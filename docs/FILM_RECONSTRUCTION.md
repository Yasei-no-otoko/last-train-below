# Keeping the eye sharp behind a finite pupil

At 25.6 seconds, the silver fish behind the passenger turn into circles of
light. Some are thirty pixels across. A bright flake can still leave a faint
pattern inside a circle after hundreds of exposures. This page describes the
last, spatial step used before the [HDR grade](FILM.md). It affects only
multisample film exports.

## Which pixels can exchange light?

The [thin lens](../native/scene.cpp) shifts the eye within a pupil of radius
*a* metres and aims every sample at the same focus plane at distance *f*.
In a frame *h* pixels high with vertical field of view *v*, a surface at
axial depth *z* makes a circle of confusion of radius

~~~text
R = (h a / (2 tan(v/2))) |1/z − 1/f|
~~~

The [water pass](../web/shaders/water.wgsl) evaluates this expression for
the first opaque surface. At the sky it uses zero inverse depth.
[Transparent fragments](../web/shaders/oit.wgsl) store distance along the
ray. Dividing that distance by the length of the unnormalised viewing vector
gives the axial depth. Every contributing layer can lower R, including a
single translucent fin lying across a bright, distant reflection.

If the pixel needs another transparency page, that pixel is protected. This
avoids carrying an extra floating-point value across page boundaries. The
[accumulator](../web/shaders/accumulate.wgsl) keeps the **minimum** radius
from all the exposures, capped at 256 px. The fourth lane of the half-float
capture carries its negative. A regular single-sample frame with positive
alpha bypasses the filter.

## Symmetric reconstruction

[The CPU kernel](../tools/film_denoise.py) runs in scene-linear RGB.
The standard deviation in pixels is

~~~text
σ = min(1.75, (R / 17)^1.06 × smoothstep(4.5, 12, R))
~~~

This response was selected from tests on this scene. It stays the same
across changes in sample budget. Values below 0.23 px use the identity.
Larger values select one of 128 normalised Gaussian kernels with support
out to five pixels in each direction.

For a pair of pixels *i*, *j*, evaluate each kernel at their offset and
choose the smaller weight. Each pixel adds the weighted difference from
its neighbour. Samples outside the image contribute zero difference.

~~~text
w(i,j) = min(Gᵢ(j − i), Gⱼ(i − j))
C′ᵢ = Cᵢ + Σⱼ w(i,j) (Cⱼ − Cᵢ)
~~~

Three consequences matter here.

- Every transfer has its equal and opposite partner. The sum of each
  linear colour channel is preserved up to floating-point rounding.
- Off-centre weights sum to at most one. Each result stays in the
  convex hull of the neighbouring colours.
- A sharp eye has zero off-centre weights. Its colour remains unchanged,
  and it cannot spill light into the water behind it.

This kernel addresses finite sampling of a wide pupil. It can soften
genuine microstructure in defocused regions. Areas near a sharp silhouette
and pixels replayed for deep transparency can retain more sampling noise.

## Check the result at 3840 × 2160

The following measurements use the Direct3D 12 path. The reference is
one 4,096-sample render before reconstruction. That budget uses the
analytic pupil sequence. It is a finite estimate with its own residual
error. All comparisons use the still-image shoulder and unrounded sRGB
code values on a 0–255 scale. Lower RMS means closer to that reference.

| Frame 1536 | 512 samples, raw | 512, filtered | 1,024 samples, raw | 1,024, filtered |
| --- | ---: | ---: | ---: | ---: |
| Full frame | 0.983 | 0.583 | 0.718 | 0.488 |
| Reflections behind the visitor | 1.444 | 0.834 | 1.072 | 0.708 |
| Near head and surrounding water | 2.388 | 1.360 | 1.633 | 1.134 |
| Flank and tail | 0.969 | 0.583 | 0.734 | 0.536 |
| Distant water | 0.965 | 0.516 | 0.709 | 0.437 |

At frame 770 the central board lettering was unchanged. At frame 2065
both 60 × 62 px eye crops were unchanged. At frame 3600 the filter had
no effect anywhere. The camera settings, including aperture and focus,
change throughout the film.

After building the native shaders and player, run the two tests from the
repository root. The first covers a synthetic image, including corners,
constant fields and points in focus. The second records the exact crops
and compares the film frame on the GPU. This can take several minutes.

~~~powershell
python -B tests/film_test.py FilmTests.test_lens_reconstruction
python -B tests/film_lens.py --api dx12 --output build/lens.json
~~~
