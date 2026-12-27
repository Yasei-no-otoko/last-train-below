# Windows performance on the Radeon RX 6900 XT

This page records our original SDR measurements with a busy GPU. See
[real-time HDR timings](HDR.md) for a separate set of 4K30 and 1080p60
tests with the same release executable and a different background workload.

The Windows build starts with **Direct3D 12**. That backend ranked first at 3840 × 2160 in the [paired comparison](BENCHMARK.md). It also ranked first in light mode. Use the [command line](../native/PLAYER.md) to select either backend.

The load monitor flagged **20 of 20 runs**. Other applications shared the GPU. All runs and stalls remain in the data. The ranking describes this system under that load. A test with the GPU to itself could give a different result.

## Timing

The scene runs on a fixed 60 Hz timeline. Full quality targets 30 fps at native 4K. Light quality targets 60 fps at 1920 × 1080. Each of the 20 launches includes 60 warmup frames and all 4,320 film frames. This makes **86,400 timed frames**. Each pair reverses the previous pair’s launch order.

The player renders offscreen through the SDR display transform and final blit. Wall time includes CPU updates, queue waits, GPU rendering and any extra transparency passes. The benchmark omits presentation, sound and file capture. The fps column measures throughput. Display synchronization, HDR playback and online video performance are separate questions.

| Mode | API | fps | Mean ms | p50 ms | p95 ms | p99 ms | Over budget | Gate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 4K | Direct3D 12 | 46.73 | 21.40 | 13.56 | 72.48 | 101.79 | 11.04% | Miss |
| 4K | Vulkan | 42.68 | 23.43 | 14.65 | 78.15 | 103.07 | 10.23% | Miss |
| Light | Direct3D 12 | 114.23 | 8.75 | 5.32 | 28.59 | 66.26 | 9.62% | Miss |
| Light | Vulkan | 106.18 | 9.42 | 5.60 | 28.32 | 66.95 | 10.43% | Miss |

Each timing and fps statistic is the median of five corresponding run statistics. Over budget counts individual frames across all five runs for the same API and quality. A pass requires both the median mean and the median p99 to fit the frame budget. A pass still allows an occasional slower frame.

At 4K the median means differ by 9.50% relative to the lower value. Direct3D 12 won 4 of five direct comparisons of mean wall time. The mean wall time determined the release preference. The ranking rule was fixed before the runs.

## GPU work

| Mode | API | GPU mean ms | Peak MiB | Peak layers | Frames with replay |
| --- | --- | ---: | ---: | ---: | ---: |
| 4K | Direct3D 12 | 11.45 | 1287.7 | 22 | 5,920 |
| 4K | Vulkan | 15.11 | 1310.7 | 22 | 5,920 |
| Light | Direct3D 12 | 2.84 | 373.2 | 20 | 3,580 |
| Light | Vulkan | 3.16 | 400.2 | 20 | 3,570 |

Graphics queue timestamps include all submissions for each frame. Peak memory is local video memory reported for this player. Peak layer counts refer to a single pixel. Frames with replay are totals across 21,600 frames per row. A [replay](TRANSPARENCY.md) resolves a deeper set of layers or another page before the frame can be used.

## Every run, in execution order

The last column is the 95th percentile of the busiest other GPU engine per sampling interval. Multiple engines can run concurrently. These samples cannot attribute an individual stall to a particular application.

| Mode | Pair | API | Mean ms | p99 ms | GPU mean ms | Late frames | Other GPU p95 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 4K | 1 | Direct3D 12 | 24.92 | 263.71 | 16.69 | 317 | 97.5% |
| 4K | 1 | Vulkan | 26.55 | 268.06 | 20.38 | 311 | 97.9% |
| 4K | 2 | Vulkan | 25.63 | 268.06 | 19.16 | 327 | 97.8% |
| 4K | 2 | Direct3D 12 | 21.52 | 101.79 | 11.34 | 584 | 82.2% |
| 4K | 3 | Direct3D 12 | 21.40 | 103.93 | 12.01 | 525 | 91.9% |
| 4K | 3 | Vulkan | 21.96 | 93.15 | 14.07 | 549 | 81.8% |
| 4K | 4 | Vulkan | 19.55 | 74.26 | 11.74 | 396 | 62.9% |
| 4K | 4 | Direct3D 12 | 20.62 | 100.73 | 11.45 | 473 | 82.8% |
| 4K | 5 | Direct3D 12 | 20.57 | 92.68 | 11.40 | 486 | 82.5% |
| 4K | 5 | Vulkan | 23.43 | 103.07 | 15.11 | 626 | 82.4% |
| Light | 1 | Direct3D 12 | 8.69 | 65.47 | 2.82 | 411 | 93.0% |
| Light | 1 | Vulkan | 9.94 | 80.15 | 3.14 | 488 | 93.6% |
| Light | 2 | Vulkan | 9.96 | 78.76 | 3.33 | 479 | 92.1% |
| Light | 2 | Direct3D 12 | 8.93 | 66.49 | 2.85 | 414 | 91.2% |
| Light | 3 | Direct3D 12 | 8.74 | 66.20 | 2.85 | 413 | 91.0% |
| Light | 3 | Vulkan | 9.00 | 66.78 | 3.16 | 417 | 90.1% |
| Light | 4 | Vulkan | 8.95 | 66.45 | 3.16 | 412 | 89.7% |
| Light | 4 | Direct3D 12 | 8.75 | 66.86 | 2.84 | 403 | 91.5% |
| Light | 5 | Direct3D 12 | 8.83 | 66.26 | 2.84 | 436 | 91.1% |
| Light | 5 | Vulkan | 9.42 | 66.95 | 3.19 | 456 | 90.3% |

## Reproduce

The [benchmark instructions](BENCHMARK.md) include scripts for both modes, run order, the load monitor and evidence checks. The full-quality preference in the [Windows ZIP](https://github.com/Yasei-no-otoko/last-train-below/releases/latest) applies to the following executable.

~~~text
LastTrainBelow.exe
SHA-256 d0553ce15beae22256597107eee306de12f247235730b3edb5af93a2d7832496
~~~
