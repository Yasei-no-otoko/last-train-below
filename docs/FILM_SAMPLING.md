# Sampling a moving camera through a finite pupil

A small glint on a fish can cross several pixels while the shutter is open. Each sample changes three things together. It shifts the sensor within a pixel, moves the camera origin within the circular pupil and evaluates the animation at a different instant. A good distribution in each domain can still leave gaps when the three shifts line up.

[The camera tables](../native/film_samples.hpp) cover 32, 64, 128, 256, 512 and 1,024 samples per output frame. At these budgets, each sample has the same weight. The full-frame renderer uses one camera per pass. The tables do not add a per-pixel random rotation. The image accumulator remains FP32.

## Runtime contract

Call `film_samples::lookup(index, count, sample)` with a zero-based chronological index. A false result leaves the destination unchanged so the renderer can use its existing fallback.

- `sensorX` and `sensorY` use pixels, positive right and down, inside a centered unit square.
- `pupilX` and `pupilY` use a unit-radius disk, positive right and up. Multiply both by the physical aperture radius in metres. Shift the eye and adjust the off-axis projection so all rays still meet the original focus plane.
- Shutter time stays at `(index + 0.5) / count - 0.5` in units of one exposure. Scale by the shutter angle divided by 360 and the frame rate. This retains monotonic scene evaluation.
- The second half mirrors the first half in reverse order, including time. The first four tables retain their original 240 four-float rows, or 3,840 bytes. The two close-up tables add 12 KiB, bringing the total to 1,008 rows and 16,128 bytes. Changing the sample count selects another complete table. A prefix of a larger table does not have the same guarantees.

## Construction and attribution

Marin Moran, William Donnelly and Alan Wolfe presented [Stealthy Blue Noise](https://sa2026.conference-schedule.org/presentation/?id=papers_2007&sess=sess104) at SIGGRAPH Asia 2026 ([ACM Transactions on Graphics](https://doi.org/10.1145/3842562)). Their public description of low-frequency suppression and spectral targets inspired the design. The [stealthy-potential formulation](https://arxiv.org/abs/1508.04749) provides the underlying structure-factor objective.

This project independently implements a finite camera integration rule. The optimizer and tables are original MIT-licensed work. No paper figures, author code or third-party point tables are included. The additional pupil, shutter and projected-glint constraints are specific to this project. We make no claim of reproducing the authors' full algorithm or their spectral-gap bound.

To generate the tables, [the optimizer](../tools/film_samples.py) represents a sample by five numbers. It uses a screen-down half-radius pupil during fitting so all coordinates lie between −0.5 and 0.5. It converts the pupil orientation and scale at export.

1. Fit the sample Fourier response to the analytic product of a square pixel, a uniform disk and a uniform shutter. The square and shutter contribute normalized sinc terms. For a disk of radius *r* the factor is *2 J₁(a) / a*, with *a = 2πr |k|* and value one at zero.
2. Minimize the weighted squared response error using L-BFGS-B with an analytic gradient. Fit mixed projections through positive and negative defocus and linear image motion. Penalize close neighbors on the periodic pixel square and inside the physical pupil.
3. Refine the low Fourier modes and covariance together using minimum-norm Gauss–Newton steps. The pixel has zero target amplitude for all nonzero integer frequencies of length at most 0.46√N. The half-radius pupil matches the disk response through 0.39√N. The optimizer keeps the measured first and second moments of the sensor and pupil consistent with their uniform distributions and suppresses all ten pairwise correlations.
4. Round positions to FP32, reconstruct the reflected samples and verify the constraints again. The shutter midpoints are exact for the supported powers of two.

The 512- and 1,024-sample fits also include glints with defocus radii of 3–47 pixels. A spatial index finds close neighbors during optimization. After the initial fit, three short refinement steps separate points that nearly overlap when projected through the pupil. For a signed blur radius *R*, the projected point in screen coordinates is the sensor offset plus *R* times the screen-oriented unit pupil. The refinement tests both defocus signs at radii of √N / 2.2 and √N / 1.1 pixels. Each step restores the spectral and moment constraints. A final spacing check catches collisions introduced by the correction itself.

## Sun, shadow map and fog

[The beam sampler](../native/beam.hpp) reuses different rows of the same tables for the solar disk and shadow-map subtexel position. A third permutation selects a midpoint within each fog interval. For chronological sample *i*, the row is `(stride * i + offset) % count`. Each stride is odd, so every row appears once at these power-of-two budgets. The solar sample covers a spherical cap before refraction. The shadow-map pitch accounts for the selected map size.

[The permutation test](../tests/film_beam.py) searches the sun, shadow and fog orders in sequence. The four original sets preserve their earlier orders, including the orientation of tied solutions. At 512 and 1,024 samples, circular correlations screen all offsets for each candidate stride. A second pass checks squared coordinates and sine and cosine features. The search also excludes fog strides that align with low integer frequencies of the shutter.

Before refraction, the largest absolute pairwise correlation among the ten camera and light coordinates was 0.03193 at 512 and 0.01707 at 1,024. Low correlation does not guarantee independence under occlusion or nonlinear lighting. The beam permutations leave the original camera coordinates and shutter order intact.

## Optical validation

[The test](../tests/film_samples.py) reads the generated C++ values and reconstructs the earlier paired Halton sensor and coprime-annulus pupil from their FP32 formulas. It measures the Fourier response of both patterns against the analytic integral. By Parseval's identity the weighted RMS discrepancy estimates the spatial L² error of a Gaussian highlight, normalized to the energy of the original glint.

Each case uses 32,768 held-out scrambled Sobol probes. Glint standard deviations are 0.25, 0.50 and 0.75 pixels. The test varies the defocus sign and the motion direction. Radii and full-exposure movements below are in pixels. The entries give the percentage change in RMS error. Negative numbers indicate lower error.

| Synthetic case | Radius | Movement | 32 | 64 | 128 | 256 | 512 | 1,024 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sensor | 0 | 0 | −77.5% | −95.8% | −96.6% | −93.5% | −92.8% | −98.1% |
| Defocus | 0.5–9 | 0 | −6.7% | −45.1% | −24.8% | −24.8% | −48.3% | −76.7% |
| Motion | 0 | 1–18 | −10.8% | −14.3% | −29.3% | −24.3% | −26.6% | −12.1% |
| Combined | 0.5–8 | 1–14 | +0.7% | −7.0% | −6.3% | −13.1% | −24.8% | −42.2% |
| Extreme | 9–28 | 3–25 | −0.9% | −2.2% | +1.3% | −0.7% | −9.1% | −22.5% |

The largest constrained-mode error power, N times squared amplitude error, was 4.38 × 10⁻¹³ for the original four sets and 2.52 × 10⁻¹² over all six after FP32 conversion. The largest absolute cross-correlation among the five camera coordinates was 1.52 × 10⁻⁸. These measurements characterize the camera samples. Real footage includes occlusion, appearance changes, animated geometry, lens focus pulls and highlights sharper than the synthetic test. Very large moving highlights can still resolve individual samples.

### Wide bokeh

A separate test uses 32,768 held-out probes per case, zero motion and equal probability of either sign of defocus. The table gives absolute normalized RMS error, so different sample budgets can be compared directly. The fallback columns use the paired Halton and annulus rule at the same budget.

| Blur radius in pixels | Glint σ in pixels | 256 | 512 fallback | 512 | 1,024 fallback | 1,024 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8–20 | 0.5 | 0.03554 | 0.05275 | 0.01982 | 0.06415 | 0.01072 |
| 8–20 | 1.0 | 0.01481 | 0.04883 | 0.00787 | 0.05946 | 0.00330 |
| 20–48 | 0.5 | 0.05455 | 0.04551 | 0.03285 | 0.04807 | 0.01877 |
| 20–48 | 1.0 | 0.03601 | 0.05356 | 0.01715 | 0.06662 | 0.00798 |

For a close-up, 512 is a useful starting point. Moving to 1,024 doubles the number of full-scene passes. Reserve that cost for shots where individual samples remain visible. Even at 1,024, a point projected over a disk of radius 24 pixels has only about 0.57 sample centers per pixel on average. A wider physical highlight integrates more smoothly. Increasing the sample count cannot guarantee a continuous disk for an arbitrarily sharp source.

## Reproduction

The renderer only needs the header. The offline tools were checked with 64-bit Python 3.12, NumPy 2.2.6 and SciPy 1.16.2 on Windows. Run these commands in a project virtual environment.

~~~powershell
python -m pip install numpy==2.2.6 scipy==1.16.2
python tests/film_samples.py --optical
python tests/film_beam.py
python tools/film_samples.py
~~~

The last command regenerates the sample sets in memory and compares them with the header. Use `--write` to replace the header intentionally. BLAS, compiler and CPU rounding can change the path of the nonlinear optimizer. Keep the baked header for identical camera coordinates across machines. Run the independent test whenever regenerating the samples.

The generator works from fixed seeds without cached samples. The optical test checks the exact binary32 contents of the original 240 rows. To reproduce the six C++ beam cases from the camera header alone, run `python tests/film_beam.py --emit`. Running it without that flag checks the cases against `native/beam.hpp`.

The [standalone C++ lookup test](../tests/film_samples.cpp) also checks out-of-range behavior, the pupil boundary and the observed covariance. From a Visual Studio developer shell at the repository root, run the following.

~~~powershell
New-Item -ItemType Directory -Force build/sampler | Out-Null
cl /nologo /std:c++20 /W4 /WX /fp:precise /O2 /EHsc tests/film_samples.cpp /Fo:build/sampler/check.obj /Fe:build/sampler/check.exe
.\build\sampler\check.exe
~~~
