# CORTAO attribution

Daniel Isheden created [Circular Occluder Ray-Traced Ambient Occlusion](https://github.com/theagentd/CORTAO). This project adapts the generic v1.0.3 reference implementation at [commit 420b168d88dd6f9276077ba62f3711cac9d7b46c](https://github.com/theagentd/CORTAO/tree/420b168d88dd6f9276077ba62f3711cac9d7b46c).

Copyright (c) 2026 Daniel Isheden. The [upstream MIT terms](LICENSE) accompany the shaders, lookup tables and test adapter. The web distribution carries [the same notice](../../web/assets/ao-license.txt).

| Upstream file or directory | Local use |
| --- | --- |
| `src/CORTAOParameters.h` and `src/shaders/CORTAOBase.h` | Camera and radius parameters, sampling seeds, packed normals |
| `src/shaders/CORTAOPrepass.h` | [Packing](../../web/shaders/ao-pack.wgsl) and [representative mip selection](../../web/shaders/ao-mip.wgsl) |
| `src/shaders/CORTAOMainPass.h` | [Perspective disk tracer](../../web/shaders/ao-main.wgsl) and optional [reference comparison](../../tests/ao_reference.hlsl) |
| `src/shaders/CORTAOFilterPass.h` | Depth and normal weighting adapted for the [tiled filter](../../web/shaders/ao-filter.wgsl) |
| `tables/occluder/24x24x16x16_R16_UINT.bin` | [Unchanged occluder bytes](../../web/assets/ao-occluder.bin) |
| `tables/normal/CORTAOBentNormalLookupTable16Rays.h` | [Signed byte pairs extracted from the C initializer](../../web/assets/ao-bent.bin) |

[Reproduction and validation](../../docs/CORTAO.md) cover the local changes and the exact input and output checks.
