# The train is a school of fish

Look through the door as it opens. The near and far windows slide past each other in perspective. The empty space between them belongs to the two little amber fish.

## Anatomy

Every fish comes from one hand-authored profile. [The mesh builder](../core/fish_mesh.h) interpolates separate heights for the back and belly and a third curve for the half-width. The body narrows just before the forked tail. Each lobe has its own outline, so the cleft stays open against a bright background. The nearest fish add curved corneas, ridges along the jaw and gill cover, and translucent fans with bowed edges and individual rays.

[The shader](../web/shaders/fish.wgsl) bends this geometry with a travelling wave. Excursion grows toward the tail. The normal follows the inverse transpose of the local bend so specular reflections travel with it. Paired fins move about their roots. The flank carries staggered arcs of scales, a lateral stripe and a row of small dark spots. Fine highlights fade with projected fish size to reduce sparkle in the distance.

## A carriage without a hull

[The formation builder](../core/fish_school.h) places fish along interrupted courses. Rounded gaps in two near layers make windows. A third layer on the far side and a darker inner school give them depth. The gold roof trim, silver window corners, door seams and running lights are groups of fish. At the front of the train the same courses taper into a prow. The observation window at the rear slopes back above the two lights. There is no backing mesh beneath the school.

Three bowed groups of broad, dark fish shield the central opening from bright water behind the train. Their material receives a small amount of bounced light. A further 20 fish swim between this group and the near door, clearing a quiet pool of water when the door parts. The nearer of the two juvenile fish has a russet back. The other has a pale crescent under a bright blue-green iris.

Each fish has a seeded place in the formation. Its pose combines a shared travelling current with individual phase, pitch and bank. The choreography is deterministic and can be sampled at any instant. The dense school permits overlap, particularly where the two door layers pass in front of their neighbours. It uses prescribed paths and does not model individual collisions or fluid dynamics.

The near door begins opening at the bottom. Fish surge slightly toward the platform before swimming to the sides. The pair approach as the opening grows. On contact, a wave of rolling silver flanks starts at the door. The juveniles swim in opposite arcs, come together again and follow the train to the rear. They turn crimson as the train departs. Their pulses crest together 16 seconds after departure, at the 66-second mark of the film. The two tail lights retain the same instance identities as the pair at the door.

The central carriage is 12 metres long and its centre is at `(0, 2.15, −2)` while stopped. The other centres lie 12.35 metres either side along the track. The leftward path bends at longitudinal station −12 m with a 17 m radius, then continues along the tangent after 1.27 radians. Offsets are measured along the local track normal through the turn.

## Geometry budget

The two protagonists keep the most detailed mesh. The rest are assigned once in order of proximity to the near doorway. The fixed partition keeps the silhouette stable through the camera move.

| Level | Fish | Opaque triangles per fish | Translucent triangles per fish |
| --- | ---: | ---: | ---: |
| 0 | 2 | 4,672 | 3,456 |
| 1 | 510 | 380 | 96 |
| 2 | 3,584 | 80 | 0 |
| 3 | 12,288 | 30 | 0 |

The four meshes share 4,972 vertices and 26,142 indices. A full school has **16,384 fish and 914,376 triangles** before clipping, counting each opaque and translucent surface once. Shadow draws add work to a rendered frame. The two far levels use opaque fins for stable coverage.

## Time and identity

[The simulation](../core/fish.h) writes three float4 values per fish, 48 bytes in total. Position and length occupy the first vector. Heading and bank occupy the second. The third carries tail phase, excursion, a persistent colour seed and a palette index whose fractional part drives the flash. Each complete pose buffer occupies 768 KiB.

Retaining previous animation transforms for motion vectors is also discussed in [Aaron Scherzinger’s GDC 2026 presentation on Anno 117](https://media.gdcvault.com/gdc2026/Slides/Scherzinger_Aaron_AllRaysLeadToRome.pdf). Here the vertex pass evaluates the same deforming body twice using the current and previous pose buffers. Reprojection can follow a moving tail even while the centre of the fish stays still.

## Reproduce the checks

Run these commands from the repository root in PowerShell with Clang, wasm-ld and Node available.

```powershell
New-Item -ItemType Directory -Force -Path build/fish | Out-Null
clang++ --target=wasm32 -std=c++20 -O3 -msimd128 -mbulk-memory -ffp-contract=off -ffreestanding -fno-builtin -fno-exceptions -fno-rtti -nostdlib "-Wl,--no-entry,--export-all" tests/fish.cpp -o build/fish/test.wasm
node tests/fish-smoke.mjs
```

For a Windows native check, run these commands in a Visual Studio x64 developer shell after creating the same build directory.

```powershell
cl.exe /nologo /std:c++20 /O2 /fp:precise /W4 /utf-8 /DFISH_STANDALONE /Fo:build/fish/rig.obj /Fe:build/fish/rig.exe tests/fish.cpp
& .\build\fish\rig.exe
```

[The rig checks](../tests/fish.cpp) exercise mesh bounds, triangle areas, normal lengths, unique fish IDs, window clearance, a fully open door, the taper at both ends, the track tangent, juvenile spacing and frame-to-frame heading changes at 60 Hz. [The WebAssembly smoke test](../tests/fish-smoke.mjs) checks for zero imports, verifies the short-lived response wave, measures the 20 inner fish clearing the opening and seeks backwards to reproduce a pose. Add `--benchmark` to time 600 pose updates in Node. This measures CPU animation only.

With Python and `wgpu` installed, run `python tests/fish-material.py` to sample the actual WGSL in a compute pass. The test checks the dark interior, roof highlights, two amber hues, eye glints and synchronized red pulses. It reads the material in scene-linear units before the lighting, water attenuation and display transforms.
