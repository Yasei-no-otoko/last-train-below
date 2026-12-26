# Two Lights, One Fare

The visitor calls in A4. The other fish answers in E5. The station keeps
trying to finish its announcement. Once the pair is together, the departure
bell finally reaches D5. Listen for the two higher notes close together when
the tail lights wink. One low humpback call drifts from right to left
behind the final chord as the train disappears.

The score, underwater ambience, signal board, scales and rail sounds are
synthesized locally. The instruments use detuned string pairs, split bronze
modes, bowed harmonic tables and breath-shaped pitch curves. Two generated
stereo impulse responses place the close mechanical sounds inside the
station and the long decays beyond the platform. No sample packs, recorded
performances, downloaded impulse responses or runtime audio services are
required.

## Render and check

Run these commands at the repository root. The reference render used Python
3.12.10, NumPy 2.2.6 and SciPy 1.16.2. Generation uses fixed random seeds.
The folder supplied to `--masters` receives the large film masters. The
optional `--assets` output replaces the seven small WAVs at the specified path.

```sh
python -m pip install numpy==2.2.6 scipy==1.16.2
python -B audio/render.py --masters build/audio --assets web/assets/audio
python -B audio/check.py --masters build/audio --report build/audio/levels.json
```

For a quick check of the packaged assets alone, run `python -B audio/check.py`.
To regenerate only the departure board, run
`python -B audio/render.py --only board --assets web/assets/audio`.
For a fresh render without changing packaged assets, use
`--assets build/parts` on both commands. Floating-point libraries and processor
families can produce slightly different last bits. The checker tests format,
levels, loop transitions, rapid hold/release overlap, chime pitches and timing.
When masters are present it also compares both parts of the scripted replay
to the full score.

## Picture sync

Both masters are stereo linear PCM, 48 kHz, 24 bits. Start each on picture
frame zero. At 60 fps each picture frame covers 800 audio sample frames.

| Mix | Sample frames | Duration | Integrated | True peak |
| --- | ---: | ---: | ---: | ---: |
| `film.wav` | 3,456,000 | 72 s | −16.9 LUFS | −2.7 dBTP |
| `cut.wav` | 1,152,000 | 24 s | −15.6 LUFS | −3.1 dBTP |

The levels above were measured on the masters with FFmpeg's `ebur128`
filter and true-peak analysis. Encoded streams need their own measurement.

| Event | Film | Short cut |
| --- | ---: | ---: |
| First two notes | 0.26, 1.26 | 0.26, 1.26 |
| Split-flap board | 11.22 | 2.22 |
| First hold and recoil | 19.55, 20.10 | 5.55, 6.10 |
| Successful hold | 32 | 8 |
| Reunion | 34 | 10 |
| Rail bell A4, E5, D5 | 40, 41, 42 | 12, 13, 14 |
| Train begins to leave | 50 | Already moving at 16 |
| Tail lights | 66 | 22 |
| Distant whale | 67.4–71.5 | — |

The short cut has its own continuous arrangement. Its picture uses the
half-open intervals 0–2, 11–14, 19–21, 31–36, 40–44, 51–55 and 64–68
seconds of the film.

## Interactive playback

The web and Windows players share stereo 24 kHz, 16-bit PCM. Six parts
total 6,125,064 bytes. `station.wav` and `open.wav` are 16- and 4-second
loops rendered with wrapped reverb tails. Holding the door starts
`hold.wav` and raises the current with the opening. An early release triggers
`release.wav`. On reunion, the loops recede underneath the 38-second
`home.wav`. The bell, departure and tail lights are on this single recording.

The first request for the destination board schedules `board.wav` once
per interactive run. The story supplies `signAt` in `light.w` as the scene
time of the first click, 680 ms after that request. A negative value means
the board has not been requested. The five clusters start 49 ms apart.
The final latch lands 1.48 s after the first click. Restart re-arms the
cue. The film and short cut already contain their own board sounds.

Scripted playback also loads `prelude.wav` (3,264,044 bytes) on demand
and queues `home.wav` at 34 seconds. The two parts follow the film master
with headroom and 2.5 ms tapers at their shared boundary. Use the 48 kHz
masters for video exports.

- **Web** — Import `Sound` from `web/sound.js` and construct one instance.
  Optionally call `preload()` while preparing the scene to fetch the six
  interactive files without opening an audio device. Call `unlock(film)`
  from a user gesture. Passing true requests the film prelude in parallel
  with the other recordings. Both methods resolve to a boolean. Call
  `update(t, hold, openFraction, joined, departSeconds, muted, film, signAt)` each
  frame. Call `reset()` on replay and `dispose()` on teardown.
- **Windows** — Initialize COM and include `audio/engine.hpp` in the host.
  Link `xaudio2.lib` and `ole32.lib`. Use `train::Audio` and pass the absolute
  path to the packaged `assets/audio` directory to `open()`. It returns
  false if the device or required assets are unavailable. Call
  `update(t, hold, openFraction, joined, departSeconds, film, signAt)`, with separate
  `mute(bool)` and `setPaused(bool)` controls. Call `reset()` on replay and
  `close()` before uninitializing COM.

Both paths take scene seconds in `t`, and the scene's `time.z` as
`departSeconds`. The two fish meet when `time.z >= -16`. Use `extra.x > 0.5`
for hold and `time.x` for opening. The optional `film` and `signAt`
arguments default to false and −1 respectively.

The browser can play the press and release sounds while longer files are
loading. If the duet arrives late, the browser synthesizes its first six
bell strikes and joins the recording at the current scene time. During a
film selected by the viewer, the first frame waits up to six seconds for
sound. A film opened directly by URL starts silently until a user gesture.

## Rights

Source code is provided under the repository's MIT license. The rendered
music and sound assets are reserved separately under the project's asset
terms.
