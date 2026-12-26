# Last Train Below · Windows

A platform on the seafloor. Two fish on opposite sides of a closing door.
Hold the left mouse button or the space bar until the amber line fills.
The guide fades when the two fish meet. After the last light fades, press
R to begin again, F to watch the film, or Esc to exit.

| Control | Action |
| --- | --- |
| Mouse | Look around. Hold Shift to move farther. |
| S | Hold to examine the station sign. |
| R | Return to the beginning. |
| F | Switch between live interaction and the 72-second film. |
| P / M | Pause or mute. |
| H | Switch between SDR and scRGB on an HDR-enabled display. |
| L | Switch between the light 1080p window and full quality at the display resolution. |
| F11 | Switch between windowed and fullscreen. |
| Esc | Exit. |

The player opens borderless at the desktop resolution, including native 4K
on a 4K display. It tries scRGB when the display already supports HDR.
Use **L** for smaller shadows and caustic maps in a window up to 1920 × 1080.
**F11** fills the display at native resolution in either lighting mode.

Keep the executable, shaders and assets together. The player runs locally
on Windows x64. It needs a Direct3D 12 GPU with rasterizer-ordered views
or a Vulkan GPU with pixel and sample interlock. A monitor's HDR setting
is never changed. The player uses SDR if Windows HDR is unavailable.

Open a terminal in this directory to select a backend explicitly.

~~~powershell
.\LastTrainBelow.exe --api dx12 --width 1920 --height 1080
.\LastTrainBelow.exe --api vulkan --film --hdr
.\LastTrainBelow.exe --light
.\LastTrainBelow.exe --windowed --sdr
.\LastTrainBelow.exe --no-hud
.\LastTrainBelow.exe --help
~~~

The film and captures always omit the guide. Use --no-hud to play without
prompts and loop back to the platform after departure.

An unavailable explicit choice produces an error. The default
launch tries the preferred API first, then the other API if setup fails.
The text file preferred-api.txt, when present, records the release preference.

## 日本語

海底駅で、扉を隔てて二匹の魚が出会おうとしています。
琥珀色の線が両端まで伸びるまで、左クリックかスペースキーを長押ししてください。
二匹が出会うと操作案内が消えます。最後の光が消えたら、Rで再プレイ、
Fで映像を再生、Escで終了できます。

マウスで視点を動かし、Shiftで大きく移動できます。Sを押している間は駅名標に近づきます。
Rで最初から、Fで72秒の映像と操作モードを切り替えます。Pで一時停止、Mで消音、
HでHDRとSDR、F11で全画面を切り替え、Escで終了します。

初回は画面の解像度で全画面表示します。4Kディスプレイなら4Kで描画します。
Lで軽量版に切り替えると、影と集光の計算を軽くし、最大1920×1080のウィンドウに
戻ります。軽量版で起動する場合は引数に --light を指定してください。

WindowsでHDRを有効にした対応画面ではscRGBで表示できます。実行ファイルと
shaders、assetsの各フォルダーは同じ場所に置いてください。
--no-hud を指定すると操作案内を消し、列車が出発した後は自動で最初に戻ります。
映像モードと書き出しに操作案内は入りません。
