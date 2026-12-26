# SPDX-License-Identifier: MIT
"""Compare the production caustic atlas to independent CPU ray projection."""

import argparse
from itertools import product
import math
from pathlib import Path
import re

import numpy as np
import wgpu

SHADERS = Path(__file__).resolve().parents[1] / "web" / "shaders"
DEPTHS = (7, 13, 18, 20)
INDEX = 1.335
RADIUS = 0.004652


def source(*parts):
    return "\n".join((SHADERS / f"{p}.wgsl").read_text(encoding="utf8") for p in parts)


def axis(t):
    light = np.array([-.423 + .041 * math.sin(t * .19), .82, -.27])
    return light / np.linalg.norm(light)


def autocorrelation(x):
    """Integral of two unit tents separated by x texels."""
    t = np.abs(x)
    return np.where(t < 1, (4 - 6*t*t + 3*t*t*t) / 6, np.maximum(0, 2-t)**3 / 6)


def disk_weights(radius):
    """Fit a normalized, nonnegative 5 by 5 kernel without using any scene image."""
    offsets = np.array(list(product(range(-2, 3), repeat=2)))
    symmetries = ((0, 0), (1, 0), (1, 1), (2, 0), (2, 1), (2, 2))
    groups = np.zeros((25, 6))
    for i, (x, y) in enumerate(offsets):
        key = max(abs(x), abs(y)), min(abs(x), abs(y))
        groups[i, symmetries.index(key)] = 1
    multiplicity = groups.sum(0)
    # Integrate the correlation against a continuous disk. Gauss-Legendre
    # in squared radius makes each azimuthal ring proportional to its area.
    q, w = np.polynomial.legendre.leggauss(48)
    theta = (np.arange(192) + .5) * (math.tau / 192)
    points = np.sqrt((q + 1) * .5)[:, None, None] * radius * np.stack((np.cos(theta), np.sin(theta)), 1)
    target = autocorrelation(points[:, :, None, :] - offsets[None, None, :, :]).prod(3)
    rhs = (target.mean(1).T @ (w * .5)) @ groups
    gram = groups.T @ autocorrelation(offsets[:, None, :] - offsets[None, :, :]).prod(2) @ groups
    # Six symmetry classes give 63 nonempty supports. Solve the constrained
    # least-squares problem on each, keeping the best nonnegative solution.
    best, weights = math.inf, None
    for mask in range(1, 64):
        use = np.flatnonzero(mask & (1 << np.arange(6)))
        system = np.block([[gram[np.ix_(use, use)], multiplicity[use, None]],
                           [multiplicity[None, use], np.zeros((1, 1))]])
        active = np.linalg.solve(system, np.r_[rhs[use], 1.])[:-1]
        if active.min() < -1e-8:
            continue
        candidate = np.zeros(6)
        candidate[use] = np.maximum(active, 0)
        loss = candidate @ gram @ candidate - 2 * rhs @ candidate
        if loss < best:
            best, weights = loss, candidate
    assert weights is not None and abs(multiplicity @ weights - 1) < 1e-7
    return weights


def verify_weights(show):
    cos_water = axis(0)[1]
    cos_air = math.sqrt(1 - INDEX**2 * (1 - cos_water**2))
    factor = RADIUS * math.sqrt(cos_air) / (INDEX * cos_water**2)
    rows = re.findall(r"irradiance\+=select\(vec4f\(([^)]+)\),vec4f\(([^)]+)\),light\)",
                      source("caustic"))
    for column, n in enumerate((512, 256)):
        expected = np.array([disk_weights(depth * factor * n / 18) for depth in DEPTHS]).T
        actual = np.array([np.fromstring(pair[column], sep=",") for pair in rows])
        if show:
            print(f"{n} x {n}, weights per tap in shader order")
            for row in expected:
                print("vec4f(" + ",".join(f"{v:.9f}" for v in row) + ")")
        np.testing.assert_allclose(actual, expected, atol=1e-8, rtol=0)


def surface(n, t):
    """Share only the wave parameters and the two sub-texel sample positions."""
    rows = re.findall(r"swell\(uv,t,vec2f\((-?\d+),(-?\d+)\),([\d.]+),([\d.]+)\)",
                      source("refract"))
    assert len(rows) == 20, "check the surface spectrum"
    y, x = np.indices((n, n))
    x, y = (np.concatenate((i.ravel() + .25, i.ravel() + .75)) * (18 / n) for i in (x, y))
    h, dx, dz = np.zeros((3, len(x)))
    for i, j, amplitude, offset in np.array(rows, dtype=np.float64):
        kx, kz = i * math.tau / 18, j * math.tau / 18
        phase = kx * x + kz * y + offset - .30 * t * math.sqrt(9.81 * math.hypot(kx, kz))
        h += amplitude * np.cos(phase)
        slope = -amplitude * np.sin(phase)
        dx += kx * slope
        dz += kz * slope
    scale = 1 / np.sqrt(1 + dx * dx + dz * dz)
    return x, y, h, -dx * scale, scale, -dz * scale


def emitter(light, count):
    """Equal-area angular samples in opposite pairs about the air-side axis."""
    air = light.copy()
    air[[0, 2]] *= INDEX
    air[1] = math.sqrt(1 - air[0] ** 2 - air[2] ** 2)
    if count == 1:
        return air[None, :]
    a = np.cross(air, [0, 1, 0])
    a /= np.linalg.norm(a)
    b = np.cross(air, a)
    i = np.arange(count // 2)
    u = 1 - (1 - math.cos(RADIUS)) * (i + .5) / (count // 2)
    phi = math.pi * (3 - math.sqrt(5)) * i
    delta = np.sqrt(1 - u * u)[:, None] * (np.cos(phi)[:, None] * a + np.sin(phi)[:, None] * b)
    return np.concatenate((u[:, None] * air + delta, u[:, None] * air - delta))


def transmit(ci, ct):
    s = (ci - INDEX * ct) / (ci + INDEX * ct)
    p = (ct - INDEX * ci) / (ct + INDEX * ci)
    return 1 - (s * s + p * p) / 2


def reference(n, samples, light, count):
    """Intersect horizontal planes in world metres and bin in float64."""
    x, z, h, nx, ny, nz = samples
    out = np.zeros((4, n * n))
    for ax, ay, az in emitter(light, count):
        ci = ax * nx + ay * ny + az * nz
        # Conserve the tangential wave vector, then restore unit ray length.
        tx, ty, tz = (ci * nx - ax) / INDEX, (ci * ny - ay) / INDEX, (ci * nz - az) / INDEX
        ct = np.sqrt(1 - tx * tx - ty * ty - tz * tz)
        tx -= nx * ct
        ty -= ny * ct
        tz -= nz * ct
        flat = math.sqrt(1 - (1 - ay * ay) / INDEX**2)
        w = ci / (ny * ay) * transmit(ci, ct) / transmit(ay, flat) / (2 * count)
        for layer, depth in enumerate(DEPTHS):
            distance = (depth + h) / -ty
            u = (x + tx * distance + depth * light[0] / light[1]) * (n / 18) - .5
            v = (z + tz * distance + depth * light[2] / light[1]) * (n / 18) - .5
            ix, iz = np.floor(u).astype(np.int32), np.floor(v).astype(np.int32)
            u -= ix
            v -= iz
            columns = ix & (n-1), (ix+1) & (n-1)
            for j, wy in enumerate((w * (1-v), w * v)):
                row = ((iz + j) & (n-1)) * n
                for col, wx in zip(columns, (1-u, u)):
                    out[layer] += np.bincount(row + col, wy * wx, minlength=n*n)
    return out.reshape(4, n, n).transpose(1, 2, 0)


# Exercise the actual world-to-atlas transform and receiver, one full tile
# away from the origin in each direction. Sample all four depth knots.
LOOKUP = """
@group(0) @binding(1) var sunAtlas:texture_2d<f32>;
@group(0) @binding(2) var<storage,read_write> receivers:array<vec4f>;
@group(0) @binding(3) var sunDepth:texture_depth_2d;
fn receiver(q:vec2f,d:f32)->f32 {
    let xz=q-f.light.xz*(d/f.light.y);
    return readCaustic(vec3f(xz.x,20.-d,xz.y));
}
@compute @workgroup_size(8,8) fn sampleCS(@builtin(global_invocation_id) id:vec3u) {
    let n=textureDimensions(sunAtlas).x;
    let q=(vec2f(id.xy)+.5)*(18./f32(n))+vec2f(18,-18);
    receivers[id.y*n+id.x]=vec4f(receiver(q,7.),receiver(q,13.),receiver(q,18.),receiver(q,20.));
}
"""


class Atlas:
    def __init__(self, device, n, t, light):
        self.d, self.n = device, n
        bu, tu = wgpu.BufferUsage, wgpu.TextureUsage
        self.raw = device.create_buffer(size=16*n*n, usage=bu.STORAGE | bu.COPY_DST | bu.COPY_SRC)
        self.samples = device.create_buffer(size=16*n*n, usage=bu.STORAGE | bu.COPY_SRC)
        self.texture = device.create_texture(size=(n, n, 1), format="rgba16float",
                                             usage=tu.STORAGE_BINDING | tu.TEXTURE_BINDING | tu.COPY_SRC)
        frame = np.zeros((16, 4), "<f4")
        frame[3, 3], frame[6, :3], frame[7, 1] = t, light, float(n == 256)
        uniform = device.create_buffer_with_data(data=frame, usage=bu.UNIFORM)
        atlas = self.texture.create_view()

        def pipeline(code, name, *resources):
            module = device.create_shader_module(code=code)
            p = device.create_compute_pipeline(layout="auto", compute={"module": module, "entry_point": name})
            entries = [{"binding": i, "resource": r}
                       for i, r in enumerate(({"buffer": uniform}, *resources))]
            group = device.create_bind_group(layout=p.get_bind_group_layout(0), entries=entries)
            return p, group

        scatter = source("frame", "refract")
        flat = re.sub(r"let h=seaLens\([^;]+\);", "let h=vec3f(0.);", scatter)
        assert flat != scatter
        self.scatter = pipeline(scatter, "refractCS", {"buffer": self.raw})
        self.flat = pipeline(flat, "refractCS", {"buffer": self.raw})
        self.focus = pipeline(source("frame", "caustic"), "causticCS", atlas, {"buffer": self.raw})
        self.lookup = pipeline(source("frame", "physical", "sunlight") + LOOKUP,
                               "sampleCS", atlas, {"buffer": self.samples})

    def run(self, flat=False):
        n, queue = self.n, self.d.queue
        encoder = self.d.create_command_encoder()
        encoder.clear_buffer(self.raw)
        for i, (pipeline, group) in enumerate((self.flat if flat else self.scatter,
                                                self.focus, self.lookup)):
            work = encoder.begin_compute_pass()
            work.set_pipeline(pipeline)
            work.set_bind_group(0, group)
            work.dispatch_workgroups(n // 8, n // 4 if i == 0 else n // 8)
            work.end()
        queue.submit([encoder.finish()])
        shape = n, n, 4
        raw = np.frombuffer(queue.read_buffer(self.raw), "<u4").reshape(shape)
        samples = np.frombuffer(queue.read_buffer(self.samples), "<f4").reshape(shape)
        buf = queue.read_texture({"texture": self.texture}, {"bytes_per_row": n*8}, (n, n, 1))
        atlas = np.frombuffer(buf, "<f2").reshape(shape).astype(np.float64)
        totals = raw.sum((0, 1))
        assert totals.min() == totals.max(), "lost power in integer splats"
        assert np.all(np.isfinite(atlas)) and atlas.min() >= 0
        np.testing.assert_allclose(atlas.mean((0, 1)), 1, atol=.002)
        assert np.sqrt(np.mean((samples - atlas)**2)) < .0005, "receiver or wrap mismatch"
        if flat:
            # The last disk sum can round to the adjacent half below unity.
            assert np.all(raw == 4096), "a flat surface should give uniform flux"
            np.testing.assert_allclose(atlas, 1, atol=2**-11)
        return raw / 4096, atlas


def compare(device, n, t, count):
    light = axis(t)
    graph = Atlas(device, n, t, light)
    graph.run(flat=True)
    bins, filtered = graph.run()
    samples = surface(n, t)
    center = reference(n, samples, light, 1)
    disk = reference(n, samples, light, count)
    print(f"{n} x {n}, t={t:g}s, {count} source directions")
    print("depth   mean     center RMS    disk RMS   RMS/contrast   correlation")
    for i, depth in enumerate(DEPTHS):
        rms = np.sqrt(np.mean((bins[..., i] - center[..., i])**2))
        err = np.sqrt(np.mean((filtered[..., i] - disk[..., i])**2))
        corr = np.corrcoef(filtered[..., i].ravel(), disk[..., i].ravel())[0, 1]
        normalized = err / disk[..., i].std()
        print(f"{depth:3} m  {filtered[..., i].mean():.6f}   {rms:.6f}    {err:.6f}"
              f"     {normalized:.6f}     {corr:.6f}")
        assert rms < .002 and normalized < .10 and corr > .995, f"failed at {depth} m"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, choices=[256, 512], default=512)
    parser.add_argument("--time", type=float, default=0)
    parser.add_argument("--directions", type=int, choices=[32, 64, 128], default=64)
    parser.add_argument("--weights", action="store_true", help="just derive and verify the two filter tables")
    args = parser.parse_args()
    verify_weights(args.weights)
    if args.weights:
        raise SystemExit
    adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    print(adapter.info, flush=True)
    compare(adapter.request_device_sync(), args.size, args.time, args.directions)
