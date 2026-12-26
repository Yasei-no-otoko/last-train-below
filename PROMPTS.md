# Last Train Below · Production prompts

The starting image was a railway station under the sea. The exercise was to
make opening a door matter. In the finished scene, the player holds a train
of fish together just long enough for the last passenger to get aboard.

These are excerpts from the creator's actual inputs to GPT-6.3 Astra in
OpenAI Codex, in production order. The Japanese passages preserve the original
wording. Some short responses were selected from choices in the conversation.
English headings and notes are editorial. Account details, publishing
operations and instructions about other projects are omitted.

## 1. The brief

> 12 days in Astra用の3Dプロジェクトを1月5日の期限までにじっくり作成してください。
> 受賞のためにクオリティ最優先で、公開用リポジトリも用意して下さい。
> PCでのWASM/WebGPUまたは4K HDR Youtubeでの公開を想定し、スレッドにある既存作品に確実に勝る体験を企画開発して下さい。

The brief set two ways to experience the work on a PC. The player can
intervene at the station, and the camera can follow a complete performance
through the same world.

## 2. Place, action and the local joke

> 主催がYCombinatorなので日本を題材にする場合はカリフォルニア州でも伝わる題材にして下さい。そのため現在では海底の駅が有力です。

> PCで扉を開ける体験＋同じ場面の4K HDR短編（推奨）

> カリフォルニア州でも伝わる題材として、海底の駅の作品内にカリフォルニア高速鉄道と直通路線であるというネタを仕込んでください。

The fictional last service from Monterey Bay calls at Gilroy and continues on
California High-Speed Rail. A departure board spells out the consequences.
“No transfers. No surfacing.” In the player, hold **S** to read it.

## 3. Rendering

> GDC/SIGGRAPH/SIGGRAPH ASIA 2026 SOTAレベルの描画技術を取り込んでください。リアルタイム向けには最新SSAOのCORTAOを採用するなど

> 海底の中の映像を高忠実度で再現するために半透明順序もDX12/Vulkanの最新の手法を適用してください。
> https://x.com/dsedb/status/2136266300179804407

> DX12とVulkanの6900XTで高速な方をWindows版で用いる

> ネイティブ4Kの画質を優先し、30fpsを下限目標にする。60fps用の軽量設定も用意（推奨）

The numbers above are targets. The [reading guide](docs/REFERENCES.md)
connects the research to the actual shaders. The [benchmark protocol](docs/BENCHMARK.md)
describes the paired Windows runs.

## 4. Implementation

> Implement the proposed plan.

The rail timetable, two amber fish, 16,384-member school, door mechanics,
score and final camera move emerged during development. For a starting point
for a remix, trace the hold in [the story clock](core/story.h), the first
two poses in [the school](core/fish.h), and the answering notes in
[the score](audio/score.py).
