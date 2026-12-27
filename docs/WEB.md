# Last Train Below in a browser

One sardine is still on the platform. Hold **Space**, press and hold the scene, or open **Journey details** and choose **Open the doors with one tap**. A short press lets the doors begin to close again. Completing the hold starts the 38-second departure. **Watch the film** plays the full 72-second story with the same renderer.

## Compare the images

Open [Rendering studies](https://last-train-below.yasei-no-otoko.chatgpt.site/studies.html)
from **Journey details**. Drag across a matching pair or move the boundary
with the arrow keys. Home and End show the entire image on either side.
The difference button shows the absolute change in each display channel.
Gains are 6× for contact shadows, 1× for the glass knot and 3× for caustics.
The knot is a diagnostic mesh. The other images use the station camera.
These PNGs load only on the comparison page. See [the capture method](COMPARISON.md).

## Run locally

The static site lives in `web/`. From the repository root, run

~~~sh
python -m http.server 8080 --bind 127.0.0.1 --directory web
~~~

Visit [the local station](http://127.0.0.1:8080/) in a desktop browser with hardware WebGPU and WebAssembly SIMD. Serve the files over loopback HTTP or HTTPS so the browser can load the modules, shaders and binary assets. The page has no npm runtime dependencies. If you change the C++ scene, run `python tools/build-web.py` with `clang++` and `wasm-ld` on the path to regenerate `web/assets/scene.wasm`.

| Input | While waiting | During playback |
| --- | --- | --- |
| Space | Hold to open the doors | Pause or resume |
| S | Hold to read the departure board | |
| Shift + pointer | Look around | |
| R | Reset | Return to the platform |
| F | Start the film | Switch between the film and the platform |
| P | | Pause or resume |
| M | Toggle sound | Toggle sound |
| C | | Toggle bilingual sound captions during the 72-second film |
| H | Hide or restore the interface | Hide or restore the interface |

Clicking the station name also opens the board. Click the scene once to dismiss it, then press and hold to board. The details dialog pauses playback while open. During playback, moving the pointer wakes the controls. Browser audio may require a user gesture.

**CC** follows the selected language. Add `?cc&film=1` or `?cc&film=1&lang=ja` to start with captions. The cues describe the music and sound effects in both film players. The live door interaction has variable timing.

A Japanese browser opens the player and studies in Japanese. Other browsers use English. Choose `?lang=ja` or `?lang=en` to override the browser language. Switching languages keeps the current scene and updates the link for sharing.

The page also accepts `?film=1`, `?light`, `?uhd`, `?stats` and `?fallback`. Combine them with `&`, for example [light mode with counters](http://127.0.0.1:8080/?light&stats). The fallback uses `assets/film.mp4` when staged. If it is missing, the page reports a preview error and offers a retry.

If GPU preparation takes longer than 4.5 seconds, **Watch the film** becomes
available during loading. It plays the SDR movie while the browser continues
preparing the 3D scene. Use **Back to platform** to return at any point.
Loading the scene never replaces the film in mid-playback.

The default canvas follows the display up to 1920 × 1080. The light mode
caps width at 1280 and uses smaller shadows and caustic maps. For PCs with
ample dedicated video memory, [the UHD mode](http://127.0.0.1:8080/?uhd)
renders 3840 × 2160 even inside a smaller window. It also uses a 3072²
shadow map. This increases GPU load and memory use. If both modes are
specified, light mode takes priority. All browser modes use SDR.
The Windows player also offers HDR display output.

The sign atlas ships both as raw RGBA and as a 276 KB deflate stream.
The browser requests the smaller file when it supports DecompressionStream.
If decompression fails it can read the same raw texture as Windows.

## Rendering

[The renderer](../web/gpu.js) takes one WASM snapshot per accepted frame. It submits one command buffer and admits at most two frames at once. A busy renderer returns `null` before advancing the scene. The WebGPU presentation path uses SDR. The full preset caps the render surface at 1920 × 1080 with 2048-pixel shadows and a 512-pixel caustic map. Light mode caps it at 1280 × 720 and uses 1536 and 256 respectively.

The [transparency passes](TRANSPARENCY.md) share a 128 MiB fragment pool. If it fills, the renderer subdivides the affected regions and replays the same snapshot. A GPU check holds the previous image and temporal history until a complete frame is available. The counters report completed frames per second, GPU span when timestamp queries are available, peak layers per pixel, replays and dropped submission attempts.

## Browser regression

The tests use Node.js, Playwright and an installed browser. They launch isolated headless sessions and an ephemeral loopback server. No separate app server is needed. If Playwright is already resolvable, skip the installation. Otherwise, the following PowerShell setup keeps the test package under the ignored build directory.

~~~powershell
npm install --prefix build/web/browser --no-save playwright@1.66.0
$env:NODE_PATH = (Resolve-Path 'build/web/browser/node_modules').Path
~~~

Run [the journey test](../tests/webgpu-journey.mjs) from the repository root. Edge is the default. Use `--channel=chrome` for an installed Chrome.

~~~sh
node tests/webgpu-journey.mjs
node tests/webgpu-journey.mjs --fallback-only --tag=missing-preview
node tests/webgpu-journey.mjs --film --tag=full-journey
~~~

The default run opens the real page in a 390 × 844 touch viewport and a 768 × 432 desktop viewport. It exercises the language switch, retry and single-tap route, checks that touch targets fit, then drives the board, pointer hold, short and full Space holds, pause, resume, dialog and control auto-hide. It waits for visible UI states and timeline progress. The test blocks off-origin requests and mutes browser output. Portrait coverage uses browser emulation. These checks do not measure phone performance or verify audible playback.

The journey server always returns a 404 for the fallback movie, even with an MP4 present. `--fallback-only` checks just this recovery path with GPU acceleration disabled. `--film` waits for the actual WebGPU film to finish and exercises **Play again**. A failed run exits nonzero. Look under `build/web/` for `journey.json` and, when available, `journey-failure.png`. A tag changes the filename prefix.

### Check the rendering comparison

Run `node tests/studies.mjs` to verify all nine PNG files, chapter links,
keyboard and touch input, difference modes and both languages. It runs in a
software browser with a local server and also tests recovery from a missing
image. To select a local Chromium executable, pass `--executable=PATH`.

### Check the MP4 fallback

[The fallback test](../tests/webgpu-fallback.mjs) serves `web/assets/film.mp4` with HTTP byte ranges. Use `--file` to stream a separate 72-second preview from disk without copying it into the site. Use a browser with H.264 and AAC support.

~~~sh
node tests/webgpu-fallback.mjs
node tests/webgpu-fallback.mjs --file=build/preview.mp4 --quick --tag=preview
~~~

The test opens the page with `?fallback` and again with the WebGPU API unavailable. It disables GPU acceleration and checks the browser's reported media decoders. After a user gesture it verifies keyboard and touch controls, mute, dialog pause, fullscreen where permitted, and video seeking at 34 seconds and near the ending. The progress bar displays playback time. The seek test uses the video element directly.

By default **Play again** runs the film from start to end at normal speed. `--quick` confirms the restart and skips that continuous replay. Both runs check recovery from missing and corrupt media. They also delay the first media response and interrupt playback with pause, return and the details dialog. The test checks all four HDR links against the page configuration without contacting YouTube. The link in the top bar appears during loading and on the platform at widths of 650 CSS pixels and above. The journey details, fallback and end screens also link to the film. The default report is `build/web/fallback.json`. A successful test confirms decode and control behavior. It does not assess speaker output, HDR playback or a remote host's range support.

### Check the renderer

[The renderer smoke tests](../tests/webgpu-smoke.mjs) run independently of the page controls.

~~~sh
node tests/webgpu-smoke.mjs --compile --tag=pipelines
node tests/webgpu-smoke.mjs --controls --tag=frame-controls
node tests/webgpu-smoke.mjs --replay --tag=transparency
node tests/webgpu-smoke.mjs --time=0,13,34,53,70 --timestamps --tag=shots
node tests/webgpu-smoke.mjs --uhd --width=3840 --height=2160 --timestamps --tag=uhd
~~~

The replay check limits the fragment pool inside the test response and compares every presented image against an unrestricted run. The screenshot command samples fixed times. Use a continuous playback run for frame pacing.
