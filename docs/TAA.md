# Temporal anti-aliasing in Last Train Below

The interactive renderer draws one sample per pixel and reconstructs a full-resolution image after water and transparency, before bloom. [Geometry](../web/shaders/geometry.wgsl) and [temporal reconstruction](../web/shaders/temporal.wgsl) share the same source on WebGPU, Vulkan and Direct3D 12. The film renderer bypasses this pass and uses [independent camera samples](FILM_SAMPLING.md).

## Following a moving fish

1. The vertex shader evaluates each surface at the current and previous times. This includes the previous fish transform and deformation. The fragment shader stores the displacement to the previous projection in pixels, a surface token and the previous projected depth in metres. Comparing against this predicted depth lets a fish swim toward the camera without rejecting valid history simply because its distance changed.
2. Motion already includes the offsets of the two projected samples. The shader adds the current lens offset and subtracts the previous offset to map onto the stable history grid. Normal playback adds no camera jitter.
3. Each of the four neighboring history samples must independently match the token, predicted depth and world normal. The normal dot product must exceed 0.80. Depth tolerance includes a 14 mm floor and a term that grows with depth and projected pixel size. Rejected taps receive zero weight before interpolation. The shader normalizes the remaining weights and reduces confidence when only part of the footprint survives.
4. An 8 × 8 workgroup shares a 10 × 10 tile. Each output pixel reconstructs the current color from a separable 3 × 3 neighborhood. The kernel accounts for an explicit subpixel offset. It restores some center-sample detail where the history is reliable.
5. The current neighborhood bounds historical color in compressed YCoCg using the observed range and 1.6 standard deviations. A large luminance correction reduces confidence. The final blend runs in linear light, with a maximum history weight of 36% that falls as motion increases. Per-channel bounds keep the result within the local RGB range.

The two existing RGBA16F history textures carry linear RGB and supported history length in one, then the surface token, octahedral world normal and positive depth in the other. The token uses an exactly representable, normal binary16 value. Fish have individual identities up to 16,384. Other opaque surfaces use the low eight bits of their material index in a separate range. Changing that allocation requires updating both the geometry and the identity tests. The 256-byte [frame layout](../web/shaders/frame.wgsl), texture count and bind groups stay unchanged. Offline frames retain the original split ID bytes.

## When history is unreliable

- A reset, invalid history flag, size change, time jump of at least 101 ms, camera displacement of at least 2 m, or forward-vector dot product of 0.85 or less returns the current sample directly. The AO diagnostic also passes through unchanged and writes an invalid history token.
- A newly visible surface, an off-screen projection or a pixel without opaque depth uses spatial reconstruction when the frame itself is valid. No rejected history color contributes.
- A transparent fin, bubble or shaft of light can move independently of the opaque surface beneath it. These layers have no separate motion or identity buffer. Clipping and a low history weight limit trails. Fine translucent edges can still sparkle. Different parts of a station structure with the same material, depth and orientation can also be difficult to distinguish.
- A stationary view receives no extra coverage samples. Very fine lettering can soften, and detail already missing from the current samples cannot always be recovered.

## Measured image quality

These are development measurements from 26 December 2026, before subsequent station-board and camera edits. The baseline used rounded nearest-pixel reprojection, split identity bytes, current versus previous depth and one scalar normal comparison. Its history weight could reach 82%. The baseline shader source SHA-256 prefixes were `4284ebe9079b` for temporal and `79299eec0496` for geometry.

On a Radeon RX 6900 XT running Vulkan, both versions rendered 16 frames along the same camera path at 960 × 540 with 1/30 s between frames. The table compares the last frame to 32 independent sensor positions at that exact instant. The reference held time and the pupil fixed, disabled history on every sample and averaged the linear scene output after the finish pass in FP32. All three images used the same [display shoulder and sRGB conversion](../web/shaders/display.wgsl). This reference isolates screen-space sampling from shutter blur and depth of field.

Each pair gives **baseline → revised**. RGB error is in 0–255 display units. The edge metric takes pixels above the 90th percentile of the reference luma gradient magnitude. SSIM uses luma with an 11 × 11 Gaussian window and a standard deviation of 1.5 pixels.

| View and time | Mean absolute error | RMS error | Edge RMS error | SSIM |
| --- | ---: | ---: | ---: | ---: |
| Platform, 2.0 s | 3.24 → 2.20 | 6.89 → 5.16 | 16.10 → 11.93 | 0.919 → 0.951 |
| Station lettering, 12.5 s | 2.59 → 1.63 | 6.27 → 4.24 | 17.34 → 11.29 | 0.965 → 0.983 |
| Opening doors, 21.5 s | 3.59 → 2.12 | 7.11 → 5.20 | 16.16 → 12.43 | 0.914 → 0.954 |
| Leading fish, 34.4 s | 2.12 → 1.36 | 4.91 → 3.66 | 13.09 → 9.77 | 0.964 → 0.979 |
| Train, 49.5 s | 2.69 → 1.63 | 5.56 → 3.97 | 13.49 → 9.80 | 0.949 → 0.973 |
| Equal-weight mean | **2.84 → 1.79** | **6.15 → 4.45** | **15.24 → 11.04** | **0.942 → 0.968** |

For the lettering and doors, the last eight consecutive frames each had their own 32-sample reference. We subtracted the reference from each frame, took the RMS difference of successive error images and averaged seven intervals. The values fell from **5.91 to 4.55** for the lettering and **8.58 to 6.81** for the doors. This measures changing image error during motion. Both shimmer and moving residual errors contribute.

### Why playback keeps the camera centered

An early eight-phase jitter experiment with strict rejection and no spatial reconstruction increased the five-view mean RMS error from 6.15 to 7.61. Silhouette pixels could lose their history and expose the offset of the current sample. After adding spatial reconstruction, a controlled comparison with the same intermediate filter gave 4.58 at ±0.219 pixels, 4.51 at ±0.055 pixels and 4.48 with centered samples. Centered playback also removed the extra movement on frozen frames. The final filter keeps this choice and accepts explicit offsets through the existing lens fields.

## Native GPU cost

The same development snapshot ran headless at 3840 × 2160 with full-quality settings, one sample, no HUD and no presentation. Each backend and version ran 28 frames starting at 21 s with 1/30 s steps. The first eight warmed up the renderer. The remaining 20 supplied GPU timestamps, including occasional transparency replays. History copies are separate from the temporal pass.

| API | Temporal median, baseline → revised | Revised history copies, median | Revised frame median | Revised frame p95 |
| --- | ---: | ---: | ---: | ---: |
| Vulkan | 1.203 → 1.209 ms | 0.901 ms | 13.70 ms | 14.48 ms |
| Direct3D 12 | 1.203 → 1.216 ms | 0.778 ms | 12.63 ms | 13.72 ms |

The measured GPU times are below the 33.33 ms budget for 30 fps on this short path. The small differences in pass time are within the run-to-run variation expected from this sample size. These numbers exclude CPU work and display latency. They do not establish sustained browser performance or cover other adapters. See the [native benchmark guide](BENCHMARK.md) for longer runs on a fixed build.

## Checks

With Playwright on the Node module path and Microsoft Edge available, run the following commands from the repository root after building the WebAssembly scene.

~~~powershell
node tests/taa-browser.cjs
node tests/webgpu-smoke.mjs --time=12.5,21.5 --width=960 --height=540 --frames=7 --timestamps --tag=taa
~~~

The [WebGPU test](../tests/taa-browser.cjs) reads back a 33 × 17 fixture that exercises partial workgroups, a moving surface, jitter cancellation, resets, camera cuts, resize, AO isolation, identity, normal and depth rejection, off-screen motion and HDR clipping. Changing the rejected half of a bilinear footprint from black to a linear value of 100 produced identical foreground output. On Edge 159 with AMD RDNA 2, the fixture passed and the two scene checks completed 14 frames with zero reported errors or drops.

Separate native checks ran on both APIs with NRI validation. At 512 × 288, three offline frames with eight samples each were byte-identical to the baseline on each backend. Four AO diagnostic frames preserved the original AO buffer exactly and displayed its visibility channel. The first frame, an explicit history discard and a 15-second cut all matched the current water pass exactly. These checks cover the tested frames and settings. They do not certify an entire film export.
