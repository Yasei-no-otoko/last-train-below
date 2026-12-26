# Contact lighting in Last Train Below

The station uses Daniel Isheden's [CORTAO v1.0.3](https://github.com/theagentd/CORTAO/tree/420b168d88dd6f9276077ba62f3711cac9d7b46c) to estimate how much of the surrounding hemisphere is visible to each opaque surface. The direction of the visible part is the **bent normal**. It helps distinguish a fish with open water overhead from one sheltered beneath a ledge.

Each pixel samples 16 positions along a rotated golden-angle spiral. The reconstruction treats each sample as a circular occluder with an apparent radius adjusted for viewing angle, sample area and distance. A lookup table returns the subset of 16 cosine-weighted rays that the disk covers. Taking the union of those masks prevents double counting. Visibility is one minus the population count divided by 16. A second table returns the mean surviving direction in tangent space.

The technique only sees the surfaces stored in the opaque normal and depth buffer. Objects behind them, off-screen geometry and transparent layers can be absent. Visibility is a factor for indirect lighting. Applying it to emission, direct light or the water column would also darken light that never touched the surface.

## Integration

All four standalone shaders use group 0 and the entry point `main`. [The pipeline manifest](../web/pipeline.json) assigns the exported entry names. Dispatch counts round up in each dimension. An 8 × 8 workgroup covers 8 × 8 output pixels.

| Pass | Group | Bindings in increasing order from zero |
| --- | --- | --- |
| [aoPack](../web/shaders/ao-pack.wgsl) | 8 × 8 | Frame, normalZ, packed mip 0 output |
| [aoMip](../web/shaders/ao-mip.wgsl) | 8 × 8 | One source mip, next mip output |
| [aoMain](../web/shaders/ao-main.wgsl) | 16 × 16 | Frame, normalZ, all packed mips, occluder LUT, bent LUT, raw output |
| [aoFilter](../web/shaders/ao-filter.wgsl) | 8 × 8 | normalZ, raw, filtered output |

- **Frame** uses the [scene's 256-byte uniform](../web/shaders/frame.wgsl). The view-to-world rotation has columns right, up and minus forward. The first three W components give the tangent of half the vertical field of view, aspect ratio and radius in metres. A non-positive radius returns unit visibility. The lens ZW offset is in pixels, positive right and down.
- **normalZ** is full-resolution `rgba16float`. XYZ holds the world normal. W is the positive forward distance in metres, with zero marking background.
- **Packed data** is `r32uint` with six levels. The low ten bits of the expanded float depth carry two signed, dithered spheremap coordinates. Five reductions pick one representative from each 2 × 2 footprint using the reference parity rule. Source and destination views each expose just one non-overlapping level. The output extent is the input extent divided by two, rounded down and clamped to one.
- **Tables** are tightly packed 2D images with no headers. `ao-occluder.bin` is 24 × 384 `r16uint`, 48 bytes per row. Slice Z starts at row 24Z. `ao-bent.bin` is 256 × 256 `rg8snorm`, 512 bytes per row. The low mask byte selects X. Upload via `queue.writeTexture` or pad the staging rows for the native buffer-copy API. Neither lookup uses a sampler.
- **Raw and filtered results** are full-resolution `rgba16float`. XYZ contains a normalized world-space bent normal. W contains visibility in [0, 1]. Background writes (0, 0, 0, 1) every frame, including where a fish moved away.

## Adaptations

The perspective tracer keeps the reference 20% screen-height radius limit, mip bias of −4, maximum slope compensation of 4, backface threshold of 0.5 and zero backface boost. The WGSL version uses integer texel loads with explicit border handling and expands the 16 spiral positions as constants. It reads already-linear depth, handles projection jitter in both directions and guards the spheremap pole.

The station uses its own 13-tap tiled filter. It estimates local depth slope from one-sided differences, rejects unrelated surfaces by depth and normal and weights the incoming direction by visible light. A partially symmetric kernel preserves contact at a silhouette. Averaging blocked weight keeps an unoccluded pixel exactly white through the half-float write.

Interactive views keep a fixed random seed. Offline accumulation (control flag 64) derives the ray and sample rotations from the subpixel lens offset. Restarting a capture reproduces the same sequence independently of render order. Mip selection stays fixed. The four passes store no history.

## Reproduction

The [upstream MIT notice](../third_party/CORTAO/LICENSE) also ships [beside the browser assets](../web/assets/ao-license.txt). The [asset tool](../tools/ao_luts.py) pins the commit and verifies SHA-256 for the inputs and generated binaries. The default check works offline with standard Python. The second command downloads the pinned table files and regenerates the checked-in copies. Use `--from-dir PATH` with a byte-exact upstream tree for an offline rebuild.

~~~powershell
python tools/ao_luts.py
python tools/ao_luts.py --fetch
~~~

The GPU tests use Python 3.12, NumPy 2.2.6 and wgpu-py 0.33.0. The optional upstream comparison needs a [DXC build with SPIR-V support](https://github.com/microsoft/DirectXShaderCompiler/releases) on PATH. Use `--dxc PATH` to select one. Its first run downloads two verified headers to `build/ao`. Later runs can omit `--fetch`.

~~~powershell
python -m venv build/ao/venv
$python = '.\build\ao\venv\Scripts\python.exe'
& $python -m pip install numpy==2.2.6 wgpu==0.33.0
$env:WGPU_BACKEND_TYPE = 'Vulkan'
& $python tests/ao_gpu.py
& $python tests/ao_upstream.py --fetch
$env:WGPU_BACKEND_TYPE = 'D3D12'
& $python tests/ao_gpu.py
& $python tests/ao_upstream.py
~~~

[The GPU suite](../tests/ao_gpu.py) reads back odd-sized images, packed depths, every mip, 16-ray quantization, rotated world normals, thin objects, empty pixels, disabled AO and repeatable film samples. Add `--benchmark 80` for native wgpu timestamp measurements on a synthetic corner. [The comparison](../tests/ao_upstream.py) compiles the unmodified upstream main pass with [a test adapter](../tests/ao_reference.hlsl). It compares the ray masks, visibility and directions before filtering. Both tracers use the same packed input, camera, LUTs and fixed seed.

[The browser check](../tests/ao_browser.cjs) uses installed Edge, a temporary profile and an in-memory localhost page. It requires hardware WebGPU and JavaScript Float16Array. Set `AO_BROWSER=chrome` to select installed Chrome. If the browser offers timestamp queries, it records 80 GPU intervals per resolution after six warm-up frames.

~~~powershell
npm install --prefix build/ao/browser --no-save playwright@1.66.0
$env:NODE_PATH = (Resolve-Path 'build/ao/browser/node_modules').Path
node tests/ao_browser.cjs
~~~

## Measurements on 26 December 2026

On a Radeon RX 6900 XT, wgpu-native's Vulkan and D3D12 backends both matched all 39,321 masks in a 257 × 153 synthetic view with a corner, rounded occluders, a thin strip and an off-centre lens. Among the 4,347 pixels with nonzero occlusion, mean absolute visibility error was zero and mean bent-normal angle error was 0.0042°. The test allows small differences from trigonometry and texel rounding on other GPUs.

The separate 193 × 129 corner fixture measured 0.721 visibility next to the side wall and 1.000 on the distant wall. The filter reduced the standard deviation along vertical strips from 0.169 to 0.052. For the eight-offset film fixture, average strip noise after accumulation dropped from 0.0388 with fixed rotations to 0.0180 with lens-dependent rotations.

Edge 159.0.4402.78 reported an AMD RDNA 2 hardware adapter. These quantized browser timestamps cover the four AO stages, including five mip dispatches, on a stationary two-wall input. They exclude scene geometry, lighting, composition and display.

| Resolution | Median GPU time | 95th percentile |
| --- | ---: | ---: |
| 1920 × 1080 | 0.524 ms | 0.524 ms |
| 3840 × 2160 | 2.556 ms | 2.687 ms |
