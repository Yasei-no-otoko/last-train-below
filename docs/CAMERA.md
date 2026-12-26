# Camera and interaction replay

[The CPU test](../tests/camera.cpp) runs the production [camera](../core/story.h),
[fish motion](../core/fish.h) and [scene generator](../core/scene.h).
It checks whether the two juveniles and the departure board stay in view, and
whether the camera can reach them without crossing a column or a moving frond.

## Run from the repository root

With a C++20 compiler and PowerShell, use either build below. No window,
graphics driver or downloaded assets are required.

```powershell
New-Item -ItemType Directory -Force build/camera | Out-Null
g++ -std=c++20 -O2 -ffp-contract=off -Wall -Wextra -Wpedantic tests/camera.cpp -o build/camera/camera.exe
if ($LASTEXITCODE -ne 0) { throw "Camera build failed" }
./build/camera/camera.exe
```

For MSVC use an x64 Developer PowerShell.

```powershell
New-Item -ItemType Directory -Force build/camera | Out-Null
cl.exe /nologo /std:c++20 /O2 /W4 /EHsc /permissive- /fp:precise /Fo:build\camera\check.obj /Fe:build\camera\camera.exe tests\camera.cpp
if ($LASTEXITCODE -ne 0) { throw "Camera build failed" }
./build/camera/camera.exe
```

A passing run prints `Camera validation passed` and returns zero. Each
measurement reports the worst replay time, input coordinates and eye position.
A nonzero exit indicates a failed assertion or an invalid scene. Checks stay
active in release builds.

## What runs

| Replay | Camera poses | Subject rays |
| --- | ---: | ---: |
| 72-second film at 60 Hz | 4,320 | 44,434 |
| Pointer grid and changing controls | 297,960 | 2,451,739 |
| Pause, hold and live departure | 11,296 | 108,408 |
| Varying the time of departure | 58,587 | 585,870 |

The film uses frames 0 through 4,319 at 3840 × 2160. The live replays use
1920 × 1080. Both use a 16∶9 centre projection without jitter. Each frame
checks the camera basis, focus, control ranges and finite values. Sequential
replays also check the previous camera and lens data. A film step must move
less than 25 cm and successive forward vectors must have a dot product above
0.995.

* **Pointer and keyboard.** A 17 × 5 grid covers both axes from −1 to +1
  following 0, 9 or 25 seconds of idle time. Each point exercises free look,
  Shift inspection, S for the sign and alternation between Shift and S every
  17 frames. Each path ends with a hold. A moving pointer also switches
  controls every 1, 5, 13, 37 or 119 frames with raw input and with the web
  player's additional exponential smoothing.
* **P and Space.** At 10, 24, 30, 60 and 120 Hz, wait 55 seconds, interrupt
  a short hold, release, then finish another hold with Shift and S pressed.
  Pause before and after the crossing, during departure and during the short
  hold. Simulate 38 seconds of joined travel, then reset. Separate simulated
  stalls check that input integration is capped at 100 ms while the duet
  follows elapsed presentation time.
* **Different waits.** The background keeps moving while the viewer waits.
  The test sets the join clock to every whole second from 2 through 178 and
  seeks the last turn, equivalent to film seconds 61 through 72 inclusive
  at 30 Hz. This catches a leaf that can cover one of the two tail lights
  only at certain phases of the current.

## Geometry and framing

[The spatial queries](../tests/camera_scene.h) build a bounding volume
hierarchy from the opaque station and [ocean](OCEAN.md) draw ranges.
Per-vertex bounds include the full sway of the kelp and anemones. Candidate
triangles use the current pose, evaluated on demand with CPU copies of the
[marine motion](../web/shaders/ocean.wgsl) and [split-flap motion](../web/shaders/station.wgsl).
Keep the formulas in sync when
changing the shader. A second hierarchy isolates the rail heads by finish
and height. Known intersections with the sign and a rail guard against empty
or misidentified geometry.

| Check | Required | Measured film minimum |
| --- | ---: | ---: |
| Eye to opaque geometry, search capped at 40 cm | 0.10 m | 0.19867 m |
| Eye to rail heads | 0.25 m | 2.86538 m |
| Clear distance straight ahead, capped at 1.6 m | 0.45 m | 1.60000 m |
| Lower bound on eye to fish distance | 0.10 m | 1.74426 m |
| Board margin | 0.010 NDC | 0.10780 NDC |
| Juvenile margin | 0.005 NDC | 0.17617 NDC |

The table records one Windows run with MSVC and GCC. The smallest rail
clearance across the live replays was 2.86188 m. The Shift inspection
spanned 10.574 m horizontally and 2.778 m vertically. Last digits can vary
with compiler and floating-point settings.

The lens test uses point-to-triangle distance and checks the segment from the
previous eye to the new one against the current geometry. Each film frame
also checks all 16,384 fish against a sphere of radius 0.72 times fish length.
The test bounds all four levels of detail, including moving fins and tails.

[Framing](../tests/camera_framing.h) uses the margin
`1 − max(abs(x), abs(y))` in normalized device coordinates (NDC). A margin
of 0.10 leaves 5% of the limiting frame dimension. Each sampled subject
point must have a clear segment to the eye.

* The board uses a 3 × 3 grid across its front face from 10.6 through
  14.65 seconds and while the live sign view has settled. Two additional
  rays per letter must hit the cards in all 13 positions, including
  while the falling leaves swing out over the board.
* Each juvenile gets five samples around its centre, offset by 27% of body
  length horizontally and 13% vertically. The film checks both fish before
  7.5 seconds and from 17.8 seconds onward. The close-up from 23 to just
  before 28 seconds follows the first fish alone.
* During pans at least one of the two fish or the board centre must remain
  in frame. The most central of those three must have a clear sightline.

The reunion check reconstructs the animated snouts including head motion.
They must face one another and stay within 5 mm for the first 0.62 seconds
after joining. The continuous contact window must last 0.60 to 1.15 seconds,
including approach and release, with a shared vertical movement of 5 to
25 mm. The film measured 0.933 seconds of contact and 12 mm of lift.

## Scope

The replays sample geometry and control state. They cannot guarantee every
pointer path or wait duration. Review rendered shots for fish overlapping
other fish, transparent bubbles and particles, the board lettering, colour,
focus and exposure. Verify real keyboard routing and audio in the players.
