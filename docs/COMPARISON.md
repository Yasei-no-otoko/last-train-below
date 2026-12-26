# Three rendering studies

The silent companion to *Last Train Below* runs for 30 seconds. It uses a
1920 × 1080, 30 fps SDR edit so a viewer can inspect a moving split, compare
the same crop on both sides and pause on the difference image.

| Time | Study | What to look for |
| --- | --- | --- |
| 0–2 s | Monterey Bay | The school forms the train. |
| 2–10 s | [Ambient occlusion](CORTAO.md) | Watch the overlapping silver fish below the window. The split first reveals CORTAO, then the visibility mask. The last pair shows the absolute change at 6× gain beside the lit result. |
| 10–18 s | [Order-independent transparency](TRANSPARENCY.md) | A synthetic glass knot shows how drawing in triangle order can put a distant tube in front of a near one. Both panels render the same rotating mesh. |
| 18–28 s | [Water caustics](CAUSTICS.md) | Follow the moving pool of light by the platform bench. The wipe gives way to two matching crops, then a 3× absolute difference beside the Snell result. |
| 28–30 s | Departure | A full frame from the same camera take continues the shot. |

## Interactive viewer

Open [the studies](https://last-train-below.yasei-no-otoko.chatgpt.site/studies.html)
to drag a boundary between the matched frames. The browser shows the original
PNG files at a common scale. See also the
[visibility channel](../web/assets/studies/01-cortao-visibility.png)
from the CORTAO shot. The camera and test knot use different aspect ratios.
The middle study keeps the entire knot crop in view against a black field.

For the station, the difference images contain absolute RGB differences in
display code values at 6× and 3×, clipped at white. The knot uses the
browser's difference blend at display resolution with no extra gain. These
are visual comparisons. They do not measure physical light intensity.

## Controls

The station captures use the native film camera, linear RGBA16F output,
eight samples per frame, a 144° shutter and strict transparency replay.
Both sides of every station comparison share their frame times, scene,
camera and display transform. The two raw sources of each pair can be
inspected at full size in the output's `review` folder.

* **Ambient occlusion.** The three runs start at film frame 570 at 30 fps.
  In [water.wgsl](../web/shaders/water.wgsl), `--no-ao` substitutes the
  surface normal and unit visibility for CORTAO's indirect light inputs.
  The estimator still runs. `--ao-only` displays filtered visibility as a
  scalar from black to white. Darker pixels see less of the hemisphere around the
  surface. This diagnostic bypasses the film grade and SDR shoulder.
* **Transparency.** The middle chapter uses all 240 lossless frames from
  the [synthetic test](../tests/oit-demo.cpp). It replaces the two text
  bands and the divider. The 430,080-triangle mesh uses four samples per
  pixel. The left panel uses draw-order blending. The right panel sorts
  intersections per pixel and resolves them front to back, replaying any
  pixels that exceed eight layers. These measurements apply to the knot.
* **Caustics.** Both runs start at frame 1530. The control compiles the
  [archived kernel](../tools/comparison/legacy-caustic.wgsl) into a separate
  shader directory. Its wave-curvature estimate uses the footprint of a
  projected ray bundle. A no-op `refractCS` and an unused input at binding 2
  preserve the current graph layout. The production path refracts rays
  through individual wave normals, adds their flux at four depths and
  filters the result for a finite sun.

The caustic comparison changes the model as a whole, including its wave
spectrum. The archived field was evaluated at 7, 13, 18 and 24 m. The new
field uses 7, 13, 18 and 20 m. Both runs use today's receiver interpolation
with a 20 m endpoint. This isolates two shader entries while keeping every
downstream shader identical. The control visualizes the earlier kernel
inside the current film. It cannot reproduce every detail of an older build.

The station images use the two hue-preserving shoulders and sRGB transfer
from [display.wgsl](../web/shaders/display.wgsl). Each difference panel
shows `min(255, gain × abs(A − B))` per 8-bit display channel. Bright
differences can clip. These images measure visible change without ranking
physical accuracy, and the capture rate says nothing about GPU throughput.

## Rebuild the reel

Use the repository root on Windows x64. Prepare the native toolchain,
including MSVC, CMake, Ninja, Cargo, DXC and `spirv-val`. Allow about 35 GB
for captures and intermediates in addition to the native build. The edit
uses the bundled [Barlow fonts](../third_party/barlow/README.md). It needs
Python 3.11 or 3.12 and FFmpeg with libx264, either on PATH or supplied by
`imageio-ffmpeg`.

~~~powershell
python -m pip install numpy==2.2.6 numba==0.62.1 opencv-python==4.12.0.88 Pillow==12.0.0 av==18.0.0 imageio-ffmpeg
python -B tools/shaders.py --native
./tools/build-native.ps1 -OitTests
python -B tools/oit-demo.py --frames all
python -B tools/oit-audit.py build/oit-demo/output
python -B tools/comparison/capture.py --snapshot --capture
python -B tools/comparison/compose.py --preview
python -B tools/comparison/compose.py
python -B tools/comparison/verify.py
~~~

The default run uses Direct3D 12. For Vulkan, add `--api vulkan` to the OIT
demo, OIT audit and station capture commands. Use the same backend for all
three. For separate paths, point `compose.py --oit` at the audited OIT
output and `--out` at the delivery folder. Pass that delivery folder to
`verify.py` as its sole positional argument.

## Refresh after an art change

1. Rebuild the production shaders and player. Keep the OIT plates if the
   synthetic test and its shaders are unchanged.
2. Repeat `capture.py --snapshot --capture`. The script copies the player,
   assets and shaders into `build/comparison` and checks that only the
   `causticCS` and `refractCS` binaries differ between the two variants.
   It never patches production shaders. An interrupted run can resume with
   `--capture` alone. Completed captures are reused only after checking their
   settings and SHA-256 hashes against the frozen inputs.
3. Check the ten stills from `compose.py --preview` in
   `build/comparison/preview`. If the camera changes, adjust the timing in
   [capture.py](../tools/comparison/capture.py) and the paired crop origins
   in [graphics.py](../tools/comparison/graphics.py). The 960 × 846 detail
   views use native pixels and identical coordinates on both sides.
4. Run the full composition and verification commands. `--encode-only`
   repeats the encode from checked lossless frames in an existing edit.

The default destination is `build/comparison/output`. It contains
`Last-Train-Below-Rendering-Studies-1080p30.mp4`, an input manifest and
`audit.json`. The audit checks the MP4 and H.264 colour tags separately,
requires one silent video track and exactly 900 presentation times, and
matches the decoded content against its source and neighbouring frames at
quarter resolution. It also compares the full-resolution station examples
against the independent [still developer](../tools/stills.py), allowing one
8-bit step of rounding. The contact sheet and three decoded samples in
`review` come from the final MP4.

## Export only the nine guide images

Use the dependencies and the first two build commands above
(`tools/shaders.py --native` and `tools/build-native.ps1 -OitTests`).
The private build supplies `LastTrainBelow.exe`, `OitDemo.exe` and
`mark.ico`. The exporter uses the native shaders, DXC and the Naga compiler
from the same checkout. It needs no movie or encoder.

~~~powershell
python -B tools/comparison/plates.py
~~~

For a standalone build, point `--native` at its private build directory
and `--package` at the matching staged player. The exporter checks the
player and film assets against the package, copies its shaders and works
in a temporary folder under `build/plates`. Both inputs remain unchanged.
Add `--prepare-only` to run the checks and compile without launching either
renderer. Use `--dxc PATH` if DXC is outside PATH.

~~~powershell
python -B tools/comparison/plates.py --native build/native-standalone --package $stage
~~~

The default Direct3D 12 run captures film frame 625 with CORTAO off, on
and visibility only, frame 1647 with both caustic models, and synthetic
knot frame 143. Use `--api vulkan` for Vulkan. These zero-based frame
numbers use the same 30 fps clock, sample settings, tone curves, crops and
difference gains as the reel. The common export code writes nine RGB PNGs
to `build/plates/review` or the directory passed to `--out`. Station images
are 1920 × 1080. Each synthetic panel is 960 × 846.

If the full reel has already been captured, the following CPU-only command
uses its local `build/comparison` snapshot and raw sequences together with
the audited OIT output. It performs the same metadata checks as preview
mode. This reproduces the recorded art. Use fresh single frames after a
change to the scene, shader or player.

~~~powershell
python -B tools/comparison/plates.py --from-reel --oit build/oit-demo/output
~~~
