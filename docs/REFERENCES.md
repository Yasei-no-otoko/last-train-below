# Graphics reading guide

Follow a detail in *Last Train Below* from the published work to the
code that draws it. The notes distinguish reused software, implementations
of published ideas and experiments that stayed out of the player.

## A tail flick between frames

In [*All Rays Lead to Rome*, GDC 2026, slide 54](https://media.gdcvault.com/gdc2026/Slides/Scherzinger_Aaron_AllRaysLeadToRome.pdf#page=54),
Aaron Scherzinger describes retaining the previous frame's bone matrices
to compute motion vectors. The fish use the same principle with procedural
animation. [The vertex shader](../web/shaders/geometry.wgsl) evaluates
[the swimming motion](../web/shaders/fish.wgsl) twice, once for each pose
and tail phase. A tail can move several pixels while its fish stays in
place. [Temporal filtering](TAA.md) checks the fish's identity before
reusing a previous sample.

## Sediment at the door

Seung-wook Kim and Kiwon Um presented [*Lanczos Advection* at SIGGRAPH Asia
2026](https://sa2026.conference-schedule.org/presentation/?id=papers_1772&sess=sess127).
[Algorithm 1](https://rtg.hufs.ac.kr/publications/SIGRAPHASIA26_lowres.pdf#page=7)
bounds the reconstruction using nearby source values. Our
[48 × 32 flow solver](../core/ocean_flow.h) falls back to bilinear
interpolation outside that range and limits the velocity correction to
2% of the local span. The [door wake](OCEAN.md#the-sediment-wake) is a
two-dimensional adaptation. It computes paths for 448 grains at mesh
creation and plays them back with the opening of the door.

## Contact shading between fish

Four WGSL passes adapt Daniel Isheden's
[CORTAO v1.0.3](https://raw.githubusercontent.com/theagentd/CORTAO/420b168d88dd6f9276077ba62f3711cac9d7b46c/README.md).
The project preserves the upstream occluder table byte for byte and
extracts signed byte pairs from the 16-ray bent-normal table. The station
uses a 13-tap filter and applies visibility to indirect lighting on opaque
surfaces. See the [source mapping](../third_party/CORTAO/README.md),
[MIT notice](../third_party/CORTAO/LICENSE) and [validation notes](CORTAO.md).

## A fin seen through kelp

[Zellmann, Sahistan and Wald's SIGGRAPH 2026 course, Fig. 4](https://dvr-course.github.io/res/Advanced_Real-Time_Volume_Graphics_Course_Notes.pdf#page=11)
shows how transmittance accumulates along a ray. The
[water shader](../web/shaders/water.wgsl) samples the light field at the
ends of each gap between transparent surfaces. The
[shared resolve](../web/shaders/oit.wgsl) alternates those water intervals
with the surfaces in depth order.

- **WebGPU** uses the [dynamic fragment buffer of Maule et al.](https://doi.org/10.1016/j.cag.2013.07.006).
  A prefix sum assigns each pixel a range. The browser splits overflowing
  rectangles and retries the same frame.
- **Direct3D 12 and Vulkan** use [rasterizer-ordered views](https://learn.microsoft.com/en-us/windows/win32/direct3d12/rasterizer-order-views)
  and [fragment shader interlock](https://docs.vulkan.org/refpages/latest/refpages/source/VK_EXT_fragment_shader_interlock.html),
  respectively. These serialize overlapping storage updates. The
  [pixel shader](../native/oit.hlsl) sorts the fragments.
- **Deep pixels** follow the nearest-hit batching idea in
  [Kraaijeveld et al., §3.5](https://doi.org/10.1111/cgf.70372), originally
  applied to voxelized lines. Our [native implementation](OIT.md) adds
  a shared pool, separate retries for pool exhaustion and a repeat count
  for identical records. The [tests](TRANSPARENCY.md#conformance-tests)
  deliberately exhaust the pool and reverse submission order.

## Small glints in the film

[*Stealthy Blue Noise*, SIGGRAPH Asia 2026](https://sa2026.conference-schedule.org/presentation/?id=papers_2007&sess=sess104)
by Marin Moran, William Donnelly and Alan Wolfe inspired the choice of
spectral targets. The film's [optimizer](../tools/film_samples.py) and
[camera tables](../native/film_samples.hpp) were developed independently.
They fit a square pixel, a circular pupil and an open shutter together.
[The sampling study](FILM_SAMPLING.md) measures error for moving highlights
and describes the limits of the comparison.

## Why the school still uses direct draws

[Scherzinger's grass renderer, slide 80](https://media.gdcvault.com/gdc2026/Slides/Scherzinger_Aaron_AllRaysLeadToRome.pdf#page=80)
generates indirect draws by level of detail. A prototype applied that idea
to the school, building separate lists for the camera and the sun while
preserving fish IDs. An early test on a Radeon RX 6900 XT sampled the
72-second film once per second at 1280 × 720. The prototype increased
median GPU frame time by less than 0.005 ms on each native API.
With no measurable benefit, the player keeps direct indexed draws
for the [four fish meshes](FISH.md).
