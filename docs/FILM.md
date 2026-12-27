# Last Train Below on film

The film follows the same scene as the player. It runs for 72 seconds at 60 fps.
The full-length SDR version keeps all 4,320 frames and the same score for X.
A separate 24-second trailer keeps the through-service sign, the first
attempt at the doors, the reunion, the departure and the last wink. Its
mix follows the cuts.

| Deliverable | Picture | Audio |
| --- | --- | --- |
| Last-Train-Below-2160p60-HDR.mp4 | 3,840 × 2,160, 4,320 frames, HEVC Main 10, BT.2020 PQ | 48 kHz stereo AAC, 320 kb/s |
| Last-Train-Below-1080p60-X.mp4 | 1,920 × 1,080, 4,320 frames, H.264 High, BT.709 SDR | 48 kHz stereo AAC, 320 kb/s |
| Last-Train-Below-1080p30-X.mp4 | 1,920 × 1,080, 720 frames, H.264 High, BT.709 SDR | 48 kHz stereo AAC, 192 kb/s |
| film.mp4 | 1,280 × 720, 2,160 frames, H.264 High, BT.709 SDR | 48 kHz stereo AAC, 192 kb/s |

## Set up

Run from the repository root. The capture stage uses the Windows native build.
Grading, both encoders, and the test suite run on the CPU. The tested toolchain
uses 64-bit Python 3.12, FFmpeg 9.0.2 with libzimg, FFV1, libx265, libx264,
AAC and trace_headers, and the packages pinned below. Put ffmpeg.exe on PATH or
set FFMPEG_BINARY to its full path. Keep the working directory for film exports
outside the repository.

~~~powershell
python -m pip install numpy==2.2.6 numba==0.62.1 av==18.0.0
$filmDir = Join-Path $HOME 'Videos\LastTrainBelow\film'
python -B tools/film.py doctor --output $filmDir
python -B tests/film_test.py -v
~~~

The test generates a 320 × 180 moving colour chart, destroys and rebuilds one
temporary checkpoint, verifies all four compressed outputs, and tests a mismatched
MP4 colour tag. It never starts the renderer. To put the temporary test data on
a specific drive, set FILM_TEST_DIR to an existing directory there.

## Capture and resume

Build the native executable first. The default path is build/native/LastTrainBelow.exe.
The default film settings use Direct3D 12 and eight samples per output frame.
Use --api vulkan to select Vulkan. For a comparison run, choose a separate
output directory for each build, API and sample count.

~~~powershell
$opts = @('--output', $filmDir, '--api', 'dx12', '--samples', '8')
python -B tools/film.py checkpoints @opts --sections 0
python -B tools/film.py checkpoints @opts
~~~

The first command renders four seconds. Check the reported size and time, then
budget for 18 sections plus the MP4 files. The second command checks any completed
sections and resumes. The section indices run from 0 through 17. To inspect the
reunion first, render section 8. One process should write a given output directory
at a time.

For a variable budget use --section-samples in place of --samples. Pass
one comma-separated list of powers of two between 1 and 4096, in order
from the start of the film. Use one value per section, 18 by default.
Keep the full list even when rendering a single section.
[Camera sampling](FILM_SAMPLING.md) describes which counts use the
fitted sample tables. By default a changed plan requires a new output directory.

### Sharing the GPU during a long capture

The current source build supports paced capture. Build the executable from
this revision before using the new flags. The v1.0.0 player predates them.
The following example produces a single second in a separate directory.

~~~powershell
$shortDir = Join-Path $HOME 'Videos\LastTrainBelow\paced'
$short = @('--output', $shortDir, '--api', 'dx12', '--samples', '256',
           '--chunk-seconds', '1', '--capture-duty', '53', '--share-gpu')
python -B tools/film.py checkpoints @short --sections 0
~~~

Choose one, two or four seconds per checkpoint for 72, 36 or 18 sections.
Keep that choice through capture, encode and verification. Every checkpoint
has its own lossless stream and receipt. A shorter checkpoint limits the
work lost to an interruption. The film and the edit use the same 4,320
source positions and audio timing at all three sizes.

The optional duty setting takes a percentage from 1 to 99. After each
group of up to four shutter samples, the player measures its graphics
queue time and waits on a process-local timer if the group ran ahead.
For example, 53 targets 53 ms of measured GPU time in 100 ms of wall time.
Scheduling and other GPU work affect both clocks. Individual sleeps are
bounded at one second. This setting cannot enforce a system-wide limit.
It changes the gaps between submissions, leaving shutter times and weights
intact. A different percentage can be used when resuming the same build.

In this mode the player checks its DXGI local memory budget before each
group and stops if the reading fails or less than 512 MiB remains in that
process budget. A fence wait of at least 250 ms adds a half-second pause.
A wait of 1.5 seconds or longer stops the job. These are conservative
capture choices. The operating system and driver settings stay unchanged.
Paced capture stops on a renderer failure, including errors during setup.
Inspect the last frame, sample, timing and adapter diagnostics before
resuming. The wait checks take effect when a fence wait returns.
For each paced launch the Python tool prints a unique log name under
`diagnostics` in the output directory. Follow that file with
`Get-Content -LiteralPath $logPath -Tail 8 -Wait` in another terminal
to see current frames and waits. The console summary follows after the
player exits. Keep local diagnostics private.

The extra --share-gpu switch is for a discrete Windows GPU with at least
4 GiB of dedicated memory, a working GPU Adapter Memory performance counter
and a multi-sample film exposure up to 3840 × 2160. It checks the adapter's
total dedicated usage separately from the [DXGI memory budget](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_4/ns-dxgi1_4-dxgi_query_video_memory_info)
for the current process. The thresholds below are for this scene. Other
applications can change the available memory between readings.

* Before allocating the scene, wait for at least 3 GiB of unused adapter
  memory across ten readings one second apart. After a low reading, require
  40 consecutive qualifying readings. Each wait has a one-hour limit.
  Require 2 GiB of room in the process budget before allocation and check
  both counters again before uploading the scene.
* During an exposure, read adapter usage at most four times a second. If
  less than 1 GiB remains on the adapter, or the process has less than
  512 MiB in its budget, check the queue and release the scene. Wait for
  40 qualifying readings before reopening on the same adapter and driver.
  The new player does its own ten-reading setup check as well.
  Discard the unfinished exposure and integrate that frame again from
  the first sample. No partial pixels go to the film writer.
* Allow four voluntary releases per player invocation. Errors, missing
  telemetry and device loss stop capture. A failed player stays stopped.
  If the computer is busy for long periods, wait for a quieter time.

Sharing also reduces the number of full-size RGBA16F images from nine to
five. At 3840 × 2160 the four omitted images total 253.125 MiB of texels
before alignment and driver overhead. The same physical image holds motion,
raw occlusion, water and finally the captured frame, in that order. The
second shared image holds filtered occlusion until all transparency replays
finish. Then the composite replaces it. The accumulated sum is still FP32.

Keep the sharing option consistent within an output directory. The
checkpoint identifies the shared layout. Run the [CPU graph test](../tests/film_graph.cpp)
from a Visual Studio x64 Developer PowerShell at the repository root.

~~~powershell
New-Item -ItemType Directory -Path build/film-test -Force | Out-Null
Push-Location build/film-test
cl.exe /nologo /std:c++20 /W4 /utf-8 /EHsc /permissive- /I../.. ../../tests/film_graph.cpp ../../native/graph.cpp ../../native/scene.cpp /Fe:film_graph.exe
if ($LASTEXITCODE -eq 0) { .\film_graph.exe }
Pop-Location
~~~

### Short idle windows on Direct3D 12

A machine doing two kinds of graphics work can have short pauses in
the middle of an otherwise busy minute. To keep a partially integrated
exposure across a pause, set an explicit DX12 backend and add
`--capture-gaps` to the sharing options. This is an optional setting
in the source build. Use a fresh output directory for a different
renderer binary.

~~~powershell
$gapDir = Join-Path $HOME 'Videos\LastTrainBelow\gaps'
$gap = @('--output', $gapDir, '--api', 'dx12', '--samples', '256',
         '--chunk-seconds', '1', '--capture-duty', '84', '--share-gpu', '--capture-gaps')
python -B tools/film.py checkpoints @gap --sections 0
~~~

The [activity reader](../native/adapter_activity.hpp) sums the other
clients of each engine on this adapter using Windows performance counters.
It tracks the busiest ordinary engine and the busiest numbered video codec
separately. Duplicated or delayed accounting can inflate these numbers.
The monitor also checks dedicated memory on the
adapter and the process budget. [Shared GPU memory](https://devblogs.microsoft.com/directx/gpus-in-the-task-manager/)
is system RAM. The player requests a lower [residency priority](https://learn.microsoft.com/en-us/windows/win32/api/d3d12/nf-d3d12-id3d12device1-setresidencypriority)
for its own GPU-local scene buffers and textures. It never adds shared RAM
to the reported available local memory.

This mode replaces the initial ten-reading check. Before the scene is
allocated, four clear readings 125 ms apart must show 3 GiB free, 2 GiB
left in the process budget and less than 25% on the busiest ordinary
engine used by other processes. The extra codec checks below also apply.
During setup, before each group and before readback, check for a completed
fence and a healthy device. The [gate](../native/capture_gaps.hpp) reserves
room for the difference between peak and current process usage in case data
must move back into local memory.

* Keep working with at least 1,664 MiB of adjusted adapter room, 512 MiB
  of adjusted budget headroom and ordinary engine activity under 40%. At a pause,
  keep the FP32 sum and the next shutter index. Resume on three clear
  readings with 1,792 MiB of room, 640 MiB of headroom and activity under
  25% on ordinary engines. The checks cannot predict new work arriving
  during a group.
* The requested duty is a ceiling on the pacing target. Sustained work
  targets at most 64%. For three seconds after a pause of at least a
  second the target may rise to 84%. Neither setting overrides the fence
  checks or changes the samples. The pacing clock restarts when work resumes.
* If unadjusted free local memory or process headroom falls below 512 MiB,
  release the scene immediately after checking queue health. Also release
  it after 12 seconds with less than 1 GiB adjusted room or less than
  512 MiB adjusted budget headroom. An engine-only pause can last up to
  two minutes with the sum intact.
* After a release wait one second, then require the same driver, adapter
  and four-reading acquisition check. The limits remain four handoffs
  per invocation and one hour for each acquisition. Only an unfinished
  exposure is repeated. A release during setup stops that launch.
* A missing rate for a new external client keeps the gate closed until
  readings recover. A missing array of engine rates blocks submission
  and stops the job on the fifth consecutive invalid interval. A failed
  memory query, a failed fence or device loss stops the job.

#### A video playing during capture

During one pause on the RX 6900 XT, the Video Codec 0 counter read
57–67% while the 3D counter read 8–10% in four samples. The original
gate waited for both to drop below 25%. Windows can schedule separate
[engines](https://devblogs.microsoft.com/directx/gpus-in-the-task-manager/)
concurrently. Some of them share cores. The current
[grouping](../native/engine_pressure.hpp) keeps 3D, compute, copy,
unknown labels and mixed labels on the same index in the ordinary group.
Only an exact `Video Codec` label followed by a space and a number can
enter the second group. At least one ordinary reading must be present.
Missing rates still block work.

* At 25% codec activity or above, keep 2,304 MiB of adjusted adapter
  room and 768 MiB of adjusted budget headroom to continue. To reopen
  after a pause, require 2,560 and 896 MiB respectively. The initial
  allocation still requires 3 GiB and 2 GiB.
* Limit the pacing target to 52% while codec activity is at least 25%,
  and to 36% once it reaches 75%. A lower user setting still wins.
  A codec reading of 85% or above pauses submissions. Acquisition and
  reopening both require less than 80%.

These thresholds are tuning choices for the film. The queues can still
compete for memory bandwidth, power and driver time. The checks for
fence completion, device health and local memory pressure stay active.

Run the [portable test](../tests/capture_gaps.cpp) to exercise engine
grouping, the gate, duty ceilings, fault paths and sample order under
simulated pressure.

~~~powershell
New-Item -ItemType Directory -Force build/film-test | Out-Null
cl /nologo /std:c++20 /W4 /WX /fp:precise /O2 /EHsc tests/capture_gaps.cpp /Fo:build/film-test/gaps.obj /Fe:build/film-test/gaps.exe
.\build\film-test\gaps.exe
~~~

### Keeping complete frames in host memory

For a long exposure, a protective stop near the end of a one-second
section can cost up to 59 completed frames. The optional
`--retain-frames` setting keeps the already completed frames of that
section in system RAM. The GPU still holds just one FP32 exposure sum.
This setting leaves the adapter budget and all stop thresholds unchanged.

Install `psutil==7.1.0` for the memory check. Use a source build with
Direct3D 12, `--capture-gaps`, one-second sections and an explicit
72-entry plan. In a new folder, the following example renders just the
second beginning at frame 900.

~~~powershell
$work = Join-Path $HOME 'Videos\LastTrainBelow\retained'
$plan = (@(512) * 72) -join ','
$shared = @('--output', $work, '--api', 'dx12', '--chunk-seconds', '1',
            '--capture-duty', '54', '--share-gpu', '--capture-gaps',
            '--section-samples', $plan, '--replan-unfinished',
            '--retain-frames', '--sections', '15')
python -B tools/film.py checkpoints @shared
~~~

The [frame store](../tools/film_retain.py) copies each complete RGBA16F
image before the grade. At 4K the first 59 frames take 3,733.6 MiB in
total. The cache starts only when available RAM exceeds the whole section
by 18 GiB. Under 16 GiB it releases its copies. On success it leaves no
extra files. A process crash loses the in-memory copies.

A completed fence wait of 1.5 seconds or longer stops the capture.
The store requires the corresponding exit message, an ordered list of
complete exposures and zero bytes from the interrupted frame. It can
then save those complete exposures to a raw file and a checked JSON
record under `safety`. A device loss, failed fence, partial image or
missing receipt rules out recovery. The job always exits with an error
when interrupted.

Inspect the diagnostic log and the system before proceeding. If the
device is healthy and contention has cleared, take the ID printed after
`Stored complete frames for separate review`. Keep the original folder,
renderer, full sample plan and single section number. To explicitly use
that ID, run the following command with the options above.

~~~powershell
$id = Read-Host 'Reviewed prefix ID'
python -B tools/film.py checkpoints @shared --resume-prefix $id
~~~

The loader checks the log, the source identity, the entire raw file
and each image hash before launching the renderer. The first new exposure
starts at the first missing frame. The usual grade, FFV1 round trip and
pixel verification cover the whole second. The raw pair is retained for
inspection. Use only files from your own trusted capture directory.
Neither an incomplete FFV1 stream nor a raw file alone is a checkpoint.

Run `python -B tests/film_retain_test.py` for CPU-only tests. The tests
compare the decoded pixels, frame records and light measurements with a
continuous capture after one and two interruptions. They also cover
memory pressure, device errors, altered records and damaged raw inputs.

### What the renderer writes

Each section calls the renderer with zero-based frame numbers. A typical command
inside the tool is shown here for reference. It emits binary bytes on stdout.

~~~text
LastTrainBelow.exe --api dx12 --width 3840 --height 2160 --film --start 1920 --frames 240 --samples 8 --capture -
~~~

The stream contains tightly packed top-down little-endian RGBA16F, with no headers
or row padding. The renderer accumulates its jittered samples before readback.
The input has linear BT.709 primaries after exposure and before the display curve.
In multisample captures the fourth lane carries the negative radius used
by [finite-pupil reconstruction](FILM_RECONSTRUCTION.md). This is applied
once before the grade. The renderer has a 60-second GPU fence wait. If
an unpaced run exits with the explicit fence timeout, the tool discards the unfinished
frame, verifies the source hashes and relaunches at that exact frame. It
allows two restarts per section. Offline frames use absolute shutter times
and have no temporal history. Device loss, other short reads, trailing
bytes, non-finite RGB or any other process failure abort the section.

Each checkpoint is a lossless FFV1 v3 stream of **graded 12-bit full-range PQ GBR
4:4:4** with slice CRCs. This representation preserves every graded code value.
Changing the grade requires a fresh capture from scene-linear light. The tool
decodes and compares SHA-256 over all pixels before accepting a section. A JSON
record stores the per-frame measurements, renderer and asset identity, sample
count and both file and pixel hashes. Incomplete work uses a .partial suffix.
On restart, a missing or damaged section is rendered again. A changed source
identity stops the run so frames from different builds cannot silently mix.
The identity includes the executable, compiled shaders, three GPU texture
inputs, grading and reconstruction code, and sample settings. It uses the
player's own asset directory when available. Changes to the separate score,
poster and preview movie have no effect on the image capture.

### Changing only unfinished sections

Use `--replan-unfinished` with a full `--section-samples` list to adjust the
remaining work. Keep every completed section at its original count, including
any sections rendered out of order. A uniform `--samples` run can also resume
this way. The following example assumes sections 0 and 1 were captured at
512 samples and all later sections are still open. Sections 6 and 8 get
1,024 samples. The other open sections get 256.

~~~powershell
$plan = '512,512,256,256,256,256,1024,256,1024,256,256,256,256,256,256,256,256,256'
$resume = @('--output', $filmDir, '--api', 'dx12', '--replan-unfinished', '--section-samples', $plan)
python -B tools/film.py checkpoints @resume
python -B tools/film.py master @resume
python -B tools/film.py social @resume
python -B tools/film.py cut @resume
python -B tools/film.py fallback @resume
python -B tools/film.py verify @resume --target all --deep
~~~

Before starting a capture, the tool checks every committed section, even
outside `--sections`. A completed section must match the requested count at
its own index. The other entries in its original plan may differ. The
renderer, shaders, grading and reconstruction code, texture hashes, API,
format, dimensions and timing must all match. A conflicting count, unexpected
boundary, damaged record, missing member of an MKV/JSON pair or file hash
mismatch stops a replan before new work begins. A replan never repairs or
replaces existing checkpoint files. Add `--deep` to preflight all decoded
pixel hashes before resuming. Preserve the original pair and restore
damaged data from a trusted copy before retrying. Keep one writer per directory.

Continue passing both options to every command that uses a mixture of plans.
For a single unchanged plan, the original commands below still work. Encoding
and verification can infer that plan from the records when the API and sample
arguments are omitted. If supplied, those arguments must match.

## Soundtrack, master and edit

Supply interleaved stereo PCM24 WAVs at 48 kHz. The main score has 3,456,000
sample frames and the dedicated short mix has 1,152,000. By default the tool
looks in an audio directory beside the film directory for film.wav and cut.wav.
Use --audio and --cut-audio for other filenames.

~~~powershell
python -B tools/film.py master --output $filmDir
python -B tools/film.py social --output $filmDir
python -B tools/film.py cut --output $filmDir
python -B tools/film.py fallback --output $filmDir
python -B tools/film.py verify --output $filmDir --target all --deep
~~~

For a single unattended pass with both soundtracks ready, run
~~~
python -B tools/film.py all @opts
~~~

The four encodes can also run from a transferred set of checkpoints and JSON
records. No native build is needed at that stage. The default is x265 slow CRF 13
for the master. The social command uses x264 slow CRF 13 with a 24 Mb/s
VBV cap and one keyframe at least every two seconds. Each SDR frame comes
directly from the 12-bit checkpoints. The 24-second trailer uses x264 slow
CRF 14 with a 20 Mb/s VBV cap. Adjust
--threads to control CPU usage. The fallback runs the complete 72-second
timeline through the same SDR trim. It uses x264 slow CRF 15, a 2.35 Mb/s
VBV cap and spline36 downsampling to 720p. Each output passes the audit
before it replaces an earlier MP4. Copy the verified film.mp4 to
web/assets/film.mp4 for the in-browser fallback.

The short uses these half-open ranges in seconds. For each range it takes every
other frame at the original cadence. This preserves the fast movement of the
school without blending across an edit. The [X web upload limits](https://help.x.com/en/using-x/x-videos)
informed the choice of 30 fps and the bitrate cap.

| Film | Short | Action |
| --- | --- | --- |
| 0–2 | 0–2 | First call |
| 11–14 | 2–5 | Through-service sign |
| 19–21 | 5–7 | First attempt |
| 31–36 | 7–12 | Hold and reunion |
| 40–44 | 12–16 | Doors and three-note bell |
| 51–55 | 16–20 | Departure |
| 64–68 | 20–24 | Tail wink |

## Colour and verification

Each FFV1 checkpoint is a single 12-bit RGB stream. Verify the dimensions,
colour tags, frame count, keyframes and local timestamps before hashing
the decoded planes. Slice CRC errors can leave the visible pixels unchanged
and the decoder can still exit successfully. Reject any error-level output
from the decoder as well as a failed process, unexpected byte count or
pixel hash mismatch. The [CPU tests](../tests/film_test.py) flip one bit
in a test frame's CRC and check that the stream is rejected.

The HDR signal uses [203 cd/m² reference white](https://www.itu.int/dms_pub/itu-r/opb/rep/R-REP-BT.2408-8-2024-PDF-E.pdf)
at linear 1.0. Negative components clamp to zero and are counted. For a pixel with
maximum channel x above knee k, every channel is multiplied by the same gain

~~~text
(k + (p - k) * (1 - exp(-(x - k) / (p - k)))) / x
~~~

The HDR knee is 1 and the peak p is 1000/203. The result is transformed from
D65 BT.709 to D65 BT.2020 in linear light and encoded through ST 2084. The
virtual mastering target is BT.2020 D65 with a range of 0.0001–1000 cd/m².
Those ST 2086 values describe the rendering target. Physical display calibration
is a separate check.

The levels.json file records MaxCLL as the highest linear BT.2020 RGB component
across the film. MaxFALL is the maximum, over frames, of the spatial mean of
the brightest component at each pixel. Both are measured immediately before PQ
quantization and rounded up to whole cd/m². The separate meanY series is
luminance. The [x265 HDR10 options](https://x265.readthedocs.io/en/latest/cli.html#cmdoption-max-cll)
carry the measurements in SEI. The HDR encode uses BT.2020 non-constant
luminance, limited-range 10-bit 4:2:0, top-left chroma and error-diffusion
dithering. The SDR trim decodes PQ, integrates each 2 × 2 footprint in linear
light, returns to BT.709, and uses k = 0.4, p = 1 with an ideal BT.1886 display
curve. The final SDR stream is limited-range 8-bit 4:2:0.

At 2160p60 the master targets Main 10, Level 5.1, High tier. A quality-only
encode can signal Main tier even when its data rate exceeds that tier's
budget. The [x265 level controls](https://x265.readthedocs.io/en/master/cli.html#cmdoption-level-idc)
and [level table](https://github.com/videolan/x265/blob/master/source/encoder/level.cpp)
guide the rate and buffer settings. The encoder signals a 136 Mb/s fill
rate and a 48 Mbit buffer. Its rate control can vary the quantizer on busy
frames. Two runs can give different compressed bytes.

The audit checks the decoder configuration in the MP4 against the bitstream
profile, tier and level, then reads the rate and buffer size from the HEVC
HRD parameters. In decode order, it subtracts one frame interval of service
from the outstanding bits, clamps at zero and adds the next sample. The
largest demand must fit the buffer. A sliding 60-frame sum is also reported.
This checks the film's packet budget. A full standards conformance test or
a test on a specific hardware decoder would be separate.

Verification reads the MP4 sample entry and the codec headers independently.
It expects 9/16/9 in both the HDR colr/nclx and HEVC SPS/VUI, and 1/1/1 in
both for SDR. It checks the mastering target and content levels, all packet
timestamps, exact video and audio durations, and a full software decode of both
tracks. The adjacent export JSON includes file hashes and technical results.
Use verify --target master, social, cut or fallback to examine a single file.
The default "both" checks the main film and trailer. Use "all" for all four.
Keep `levels.json` and the adjacent export JSON with each video. Each new
checkpoint records its own `sampleCount`. Earlier records supply that count
from the scalar or matching entry in `source.samples`. The aggregate and
each export record the actual chronological list as `sectionSamples`,
along with per-section hashes of the files, original records and original
source identities. Those original identities can contain different plans.

Verification reads all checkpoint files when present, compares the summary
and export report with the original records, and checks the MP4 file hash.
It never rewrites the summary or receipts. With a transferred movie and
both JSON files, it can compare the recorded schedule, hashes and video
without the renderer or original checkpoint files. The `--deep` option
requires the original checkpoints and additionally decodes every FFV1
section to check its pixel hash.

## Playback review

On a calibrated HDR-capable display, enable HDR and review the 2160p file in a
player that outputs PQ or properly mapped scRGB. Check the sign at 11 seconds,
the opening at 32 seconds and the tail at 66 seconds. Watch for clipped lettering,
dark-water banding, halos, flicker and discontinuities at checkpoint boundaries.
Repeat the review with the full-length SDR film and trailer on an SDR display.

After upload and processing, look for the HDR label in the YouTube quality menu
and confirm the 2160p60 rendition on a compatible device. [YouTube's HDR guidance](https://support.google.com/youtube/answer/7126552?hl=en)
describes supported formats and playback. Local metadata verification covers
the delivered file. Record physical playback and the hosted rendition separately.

## Reproduce the released film

The [YouTube edition](https://youtu.be/X1biohmJlvA) and the small film in the browser
came from the same set of 2,457,600 camera samples. The film uses
256 to 1,024 samples per frame. The widest apertures near the
doors need more samples to smooth out highlights on distant scales.
The one-second checkpoints let us spend more time on those views.

The 12-bit grade reached a measured MaxCLL of 987 cd/m² and
MaxFALL of 45 cd/m². The highest single component occurs
at 54.50 seconds. The 10-bit master carries those measurements.
The service transcodes the upload for playback.

Use the [native source build](BUILD.md) and the toolchain above, including
SciPy 1.16.2 for the [score](../audio/README.md). Run from a fresh PowerShell
window at the repository root. Choose a new working folder. Each line of
the sample list covers twelve seconds, starting at zero. The example
uses 24 CPU threads. Reduce that number on a smaller machine.

~~~powershell
$project = Join-Path $HOME 'Videos\LastTrainBelow\release'
$score = Join-Path $project 'audio'
$movie = Join-Path $project 'film'
python -B audio/render.py --masters $score
if ($LASTEXITCODE) { throw "Could not render the score" }
$plan = @(
    256, 256, 256, 256, 256, 256, 256, 256, 256, 256, 256, 512
    512, 512, 1024, 512, 512, 512, 256, 256, 512, 512, 1024, 1024
    1024, 1024, 1024, 1024, 512, 256, 256, 256, 512, 1024, 1024, 1024
    1024, 1024, 512, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 512
    512, 512, 512, 256, 256, 256, 256, 512, 512, 512, 512, 512
    512, 512, 512, 512, 256, 256, 256, 256, 512, 512, 512, 512
) -join ','
$settings = @('--output', $movie, '--api', 'dx12',
              '--section-samples', $plan, '--chunk-seconds', '1', '--replan-unfinished',
              '--crf', '3', '--threads', '24')
python -B tools/film.py checkpoints @settings --capture-duty 64 --share-gpu --capture-gaps
if ($LASTEXITCODE) { throw "Check the capture diagnostics" }
python -B tools/film.py master @settings --preset slower
if ($LASTEXITCODE) { throw "Check the master encode" }
python -B tools/film.py social @settings --preset slow
if ($LASTEXITCODE) { throw "Check the social encode" }
python -B tools/film.py cut @settings --preset slow
if ($LASTEXITCODE) { throw "Check the cut encode" }
python -B tools/film.py fallback @settings --preset slower --web-two-pass
if ($LASTEXITCODE) { throw "Check the fallback encode" }
python -B tools/film.py verify @settings --target all --deep
~~~

The browser film uses `--web-two-pass`. We convert once to a temporary
1,280 × 720 YUV file and let x264 read the same 2,160 frames twice.
The first pass measures motion and detail. The second spends more bits
on the moving school, with a target of 2.59 Mb/s for video and an 8 Mb/s
peak. Both passes use the same 4:2:0 samples. Allow 3.2 GB of temporary
space. The export checks the 25 MiB size limit before replacing the film.
The regular one-pass option above remains available without the flag.

The example fixes all sample counts from the start. During production
we revised the counts for unfinished sections and varied the GPU duty
between 54 and 84 percent. The duty setting controls when a new batch
of samples can run. It has no effect on the shutter or lens positions.
To use the optional [host memory cache](#keeping-complete-frames-in-host-memory),
install `psutil==7.1.0` and add `--retain-frames` to the `checkpoints` command
only. Pausing in the middle of an exposure preserves
the sample order. In a comparison at 256 samples per frame on the same
Radeon RX 6900 XT, all 120 opening frames matched the original
capture exactly in all three 12-bit channels. Other drivers, compilers
and encoder runs can produce different bytes.

### Sharing the GPU during a long exposure

After the first [production prompts](../PROMPTS.md), the creator sent a
Task Manager graph and this observation during capture.

> 共有VRAMに余裕があり、GPUに遊休時間が生じています。

There was spare shared GPU memory and the GPU had idle periods. In the
log for the first second, frame 18 had reached 128 of 256 samples.
It waited for 52.984 seconds, then continued from the same accumulator.
The system RAM cache holds finished frames. The GPU keeps the unfinished
pixel sums. A busy video engine can now run alongside limited drawing
when the other engines and local memory budget allow it.

The release used two separate capture folders. We recorded 25
one-second sections before [the change to codec pacing](../native/engine_pressure.hpp)
and the other 47 after it. We kept the same scene, shaders, grade,
device and camera. As a check, we rendered 13 frames under both builds
at the original counts of 256, 512 or 1,024 samples. All 12-bit channel
values and per-frame measurements matched for those frames. The final
edit copied whole FFV1 sections without recompression and preserved
each capture record. A new render only needs the current build.

### Real-time 4K HDR on the Radeon RX 6900 XT

The Windows player targets 30 fps at native 3840 × 2160 with HDR enabled.
The film above uses a separate, offline 60 fps render. Both use the same
[ordering and water integration](TRANSPARENCY.md).

To exercise HDR on Windows, we ran the [release build](https://github.com/Yasei-no-otoko/last-train-below/releases/tag/v1.0.0)
on a Radeon RX 6900 XT with an active 4K HDR display. We checked the
executable, assets and shaders against the release ZIP. The player reported
`dx12 3840 x 2160 scRGB quality` on all five runs. We stepped through
the entire 72-second scene at 30 Hz and timed the process from launch to exit.
The timer includes initialization, drawing and swap chain presentation calls.

| Run | Seconds for 2,160 frames |
| --- | ---: |
| 1 | 37.253 |
| 2 | 37.381 |
| 3 | 36.933 |
| 4 | 39.529 |
| 5 | 37.102 |

The slowest run completed the work in 39.53 seconds. This is a throughput
test. A hidden window uses the HDR swap chain without playing audio or
showing the image on the desktop. The numbers do not measure panel refresh
or guarantee a minimum frame rate. The [separate timing study](PERFORMANCE.md)
records slow frames when other applications shared the GPU.

To repeat it, enable HDR on the display. Open PowerShell in the extracted
release folder and use the following command. Each run should report
`scRGB quality`. An SDR fallback makes that run unsuitable for this test.

~~~powershell
1..5 | ForEach-Object {
    Start-Sleep -Seconds 3
    $watch = [Diagnostics.Stopwatch]::StartNew()
    .\LastTrainBelow.exe --api dx12 --film --hdr --width 3840 --height 2160 --fps 30 --frames 2160 --hidden --mute
    $watch.Stop()
    if ($LASTEXITCODE) { throw "The player exited with code $LASTEXITCODE" }
    $watch.Elapsed.TotalSeconds
}
~~~
