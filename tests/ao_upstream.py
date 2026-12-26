"""Compare the WGSL disk tracer with immutable upstream HLSL on identical G-buffers."""
import argparse
from pathlib import Path
import subprocess
import sys
import urllib.request

import numpy as np
import wgpu

sys.dont_write_bytecode = True
from ao_gpu import Graph, ROOT, TU, corner, read

sys.path.insert(0, str(ROOT.parent / "tools"))
from ao_luts import RAW, checked

HEADERS = {
    "CORTAOBase.h": "bcfafa412c97849ce35f5a7eed97541f10145f9914608ce1860a148e314aa6f6",
    "CORTAOMainPass.h": "cb7e597412e9905d68895215085367ed0b4361488636e43445591619c16cee4b",
}
BUILD = ROOT.parent / "build" / "ao"


def compile_reference(dxc, fetch):
    include = BUILD / "upstream" / "src" / "shaders"
    include.mkdir(parents=True, exist_ok=True)
    for name, digest in HEADERS.items():
        source = include / name
        if fetch:
            with urllib.request.urlopen(RAW + "src/shaders/" + name, timeout=60) as stream:
                source.write_bytes(checked(name, stream.read(65536), digest))
        checked(name, source.read_bytes(), digest)
    spv = BUILD / "upstream.spv"
    subprocess.run([dxc, "-T", "cs_6_6", "-E", "main", "-spirv", "-fspv-target-env=vulkan1.1",
                    "-HV", "2018", "-O3", "-I", str(include),
                    str(Path(__file__).with_name("ao_reference.hlsl")), "-Fo", str(spv)], check=True)
    return spv.read_bytes()


def instrumented_shader():
    text = (ROOT / "shaders" / "ao-main.wgsl").read_text(encoding="utf-8")
    marker = "let bits = aoTrace(ctx);"
    assert text.count(marker) == 1
    output = "@group(0) @binding(6) var masks: texture_storage_2d<r32uint, write>;\n"
    return output + text.replace(marker, marker + "\n    textureStore(masks, p, vec4u(bits));")


def compare_shader(graph, code):
    device = graph.d
    w, h = graph.wh
    pipeline = device.create_compute_pipeline(
        layout="auto", compute={"module": device.create_shader_module(code=code), "entry_point": "main"})
    usage = TU.STORAGE_BINDING | TU.COPY_SRC
    color = device.create_texture(size=(w, h, 1), format="rgba16float", usage=usage)
    masks = device.create_texture(size=(w, h, 1), format="r32uint", usage=usage)
    resources = graph.main_inputs + [color.create_view(), masks.create_view()]
    group = device.create_bind_group(layout=pipeline.get_bind_group_layout(0), entries=[
        {"binding": idx, "resource": r} for idx, r in enumerate(resources)])
    enc = device.create_command_encoder()
    cp = enc.begin_compute_pass()
    cp.set_pipeline(pipeline)
    cp.set_bind_group(0, group)
    cp.dispatch_workgroups((w + 15) // 16, (h + 15) // 16)
    cp.end()
    device.queue.submit([enc.finish()])
    return read(device.queue, masks), read(device.queue, color)


def run(spv):
    adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    print(adapter.info)
    # DXC emits read-write decorations for the two test UAVs.
    device = adapter.request_device_sync(required_features=["texture-adapter-specific-format-features"])
    w, h = 257, 153
    graph = Graph(device, w, h)
    jitter = (.375, -.125)
    g, k = corner(w, h, jitter)
    y, x = np.indices((h, w))
    # Multiple scales and tilted normals across densely occluded silhouettes.
    for cx, cy, z, r in [(66, 64, 4.25, 24), (k, 104, 3.75, 19), (94, 36, 4.6, 7)]:
        nx, ny = (x - cx) / r, (cy - y) / r
        nz = np.sqrt(np.clip(1 - nx ** 2 - ny ** 2, 0, 1))
        sphere = np.stack([nx, ny, nz, z - nz * r * z / h], axis=-1)
        g[nz > 0] = sphere[nz > 0]
    g[20:120, 25:28] = [0, 0, 1, 4.65]
    graph.set_scene(g, jitter=jitter)
    graph.render()
    a, colors_a = compare_shader(graph, spv)
    b, colors_b = compare_shader(graph, instrumented_shader())
    occupied = (a | b) != 0
    assert occupied.sum() > 1000
    changed = np.count_nonzero(a != b)
    mask_error = changed / occupied.sum()
    vis_error = np.abs(colors_a[occupied, 3] - colors_b[occupied, 3]).mean()
    angular = np.sum(colors_a[:, :, :3] * colors_b[:, :, :3], axis=-1)
    norm = np.linalg.norm(colors_a[:, :, :3], axis=-1) * np.linalg.norm(colors_b[:, :, :3], axis=-1)
    angle = np.degrees(np.arccos(np.clip(angular / norm, -1, 1)))
    print(f"Non-empty pixels {occupied.sum()}/{w*h}, mask mismatches {changed} "
          f"({mask_error:.4%}), visibility MAE {vis_error:.6f}, "
          f"mean bent-normal error {angle[occupied].mean():.5f} degrees")
    # Trigonometric precision, FMA contraction and UV rounding are backend-dependent.
    assert mask_error < .01 and vis_error < .002 and angle[occupied].mean() < .15


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dxc", default="dxc", help="DXC executable built with SPIR-V support")
    parser.add_argument("--fetch", action="store_true", help="download two pinned upstream headers")
    args = parser.parse_args()
    run(compile_reference(args.dxc, args.fetch))
