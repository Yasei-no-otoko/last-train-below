# SPDX-License-Identifier: MIT
"""Generate the fixed camera cubatures for Last Train Below.

An independent Fourier-moment optimizer for a box pixel, circular pupil and
box shutter. Only the baked C++ tables are used by the renderer. See
docs/FILM_SAMPLING.md for the assumptions, tests and research credits.
"""

import argparse
from pathlib import Path
import os

# Pin the numerical backend to one worker before importing NumPy.
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np
from scipy.optimize import minimize
from scipy.special import j1
from scipy.spatial import cKDTree

TAU = 2 * np.pi
HEADER = Path(__file__).resolve().parents[1] / "native" / "film_samples.hpp"


def ideal(k):
    """Characteristic function of the independent target measures.
    Components are pixel XY, half-pupil XY in sensor orientation, and time.
    The disk has radius 1/2 here, so its transform is 2 J1(pi |k|)/(pi |k|).
    """
    a = np.pi * np.hypot(k[:, 2], k[:, 3])
    j = np.ones_like(a)
    nz = a > 0
    j[nz] = 2 * j1(a[nz]) / a[nz]
    return np.sinc(k[:, 0]) * np.sinc(k[:, 1]) * j * np.sinc(k[:, 4])


def modes(cut):
    """Integer frequencies in the low-frequency half disk, excluding DC."""
    q = np.arange(-int(cut), int(cut) + 1)
    x, y = np.meshgrid(q, q)
    keep = ((x > 0) | ((x == 0) & (y > 0))) & (x * x + y * y <= cut * cut)
    return np.column_stack((x[keep], y[keep])).astype("f8")


def optical_modes(count, rng, n):
    """Project glint frequencies through a signed defocus and linear motion."""
    angle = rng.uniform(0, TAU, count)
    f = np.exp(rng.uniform(np.log(0.05), np.log(1.34), count))

    def random_speed(upper):
        b = (rng.integers(0, 2, count) * 2 - 1) * np.exp(
            rng.uniform(np.log(0.12), np.log(upper), count)
        )
        b[rng.random(count) < 0.25] = 0
        return b

    r = random_speed(min(18, 1.8 * np.sqrt(n)))
    mt = random_speed(min(22, 1.8 * np.sqrt(n)))
    z = np.column_stack((f * np.cos(angle), f * np.sin(angle)))
    return np.column_stack((z, 2 * r[:, None] * z, f * mt))


def energy_modes(n, seed):
    """Soft spectral objectives, including mixed shutter and defocus projections."""
    chunks = []
    weights = []
    rng = np.random.default_rng(seed)

    def add(k, w):
        chunks.append(k)
        weights.append(np.broadcast_to(w, (k.shape[0],)).copy())

    for is_lens in [False, True]:
        fs = modes((0.75 if is_lens else 0.66) * np.sqrt(n))
        k = np.zeros((len(fs), 5))
        k[:, 2:4] = fs if is_lens else 0
        k[:, :2] = fs if not is_lens else 0
        add(k, 7.0 / (1.0 + 0.27 * np.sum(fs**2, axis=1)))
        # Additional non-periodic directions are important at the pupil edge.
        count = n
        phi = rng.uniform(0, TAU, count)
        r = rng.uniform(0.1, (0.90 if is_lens else 0.78) * np.sqrt(n), count)
        vec = np.column_stack((r * np.cos(phi), r * np.sin(phi)))
        k = np.zeros((len(vec), 5))
        j = 2 if is_lens else 0
        k[:, j : j + 2] = vec
        add(k, 1.4 / (1 + 0.08 * r * r))
    # Protect the low frequencies of projected sample combinations.
    k = optical_modes(7 * n, rng, n)
    k2 = np.sum(k**2, axis=1)
    add(k, 1.85 / (1 + 0.2 * k2))
    # Extra constraints for the chronological pixel/time projection.
    count = 4 * n
    f = np.sqrt(rng.uniform(0.0, 1.0, count)) * 1.15
    phi = rng.uniform(0, TAU, count)
    mt = rng.uniform(-1.0, 1.0, count) * np.minimum(18 * f, np.clip(0.18 * n, 4, 22))
    z = np.column_stack((f * np.cos(phi), f * np.sin(phi)))
    k = np.column_stack((z, np.zeros((count, 2)), mt))
    add(k, 1.75 / (0.5 + f * f + 0.08 * mt * mt))
    # Multi-scale projection targets in the 4D aperture/motion space.
    count = 9 * n
    f = np.clip(np.sqrt(-np.log(rng.uniform(0.001, 1.0, count))) * 0.43, 0.05, 1.25)
    phi = rng.uniform(0, TAU, count)
    mt = rng.uniform(-13, 13, count) * f
    R = rng.uniform(-7.0, 7.0, count)
    z = np.column_stack((f * np.cos(phi), f * np.sin(phi)))
    k = np.column_stack((z, 2 * R[:, None] * z, mt))
    add(k, 0.85 / (0.5 + 0.08 * np.sum(k * k, axis=1)))
    # Low-order joint modes for lens/sensor/time projections.
    for a, b in [(0, 1), (2, 3), (4, 4)]:
        count = n // 2
        k = rng.uniform(-1.4, 1.4, (count, 5))
        k[:, a : b + 1] = 0
        add(k, 0.38)
    # Wide circles of confusion in the 4K close-ups. Protect additional
    # Fourier directions on both sides of the focal plane. Most are static.
    if n >= 512:
        rng = np.random.default_rng(270811 + n)
        count = 4 * n
        phi = rng.uniform(0, TAU, count)
        f = np.clip(np.sqrt(-np.log(rng.uniform(0.001, 1.0, count))) * 0.32, 0.055, 1.1)
        radius = np.exp(rng.uniform(np.log(3), np.log(47), count))
        radius *= rng.choice([-1, 1], count)
        z = np.column_stack([f * np.cos(phi), f * np.sin(phi)])
        movement = rng.uniform(-20, 20, count)
        movement[rng.random(count) < 0.9] = 0
        k = np.column_stack([z, 2 * radius[:, None] * z, f * movement])
        add(k, 0.17 / (0.8 + 0.005 * np.square(k).sum(1)))
    return np.concatenate(chunks), np.concatenate(weights)


def initial(n, seed):
    m = n // 2
    r = np.random.default_rng(seed)
    xy = r.uniform(-0.5, 0.5, (m, 2))
    index = r.permutation(m)
    rad = 0.5 * np.sqrt((index + 0.5) / m)
    phi = np.pi * (index * (np.sqrt(5) - 1) / 2 + r.integers(0, 2, m))
    pupil = np.column_stack((np.cos(phi) * rad, np.sin(phi) * rad))
    return np.column_stack((xy, pupil))


def separation(x, n, threshold, periodic):
    # Pairs include each pupil point's reflection in the other shutter half.
    allx = np.vstack([x, -x])
    d = x[:, None, :] - allx[None, :, :]
    if periodic:
        d -= np.rint(d)
    r2 = np.einsum("ijk,ijk->ij", d, d)
    idx, jdx = np.nonzero((r2 < threshold**2) & (r2 > 1.0e-20))
    r = np.sqrt(r2[idx, jdx])
    e = threshold - r
    g = np.zeros_like(x)
    np.add.at(g, idx, d[idx, jdx] * (-4 * e / r)[:, None])
    return e @ e, g


def sparse_separation(x, n, threshold, periodic):
    """Evaluate close pairs in stable order without the dense distance matrix."""
    allx = np.vstack([x, -x])
    tree = cKDTree(allx + 0.5, boxsize=1.0) if periodic else cKDTree(allx)
    pairs = tree.query_pairs(threshold, output_type="ndarray")
    i, j = pairs[np.lexsort((pairs[:, 1], pairs[:, 0]))].T
    v = allx[i] - allx[j]
    if periodic:
        v -= np.rint(v)
    r = np.sqrt((v * v).sum(1))
    e = threshold - r
    grad = v * (-2 * e / np.maximum(1e-15, r))[:, None]
    g = np.zeros_like(allx)
    np.add.at(g, i, grad)
    np.add.at(g, j, -grad)
    return e @ e, 2 * g[: n // 2]


def optimize(n, seed):
    """Optimize a half-set; the opposite shutter half is its exact inversion."""
    m = n // 2
    k, w = energy_modes(n, seed=100000 + n)
    truth = ideal(k)
    k *= TAU
    t = (np.arange(m) + 0.5) / n - 0.5
    x0 = initial(n, seed + 6743 * n)
    kt = np.ascontiguousarray(k[:, :4].T)
    kt_time = t[:, None] * k[:, 4]

    if n >= 512:
        pairs, weight, gap = sparse_separation, 7.0, (0.688, 0.732)
    else:
        pairs, weight, gap = separation, 3.5, (0.675, 0.655)

    def objective(x):
        # Cosines suffice because an inversion-symmetric sample has zero
        # imaginary component. The objective and its gradients use FP64.
        x = x.reshape(m, 4)
        ph = x @ kt + kt_time
        res = np.cos(ph).mean(0) - truth
        loss = res @ (w * res)
        # Reuse the phase matrix to limit memory for the larger fits.
        np.sin(ph, out=ph)
        ph *= (-2 / m) * w * res
        g = ph @ kt.T
        # Deviation from a uniform sensor square and constant-radiance pupil.
        z = np.column_stack([x, t])
        cov = z.T @ z / m - np.diag(
            [1 / 12, 1 / 12, 1 / 16, 1 / 16, (1 - 1 / n**2) / 12]
        )
        loss += 3200.0 * np.sum(cov**2)
        g += (12800.0 / m * z @ cov)[:, :4]
        pupil = x[:, 2:]
        radius = np.sqrt(np.sum(pupil * pupil, axis=1))
        bad = np.maximum(radius - 0.499995, 0.0)
        loss += 75.0 * (bad @ bad)
        g[:, 2:] += 150.0 * pupil * (bad / np.maximum(radius, 1.0e-16))[:, None]
        for i, thresh, periodic in [(0, gap[0], True), (2, gap[1], False)]:
            e, d = pairs(x[:, i : i + 2], n, thresh / np.sqrt(n), periodic)
            loss += weight * e
            g[:, i : i + 2] += weight * d
        return loss, g.ravel()

    result = minimize(
        objective,
        x0.ravel(),
        jac=True,
        method="L-BFGS-B",
        bounds=[(-0.499999, 0.499999)] * x0.size,
        options={"maxiter": 320, "ftol": 5.0e-13, "gtol": 1.0e-9},
    )
    x = result.x.reshape(m, 4)
    x[:, 2:] /= np.maximum(1, np.linalg.norm(x[:, 2:], axis=1) / 0.4999999)[:, None]
    z = np.column_stack((x, t)).astype("f4").astype("f8")
    points = np.vstack([z, -z[::-1]])
    return points


def constraints(n):
    fs = modes(0.46 * np.sqrt(n))
    fl = modes(0.39 * np.sqrt(n))
    K = np.zeros((len(fs) + len(fl), 5))
    K[: len(fs), :2] = fs
    K[len(fs) :, 2:4] = fl
    return K


def lock(x):
    """Enforce low modes and covariance with minimum-norm Gauss-Newton steps.

    Symmetry already fixes all first moments. The shutter is strictly
    chronological: its midpoint times are constants, never optimization
    variables. The last diagonal entry of its covariance is left alone.
    """
    z = x[: len(x) // 2].copy()
    n, m = len(x), len(z)
    K = constraints(n)
    target = ideal(K)
    k = K * TAU
    mu = np.diag([1 / 12, 1 / 12, 1 / 16, 1 / 16, 0])
    a, b = np.triu_indices(5)
    a, b = a[:-1], b[:-1]
    eye = np.eye(5)[:, :4]
    for step in range(25):
        phase = k @ z.T
        d = (z.T @ z / m - mu)[a, b] * 12.0
        residual = np.concatenate((np.cos(phase).mean(1) - target, d))
        if max(abs(residual)) < 2e-12:
            break
        j1 = -np.sin(phase)[:, :, None] * k[:, None, :4] / m
        j2 = (
            z[:, a].T[:, :, None] * eye[b, None, :]
            + z[:, b].T[:, :, None] * eye[a, None, :]
        ) * (12.0 / m)
        J = np.concatenate((j1, j2))
        # Active boundary constraints suppress outward normal steps on
        # the circle and freeze outward-pointing coordinates on the square.
        for _ in range(4):
            A = J.reshape(len(J), 4 * m)
            delta = -(
                A.T @ np.linalg.solve(A @ A.T + 1.0e-12 * np.eye(len(J)), residual)
            ).reshape(m, 4)
            sat = (np.abs(z[:, :2]) > 0.499995) & (delta[:, :2] * z[:, :2] > 0)
            J[:, :, :2][:, sat] = 0
            zz = z[:, 2:4]
            dd = delta[:, 2:]
            ring = (np.linalg.norm(zz, axis=1) > 0.499995) & (
                np.sum(dd * zz, axis=1) > 0
            )
            normal = zz[ring] / np.linalg.norm(zz[ring], axis=1)[:, None]
            J[:, ring, 2:] -= (J[:, ring, 2:] * normal[None, :, :]).sum(
                axis=2, keepdims=True
            ) * normal[None, :, :]
            if not np.any(sat) and not np.any(ring):
                break
        z[:, :4] += delta
        z[:, :2] = np.clip(z[:, :2], -0.499999, 0.499999)
        z[:, 2:4] /= np.maximum(1, np.linalg.norm(z[:, 2:4], axis=1) / 0.499999)[
            :, None
        ]
    return np.vstack([z, -z[::-1]]).astype("f4").astype("f8")


def spread_glints(points):
    """Reduce close pairs after projection and restore the Fourier constraints."""
    n = len(points)
    root = np.sqrt(n)

    def refine(half):
        half[:, :2] = np.clip(half[:, :2], -0.499999, 0.499999)
        half[:, 2:4] /= np.maximum(1, np.linalg.norm(half[:, 2:4], axis=1) / 0.499999)[
            :, None
        ]
        return lock(np.vstack([half, -half[::-1]]))

    # Projected position divided by twice the signed defocus radius.
    # Test two magnitudes on each side of focus, plus the pupil alone.
    for _ in range(3):
        half = points[: n // 2].copy()
        move = np.zeros_like(half)
        for scale in (-1.1, -0.55, 0.55, 1.1):
            shear = scale / root
            p = half[:, 2:4] + shear * half[:, :2]
            _, grad = separation(p, n, 0.68 / root, False)
            move[:, 2:4] += grad
            move[:, :2] += grad * shear
        _, grad = separation(half[:, 2:4], n, 0.74 / root, False)
        move[:, 2:4] += grad * 2
        points = refine(half - 0.030 * move)

    # The moment correction can bring an isolated pair too close together.
    for _ in range(12):
        half = points[: n // 2].copy()
        for col in (0, 2):
            _, grad = separation(half[:, col : col + 2], n, 0.65 / root, col == 0)
            half[:, col : col + 2] -= 0.185 * grad
        points = refine(half)
        if all(
            separation(points[: n // 2, c : c + 2], n, 0.608 / root, c == 0)[0] == 0
            for c in (0, 2)
        ):
            return points
    raise RuntimeError("Unresolved sample collisions")


SEEDS = {32: 8, 64: 11, 128: 2, 256: 3, 512: 2, 1024: 2}


def header(tables):
    """Convert the optimizer's screen-down half-disk to a world-up unit pupil."""
    out = [
        "// SPDX-License-Identifier: MIT",
        "// Generated by tools/film_samples.py. See docs/FILM_SAMPLING.md.",
        "#pragma once",
        "",
        "namespace film_samples {",
        "struct Sample {",
        "    float sensorX, sensorY; // Pixel offsets, positive right and down.",
        "    float pupilX, pupilY;   // Unit pupil, positive right and up.",
        "};",
        "",
        "// The second half is the inverted first half in reverse shutter order.",
        "inline constexpr Sample samples[] = {",
    ]
    offsets = {}
    offset = 0
    for n, points in tables.items():
        offsets[n] = offset
        out.append(f"    // {n} samples")
        for row in points[: n // 2, :4]:
            scaled = (row * np.array([1.0, 1.0, 2.0, -2.0])).astype(np.float32)
            values = ", ".join(f"{v:.8e}f" for v in scaled)
            out.append("    {" + values + "},")
        offset += n // 2
    out.extend(
        [
            "};",
            "",
            "// False leaves out untouched so that other sample counts can use a fallback.",
            "inline constexpr bool lookup(unsigned index, unsigned count, Sample& out) {",
            "    if (index >= count) return false;",
            "    unsigned offset = 0;",
            "    switch (count) {",
        ]
    )
    for n, start in offsets.items():
        out.append(f"        case {n}u: offset = {start}u; break;")
    out.extend(
        [
            "        default: return false;",
            "    }",
            "    const bool inverse = index >= count / 2u;",
            "    const unsigned i = inverse ? count - 1u - index : index;",
            "    const auto& p = samples[offset + i];",
            "    out = inverse ? Sample{-p.sensorX, -p.sensorY, -p.pupilX, -p.pupilY} : p;",
            "    return true;",
            "}",
            "} // namespace film_samples",
            "",
        ]
    )
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="replace the generated header"
    )
    args = parser.parse_args()
    tables = {}
    for n, seed in SEEDS.items():
        points = lock(optimize(n, seed))
        if n >= 512:
            points = spread_glints(points)
        k = constraints(n)
        residual = np.exp(1j * TAU * points @ k.T).mean(axis=0) - ideal(k)
        maximum = n * np.max(np.abs(residual) ** 2)
        if maximum > 1.0e-8:
            raise RuntimeError(f"Failed spectral target at {n} samples ({maximum:.3g})")
        if not np.all(np.linalg.norm(points[:, 2:4], axis=1) <= 0.5):
            raise RuntimeError("Pupil sample outside disk")
        if not np.all(np.abs(points[:, :2]) <= 0.5):
            raise RuntimeError("Pixel sample outside square")
        print(
            f"{n} samples, largest constrained-mode error power {maximum:.3g}",
            flush=True,
        )
        tables[n] = points
    text = header(tables)
    if args.write:
        HEADER.write_text(text, encoding="utf-8", newline="\n")
        print("Wrote", HEADER.name)
    elif HEADER.read_text(encoding="utf-8") != text:
        raise SystemExit(
            "Baked tables differ from this numerical build. See docs/FILM_SAMPLING.md."
        )
    else:
        print("Matched all baked tables")


if __name__ == "__main__":
    main()
