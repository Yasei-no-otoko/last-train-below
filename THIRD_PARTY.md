# Third-party notices for Last Train Below

The components below retain their upstream licenses. The project's license and
media terms apply to the project's own contributions. This guide identifies
where to find the complete third-party notices.

Paths beginning with `web/`, `native/`, `tools/`, `tests/` or `third_party/`
refer to the source tree. The hosted site serves the contents of `web/`.
Windows package paths are relative to `LastTrainBelow.exe`.

## Barlow typefaces

Copyright 2017 The Barlow Project Authors ([Barlow](https://github.com/jpt/barlow)).
Both typefaces use the [SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/).

| Typeface | Google Fonts source | Files in both `third_party/barlow/` and `web/assets/fonts/` |
| --- | --- | --- |
| Barlow Bold, version 1.408 | [Barlow](https://github.com/google/fonts/tree/6d63f9ffb47704699f74fed2aa77f378bd908081/ofl/barlow) | `Barlow-Bold.ttf` and `barlow-OFL.txt` |
| Barlow Condensed SemiBold, version 1.408 | [Barlow Condensed](https://github.com/google/fonts/tree/cffbc424fcb5505f068e47bd9e0ee9c20e0d183b/ofl/barlowcondensed) | `BarlowCondensed-SemiBold.ttf` and `barlowcondensed-OFL.txt` |

The website serves the same TrueType files as the source distribution.
The CSS names Pacific and Rail are local family aliases. The build makes no
changes to either font's outlines, internal names or file format. Keep both
OFL notices beside the downloadable font files.

The lettering on the station signs and Windows controls is drawn from these
fonts. `tools/rail.py` creates `web/assets/rail.bin` and
`native/make-hud.py` creates `native/hud.bin`. These are fixed images of
signs, words and controls. The Windows player reads them as textures from
`assets/`. It includes the two OFL notices in `licenses/` and ships no TTF
files. The [OFL FAQ](https://openfontlicense.org/ofl-faq/) explains the
distinction between rendered graphics and redistribution of font software.

## CORTAO

Copyright (c) 2026 Daniel Isheden. [Circular Occluder Ray-Traced Ambient
Occlusion v1.0.3](https://github.com/theagentd/CORTAO/tree/420b168d88dd6f9276077ba62f3711cac9d7b46c)
is distributed under the MIT License.

The project adapts the reference packing, mip selection, occlusion tracer and
filter for WGSL. The four files are `ao-pack.wgsl`, `ao-mip.wgsl`,
`ao-main.wgsl` and `ao-filter.wgsl` under `web/shaders/`. The native
player uses their compiled DXIL and SPIR-V forms. The occluder table
`ao-occluder.bin` preserves the reference bytes. `ao-bent.bin` contains byte
pairs extracted from the upstream 16-ray bent-normal table. See
`third_party/CORTAO/README.md` for the source mapping, including the test
adapter, and `tools/ao_luts.py` for the pinned input and output checksums.

Retain the complete notice in `third_party/CORTAO/LICENSE` in the repository.
The same notice accompanies the tables at `web/assets/ao-license.txt` in
the web tree and `assets/ao-license.txt` in the Windows package.

## Windows renderer

The Windows player links NVIDIA Render Interface and its allocation backends
statically. The build pins the upstream archives and checks their SHA-256
digests in `CMakeLists.txt`. The Windows distribution should retain these
complete notices with the executable.

| Component and pinned source | Copyright and license | Windows package files |
| --- | --- | --- |
| [NVIDIA Render Interface v193](https://github.com/NVIDIA-RTX/NRI/tree/520ffb5fc3e3604e14f8d345eb9279fb7ad9f058) | Copyright (c) 2021, NVIDIA CORPORATION. All rights reserved. MIT | `licenses/NRI.txt` |
| [Vulkan Memory Allocator](https://github.com/GPUOpen-LibrariesAndSDKs/VulkanMemoryAllocator/tree/0f1a757da579831283413295cc7f3b47eb521c77) | Copyright (c) 2017–2026 Advanced Micro Devices, Inc. All rights reserved. MIT | `licenses/vma.txt` |
| [D3D12 Memory Allocator](https://github.com/GPUOpen-LibrariesAndSDKs/D3D12MemoryAllocator/tree/effc7adce42a12b4fec956826baaff19d7e26b19) | Copyright (c) 2019–2026 Advanced Micro Devices, Inc. All rights reserved. MIT | `licenses/d3d12ma.txt` and `licenses/d3d12ma-NOTICES.txt` |
| [Vulkan-Headers v1.4.371](https://github.com/KhronosGroup/Vulkan-Headers/tree/v1.4.371) | The Khronos Group Inc. The included Vulkan C headers carry Apache-2.0 OR MIT identifiers. | `licenses/Vulkan-Headers/LICENSE.md` and the complete `licenses/Vulkan-Headers/LICENSES/` directory |

D3D12 Memory Allocator's [additional notices](https://github.com/GPUOpen-LibrariesAndSDKs/D3D12MemoryAllocator/blob/effc7adce42a12b4fec956826baaff19d7e26b19/NOTICES.txt)
acknowledge AMD, Microsoft's DirectX Graphics Samples and Vulkan Memory
Allocator. The Khronos notice covers the headers used for compilation.
The archive's license directory contains both Apache-2.0 and MIT texts.

The standalone release uses the static Microsoft C/C++ runtime. Direct3D 12,
DXGI and XAudio2 are Windows components. Vulkan playback depends on a
system Vulkan loader and a compatible driver. These components retain their
vendors' terms. The package does not ship a separate NRI DLL, Vulkan SDK,
graphics driver or shader compiler.

## Build, test and media tools

- The browser scene is built with Clang and wasm-ld as a freestanding
  WebAssembly module. The web application loads its fonts, shaders, textures
  and audio locally from the site's asset tree.
- The Rust helper in `native/shaderc/` uses [Naga 31.0.1](https://docs.rs/crate/naga/31.0.1)
  under MIT OR Apache-2.0. Its dependency versions are recorded in
  `native/shaderc/Cargo.lock`. Microsoft DirectX Shader Compiler and
  SPIRV-Tools also participate in shader compilation and validation.
- Development and optional tests use Python packages including Pillow, NumPy,
  SciPy, Numba, PyAV, OpenCV and wgpu-py. Browser tests use Node.js and
  Playwright. The film and comparison workflows use separately installed
  encoding tools including FFmpeg. The project distributes rendered media
  separately from the tools that create it.
- `tools/oit-demo.py` draws the optional transparency study's captions with
  Segoe UI, Segoe UI Semibold and Consolas installed on Windows. The captions
  are rasterized into the video. The Windows font files are not redistributed.
  See [Microsoft's font FAQ](https://learn.microsoft.com/en-us/typography/fonts/font-faq).

These development tools and their dependency trees are outside the player
and website packages. Redistributing a tool or SDK separately calls for a
review of that distribution's own licenses and notices.
