"""GPU conformance tests for the production shader library. See docs/TRANSPARENCY.md."""
import argparse
import math
from pathlib import Path
import random
import shutil
import struct
import subprocess

import numpy as np
import wgpu


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/oit"
SCANS = ("oitScanPixels", "oitScanBlocks", "oitScanGroups", "oitScanAdd")
RESOLVE = "oitTestResolve"
U = wgpu.BufferUsage


def compile_native(dxc):
    """Check actual backend ABI, including balanced DXC interlocks."""
    for vk, ext in [(False, "dxil"), (True, "spv")]:
        out = OUT / ("OitInsertPS." + ext)
        listing = OUT / ("OitInsertPS." + ext + ".txt")
        args = [dxc, "-E", "OitInsertPS", "-T", "ps_6_6", "-HV", "2018", "-O3", "-WX"]
        if vk:
            args.extend(["-spirv", "-fspv-target-env=vulkan1.2",
                         "-fspv-extension=SPV_EXT_fragment_shader_interlock"])
        subprocess.run([*args, "-Fo", out, "-Fc", listing, ROOT / "native/oit.hlsl"], check=True)
        text = listing.read_text(encoding="utf8")
        if vk:
            assert "PixelInterlockOrderedEXT" in text and "EarlyFragmentTests" in text
            begin, end = "OpBeginInvocationInterlockEXT", "OpEndInvocationInterlockEXT"
            assert text.count(begin) == text.count(end) == 1 and text.index(begin) < text.index(end)
            for name, slot in zip(("Params", "Counts", "Layers", "Scratch", "Stats"), (0, 1, 3, 4, 5)):
                assert f"%oit{name} Binding {slot}" in text
                assert f"%oit{name} DescriptorSet 1" in text
            for i in range(3):
                assert f"%in_var_LOC{i} Location {i}" in text
            for name in ("Counts", "Layers", "Scratch"):
                assert f"%oit{name} Coherent" in text
            if validator := shutil.which("spirv-val"):
                subprocess.run([validator, "--target-env", "vulkan1.2", out], check=True)
        else:
            assert "Raster Ordered UAVs" in text and "nointerpolation" in text
        print("Compiled and checked", ext)


def record(distance, key, rgba):
    return struct.unpack("<4I", struct.pack("<fI4e", distance, key, *rgba))


def scene(width, height):
    rng = random.Random(1817)
    pixels = []
    for p in range(width * height):
        records = []
        n = (0, 1, 7, 8, 9, 17, 31, 90)[p % 8]
        for j in range(n):
            alpha = rng.choice((0.0, 1/256, 1/16, 1/8, 1/4))
            color = (rng.random()*2, rng.random()*0.12, rng.random()*0.33, alpha)
            records.append(record(rng.choice((0.5, 1.25, 3, 4, 8, 10, 13)), j % 3, color))
        rng.shuffle(records)
        pixels.append(records)
    # Several batches of exactly coincident same-key fragments.
    pixels[5] = [record(3, 11, (0.1, 0.2, 0.0, 0.016))] * 47
    # Intersecting red/blue surfaces swap visibility halfway through a row.
    for i in range(width):
        u = (i + 0.5) / width
        pixels[width+i] = [record(1+u, 1, (1, 0, 0, 0.5)), record(2-u, 2, (0, 0, 1, 0.5))]
    # A deep pixel exercises the unbounded-size heap path.
    pixels[-1] = [record(0.4+j/100, j, (0.03, 0.01, 0.0, 0.002)) for j in reversed(range(513))]
    return pixels


def reference(pixels, width, origin):
    """Independent closed form. Evaluate transmission from the eye to each surface."""
    result = []
    sigma = np.array((0.42, 0.18, 0.077))

    def transmission(d):
        thickness = max(d-1.25, 0) + 1.75 * max(d-7.5, 0)
        return np.exp(-sigma * thickness)

    for index, layers in enumerate(pixels):
        x = origin[0] + index % width
        tint = np.array((0.065 + (x % 3)*0.01, 0.22, 0.39))
        rgb = tint.copy()
        visibility = 1
        for packed in sorted(layers):
            d, _, r, g, b, a = struct.unpack("<fI4e", struct.pack("<4I", *packed))
            if d > 12:
                break
            rgb += visibility * transmission(d) * (np.array((r, g, b)) - a*tint)
            visibility *= 1-a
        rgb += visibility * transmission(12) * (np.array([2, 0.7, 0.55]) - tint)
        result.append(rgb)
    return np.asarray(result)


def check_native(player, dxc, shaderc):
    """Run the native interlock PS and common resolve with the production graph."""
    module = OUT / "test.wgsl"
    module.write_text("\n".join((ROOT / p).read_text(encoding="utf8")
        for p in ("web/shaders/oit.wgsl", "tools/test-oit.wgsl")), encoding="utf8")
    entries = subprocess.check_output([shaderc, module, OUT, "oitNativeVS", "oitNativeCS"], text=True)
    for line in entries.splitlines():
        name, stage, symbol = line.split()
        subprocess.run([dxc, "-E", symbol, "-T", stage+"_6_6", "-HV", "2018", "-O3",
                        "-Wno-conversion", "-Wno-parentheses-equality", "-Fo",
                        OUT/(name+".dxil"), OUT/(name+".hlsl")], check=True)

    pixels = []
    for y in range(8):
        for x in range(32):
            u, v = (x+0.5)/32, (y+0.5)/8
            depth = 37 if u < 0.5 + 0.5*v else 4
            records = [record(1+u, 1, (1, 0, 0, 0.5)), record(2-u, 2, (0, 0, 1, 0.5))]
            for k in range(2, depth):
                if k < 24:
                    records.append(record(3, 11, (0.0625, 0.015625, 0.03125, 0.03125)))
                elif k < 33:
                    records.append(record(4.5, 7, ((k-23)/16, 0.03125, 0.125, 0.0625)))
                else:
                    records.append(record(9.5-(k-33)*0.5, k, (0.01, 0.25, 0.125, 0.2)))
            pixels.append(records)
    expected = reference(pixels, 32, (0, 0))
    images = {}
    for backend in ("dx12", "vulkan"):
        for order in (0, 1):
            path = OUT / f"{backend}-{order}.rgba16f"
            subprocess.run([player, backend, OUT, path, str(order)], check=True)
            result = np.fromfile(path, "<f2").reshape(256, 4)
            spill = OUT / f"{backend}-{order}-spill.rgba16f"
            subprocess.run([player, backend, OUT, spill, str(order), "--spill"], check=True)
            assert path.read_bytes() == spill.read_bytes(), "Sparse pool replay changed a pixel"
            np.testing.assert_array_equal(result[:, 3], 1)
            np.testing.assert_allclose(result[:, :3], expected, rtol=0.001, atol=2e-6)
            if order == 0:
                images[backend] = result
            else:
                np.testing.assert_array_equal(images[backend], result)
                print(backend, "reversed result matches, max error", abs(result[:, :3]-expected).max())
    print("APIs produced identical bytes:", images["dx12"].tobytes() == images["vulkan"].tobytes())


class Gpu:
    def __init__(self):
        adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
        self.dev = d = adapter.request_device_sync()
        print(adapter.info["device"], adapter.info["backend_type"], adapter.info["description"])
        self.queue = d.queue
        source = (ROOT/"web/shaders/oit.wgsl").read_text(encoding="utf8")
        source += "\n" + (ROOT/"tools/test-oit.wgsl").read_text(encoding="utf8")
        module = d.create_shader_module(code=source)
        fs, cs = wgpu.ShaderStage.FRAGMENT, wgpu.ShaderStage.COMPUTE

        def layout(items):
            return d.create_bind_group_layout(entries=[
                {"binding": i, "visibility": stages, "buffer": {"type": kind}}
                for i, (stages, kind) in enumerate(items)])

        self.scene = layout([(fs, "read-only-storage")] * 2 + [(cs, "storage")])
        self.oit = layout([(cs | fs, "uniform")] + [(cs | fs, "storage")] * 5)
        shared = d.create_pipeline_layout(bind_group_layouts=[self.scene, self.oit])
        self.pipeline = {e: d.create_compute_pipeline(layout=shared,
                         compute={"module": module, "entry_point": e}) for e in (*SCANS, RESOLVE)}
        self.render = d.create_render_pipeline(layout=shared,
            vertex={"module": module, "entry_point": "oitTestVS"},
            fragment={"module": module, "entry_point": "oitTestPS", "targets": [{"format": "r8unorm"}]})

    def buffer(self, size, data=None, usage=U.STORAGE):
        b = self.dev.create_buffer(size=size, usage=usage | U.COPY_DST | U.COPY_SRC)
        if data is not None:
            self.queue.write_buffer(b, 0, data)
        return b

    def group(self, layout, buffers):
        return self.dev.create_bind_group(layout=layout, entries=[
            {"binding": i, "resource": {"buffer": b}} for i, b in enumerate(buffers)])

    def read(self, buffer, dtype="<u4"):
        return np.frombuffer(self.queue.read_buffer(buffer), dtype=dtype).copy()

    def resize(self, width, height, capacity, origin=(0, 0), pixels=None, native=False):
        self.width, self.height, self.origin = width, height, origin
        n = width * height
        blocks = (n+255)//256
        groups = (blocks+255)//256
        self.dispatch = (blocks, groups, 1, blocks)
        self.counts = self.buffer(4*n)
        self.offsets = self.buffer(4*(n+1))
        self.layers = self.buffer(capacity*16)
        self.scratch = self.buffer(48*n if native else 4*(blocks+groups))
        self.stats = self.buffer(32)
        self.output = self.buffer(16*n if pixels is not None else 16)
        self.groups = []
        for mode in range(5):
            cb = self.buffer(32, struct.pack("<8I", *origin, width, height, capacity, mode, 0, 0), U.UNIFORM)
            self.groups.append(self.group(self.oit,
                [cb, self.counts, self.offsets, self.layers, self.scratch, self.stats]))
        spans, data = [(0, 0)], [(0, 0, 0, 0)]
        if pixels is not None and not native:
            spans = []
            for row in pixels:
                spans.append((len(data), len(row)))
                data.extend(row)
        self.g0 = self.group(self.scene, [self.buffer(8*len(spans), np.array(spans, "<u4")),
            self.buffer(16*len(data), np.array(data, "<u4")), self.output])

    def compute(self, commands, mode, dispatches):
        p = commands.begin_compute_pass()
        p.set_bind_group(0, self.g0)
        p.set_bind_group(1, self.groups[mode])
        for e, x, y in dispatches:
            p.set_pipeline(self.pipeline[e])
            p.dispatch_workgroups(x, y)
        p.end()

    def scan(self, commands):
        self.compute(commands, 0, [(name, n, 1) for name, n in zip(SCANS, self.dispatch)])

    def resolve(self, commands, mode):
        self.compute(commands, mode, [(RESOLVE, (self.width+7)//8, (self.height+7)//8)])

    def web(self, pixels, width, origin=(0, 0), capacity=None, omit_last=False):
        lengths = list(map(len, pixels))
        height = len(pixels)//width
        self.resize(width, height, capacity or max(sum(lengths), 1), origin, pixels)
        texture = self.dev.create_texture(size=(width+origin[0], height+origin[1], 1),
                   format="r8unorm", usage=wgpu.TextureUsage.RENDER_ATTACHMENT)
        cmd = self.dev.create_command_encoder()
        cmd.clear_buffer(self.stats)
        cmd.clear_buffer(self.counts)
        for mode in [0, 1]:
            p = cmd.begin_render_pass(color_attachments=[{"view": texture.create_view(),
                  "load_op": "clear", "store_op": "discard", "clear_value": (0, 0, 0, 0)}])
            p.set_pipeline(self.render)
            p.set_bind_group(0, self.g0)
            p.set_bind_group(1, self.groups[mode])
            p.draw(3, max(lengths) - int(omit_last and mode == 1))
            p.end()
            if mode == 0:
                self.scan(cmd)
        self.resolve(cmd, 1)
        self.queue.submit([cmd.finish()])
        return self.read(self.output, "<f4").reshape(-1, 4)[:, :3], self.read(self.stats)

    def replay(self, pixels, width, origin):
        """Feed known front-to-back runs to the shared native resolve on the GPU."""
        n = len(pixels)
        self.resize(width, n//width, 8*n, origin, pixels, native=True)
        rows = [sorted(row) for row in pixels]
        for start in range(0, max(map(len, rows)), 8):
            layers = np.zeros((n, 8, 4), "<u4")
            counts = np.array([max(0, len(row)-start) for row in rows], "<u4")
            for j, row in enumerate(rows):
                if batch := row[start:start+8]:
                    layers[j, :len(batch)] = batch
            self.queue.write_buffer(self.layers, 0, layers)
            self.queue.write_buffer(self.counts, 0, counts)
            cmd = self.dev.create_command_encoder()
            cmd.clear_buffer(self.stats)
            self.resolve(cmd, 4 if start else 3)
            self.queue.submit([cmd.finish()])
            stats = self.read(self.stats)
            assert not any(stats[3:]), stats
            if stats[1] == 0:
                return self.read(self.output, "<f4").reshape(-1, 4)[:, :3], start//8+1
        raise AssertionError("Replay did not terminate")

    def check_scan(self, width, height):
        n = width*height
        counts = np.zeros(n, "<u4")
        counts[::127] = 1
        counts[255::256] = 17
        counts[-1] = 23
        expected = np.empty(n+1, "<u4")
        expected[0] = 0
        np.cumsum(counts, out=expected[1:])
        self.resize(width, height, int(expected[-1]))
        self.queue.write_buffer(self.counts, 0, counts)
        cmd = self.dev.create_command_encoder()
        self.scan(cmd)
        self.queue.submit([cmd.finish()])
        np.testing.assert_array_equal(self.read(self.offsets), expected)
        assert not np.any(self.read(self.counts))
        stats = self.read(self.stats)
        assert list(stats) == [expected[-1], 0, 23, 0, 0, 0, 0, 0], stats
        print(f"Scan {width}x{height} verified {n+1:,} offsets")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dxc", default=shutil.which("dxc"))
    parser.add_argument("--native-player", type=Path, help="path to the optional TestTrainOit executable")
    parser.add_argument("--shaderc", type=Path, default=ROOT/"build/shaderc/release/below-shaderc.exe")
    parser.add_argument("--uhd", action="store_true", help="also verify all 4K scan offsets")
    args = parser.parse_args()
    if args.native_player and not args.dxc:
        parser.error("--native-player requires DXC on PATH or --dxc")
    OUT.mkdir(exist_ok=True, parents=True)
    if args.dxc:
        compile_native(args.dxc)
    else:
        print("DXC unavailable. Skipping native shader compilation.")
    gpu = Gpu()
    gpu.check_scan(257, 257)
    if args.uhd:
        gpu.check_scan(3840, 2160)
    width, height = 17, 9
    origin = (7, 11)
    pixels = scene(width, height)
    expected = reference(pixels, width, origin)
    got, stats = gpu.web(pixels, width, origin)
    assert list(stats) == [sum(map(len, pixels)), 0, 513, 0, 0, 0, 0, 0], stats
    np.testing.assert_allclose(got, expected, rtol=2e-5, atol=2e-6)
    reverse, stats = gpu.web([row[::-1] for row in pixels], width, origin)
    np.testing.assert_array_equal(got, reverse)
    print(f"Reversed order identical. Maximum absolute error {abs(got-expected).max():.8g}")

    _, bad = gpu.web(pixels, width, origin, omit_last=True)
    assert bad[4] == 1, bad
    capacity = max(sum(map(len, pixels[i:i+width])) for i in range(0, len(pixels), width))
    _, overflow = gpu.web(pixels, width, origin, capacity)
    assert overflow[1] > 0 and not any(overflow[3:]), overflow
    for row in range(height):
        span = slice(row*width, (row+1)*width)
        band, flags = gpu.web(pixels[span], width, (origin[0], origin[1]+row), capacity)
        assert not any(flags[3:]) and flags[1] == 0, flags
        np.testing.assert_array_equal(got[span], band)
    print("Count mismatch detected. Scissored overflow retries reproduced the complete image.")

    result, rounds = gpu.replay(pixels, width, origin)
    np.testing.assert_allclose(result, expected, rtol=2e-5, atol=2e-6)
    assert rounds == math.ceil(513/8)
    print(f"Shared native resolve completed {rounds} batches of CPU-sorted records on the GPU.")
    if args.native_player:
        check_native(args.native_player.resolve(), args.dxc, args.shaderc)


if __name__ == "__main__":
    main()
