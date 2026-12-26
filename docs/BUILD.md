# Building Last Train Below

Run commands from the repository root. The examples use PowerShell and
[64-bit Python 3.12](https://www.python.org/downloads/). Start with the
[browser](#play-in-a-browser), [Windows player](#windows-player) or
[film](#render-the-film). For an existing build, jump to
[what to rebuild](#rebuild-after-an-edit) or [tests](#run-the-main-checks).

## Play in a browser

The checkout includes the SIMD WebAssembly scene, shaders, sign atlas,
CORTAO tables, fonts and audio. Python's standard library is enough to serve it.

~~~powershell
python -m http.server 8080 --bind 127.0.0.1 --directory web
~~~

Open [the station](http://127.0.0.1:8080/) on a desktop browser with hardware
WebGPU and WebAssembly SIMD. Hold **Space** or press and hold the scene until
the two fish meet. **F** plays the 72-second story in the renderer. Try
[light mode](http://127.0.0.1:8080/?light) on a slower GPU. Stop the server
with **Ctrl+C**. Use loopback HTTP or HTTPS for the page. Loading the HTML
from `file://` can prevent the browser from fetching modules and assets.

The [web player](WEB.md) displays SDR. The video fallback is a separate
`web/assets/film.mp4`. Its absence affects video playback on machines without
WebGPU. The live scene and the **F** sequence work independently of the MP4.

### Stage a static site

The [site builder](../tools/build-site.py) checks the file list against the
shader manifest, compares both versions of the sign atlas and verifies each
copy. Choose a new output directory outside `web/` each time.

~~~powershell
python -B tools/build-site.py --preview --out build/site
python -m http.server 8080 --bind 127.0.0.1 --directory build/site
~~~

For the complete site, put the verified [720p fallback](#render-the-film)
in `web/assets/film.mp4` and set `hdrUrl` in [main.js](../web/main.js) to
the film's `https://youtu.be/` URL with its 11-character video ID.
Run `python -B tools/build-site.py --out dist`.
Preview mode allows either item to be missing. Both commands stage local
files only. The host should serve `.wasm` as `application/wasm` and support
HTTP byte ranges for seeking in the MP4.

## Windows player

### Run a packaged copy

Keep `LastTrainBelow.exe`, `assets/` and `shaders/` together. The x64 package
statically links NRI and the MSVC runtime. Windows provides Direct3D 12, DXGI
and XAudio2. Vulkan needs a system loader and a compatible driver. Use a GPU
with Direct3D 12 rasterizer-ordered views or Vulkan pixel and sample interlock.
The probe also checks timestamp support.

Launch `LastTrainBelow.exe` for automatic backend selection. To check a
specific driver, open PowerShell **inside the package** and run the applicable
command. A successful probe prints the selected GPU and clock as JSON.

~~~powershell
.\LastTrainBelow.exe --api dx12 --probe
.\LastTrainBelow.exe --api vulkan --probe
~~~

An explicit API request fails if unavailable. **L** switches to a lighter
windowed view. On an HDR-enabled desktop, **H** switches between SDR and
scRGB. See [player controls](../native/PLAYER.md).

### Install the build tools

Use an x64 Developer PowerShell at the repository root. Install the following
tools before building from source.

| Tool | Purpose |
| --- | --- |
| [Visual Studio or Build Tools](https://learn.microsoft.com/en-us/cpp/build/vscpp-step-0-installation) | Desktop development with C++, x64 MSVC with C++20, and a recent Windows SDK including `rc.exe` and XAudio2. |
| [CMake](https://cmake.org/download/) 3.30 or newer and [Ninja](https://ninja-build.org/) | Configure, compile and stage the player. PowerShell also generates the Windows icon. |
| [Rust and Cargo](https://rustup.rs/) | Use a current `x86_64-pc-windows-msvc` toolchain with Rust 2024 support. The [shader helper](../native/shaderc/Cargo.toml) uses Naga 31.0.1 and a checked-in [lockfile](../native/shaderc/Cargo.lock). |
| [Microsoft DXC x64](https://github.com/microsoft/DirectXShaderCompiler/releases) | Keep the release DLLs beside `dxc.exe`. The build needs Shader Model 6.6 and [SPIR-V support](https://github.com/microsoft/DirectXShaderCompiler/blob/main/docs/SPIR-V.rst). |
| [SPIRV-Tools](https://github.com/KhronosGroup/SPIRV-Tools) | Put `spirv-val.exe` on PATH. The [Vulkan SDK](https://vulkan.lunarg.com/sdk/home) also supplies it. |

Check PATH after entering the developer shell. If the SDK's DXC takes
precedence and the last command finds no SPIR-V option, put the x64 DXC
release directory first.

~~~powershell
Get-Command python, cl.exe, rc.exe, cmake.exe, ninja.exe, cargo.exe, dxc.exe, spirv-val.exe
dxc -help | Select-String 'spirv'
~~~

### Build a portable copy

On first use, Cargo downloads the locked crates and CMake fetches four pinned
source archives. For a disconnected machine, [prepare both caches](#build-without-network-access)
first. The commands below use the included assets and Python's standard library.

~~~powershell
python -B tools/ao_luts.py
python -B tools/shaders.py --native
.\tools\build-native.ps1 -PackageDirectory build\player
python -B tools/verify-package.py --package build/player
.\build\player\LastTrainBelow.exe
~~~

Stop if a command fails. [Shader compilation](../tools/shaders.py) runs
separately from [CMake](../CMakeLists.txt). Naga translates the shared WGSL
to HLSL and SPIR-V. DXC compiles the HLSL to DXIL and compiles
[the native transparency pass](../native/oit.hlsl) to both formats.
The script validates SPIR-V against Vulkan 1.2 and writes the shader set to
`build/native/shaders/`.

`-PackageDirectory` selects the static runtime, builds in
`build/native-standalone/` and installs the player, both shader formats,
assets and notices. Use a fresh package directory to avoid stale files.
[Package verification](../tools/verify-package.py) checks the staged files
without launching a GPU. The optional `--release` check also needs a
preferred API and a matching [full benchmark](BENCHMARK.md).

For development, run `.\tools\build-native.ps1` without a package directory,
then `.\build\native\LastTrainBelow.exe`. This build reads assets from the
checkout. Add `-Jobs 4` to limit native compilation to four parallel jobs.

## Build without network access

The native build uses two independent caches. Keep the same source revision,
x64 toolchain and Cargo lockfile on both machines. Install the tools above
before disconnecting. Playback needs neither cache.

1. On a connected machine, populate a dedicated [Cargo home](https://doc.rust-lang.org/cargo/guide/cargo-home.html)
   with [the locked crates](https://doc.rust-lang.org/cargo/commands/cargo-fetch.html).
   The last command confirms that Cargo can resolve them offline.

   ~~~powershell
   $env:CARGO_HOME = Join-Path $PWD 'build\cargo-cache'
   cargo fetch --locked --manifest-path native/shaderc/Cargo.toml
   cargo fetch --locked --offline --manifest-path native/shaderc/Cargo.toml
   ~~~

2. Collect the four archives for [NVIDIA Render Interface (NRI), Vulkan-Headers and the two memory allocators](../THIRD_PARTY.md#windows-renderer).
   This optional helper reads the exact revisions and SHA-256 digests from
   [CMakeLists.txt](../CMakeLists.txt). It checks existing files before reuse.

~~~powershell
@'
from hashlib import sha256
from pathlib import Path
import re
from urllib.request import urlopen

dest = Path("build/native-standalone/download")
dest.mkdir(parents=True, exist_ok=True)
pattern = r"train_dependency\((\w+) (\S+) (\S+)\s+([a-f0-9]{64})\)"
pins = re.findall(pattern, Path("CMakeLists.txt").read_text(encoding="utf-8"))
if {p[0] for p in pins} != {"NRI", "vulkan_headers", "vma", "d3d12ma"}:
    raise SystemExit("Check dependency declarations in CMakeLists.txt")
for name, repo, ref, digest in pins:
    target = dest / (name + ".tar.gz")
    if target.exists():
        body = target.read_bytes()
    else:
        with urlopen(f"https://codeload.github.com/{repo}/tar.gz/{ref}") as response:
            body = response.read()
    if sha256(body).hexdigest() != digest:
        raise SystemExit(f"SHA-256 mismatch for {name}")
    if not target.exists():
        target.write_bytes(body)
    print(target.name, digest)
'@ | python -B -
~~~

3. Transfer `build/cargo-cache/` and `build/native-standalone/download/`
   to the same relative locations in the new checkout. The development build
   looks for the same four `.tar.gz` files under `build/native/download/`.
   In the target shell, set the cache path again and disable Cargo networking.

   ~~~powershell
   $env:CARGO_HOME = Join-Path $PWD 'build\cargo-cache'
   $env:CARGO_NET_OFFLINE = 'true'
   ~~~

4. Run the [portable build commands](#build-a-portable-copy) **without
   `-Offline` on the first configure**. CMake checks the local archives and
   extracts them into the selected build tree. On subsequent builds of that
   tree, `.\tools\build-native.ps1 -Offline -PackageDirectory build\player2`
   reuses the extracted sources. [CMake policy CMP0170](https://cmake.org/cmake/help/v3.30/policy/CMP0170.html)
   requires those sources to exist when `FETCHCONTENT_FULLY_DISCONNECTED` is on.

Optional Python tooling has its own dependencies. On a matching machine use
[`pip download`](https://pip.pypa.io/en/stable/cli/pip_download/) with
`--only-binary=:all: --dest build/wheels` and the package pins below. Transfer
the wheels and add `--no-index --find-links build/wheels` to `pip install`.

## Rebuild after an edit

Use the rows that match your edits. After rebuilding the affected files,
stage a fresh copy of any site or Windows package that uses them.

| Changed input | Action |
| --- | --- |
| HTML, CSS or JavaScript | Reload the web page. Keep [the site list](../tools/build-site.py) in sync when adding files. |
| Shared C++ scene in `core/` | Run `python -B tools/build-web.py` for the browser and `.\tools\build-native.ps1` for Windows. |
| WGSL or [pipeline manifest](../web/pipeline.json) | Reload the browser. Run `python -B tools/shaders.py --native` for Windows. The script skips unchanged shared modules. |
| Native C++ or the icon source `web/mark.svg` | Run `.\tools\build-native.ps1`. |
| `native/oit.hlsl` alone | Run `python -B tools/shaders.py oit`. |
| Board layout or Windows guide | Install Pillow with `python -m pip install Pillow==12.0.0`. Run `python -B tools/rail.py` to rebuild both board files or `python -B native/make-hud.py` for the Windows guide. |
| CORTAO lookup tables | `python -B tools/ao_luts.py` verifies the checked-in bytes. Use `--fetch` to regenerate from the pinned source or `--from-dir PATH` for a local [upstream tree](CORTAO.md). |
| Interactive score | With the [audio dependencies](../audio/README.md), `python -B audio/render.py --assets web/assets/audio` replaces all seven WAVs. Check them with `python -B audio/check.py`. |

The [WebAssembly build](../tools/build-web.py) needs [LLVM](https://releases.llvm.org/)
with a wasm32-capable `clang++` and `wasm-ld` on PATH. It compiles
`core/module.cpp` directly into `web/assets/scene.wasm` with SIMD and bulk
memory enabled. The module is freestanding. No WASI SDK is required.

To limit shader work, pass manifest **module names**. For example,
`python -B tools/shaders.py geometry` covers a change to `fish.wgsl` on
Windows. The browser's `gather` module also uses it. For shared includes
such as `frame.wgsl`, run the full native command. Add `--force` after
changing toolchains.

## Run the main checks

For optional Python packages, create an environment with
`python -m venv build/venv` and activate it in PowerShell with
`.\build\venv\Scripts\Activate.ps1`. Use the same shell for subsequent
`python -m pip` and test commands.

**Browser.** Install [Node.js and npm](https://nodejs.org/en/download) and
Edge, or use an installed Chrome with `--channel=chrome`. These tests start
their own loopback servers and write reports under `build/web/`.

~~~powershell
npm install --prefix build/web/browser --no-save playwright@1.66.0
$env:NODE_PATH = (Resolve-Path 'build/web/browser/node_modules').Path
node tests/webgpu-smoke.mjs --compile --tag=pipelines
node tests/webgpu-smoke.mjs --replay --tag=transparency
node tests/webgpu-journey.mjs
node tests/studies.mjs
~~~

The smoke checks compile the pipelines and exercise fragment-pool overflow.
The journey drives the actual controls. With the MP4 staged, also run
`node tests/webgpu-fallback.mjs --quick`. See [browser regression](WEB.md#browser-regression)
for full playback and missing-media checks.

Run `node tests/taa-browser.cjs` to check [temporal filtering](TAA.md).
This fixture selects Edge by default. For Chrome, set
`$env:TAA_BROWSER = 'chrome'` before running it.

**Rendering.** The following GPU tests cover [ambient occlusion](CORTAO.md),
[caustics](CAUSTICS.md) and [transparency](TRANSPARENCY.md). The last
command uses the compiled shader helper, DXC and both Windows backends.
Omit `--native-player` and its path for the wgpu-py tests alone.

~~~powershell
python -m pip install numpy==2.2.6 wgpu==0.33.0
python -B tests/ao_gpu.py
python -B tests/caustics.py --size 512
.\tools\build-native.ps1 -OitTests
python -B tools/test-oit.py --uhd --native-player build/native/TestTrainOit.exe
~~~

For a staged Windows build, `python -B native/test-hud.py --package build/player`
also exercises both backends. Use [the paired benchmark](BENCHMARK.md) to
measure frame times. For scene changes, the [camera](CAMERA.md),
[fish](FISH.md) and [kelp forest](OCEAN.md) guides include focused checks.

## Render the film

Capture needs the Windows GPU renderer. The grade, encoding and audits run
on the CPU. Use [FFmpeg](https://ffmpeg.org/download.html) on PATH with
libzimg, FFV1, libx265, libx264, AAC and `trace_headers`. To select a
specific executable, set `FFMPEG_BINARY`. The reference toolchain used
FFmpeg 9.0.2. Use the staged player below or the development
player in `build/native/`. The capture tool fingerprints the shaders beside
the executable. Pass the path to that executable, keeping its sibling
`shaders/` directory intact.

~~~powershell
python -m pip install numpy==2.2.6 scipy==1.16.2 numba==0.62.1 av==18.0.0
$media = '..\last-train-media'
$film = Join-Path $media 'film'
$audio = Join-Path $media 'audio'
$opts = @('--output', $film, '--renderer', 'build/player/LastTrainBelow.exe', '--api', 'dx12', '--samples', '8')
python -B tools/film.py doctor @opts
python -B tests/film_test.py -v
~~~

The doctor and small end-to-end film test run without starting the player.
Choose `vulkan` in `$opts` if needed. Keep the output outside the repository.
Render the [two soundtrack masters](../audio/README.md) and one four-second
section before committing disk space and time to all 18 sections.

~~~powershell
python -B audio/render.py --masters $audio
python -B audio/check.py --masters $audio
python -B tools/film.py checkpoints @opts --sections 0
~~~

Check the reported time and file size. With room for all checkpoints and
encodes, reuse the same options to resume and audit the three outputs.

~~~powershell
python -B tools/film.py all @opts
python -B tools/film.py verify --output $film --target all --deep
~~~

The [film pipeline](FILM.md) writes a 72-second 2160p60 BT.2020 PQ master,
a 24-second 1080p30 SDR edit and a 72-second 720p30 SDR fallback. Only the
last file, `film.mp4`, belongs in the site. Use a new film directory when
changing the renderer, API, visual inputs, grade or sample schedule. See
[camera sampling](FILM_SAMPLING.md), [lens reconstruction](FILM_RECONSTRUCTION.md)
and the separate [comparison workflow](COMPARISON.md) for research outputs.
