# Light on the platform

When two patches of water bend light onto the same tile, their contributions
add. Moving folds in the projected wave surface produce the bright threads
that cross the platform. The same field lights the fish, kelp and water column.

## Following a ray

[The first compute pass](../web/shaders/refract.wgsl) evaluates the height
and slope of 20 travelling waves on an 18 m square. Integer spatial frequencies
close the tile. Two staggered sample grids place two rays per atlas texel.

[The scene](../core/story.h) gives the underwater direction **L** toward the light. We reverse
Snell's law for a flat surface to find the air-side direction, then refract the
incoming ray through each local normal with a water index of 1.335. Each patch
contributes its projected area times unpolarized Fresnel transmission, normalized
to a flat surface. [Hieronymi, Macke and Zielinski](https://os.copernicus.org/articles/8/103/2012/)
describe the corresponding wave-facet optics.

For surface coordinates **u**, wave height h, downward ray **T** and depth d,
the receiver in horizontal metres is

~~~text
P = u + (d + h) T.xz / (-T.y)
atlasUV = fract((P + d L.xz / L.y) / 18)
~~~

The second term removes the drift already in [the receiver lookup](../web/shaders/physical.wgsl).
A flat surface therefore maps back to its own texel. One flat texel receives
4096 power units. We round each ray's power once, then split that integer
between four wrapped neighbours, preserving the integer sum exactly at every
depth. RGBA stores 7, 13, 18 and 20 m. The last layer lands directly on
the platform. [Receivers](../web/shaders/sunlight.wgsl) interpolate between
layers and reuse the nearest layer outside that range.

## A finite light source in real time

The beam has a [4.652 mrad angular radius](https://ntrs.nasa.gov/api/citations/19690023088/downloads/19690023088.pdf#page=14).
Its brightness and the slowed wave clock are artistic choices. At the opening
angle, a uniform disk has an approximate radius in texels of

~~~text
r = d × 0.004652 × (atlas width / 18) × sqrt(cos θair) / (1.335 × cos² θwater)
~~~

This uses the geometric mean of the two flat-interface angular scales. The
[resolve pass](../web/shaders/caustic.wgsl) uses a fixed 5 × 5 kernel per
depth and resolution. Bilinear deposition already spreads each ray into a
tent. We fit the shifted tents to the continuous disk convolved with that
tent, minimizing integrated squared error. The tent autocorrelation is a cubic
B-spline. The solver integrates over the disk using 48 radial quadrature nodes
and 192 azimuths, tries all nonempty subsets of six symmetry classes and keeps
the best nonnegative solution with unit total weight.

The footprint uses the central light angle throughout the shot. Local changes
in its eccentricity, self-shadowing between waves, spectral dispersion and
multiple scattering are outside this model. Scene occlusion and attenuation
are applied separately.

## Shadows and light shafts on film

When the [native renderer](../native/scene.cpp) captures a film with more
than one sample per frame, every exposure sample sees a different point
on the same disk. A leaf close to the ground casts a sharp shadow. Farther
above the platform, its shadow spreads over a larger area. This follows
the sampling principle in [Cook, Porter and Carpenter](https://doi.org/10.1145/800031.808590).
The visibility test here uses a rasterized shadow map.

[The beam sampler](../native/beam.hpp) recovers the air-side axis and maps
a unit disk uniformly in solid angle onto a spherical cap. For unit-disk
radius ρ and angular radius α, the chord length is 2ρ sin(α/2). Flat-water
refraction gives the direction for this sample. Both the shadow map and the
wave projection use it. The atlas pass skips its 5 × 5 filter because the
FP32 exposure accumulator already averages the disk.

For 32, 64, 128, 256, 512 and 1,024 samples, three separate permutations of the
[camera tables](FILM_SAMPLING.md) and shutter strata drive the light,
the subtexel offset of the shadow map and the water integration. Each
permutation visits every row once. Other budgets use opposing disk
samples with an axial sample for odd counts.

[The scattering pass](../web/shaders/fog.wgsl) integrates light along
camera rays on a grid, following the approach in
[Wronski's Volumetric Fog](https://advances.realtimerendering.com/s2014/wronski/bwronski_volumetric_fog_siggraph2014.pdf).
Film capture uses 96 depth intervals per 8 × 8 pixels. Playback uses 32
per 10 × 10 pixels. The interval boundaries follow a quadratic spacing
out to 76 m. At each depth the film rotates the sampling phase by a
golden-ratio increment. For interval length Δ and phase u, the fractional
distance is u − 0.0275 Δ u (1 − u). This first-order approximation gives
slightly more weight to nearby water at an extinction of 0.055 per metre.
The [water pass](../web/shaders/water.wgsl) reads the accumulated light
and optical depth at each transparent surface.

## Reproduce the atlas comparison

Run from the repository root with Python 3.12 and a WebGPU adapter.

~~~powershell
python -m pip install numpy==2.2.6 wgpu==0.33.0
python tests/caustics.py --weights
python tests/caustics.py --size 512
python tests/caustics.py --size 256
~~~

[The test](../tests/caustics.py) regenerates both weight tables, checks
flat water and power conservation, and samples the production receiver a full
tile away. Its float64 reference uses the same wave parameters but traces
64 directions across the disk independently. Center RMS compares the raw
splat to a single central direction. Disk RMS compares the filtered atlas to
the angular integral in units of flat-surface irradiance. RMS/contrast divides
that error by the reference standard deviation. Use `--time 34` to check the
reunion or `--directions 128` for denser angular sampling.

At the first frame on a Radeon RX 6900 XT, D3D12 and Vulkan gave the same
20 m results to five decimal places. These numbers measure the atlas before
shading and exposure.

| Atlas width | Mean | Center RMS | Disk RMS | RMS/contrast | Correlation |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 512 | 0.99957 | 0.00024 | 0.02998 | 0.02398 | 0.99973 |
| 256 | 0.99957 | 0.00024 | 0.06153 | 0.05159 | 0.99894 |

## Film checks

We compared two 32-sample captures at 1280 × 720 against a denser render
of the same scene using 128 samples, 128 depth intervals and a 3-pixel
grid. The earlier capture used the real-time beam and water settings.
The table reports RMS differences in linear RGB before display mapping.
The denser render estimates convergence within this model.

| Crop in pixels from top left, end excluded | Earlier | Film |
| --- | ---: | ---: |
| Opening canopy (10, 0) to (1000, 175) | 0.071903 | 0.005625 |
| Opening platform (120, 585) to (1020, 720) | 0.013251 | 0.004925 |
| Shaft at 34 s (265, 4) to (405, 520) | 0.019907 | 0.001385 |

On a Radeon RX 6900 XT, median GPU times per sample were as follows.
Each short run used two warmup frames, seven timed frames, 32 samples per
frame and a 180° shutter. The numbers cover the full graphics queue at
1280 × 720. At 3840 × 2160 the [grid dimensions](../core/graph.hpp)
imply 74.67 MiB of additional RGBA16F storage.

| API and start frame | Earlier (ms) | Film (ms) |
| --- | ---: | ---: |
| Vulkan 0 | 2.120 | 2.199 |
| Vulkan 2040 | 2.020 | 2.054 |
| D3D12 0 | 2.002 | 2.055 |
| D3D12 2040 | 1.852 | 1.909 |

To profile the current build, run the command below from the repository
root. Divide each frame's `gpuMs` by 32 and take the median.

~~~powershell
./build/native/LastTrainBelow.exe --film --capture build/light.raw --api vulkan --width 1280 --height 720 --start 2040 --frames 7 --warmup 2 --samples 32 --profile --benchmark build/light.json
~~~

Native validation passed on both APIs at 32 samples and at 3 samples in
light mode. The shared shaders also run during single-sample captures and
playback. At frame 2040 we checked single-sample scene output, SDR film
playback and live light mode against the previous build. The captures
differed slightly in half precision. Maximum absolute channel differences
were 0.000977 in linear output and 0.000489 in SDR output, with RGBA RMS
below 0.0000054 across all six comparisons.
