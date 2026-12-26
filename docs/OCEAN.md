# The kelp forest

The train leaves through a gap between two shelves of rock. Fronds on the
platform pillars frame the first view. They pass behind the camera as it
tracks the two small fish. The tallest plants bend into a canopy just below
the 20 m waterline.

## Making the reef

The same C++20 generator builds indexed geometry for the WebAssembly player
and Windows renderer. The ocean has 482,211 vertices and 691,426 triangles
across two draws. It uses no mesh files, photographs or downloaded textures.

* [The forest](../core/ocean_kelp.h) starts with branching holdfasts on
  submerged rocks. Several flexible stipes grow from each base. A pear-shaped
  gas bladder supports each near blade. A changing cross section, longitudinal
  twist and two fluted margins shape its silhouette. The closest leaves have
  80 segments along their length and 13 samples across the blade.
* [The crowns](../core/ocean_canopy.h) use splines to leave room for the
  curved track, the destination sign and the juveniles. Camera distance in
  the planned shots determines tessellation at build time. A moving camera
  never switches an individual leaf to another mesh.
* [A humpback whale](../core/humpback.h) crosses the gap beyond the
  rails after the two tail lights wink. The body, pectoral fins and
  flukes have volume. A travelling bend down the spine and an opposing
  pitch at the flukes propel the animal. Its motion follows the departure
  clock, so waiting at the platform cannot skip the crossing.
* [The substrate](../core/ocean_forms.h) has a sandy channel and eroded
  rock shelves. Encrusting life uses barycentric placement on the actual
  triangles. [Small colonies](../core/ocean_turf.h) include barnacles and
  turf algae. [Larger inhabitants](../core/ocean_life.h) include ochre
  stars, purple urchins, anemones and orange cup corals.
* [The shader](../web/shaders/ocean.wgsl) uses two travelling waves with a
  common world-space phase. The roots stay attached, the upper canopy loses
  vertical freedom near the surface, and each tip has a smaller independent
  flutter. Backlighting, edge thickness, longitudinal folds and mottled
  growth contribute to the colour of the blades.

The Monterey Bay Aquarium's guides to [giant kelp](https://www.montereybayaquarium.org/animals-the-ocean/animals-a-to-z/giant-kelp),
[kelp forests](https://www.montereybayaquarium.org/animals-the-ocean/ecosystems/kelp-forest),
[purple urchins](https://www.montereybayaquarium.org/animals-the-ocean/animals-a-to-z/purple-sea-urchin)
and [orange cup coral](https://www.montereybayaquarium.org/animals-the-ocean/animals-a-to-z/orange-cup-coral)
informed this fictional habitat. Plant widths and colony sizes favour
readability in motion.

## The sediment wake

[The local flow solver](../core/ocean_flow.h) adapts the bounded reconstruction
in Kim and Um's [Lanczos Advection, SIGGRAPH Asia 2026, Algorithm 1](https://rtg.hufs.ac.kr/publications/SIGRAPHASIA26_lowres.pdf#page=7)
to a 48 by 32 collocated slice through the door. Two outward jets disturb
sediment near the floor. Each of 36 steps backtraces the flow with a midpoint
estimate and applies a normalized, separable Lanczos-2 kernel over 16 cells.
A value outside the four adjacent samples' range falls back to bilinear
interpolation. The velocity correction is limited to 2% of the local range.
A 12-iteration pressure solve reduces divergence.

The generator advects 448 grains and packs four positions per grain into the
vertex streams. A cubic interpolant follows the opening fraction, so film
replay and interaction can use the same motion without allocating a separate
GPU flow buffer. Releasing the control early retraces the stroke. This local
model omits three-dimensional fluid coupling and independent wake history.

Two analytic eddies extend the pulse to the upper part of the doorway.
They turn in opposite directions as the doors part and coast briefly after
the two fish meet. A soft falloff around the meeting point keeps the eyes
and fins clear.

## Bubbles and marine snow

[Ten bubble plumes and 1,152 drifting specks](../core/ocean.h) use the
renderer’s [ordered transparency path](TRANSPARENCY.md). Bubble geometry
samples the silhouette more densely near the critical angle. A view ray
crosses the water-to-air boundary, intersects the interior of a unit sphere
and refracts at its exit. The two interfaces use unpolarized Fresnel
reflectance. The outer annulus uses total internal reflection. See the
[dielectric implementation in PBRT](https://pbr-book.org/4ed/Reflection_Models/Specular_Reflection_and_Transmission).

The transparent vertex path samples a procedural environment. The centre
lets the underlying scene show through. Its refracted direction changes
the environment contribution. Local fish and station geometry are not
ray traced through individual air pockets. Multiple scattering between
bubbles is omitted.

The drifting specks and 448 sediment grains use eight-sided fans with
premultiplied colour fading towards the rim. Light catches them in teal
and ivory. Another 32 tiny air motes rise from the door with a second
ring for the glint and a nearly clear centre. Each ring uses sixteen
segments for the 4K close-up. These stylized rings are
separate from the larger bubbles with two refracting interfaces. The
film camera samples the same geometry through its aperture, so particles
outside the focal plane spread into softer lights.

## Reproducing the checks

Run from the repository root in PowerShell with Clang, wasm-ld, Node.js
and Python on PATH. The optional GPU check uses NumPy and wgpu-py.
All commands write build products under `build/ocean`.

```powershell
New-Item -ItemType Directory -Force build/ocean | Out-Null
clang++ -std=c++20 -O2 -ffp-contract=off tests/ocean.cpp -o build/ocean/ocean.exe
./build/ocean/ocean.exe
clang++ --target=wasm32 -std=c++20 -O3 -msimd128 -mbulk-memory -ffp-contract=off -ffreestanding -fno-exceptions -fno-rtti -nostdlib "-Wl,--no-entry,--export-all,--strip-all" tests/ocean.cpp -o build/ocean/ocean.wasm
python -m venv build/ocean/venv
./build/ocean/venv/Scripts/python.exe -m pip install numpy wgpu==0.33.0
./build/ocean/venv/Scripts/python.exe tests/ocean_gpu.py --full-film
```

[The CPU test](../tests/ocean.cpp) checks bounds, normals, material ranges,
index validity, nondegenerate opaque triangles and the advection limiter.
It shifts a smooth scalar field half a cell in both axes. In that test the
bounded and linear methods give mean squared errors of approximately
`1.07943e-5` and `2.62776e-4` respectively.

[The GPU test](../tests/ocean_gpu.py) loads the actual WASM mesh, film
camera and WGSL. It checks animated ocean vertices against the rail,
waterline, camera, juvenile volume and main sign. It also samples the
bubble centre and total-reflection ring.

The [departure test](../tests/ocean_sight.wgsl) checks that both juvenile
centres stay inside the image. It traces a segment from the camera to each
centre and four more to offsets along camera right and up. Each segment
is tested against deformed kelp, reef, bubbles and station triangles.
The full-film option includes all 60 Hz poses between 50 and 72 seconds,
including the endpoint, for 13,210 segment queries. Marine snow, sediment
and the other fish are excluded. This checks the sampled sightlines.
Review the rendered frames separately for image composition and contrast.
