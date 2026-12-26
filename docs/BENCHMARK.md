# Comparing Direct3D 12 and Vulkan

The Windows player renders the entire 72-second film on one physical adapter.
Both backends use the same executable, C++ simulation, camera, render graph,
quality settings, exposure and frame indices. The DXIL and SPIR-V modules
are the two compiled versions of the same shaders. The player verifies
pixel interlock support and a working timestamp clock before measuring.

## Prepare a fixed build

Use Windows x64 and 64-bit Python 3.10 or newer. The comparison uses only
Python's standard library. Build the assets and shaders using the project
instructions first. These PowerShell commands run from the repository root.

~~~powershell
$work = Join-Path $HOME "Videos\LastTrainBelow\gpu"
$stage = Join-Path $work "player"
.\tools\build-native.ps1 -Standalone -PackageDirectory $stage
$exe = Join-Path $stage "LastTrainBelow.exe"
python -B tools/compare-gpu.py --exe $exe --out "$work\smoke" --smoke
~~~

The smoke test runs both APIs for 32 measured frames at 640 × 360 after four
warmup frames. It checks the evidence and output format. Its results never
select a backend. Short runs may have few complete GPU counter samples.

The default expected adapter is AMD Radeon RX 6900 XT. On another machine,
pass the exact adapter name shown by the probe. The adapter option checks the
selected device. It cannot switch the operating system's GPU preference.

~~~powershell
& $exe --api dx12 --probe
& $exe --api vulkan --probe
python -B tools/compare-gpu.py --exe $exe --out "$work\2160p" --adapter "AMD Radeon RX 6900 XT"
python -B tools/compare-gpu.py --exe $exe --out "$work\1080p" --light
~~~

## Protocol

| Setting | Full quality | Light quality |
| --- | ---: | ---: |
| Render size | 3840 × 2160 | 1920 × 1080 |
| Frame budget | 33.33 ms at 30 fps | 16.67 ms at 60 fps |
| Warmup frames per launch | 60 | 60 |
| Measured film frames per launch | 0 through 4319 | 0 through 4319 |
| Pairs | 5 | 5 |

Every launch uses a fresh process. Pairs 1, 3 and 5 start with Direct3D 12.
Pairs 2 and 4 start with Vulkan. Each launch has the same three-second
settling interval. Use the same power profile, display configuration and
background workload throughout. The tool does not change clocks, drivers,
power settings or other applications. To change the settling interval for
a whole comparison use --settle SECONDS. The per-launch timeout defaults
to 1800 seconds and can be set with --timeout SECONDS.

Frame time follows the 60 Hz film timeline even when actual throughput
differs. The simulation restarts at frame zero after warmup. Each measured
frame includes the real-time temporal pass, bloom, SDR display transform
and final blit into an offscreen target. The headless path has no refresh
cap, presentation wait, audio playback, capture stream or video encoding.
No per-pass query instrumentation or validation layers run during timing.

Wall time covers simulation, uploads, command recording, submission, waiting
for GPU completion, checking transparency counters, and any required replays.
GPU time comes from graphics-queue timestamps summed over those submissions.
It can include delays on the GPU. The frame record also separates CPU scene
updates and fence waits. Clock times in the raw JSON allow alignment with the
independent load sampler. The measurement span can exceed the sum of wall
times because it also includes between-frame telemetry.

A single transparent pass keeps the nearest eight layers. Deeper pixels
trigger another ordered pass with frozen inputs. The player checks the
counters before presenting or retaining frame history. The comparison
verifies that the render used the same deferred counter check on both APIs,
the number of submissions matches the number of rounds, and the measured
layer count bounds every depth replay. The checker separately verifies the
page count from the number of pixels with at least two layers, using the
same slot budget as the renderer. It allows early termination at an opaque
layer. Use --strict-oit directly on the player
to investigate scheduling differences separately.

## Reading the results

Each output directory contains REPORT.md, summary.json, manifest.json and
one folder per attempted pair. Every successful pair stores both engine
logs, raw per-frame JSON, command arguments and aggregate OS counter samples.
Pair markers contain SHA-256 hashes of the evidence. The raw data remains
outside the repository.

Each run reports arithmetic mean and nearest-rank p50, p95 and p99 in
milliseconds for both wall and GPU time. Its throughput is 1000 divided by
mean wall time. The reported API values are medians of the five corresponding
run statistics. Peak memory and peak layer depth use the largest observed
values. The report retains slow frames and all replays.

Choose the API with the lower median of the per-run mean wall times. If the
gap is at most 2% of the lower value, choose the lower median of the per-run
p99 wall times. An exact tie at this step remains unresolved. The gate
requires both the median mean and the median p99 to fit the profile's frame
budget. The summary reports sustained throughput, the p99 test and ranking
separately. A faster result can still miss the frame budget.

### Monitoring competing workloads

The player queries the OS-assigned budget and local video memory used by its
own process after each measured frame with
[DXGI QueryVideoMemoryInfo](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_4/nf-dxgi1_4-idxgiadapter3-queryvideomemoryinfo).
The Python runner uses
[Windows performance counters](https://learn.microsoft.com/en-us/windows/win32/api/pdh/nf-pdh-pdhaddenglishcounterw)
on the matching adapter LUID and physical node 0. It observes aggregate adapter
dedicated memory and the busiest engine after excluding the player's process.
No process names or identifiers are retained. Different GPU engines can run
concurrently, as described in
[GPU monitoring in Task Manager](https://devblogs.microsoft.com/directx/gpus-in-the-task-manager/).

Observations are taken approximately every 500 ms, or 50 ms in smoke mode.
Only complete sampling intervals inside the measured window contribute.
Engine coverage requires that the player's own counters be visible. The
report flags coverage below 80%, missing observations, adapter dedicated
memory or player usage at or above 90% of the applicable capacity or budget,
and external activity of at least 10% on the busiest engine in at least two
samples covering at least 10% of the observations. These are review
thresholds. They do not prove that another process caused a slowdown.
Unavailable data is reported as n/a. Use --no-monitor to omit the independent
sampler while retaining per-frame DXGI values.

## Resume and package

Keep the staged program and its assets unchanged. Repeat the same command
with --resume after an interruption.

~~~powershell
python -B tools/compare-gpu.py --exe $exe --out "$work\2160p" --resume
~~~

The runner checks the player, both shader sets, assets, script, OS and Python
versions, device identity, driver information, timing settings and run order.
Completed pairs are verified against their evidence hashes and revalidated
frame by frame. Incomplete pairs stay in place for diagnosis. Both halves
are rerun in a fresh folder. Use a new output directory after changing a
fingerprinted input. A second writer cannot claim the same output directory.

After reviewing a full comparison, the selected API can be recorded in
preferred-api.txt next to the tested executable. The player honors an
explicit --api choice on every launch. To stage a release from identical
sources, pass -PreferredApi dx12 or -PreferredApi vulkan to
tools/build-native.ps1 and verify the packaged executable, shaders and
assets against manifest.json before attributing measurements to the build.

## Verify the package

The verifier reads the Windows image without launching it. It inspects the
x64 import table, version information, ten icon sizes, paired shader stages,
SPIR-V entry points, texture dimensions, PCM stems and license files. It also
rejects missing, unexpected and empty files in the staged directory. A normal
check works before timing. Supplying --benchmark verifies the frame evidence
and recomputes the ranking.

~~~powershell
python -B tools/verify-package.py --package $stage
python -B tools/verify-package.py --package $stage --benchmark "$work\smoke"
~~~

For the release, keep the exact measured build. After reviewing the report
and confirming the selection, record its result using ASCII text in the
staged directory. The following example is for a completed 4K comparison.

~~~powershell
$result = Get-Content -Raw "$work\2160p\summary.json" | ConvertFrom-Json
$choice = $result.decision.fasterApi
if ($choice -notin 'dx12','vulkan') { throw 'No unique benchmark selection.' }
Set-Content -LiteralPath "$stage\preferred-api.txt" -Encoding ascii -Value $choice
python -B tools/verify-package.py --package $stage --benchmark "$work\2160p" --release --out "$work\release-verification.json"
~~~

The optional --release check requires a root license, an explicit backend
preference and the full-quality benchmark. The resulting JSON records hashes
of all package files. Keep this evidence outside the staged folder. The
verifier creates a new report and preserves any existing file at --out.
It does not certify a frame-rate target or remove load warnings.

CMake generates the Windows icon from [the web mark](../web/mark.svg)
using [the Windows drawing script](../native/make-icon.ps1). The source
uses solid fills, circles and absolute path commands M, L, C and Z.
To reproduce the ICO by itself, use an existing output directory.

~~~powershell
.\native\make-icon.ps1 -Svg .\web\mark.svg -Output "$work\mark.ico"
~~~

### Live controls

The Windows player reads assets/hud.bin only for an interactive window.
The monochrome 1280 × 512 atlas carries two prefiltered sizes of the Barlow
lettering. CMake stages it from native/hud.bin. To regenerate the atlas with
the included fonts use Python and Pillow 12.0.0. An explicit --assets directory
must include hud.bin for live play. The --no-hud option disables the guide.

~~~powershell
python -B native/make-hud.py
python -B native/test-hud.py --package $stage
~~~

The optional hardware test uses short, muted, hidden desktop runs on both
APIs. It checks packaged and external assets, the error messages on missing
or truncated masks, and the clean final blit during measurement and capture.
Run it separately from performance measurements. The film and capture paths
do not load the native atlas.
