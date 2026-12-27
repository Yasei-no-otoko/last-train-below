# A 33.33 ms budget under Monterey Bay

In the Windows player, the school of sardines can put **22 transparent
surfaces over a single pixel**. The [transparency pass](TRANSPARENCY.md)
sorts fragments, resolves the light scattered by the water between them
and repeats work when one pass cannot hold all the layers.

Can the [release build](https://github.com/Yasei-no-otoko/last-train-below/releases/tag/v1.0.0)
finish that work in time for **native 4K30 HDR** on a Radeon RX 6900 XT?
We ran the same 72 seconds five times per API. Each run used a fixed
30 Hz camera and an offscreen 3840 × 2160 RGBA16F target with the HDR
display transform. There was one sample per frame. All 21,600 timed
frames finished in under 33.33 ms, including 5,960 that needed extra
passes. The slowest took 21.58 ms.

| Renderer | Mean time | p99 | Slowest frame | Frames over budget | Frames with extra passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct3D 12 | 13.162 ms | 17.691 ms | 21.323 ms | 0 / 10,800 | 2,980 |
| Vulkan | 14.239 ms | 18.892 ms | 21.578 ms | 0 / 10,800 | 2,980 |

Mean time and p99 are the medians of the five corresponding run statistics.
The slowest frame is the maximum over all five runs. Direct3D 12 had
the shorter mean time in all five pairs. It remains the Windows default.

## What the timer sees

The clock starts with the CPU update. It includes uploads, GPU rendering,
counter readback, all additional transparency passes and the wait for
GPU completion. We used 60 warmup frames before each timed run. We
alternated which API ran first and left three seconds between runs.

The test measures rendering without audio, disk capture or display sync.
A separate [scRGB swap chain test](FILM.md#real-time-4k-hdr-on-the-radeon-rx-6900-xt)
uses a hidden window. Neither test measures refresh at the panel. The
[4K60 HDR10 short](https://youtu.be/X1biohmJlvA) uses offline accumulation
of 256 to 1,024 samples per frame.

Other work was running on the GPU during every test. The right column
below shows the 95th percentile utilization of the busiest other GPU
engine per interval. Engines can overlap. This metric cannot attribute
individual stalls. Earlier [SDR measurements](PERFORMANCE.md) under
heavier contention did include frames that took longer than 33.33 ms.
The timing, display transform and external workloads all changed between
sessions. The 4K30 result applies to this test.

| Pair | API in run order | Mean ms | p99 ms | Maximum ms | Other engine p95 |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | Direct3D 12 | 13.162 | 17.691 | 19.853 | 48.7% |
| 1 | Vulkan | 14.177 | 18.969 | 20.271 | 53.7% |
| 2 | Vulkan | 14.215 | 18.747 | 20.442 | 48.3% |
| 2 | Direct3D 12 | 13.454 | 18.852 | 21.323 | 47.6% |
| 3 | Direct3D 12 | 13.085 | 17.007 | 19.243 | 48.1% |
| 3 | Vulkan | 14.239 | 18.892 | 21.578 | 47.8% |
| 4 | Vulkan | 14.352 | 18.919 | 20.327 | 47.9% |
| 4 | Direct3D 12 | 13.123 | 17.125 | 19.285 | 48.3% |
| 5 | Direct3D 12 | 13.304 | 17.790 | 20.523 | 48.7% |
| 5 | Vulkan | 14.254 | 18.677 | 20.338 | 47.4% |

## Light mode at 1080p60

The same test in light mode used `--light --width 1920 --height 1080`
and `--frames 4320 --fps 60`. The target is 16.67 ms per frame. Across
five runs per API, no timed frame exceeded that budget. Direct3D 12
had the lower mean in every pair. The other-engine p95 ranged from
47.0% to 49.3% across these runs.

| Renderer | Mean time | p99 | Slowest frame | Frames over budget | Frames with extra passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct3D 12 | 4.516 ms | 6.131 ms | 8.108 ms | 0 / 21,600 | 3,580 |
| Vulkan | 4.728 ms | 6.404 ms | 7.915 ms | 0 / 21,600 | 3,570 |

## Repeat one run

Extract the full Windows ZIP. From PowerShell in its folder, run the
following commands. The benchmark writes a local JSON file. Keep it
private or remove the adapter identifier before sharing it.

~~~powershell
$path = Join-Path $env:TEMP ("train-" + [guid]::NewGuid() + ".json")
.\LastTrainBelow.exe --film --api dx12 --hdr --width 3840 --height 2160 --start 0 --warmup 60 --frames 2160 --fps 30 --benchmark $path
if ($LASTEXITCODE) { throw "The benchmark stopped" }
$test = Get-Content -Raw -LiteralPath $path | ConvertFrom-Json
if (!$test.hdr -or $test.offline -or $test.measurements.Count -ne 2160) {
    throw "Check the HDR mode and frame count"
}
$test.wallTime
$test.oit
@($test.measurements | Where-Object { $_.wallMs -gt (1000.0 / 30) }).Count
~~~

Use `--api vulkan` for the other renderer. The 30 Hz setting advances
the simulation by 1/30 second per frame while the benchmark runs as fast
as it can. It does not limit the GPU to 30 frames per second.
