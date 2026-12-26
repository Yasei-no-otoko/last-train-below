# Transparency in Last Train Below

A ray from the camera can cross a kelp blade, the two sides of a fin
and a second fish before reaching the station. Each surface both
contributes light and changes how much light reaches the eye from the
water behind it. Order-independent transparency (OIT) lets the renderer
submit the meshes in any order and still composite each pixel in depth
order.

This page describes the [shared shader](../web/shaders/oit.wgsl), its
two storage strategies and the tests. [The 4K case study](OIT.md) covers
the native memory budget, timing method and measurements.

## What exact means

Both paths sort the **stored records** exactly. A record is 16 bytes.
Its ordering key compares four unsigned words in the following order.

1. The bits of the positive, finite f32 distance from the eye in metres.
2. A stable u32 identifier from the geometry and instance.
3. The packed binary16 red and green channels.
4. The packed binary16 blue and opacity channels.

The last two words break ties even when two IDs collide. Completely
identical records still contribute once per occurrence. Sorting is exact
for a given set of records. Raster coverage, binary16 quantization, shading,
the sampled water model and f32 arithmetic all limit image accuracy.
The composite follows a straight ray and does not solve multiple scattering.

## How water enters the sum

Start with accumulated radiance L = 0 and throughput W = (1,1,1).
For each gap followed by a surface, process these operations in order.
All RGB products are componentwise in linear light.

```text
L += W * gap.radiance
W *= gap.transmittance
L += W * surface.premultipliedRGB
W *= 1 - surface.opacity
```

The last gap ends at the opaque hit or the water boundary. Add W times
the background radiance after integrating that gap. A replay saves the
state **before** the last gap, so it can insert more surfaces without
adding the same water twice. Coincident surfaces have no gap between them.

The transmittance recurrence follows the volume rendering model discussed
by [Zellmann, Sahistan and Wald, SIGGRAPH 2026, Fig. 4](https://dvr-course.github.io/res/Advanced_Real-Time_Volume_Graphics_Course_Notes.pdf#page=11).
In this scene [water.wgsl](../web/shaders/water.wgsl) samples the cumulative
in-scattered light and attenuation at both ends of each interval. It
recovers local radiance from their difference and transmission from their
ratio, with a lower bound on the divisor. The interval sampling and the
surface replay logic are specific to this renderer.

## Shader contract

Concatenate [oit.wgsl](../web/shaders/oit.wgsl) with the scene WGSL. The
scene supplies `oitMedium(pixel, begin, end)` for a positive-length interval
in metres. It returns an `OitMedium` containing local RGB in-scattered
radiance and RGB transmission. Coordinates are absolute target pixels.
The scene supplies the opaque surface radiance before water or tone mapping.

The two paths share the [layer vertex shader](../web/shaders/geometry.wgsl).
The flat ID remains fixed across the primitive.

| WGSL location | HLSL semantic | Value |
| --- | --- | --- |
| 0 | LOC0 | Interpolated world position minus eye. Take its length in the fragment shader. |
| 1 | LOC1 | Flat u32 ID derived from the vertex and instance. |
| 2 | LOC2 | Scene-linear premultiplied RGB and opacity in [0,1]. RGB can exceed 1. |

The [WebGPU gather](../web/shaders/gather.wgsl) explicitly tests opaque
depth before `oitSubmit`. The [native gather](../native/oit.hlsl) uses
early read-only depth tests. Both omit all-zero contributions. In the
scene compute shader, first skip the write if `oitContains(pixel)` is
false. This preserves already resolved pixels during a replay. Otherwise
call `oitResolve(pixel, opaqueMetres, opaqueRGB)` and store its linear RGB.

### Bind group 1

Let N = size.x × size.y, A = ceil(N / 256), B = ceil(A / 256).
C counts WebGPU fragment records. S counts native pool slots.
Storage bindings are raw UAVs on D3D12 and storage buffers on Vulkan
and WebGPU. Native register space 1 maps to set 1. Group 0 holds the
scene inputs and output image.

| Binding | Name | WebGPU | Native player |
| --- | --- | --- | --- |
| 0 | oitParams | 32-byte uniform, origin.xy, size.xy, C, mode, 0, 0 | Same layout with S in place of C |
| 1 | oitCounts | N atomic u32 counts | N u32 pixel tags |
| 2 | oitOffsets | N + 1 u32 offsets | 16-byte placeholder in the resolve |
| 3 | oitLayers | C records | N inline records followed by 8 × S records |
| 4 | oitScratch | A + B u32 scan words | 12 × S u32 replay words |
| 5 | oitStats | Eight atomic u32 counters | Eight atomic u32 counters |

Sizes are logical extents for the current rectangle. WebGPU may reuse
larger allocations for successive bands. The native player uses the full
render extent. The dense test harness still uses modes 3 and 4 to feed
known sorted batches into the shared resolve.

### WebGPU count, scan and scatter

The browser uses a [dynamic fragment buffer](https://www.sciencedirect.com/science/article/abs/pii/S0097849313001246).
Each pixel owns a contiguous range. The [host](../web/gpu.js) records
these steps for every rectangle.

1. Clear counts and statistics. Draw with mode 0 to count surviving
   fragments per pixel.
2. Dispatch `oitScanPixels(A,1,1)`, `oitScanBlocks(B,1,1)`,
   `oitScanGroups(1,1,1)` and `oitScanAdd(A,1,1)`. Each group has 256
   threads. The exclusive scan leaves a final end offset and resets
   the pixel counters.
3. Draw the same geometry with mode 1 to scatter the records. The two
   draws use separate uniform ranges and identical camera, time, jitter,
   depth and discard logic. Writes stay within each pixel's range.
4. Resolve in mode 1. Insertion sort handles up to eight records locally.
   Deeper pixels use an in-place heap sort over their own range.

The [resource allocator](../web/gpu-resources.js) requires A ≤ 65,535
and B ≤ 256. It caps the layer pool at 128 MiB and respects both device
buffer limits. The maximum pool holds 8,388,608 records shared across
the rectangle. At 3840 × 2160 that is about 1.01 records per pixel on
average. A single pixel may use many more.

If a rectangle exceeds capacity, the [validation pass](../web/gpu-pipelines.js)
sets indirect dispatch sizes to zero for temporal resolve and postprocessing.
The last completed image remains available. The host splits only the
overflowing rectangles, first across rows, then across columns if a
rectangle is one row tall. It resubmits the frozen snapshot with the new
plan, keeping the full viewport and projection. A queued later snapshot
waits for recovery. If a single pixel exceeds the entire pool, playback
reports an error. A count/scatter mismatch or validation failure also
stops that submission.

### Native ordered gather and replay

[D3D12 rasterizer-ordered views](https://learn.microsoft.com/en-us/windows/win32/direct3d12/rasterizer-order-views)
and [Vulkan fragment shader interlock](https://docs.vulkan.org/refpages/latest/refpages/source/VK_EXT_fragment_shader_interlock.html)
serialize overlapping pixel updates. The shader itself sorts by distance.
The three ordered buffers remain globally coherent. The renderer inserts
barriers between draws, resolve and any subsequent replay.

[Kraaijeveld et al., Computer Graphics Forum 2026, §3.5](https://doi.org/10.1111/cgf.70372)
describe sorting a bounded number of nearest hits, then continuing past
the last retained hit while tracing voxelized line sets. Here the hits
come from rasterized meshes. The four-word cursor, repeat counter, sparse
storage and separate retries for depth and pool exhaustion implement
that idea for this scene.

[Graph::oitStorage](../native/graph.hpp) allocates the buffers.
[The renderer](../native/renderer.cpp) clears the statistics every round.
**Clear the pixel tags only at the start of a new sample.** Preserve
the camera, geometry, jitter, opaque depth and water image during all
subsequent rounds.

| Mode | Work performed |
| --- | --- |
| 6 | Clear tags and gather the full sample. Resolve every pixel, including empty rays. |
| 7 | Continue rays with records beyond the current batch. Keep the same slots. |
| 8 | Reuse the pool for rays that could not acquire slots. Gather their complete records again. |

A tag of 0 means empty. The first contribution sets tag 1 and occupies
the inline record. The second requests a slot. On success, both records
move into its sorted block, the inline word holds the surviving count
and the tag becomes 4 + slot. On exhaustion, tag 2 defers the entire ray.
Resolve resets a deferred tag to 0 for a future gather. A finished
nonempty ray gets tag 3, protecting its output from later writes.

Each slot keeps the nearest eight remaining records in order. When more
are needed, resolve saves the current key, the number of occurrences
consumed at that key, radiance and throughput. The next gather skips
earlier keys and exactly that many matching occurrences. It also tracks
how many repeats it has encountered in the new draw. This preserves
identical layers even if the same key spans several batches.

Finish every mode 7 replay before reusing the pool in mode 8. A depth
replay must reduce the maximum remaining count by at least eight. The
next allocation round must request exactly the outstanding number of
slots. A violation fails the frame. A page can finish early at the
opaque or water boundary. Pool exhaustion can require more rounds than
the deepest pixel alone would predict.

The interactive player may run postprocessing before reading the counters.
It presents the frame and advances history only after all retries succeed.
Strict capture finishes the sample before updating the film accumulator.
The [Pacific Graphics 2026 poster by Tsopouridis et al.](https://cgrg.eu/publications/a-spatio-temporal-acceleration-framework-for-order-independent-transparency)
explores spatial and temporal reuse for OIT. In this renderer every sample
gathers its own records. Temporal filtering acts on the resolved image.

### Statistics per round

| Word | WebGPU | Native player |
| --- | --- | --- |
| 0 | Total compact records requested | Slot requests, including unsuccessful requests. Zero during mode 7. |
| 1 | Pixels whose range exceeds capacity | Rays needing a depth replay in this page |
| 2 | Peak surviving fragment count | Peak remaining count among rays resolved this round |
| 3 | Invalid distance, colour or alpha | Same |
| 4 | Count/scatter mismatch | Unused |
| 5 | Invalid storage extent | Invalid extent, slot or mode |
| 6 | Scan overflow | Per-pixel count overflow |
| 7 | Reserved | Reserved |

## Conformance tests

After the native build has prepared NRI and the Naga compiler, build the
optional headless test target in the same MSVC developer shell. Use Python
3.12, NumPy, wgpu-py and DXC on PATH.

```powershell
cmake -S . -B build/native -DTRAIN_BUILD_TEST_OIT=ON
cmake --build build/native --target TestTrainOit
python -m pip install "wgpu==0.33.0" numpy
python tools/test-oit.py --uhd --native-player build/native/TestTrainOit.exe
```

Without the native executable the script still exercises the GPU count,
scan, scatter, sort, optical resolve and continuation state. Set
`WGPU_BACKEND_TYPE` to `D3D12` or `Vulkan` to select the wgpu-native backend.
The optional executable runs the production graph and the ROV pixel shader
on both APIs. Its synthetic scene includes crossing colours, exactly
coincident fragments, identical keys spanning batches, opaque rejection and
partial coverage. Tests compare the GPU output to a double-precision
closed-form reference for a dry cabin and two water densities.

On a Radeon RX 6900 XT with driver 26.12.1, the 32 × 8 native test reached
37 layers at a pixel, with 192 pixels requiring replay and five rounds.
All four RGBA16F outputs were byte-identical across both APIs and both
draw orders. Maximum absolute channel error from the CPU reference was
0.000968.

The test runner repeats each native case with `--spill`. Only seven
slots are available for 256 pixels with multiple layers. The pool fills
37 pages. At least 28 of them contain a 37-layer ray, so the test allows
149 to 185 total rounds. Atomic allocation can change which pixels share
a page. The test requires the complete output to match the normal pool
byte for byte. Both APIs passed in both submission orders.

The compact-buffer test reached 513 layers, with maximum channel
error below 0.000014 in f32. Its overflow retries reproduced the unsplit
image. The 3840 × 2160 scan checked all 8,294,401 offsets. These measurements
cover the synthetic tests, independent of the full scene and browser.

## Reproduce the eight-second comparison

The study uses a separate purpose-built scene. A single welded (3,4)
torus knot has 1,920 rings, 112 vertices per ring and 430,080 triangles.
The two views share the mesh, camera, lighting, coverage and four jittered
samples per output frame. The left view uses hardware premultiplied alpha
blending in index-buffer order. The right uses the player's actual ordered
gather and continuation resolve. The medium in this test only absorbs
light. Attenuation from the eye to a surface on the left therefore equals
the product of interval transmissions on the right. This isolates the
visibility problem. The labels and glare are added after both views have
been rendered.

With the same native build and the test option enabled, run the following
in the MSVC developer shell. FFmpeg needs libx264. The Python fallback
uses the executable bundled with imageio-ffmpeg. The text overlay uses
Segoe UI and Consolas from the local Windows installation.

```powershell
cmake --build build/native --target OitDemo
python -m pip install numpy opencv-python Pillow av imageio-ffmpeg
python tools/oit-demo.py --frames 0,121
python tools/oit-demo.py --frames all
python tools/oit-audit.py build/oit-demo/output
```

Use `--api vulkan` on both scripts to produce and check the interlock
version. Choose a different `--out` directory for each backend. The
default D3D12 run saves 240 linear RGBA16F frames, lossless SDR PNG
plates, per-frame replay statistics and a 1920 × 1080, 30 fps BT.709
H.264 video. Allow about 4.5 GB for the run. `--grade-only` regenerates
plates from raw frames. `--encode-only` regenerates the video from PNGs.
The audit decodes every frame and checks the presentation timestamps,
the nearest matching source plate, luma changes between adjacent frames,
the transfer metadata and the measured replay depth.

In the D3D12 comparison on the RX 6900 XT, the deepest sample had 12
crossings. At least one sample needed a second batch in 29 of 240 frames.
This describes the synthetic knot only. The station uses different geometry,
lighting and a scattering medium.
