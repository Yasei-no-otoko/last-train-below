# Last Train Below

**Monterey Bay · Platform 1 · 23:58**

The last train to San Francisco is a school of 16,384 sardines.
One little amber fish is on the wrong side of the doors.

[**Hold the doors**](https://last-train-below.yasei-no-otoko.chatgpt.site/) · [Windows x64](https://github.com/Yasei-no-otoko/last-train-below/releases/latest) · [Watch in 4K HDR](https://youtu.be/X1biohmJlvA) · [Astra Games](https://astra-games.ycombinator.com/g/last-train-below-202) · [Production prompts](PROMPTS.md)

[![A train made of silver fish waits at a platform in a giant kelp forest](web/assets/arrival.jpg)](https://last-train-below.yasei-no-otoko.chatgpt.site/)

Hold **Space** or press and hold the scene. Let go early to hear water
rush back. While you wait, listen for one fish to call and the other to
answer. A single tap also works from the **Journey details** menu.
Headphones help.

Hold **S** to read the departure board. The train joins
California High-Speed Rail at Gilroy, a detail only possible on this
imaginary timetable. No transfers. No surfacing.

[日本語で遊ぶ](https://last-train-below.yasei-no-otoko.chatgpt.site/?lang=ja)　海底の終電は、16,384匹のイワシでできています。
ホームに残された小さな一匹のために、スペースキーか画面を長押ししてください。
駅名を押すと、カリフォルニア高速鉄道への直通案内を読めます。

Windows版ではRadeon RX 6900 XTで[リアルタイム4K30 HDRの描画](docs/HDR.md)を確認しました。GPUの負荷によっては30fpsを下回ります。
[YouTubeで72秒の短編を見る（4K HDR・60fps）](https://youtu.be/X1biohmJlvA)　[音の字幕付きで開く](https://last-train-below.yasei-no-otoko.chatgpt.site/?fallback&lang=ja&cc)

## Choose a seat

| Edition | What runs |
| --- | --- |
| [Browser](https://last-train-below.yasei-no-otoko.chatgpt.site/) | WebAssembly and WebGPU on a PC. The default tops out at 1080p. On a suitable GPU try [native 4K](https://last-train-below.yasei-no-otoko.chatgpt.site/?uhd). There is also a [lighter mode](https://last-train-below.yasei-no-otoko.chatgpt.site/?light). |
| [Windows](https://github.com/Yasei-no-otoko/last-train-below/releases/latest) | Extract the whole ZIP and open `LastTrainBelow.exe`. Direct3D 12 or Vulkan, with scRGB when Windows HDR is active. Press **L** for a lighter windowed mode. [Controls and requirements](native/PLAYER.md) |
| [Film](https://last-train-below.yasei-no-otoko.chatgpt.site/?film=1) | A continuous camera move through the same 3D station. The browser renders it live in SDR. A [small video](https://last-train-below.yasei-no-otoko.chatgpt.site/?fallback) is available without WebGPU. |
| [YouTube](https://youtu.be/X1biohmJlvA) | Watch the 72-second film in 4K at 60 fps. On an HDR display, look for the HDR label in the quality menu. [How we rendered the film](docs/FILM.md#reproduce-the-released-film) |

On a Radeon RX 6900 XT the Windows player renders the underwater scene in
real time at [4K30 HDR](docs/HDR.md). All 21,600 frames across ten
offscreen tests finished within the 33.33 ms frame budget.
Other GPU workloads can cause slow frames. The offline 4K60 HDR10 film
uses 256 to 1,024 camera samples for each frame.

Press **C** in either browser film to toggle sound captions. Choose **日本語**
or **English** to switch languages, even when paused.

Use **Shift** and the pointer to look around, **F** for the film, **P** to
pause, **M** for sound and **R** to restart. In the Windows player, **F**
switches back from the film to the platform.
See the [browser guide](docs/WEB.md) and [Windows performance measurements](docs/PERFORMANCE.md).

## Run it locally

The repository includes the browser build. From its root, run

~~~sh
python -m http.server 8080 --bind 127.0.0.1 --directory web
~~~

Open [localhost](http://127.0.0.1:8080/) in a WebGPU browser. The player
has no package install, account or API key. See [building from source](docs/BUILD.md)
for the C++20, WebAssembly, shader, score and native builds.

## How the train works

[**Compare the rendering passes**](https://last-train-below.yasei-no-otoko.chatgpt.site/studies.html) · [レンダリング比較](https://last-train-below.yasei-no-otoko.chatgpt.site/studies.html?lang=ja)

Drag a line across a frame to reveal contact shadows, see which strand
of a glass knot passes in front, or trace a line of sunlight along a tile.
Use the arrow keys to move in small steps. The viewer uses paired stills
and runs without WebGPU.

![Two amber sardines on opposite sides of the moving school](docs/images/window.jpg)

* **Every window is a gap.** The [school](docs/FISH.md) swims around the
  windows and doorways of a moving coordinate system. The camera can
  look through one side of a carriage and out the other. [One clock](core/story.h)
  drives both the live hold and the film performance.
* **The water between fins matters.** The renderer sorts the [transparent
  layers](docs/TRANSPARENCY.md) at each pixel, then accounts for the
  water between them. Native shaders use rasterizer-ordered views or
  fragment interlock. WebGPU gathers fragments and sorts them in compute.
  [The 4K study](docs/OIT.md) covers storage and replays.
* **Watch the platform floor.** [Refracted light](docs/CAUSTICS.md)
  sweeps across the station. [CORTAO](docs/CORTAO.md) shades contact
  between fish. [Temporal filtering](docs/TAA.md) follows a tail even
  as its owner holds position. The [reef and forest](docs/OCEAN.md)
  grow from code.
* **The ticket costs two notes.** The first fish sings A4. The second
  answers E5. The station bell has one more note to play. [Two Lights,
  One Fare](audio/README.md) includes the synthesizers and the stereo mix.

![The split-flap board showing the fictional California High-Speed Rail connection](docs/images/gilroy.jpg)

For the film, the [virtual lens](docs/FILM_SAMPLING.md) integrates across
the pupil and shutter. A [reconstruction pass](docs/FILM_RECONSTRUCTION.md)
protects sharp eyes and fins before the [4K HDR grade](docs/FILM.md).
The project includes [camera replays](docs/CAMERA.md), [rendering comparisons](docs/COMPARISON.md)
and a [guide to the research](docs/REFERENCES.md).

## Credits and use

Made by Wildman Inc with **GPT-6.3 Astra in OpenAI Codex** for 12 Days of Astra.
The [original prompts](PROMPTS.md) are in Japanese with English production notes.
The station and train service are fictional.

The project's original code is [MIT licensed](LICENSE). The [film, stills,
music, recordings and production correspondence](NOTICE.md) have separate
terms. See the [third-party credits and licenses](THIRD_PARTY.md) for
CORTAO, Barlow and the native dependencies.
