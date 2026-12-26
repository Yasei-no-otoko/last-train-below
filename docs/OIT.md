# Exact transparency at 4K

At 34.65 seconds, just after the two amber fish meet, the deepest pixel
has **18 transparent layers**. Rendering that frame at 3840 × 2160 takes
three rounds of eight or fewer records. The native renderer preserves the
contribution of every visible layer and assigns extra storage only
to pixels where surfaces overlap.

[Transparency in Last Train Below](TRANSPARENCY.md) defines the record,
water integration, sorting and shader bindings. This note focuses on
the storage change and how to measure it.

## Where the memory went

A fin intersecting one pixel needs a single 16-byte record. The first
native implementation reserved eight records and a continuation state
at **every** pixel, including open water. During a 220-frame close-up
at 4K, the largest number of pixels requesting a second record was
123,062 out of 8,294,400, or 1.48%.

The revised [allocator](../native/graph.hpp) gives each pixel a four-byte
tag and one inline record. On the second arrival the [gather shader](../native/oit.hlsl)
moves both records to a slot in a preallocated pool. Each slot reserves
128 bytes for eight records and 48 bytes for the state needed to resume a deep ray.
Only rays that actually continue write that state.

For N pixels the station uses S = min(N, max(1024, ceil(N / 32))) slots.
At 4K this gives 259,200 slots. The largest request used 47.5% of the
pool in this shot. Other views and geometry can exceed it.

| Native allocation | Dense baseline | Sparse player |
| --- | ---: | ---: |
| Counts or tags | 4N | 4N |
| Fragment storage | 128N | 16N + 128S |
| Replay state | 48N | 48S |
| Parameters, statistics and placeholder | 80 bytes | 80 bytes |
| **Total at 3840 × 2160** | **1,492,992,080 bytes** | **211,507,280 bytes** |

These are buffer sizes before allocator alignment. The change saves
85.8% of the transparency buffers. The whole player also holds render
targets, scene geometry, shadow maps, history and postprocessing buffers.
Its measured peak local memory fell **48.3%**, from 2.655 GB to 1.374 GB
on the Vulkan runs below. GB here means 10⁹ bytes.

## Two reasons to draw again

A **depth replay** consumes the next eight records of the same ray.
A **new page** reuses the pool for pixels that have yet to obtain a slot.
A page is one allocation round plus any depth replays required to finish
its rays. This separation lets a shallow but densely covered image finish
without allocating a larger buffer.

For example, three pixels with two layers each need two pages if the pool
has only two slots. A single pixel with 18 layers needs one page and three
rounds. Both cases use the same [replay loop](../native/renderer.cpp).
The renderer resubmits the geometry with frozen inputs. Pixel tags protect
completed results, and the host withholds provisional frames from display,
history and film accumulation. Under sustained pool pressure the extra
draws and synchronization can be expensive.

The [glass-knot comparison](../tests/oit-demo.cpp) illustrates the other
extreme. In frame 143, about 40% of the image needed a slot. Using the
station's default budget took 13 pages per sample. The comparison therefore
allocates one slot for each pixel of its half-width transparency panel.
The same frame then fit in one page and matched the dense image byte for
byte on each native backend.

WebGPU uses a different memory budget. It counts and packs records for a
screen rectangle. If the pool fills, the browser subdivides overflowing
rectangles and replays the saved frame. The native memory and time figures
below apply only to the Windows renderer. See the [browser fallback and
its limits](TRANSPARENCY.md#webgpu-count-scan-and-scatter).

## Timing the reunion shot

These are development measurements on one AMD Radeon RX 6900 XT using
Vulkan. The test rendered film frames **1950 through 2169** at 3840 × 2160
on the 60 Hz timeline, from 32.5 seconds to just before 36.167 seconds.
Each process warmed up for 30 frames and measured 220. The player used
the full-quality real-time path, one sample, deferred counter checks,
an offscreen SDR target and per-pass timestamps. Audio and validation
were off. No encoding, capture readback or display synchronization ran
during timing.

For each frame, sum the GPU times for `OIT clear`, the three
`layerVS/OitInsertPS` draws, `waterCS` and `OIT statistics`. These entries
include their replays. The reported stage time is the median of those
per-frame sums. It includes the water shading that resolves the layers.
It excludes the earlier fog grid, subsequent temporal filter and bloom.
Frame p50 and p95 are the player's nearest-rank GPU statistics. The OS
budget and peak local usage come from per-frame DXGI samples.

| 4K run | OIT and water median | Frame p50 | Frame p95 | Peak local memory | Minimum OS budget |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dense baseline | 3.128 ms | 13.83 ms | 75.80 ms | 2.655 GB | 3.056 GB |
| Sparse with allocation counts logged | 1.594 ms | 12.24 ms | 86.89 ms | 1.374 GB | 3.146 GB |
| Dense repeat | 3.153 ms | 16.16 ms | 143.59 ms | 2.655 GB | 1.590 GB |
| Sparse repeat | 1.588 ms | 14.11 ms | 17.14 ms | 1.374 GB | 16.326 GB |

The measured stage took about **49% less GPU time**. All four runs had
150 frames with one round, 50 with two and 20 with three. The peak depth
was 18. No extra pool page was needed in the instrumented sparse run.
On the 20 three-round frames the stage median fell from 7.441 ms to
2.010 ms in the first comparison.

The OS budget changed during these sequential runs. The dense build also
failed to allocate buffers on two launch attempts under memory pressure.
The table includes all measured frames of the successful runs, including
slow frames. Whole-frame p95 varied too much to infer a general latency
improvement. Use the [full-film benchmark protocol](BENCHMARK.md) for
backend selection and frame-budget checks.

## Reproduce the sparse profile

Run the packaged player from its directory in PowerShell. The dense
figures describe the earlier implementation. The current player has no
switch to restore that buffer layout.

~~~powershell
.\LastTrainBelow.exe --api vulkan --film --mute --width 3840 --height 2160 `
  --start 1950 --frames 220 --fps 60 --warmup 30 --profile --benchmark oit-4k.json
~~~

The following reads the JSON with standard Python. It sums the named
passes before taking the median, including zero-duration entries.

~~~powershell
@'
import json
from pathlib import Path
from statistics import median

run = json.loads(Path("oit-4k.json").read_text(encoding="utf-8"))
rows = run["measurements"]
passes = [i for i, name in enumerate(run["passes"])
          if name in {"OIT clear", "waterCS", "OIT statistics"}
          or name.startswith("layerVS/OitInsertPS")]
assert len(rows) == 220 and len(passes) == 6
stage = [sum(row["passMs"][i] for i in passes) for row in rows]
print("Median OIT and water, ms", median(stage))
print("Peak process-local bytes", run["vram"]["peakUsageBytes"])
print("Whole frame, ms", run["gpuTime"]["p50Ms"], run["gpuTime"]["p95Ms"])
'@ | python -
~~~

For this single-sample profile, `multiLayerPixels` counts pixels requesting
a slot. `oitPages` includes the initial page. `iterations` counts all
gather and resolve rounds. Their difference, `iterations - oitPages`, is
the number of depth replays. `overflowPixels` reports the maximum number of
rays needing another depth batch in a round. Pool exhaustion is visible in
`oitPages` even if `overflowPixels` stays zero.

## Checking the image

The matched native captures used validation and compared linear RGBA16F
bytes within each backend. Direct3D 12 and Vulkan each passed these checks.

| Check | Captured output | Result against dense |
| --- | --- | --- |
| Frame 2079, 18 layers | 3840 × 2160, 66,355,200 bytes | Identical |
| Four consecutive frames starting at 2078 | 976 × 549, temporal history enabled | Identical |
| Two frames starting at 2078 | 976 × 549, strict capture with three shutter samples | Identical |

The last two checks also passed with the pool forced to 320 slots, requiring
up to 25 rounds. Separately, seven 640 × 360 canvas readbacks in Edge 159 on
the hardware WebGPU adapter matched the earlier browser path byte for byte.
These sampled checks do not establish equality for every camera position,
adapter or shutter sample. The [conformance tests](TRANSPARENCY.md#conformance-tests)
exercise reversed submission, coincident keys and deliberate capacity
exhaustion without requiring the earlier renderer.
