# Last Train Below on film

The film follows the same scene as the player. It runs for 72 seconds at 60 fps.
The X edit keeps the through-service sign, the first attempt at the doors, the
reunion, the departure and the last wink. Its mix follows the cuts.

| Deliverable | Picture | Audio |
| --- | --- | --- |
| Last-Train-Below-2160p60-HDR.mp4 | 3,840 × 2,160, 4,320 frames, HEVC Main 10, BT.2020 PQ | 48 kHz stereo AAC, 320 kb/s |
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
temporary checkpoint, verifies all three compressed outputs, and tests a mismatched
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
one comma-separated list of 18 powers of two between 1 and 4096, in order
from the start of the film. Keep the full list even when rendering a single
section. [Camera sampling](FILM_SAMPLING.md) describes which counts use the
fitted sample tables. By default a changed plan requires a new output directory.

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
it exits with the explicit fence timeout, the tool discards the unfinished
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
python -B tools/film.py cut --output $filmDir
python -B tools/film.py fallback --output $filmDir
python -B tools/film.py verify --output $filmDir --target all --deep
~~~

For a single unattended pass with both soundtracks ready, run
~~~
python -B tools/film.py all @opts
~~~

The three encodes can also run from a transferred set of checkpoints and JSON
records. No native build is needed at that stage. The default is x265 slow CRF 13
for the film and x264 slow CRF 14 with a 20 Mb/s VBV cap for the short. Adjust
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

Verification reads the MP4 sample entry and the codec headers independently.
It expects 9/16/9 in both the HDR colr/nclx and HEVC SPS/VUI, and 1/1/1 in
both for SDR. It checks the mastering target and content levels, all packet
timestamps, exact video and audio durations, and a full software decode of both
tracks. The adjacent export JSON includes file hashes and technical results.
Use verify --target master, cut or fallback to examine a single file.
The default "both" checks the main film and the X cut. Use "all" for all three.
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
dark-water banding, halos, flicker and any discontinuity at four-second boundaries.
Repeat the review with the SDR short on an SDR display.

After upload and processing, look for the HDR label in the YouTube quality menu
and confirm the 2160p60 rendition on a compatible device. [YouTube's HDR guidance](https://support.google.com/youtube/answer/7126552?hl=en)
describes supported formats and playback. Local metadata verification covers
the delivered file. Record physical playback and the hosted rendition separately.
