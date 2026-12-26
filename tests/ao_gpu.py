"""Standalone GPU readback tests for the CORTAO passes. See docs/CORTAO.md."""
import argparse
from pathlib import Path

import numpy as np
import wgpu

ROOT = Path(__file__).resolve().parents[1] / "web"
BU = wgpu.BufferUsage
TU = wgpu.TextureUsage
LEVELS = 6


def upload(queue, texture, data, stride):
    queue.write_texture({"texture": texture}, data, {"bytes_per_row": stride}, texture.size)


def read(queue, texture, level=0):
    w, h, _ = texture.size
    w, h = max(w >> level, 1), max(h >> level, 1)
    is_uint = texture.format == "r32uint"
    data = queue.read_texture(
        {"texture": texture, "mip_level": level},
        {"bytes_per_row": (4 if is_uint else 8) * w},
        (w, h, 1),
    )
    if is_uint:
        return np.frombuffer(data, "<u4").reshape(h, w)
    return np.frombuffer(data, "<f2").reshape(h, w, 4).astype("f4")


class Graph:
    def __init__(self, device, width, height, timing=False):
        self.d = device
        self.wh = width, height
        self.uniform = device.create_buffer(size=256, usage=BU.UNIFORM | BU.COPY_DST)
        self.normal_z = device.create_texture(size=(*self.wh, 1), format="rgba16float",
                                              usage=TU.TEXTURE_BINDING | TU.COPY_DST)
        rw = TU.TEXTURE_BINDING | TU.STORAGE_BINDING | TU.COPY_SRC
        self.packed = device.create_texture(size=(*self.wh, 1), format="r32uint",
                                            usage=rw, mip_level_count=LEVELS)
        self.raw = device.create_texture(size=(*self.wh, 1), format="rgba16float", usage=rw)
        self.filtered = device.create_texture(size=(*self.wh, 1), format="rgba16float", usage=rw)

        def lut(name, w, h, fmt):
            data = (ROOT / "assets" / f"ao-{name}.bin").read_bytes()
            tex = device.create_texture(size=(w, h, 1), format=fmt,
                                        usage=TU.COPY_DST | TU.TEXTURE_BINDING)
            upload(device.queue, tex, data, 2 * w)
            return tex.create_view()

        def pipeline(name):
            src = (ROOT / "shaders" / f"ao-{name}.wgsl").read_text(encoding="utf-8")
            module = device.create_shader_module(label=name, code=src)
            return device.create_compute_pipeline(layout="auto", label=name,
                                                   compute={"module": module, "entry_point": "main"})

        self.jobs = []

        def job(shader, resources, level=0, group=8):
            entries = [{"binding": i, "resource": r} for i, r in enumerate(resources)]
            bg = device.create_bind_group(layout=shader.get_bind_group_layout(0), entries=entries)
            dims = [(max(v >> level, 1) + group - 1) // group for v in self.wh]
            self.jobs.append((shader, bg, dims))

        uniform = {"buffer": self.uniform, "size": 256}
        g = self.normal_z.create_view()
        mips = [self.packed.create_view(base_mip_level=i, mip_level_count=1) for i in range(LEVELS)]
        job(pipeline("pack"), [uniform, g, mips[0]])
        mip = pipeline("mip")
        for i in range(1, LEVELS):
            job(mip, [mips[i - 1], mips[i]], level=i)
        self.main_inputs = [uniform, g, self.packed.create_view(),
                            lut("occluder", 24, 384, "r16uint"),
                            lut("bent", 256, 256, "rg8snorm")]
        job(pipeline("main"), self.main_inputs + [self.raw.create_view()], group=16)
        job(pipeline("filter"), [g, self.raw.create_view(), self.filtered.create_view()])
        self.timing = timing
        if timing:
            self.queries = device.create_query_set(type="timestamp", count=2 * len(self.jobs))
            self.output = device.create_buffer(size=16 * len(self.jobs),
                                               usage=BU.QUERY_RESOLVE | BU.COPY_SRC)

    def set_scene(self, pixels, rotation=None, radius=1.5, jitter=(0, 0), flags=0):
        u = np.zeros((16, 4), dtype="<f4")
        u[:3, :3] = np.eye(3) if rotation is None else rotation.T
        u[2, :3] *= -1
        u[:3, 3] = 0.5, self.wh[0] / self.wh[1], radius
        u[5] = *self.wh, *jitter
        u[7, 3] = flags
        self.d.queue.write_buffer(self.uniform, 0, u)
        upload(self.d.queue, self.normal_z, np.ascontiguousarray(pixels, dtype="<f2"), 8 * self.wh[0])

    def render(self):
        encoder = self.d.create_command_encoder()
        for i, (pipeline, resources, dims) in enumerate(self.jobs):
            stamp = None
            if self.timing:
                stamp = {"query_set": self.queries, "beginning_of_pass_write_index": 2 * i,
                         "end_of_pass_write_index": 2 * i + 1}
            cp = encoder.begin_compute_pass(timestamp_writes=stamp)
            cp.set_pipeline(pipeline)
            cp.set_bind_group(0, resources)
            cp.dispatch_workgroups(*dims)
            cp.end()
        if self.timing:
            encoder.resolve_query_set(self.queries, 0, 2 * len(self.jobs), self.output, 0)
        self.d.queue.submit([encoder.finish()])
        if self.timing:
            times = np.frombuffer(self.d.queue.read_buffer(self.output), "<u8").reshape(-1, 2)
            spans = times[:, 1] - times[:, 0]
            return [spans[0], spans[1:LEVELS].sum(), spans[-2], spans[-1],
                    times[-1, 1] - times[0, 0]]


def corner(width, height, jitter=(0, 0)):
    # Front wall 5 m out, meeting an inward-facing side wall at X=.4 m.
    pixels = np.full((height, width, 4), [0, 0, 1, 5], dtype="<f4")
    x = (np.arange(width) + .5 - jitter[0] - width * .5) / height
    side = x > .4 / 5
    pixels[:, side, :3] = [-1, 0, 0]
    pixels[:, side, 3] = .4 / x[side]
    return pixels, int(np.argmax(side))


def check_outputs(graph, g):
    raw = read(graph.d.queue, graph.raw)
    result = read(graph.d.queue, graph.filtered)
    for tex in (raw, result):
        assert np.isfinite(tex).all()
        assert np.all((tex[:, :, 3] >= 0) & (tex[:, :, 3] <= 1))
        visible = g[:, :, 3] > 0
        np.testing.assert_allclose(np.linalg.norm(tex[visible, :3], axis=1), 1, atol=0.001)
        assert np.all(tex[~visible] == [0, 0, 0, 1])
    # Each raw value counts the unoccluded rays, without shaping or black crush.
    assert np.all(raw[:, :, 3] * 16 == np.rint(raw[:, :, 3] * 16))
    return raw, result


def check_mips(graph, g):
    actual = read(graph.d.queue, graph.packed)
    depth = g[:, :, 3].astype("<f2").astype("<f4").view("<u4")
    np.testing.assert_array_equal(actual & np.uint32(0xfffffc00), depth)
    for level in range(1, LEVELS):
        previous = actual
        actual = read(graph.d.queue, graph.packed, level)
        y, x = np.indices(actual.shape)
        expected = previous[np.minimum(2 * y + (x & 1), previous.shape[0] - 1),
                            np.minimum(2 * x + (y & 1), previous.shape[1] - 1)]
        np.testing.assert_array_equal(actual, expected)


def check_film(graph):
    # Eight repeatable subpixel offsets. Evaluate vertical noise on a wall
    # whose geometry is constant along that axis.
    samples = [(0, -1/6), (-.25, 1/6), (.25, -7/18), (-.375, -1/18),
               (.125, 5/18), (-.125, -5/18), (.375, 1/18), (-.4375, 7/18)]

    def render(offset, flags):
        g, _ = corner(*graph.wh, offset)
        graph.set_scene(g, jitter=offset, flags=flags)
        graph.render()
        return read(graph.d.queue, graph.filtered)

    _, k = corner(*graph.wh)
    noise = []
    for flags in (2, 2 | 64):
        frames = [render(offset, flags) for offset in samples]
        average = np.mean(frames, axis=0)[16:-16, k-7:k-1, 3]
        noise.append(average.std(axis=0).mean())
        np.testing.assert_array_equal(frames[0], render(samples[0], flags))
    print(f"Eight-sample wall noise, fixed {noise[0]:.5f}, offline {noise[1]:.5f}")
    assert noise[1] < noise[0] * .85


def run_tests(device):
    # Odd sizes exercise partial workgroups and all six mip levels.
    w, h = 193, 129
    graph = Graph(device, w, h)
    flat = np.full((h, w, 4), [0, 0, 1, 5], dtype="<f4")
    graph.set_scene(flat)
    graph.render()
    a, b = check_outputs(graph, flat)
    assert np.all(a[:, :, 3] == 1) and np.all(b[:, :, 3] == 1)
    jitter = (.375, -.125)
    g, k = corner(w, h, jitter)
    graph.set_scene(g, jitter=jitter)
    graph.render()
    check_mips(graph, g)
    raw, filtered = check_outputs(graph, g)
    contact = filtered[16:-16, k-3:k, 3].mean()
    distant = filtered[16:-16, :k-48, 3].mean()
    assert contact < .91 and distant > .995, (contact, distant)
    # The unobstructed directions on the near side lean away from +X.
    assert filtered[16:-16, k-3:k, 0].mean() < -.06
    before = raw[16:-16, k-6:k, 3].std(axis=0).mean()
    after = filtered[16:-16, k-6:k, 3].std(axis=0).mean()
    assert after < before, (after, before)
    print(f"Corner visibility {contact:.4f}, far wall {distant:.4f}, "
          f"noise standard deviation {before:.4f} -> {after:.4f}")

    # The same view with a 90-degree world rotation must have identical AO.
    rot = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], dtype="<f4")
    turned = g.copy()
    turned[:, :, :3] = g[:, :, :3] @ rot.T
    graph.set_scene(turned, rotation=rot, jitter=jitter)
    graph.render()
    raw_turn, out_turn = check_outputs(graph, turned)
    for a, b in ((raw, raw_turn), (filtered, out_turn)):
        np.testing.assert_allclose(a[:, :, 3], b[:, :, 3], atol=0.001)
        np.testing.assert_allclose(a[:, :, :3] @ rot.T, b[:, :, :3], atol=0.001)

    # Deliberately overwrite an occluded region with background. Include a
    # one-pixel, two-sided object and a grazing normal at the spheremap pole.
    g[::2, k-6:k+6] = 0
    g[:, k-10] = [0, 0, 1, 2.5]
    g[:, k-11] = [0, 0, -1, 2.5]
    graph.set_scene(g)
    graph.render()
    check_outputs(graph, g)
    check_mips(graph, g)
    graph.set_scene(g, radius=0, flags=64)
    graph.render()
    raw, result = check_outputs(graph, g)
    assert np.all(raw[:, :, 3] == 1) and np.all(result[:, :, 3] == 1)
    graph.set_scene(np.zeros_like(g))
    graph.render()
    check_outputs(graph, np.zeros_like(g))
    check_film(graph)
    print("PASS: mips, 16-ray visibility, edge filtering, world rotation, background, zero radius")


def benchmark(device, count):
    # wgpu-py 0.33 does not expose timestamp period in its public queue API.
    from wgpu.backends.wgpu_native import _ffi
    ns_per_tick = _ffi.lib.wgpuQueueGetTimestampPeriod(device.queue._internal)
    for w, h in [(1920, 1080), (3840, 2160)]:
        graph = Graph(device, w, h, timing=True)
        graph.set_scene(corner(w, h)[0])
        for _ in range(5):
            graph.render()
        times = np.array([graph.render() for _ in range(count)]) * (ns_per_tick / 1e6)
        print(f"{w}x{h} synthetic corner, {count} frames, {ns_per_tick:g} ns/tick")
        for i, name in enumerate(("pack", "five mips", "main", "filter", "GPU interval incl. gaps")):
            median, p95 = np.percentile(times[:, i], [50, 95])
            print(f"  {name:<25} {median:.3f} ms median, {p95:.3f} ms p95")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", type=int, default=0, metavar="FRAMES")
    args = parser.parse_args()
    adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    print(adapter.info)
    dev = adapter.request_device_sync(required_features=["timestamp-query"] if args.benchmark else [])
    run_tests(dev)
    if args.benchmark:
        benchmark(dev, args.benchmark)
