# 0001 標準の音声エンジン（Qwen3-TTS と Kokoro-82M の比較）

検討Issue: Spike01（#1）

## 背景

読み上げ音声は Qwen3-TTS を標準にし、動かない・遅い・誤読が直らない場合は Kokoro-82M に切り替える方針。標準をどちらにするか、Qwen3-TTS なら 0.6B と 1.7B のどちらにするかを、Mac の実機で決める。

判断の基準: 次のどれかに当てはまれば Kokoro-82M を標準にする。

- Qwen3-TTS が Mac で動かない。
- 5文の合成秒数の平均が30秒を超える。
- 誤読または不自然な区切りがある文が5文中2文以上ある（Spike02 の結果も見て最終判断する）。

## 試したこと

- 入力: `scripts/spike/tts_cases.json` の5文の `text`（原文のまま）。
- 候補:
  - Qwen3-TTS 0.6B: `Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice`、話者 `Ono_Anna`、`language="Japanese"`、`instruct` なし
  - Qwen3-TTS 1.7B: `Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice`、同じ条件
  - Kokoro-82M: `hexgrad/Kokoro-82M`、`lang_code="j"`（misaki[ja]）、声 `jf_alpha` と `jf_gongitsune` の2つ
- 実行: `uv run scripts/spike/tts_compare.py --engine <qwen-0.6b|qwen-1.7b|kokoro> [--voice <声>] --out scripts/spike/out/spike01`
- 環境: Apple M2、メモリ 24GB、macOS 26.7.1、Python 3.12、torch 2.15.0、qwen-tts 0.1.1、transformers 4.57.3、kokoro 0.9.4、misaki 0.9.4。
- デバイスは Apple Silicon の GPU（MPS）を先に試し、失敗したら CPU にする。Qwen3-TTS は flash-attn が使えないので `attn_implementation="sdpa"`、`dtype=torch.bfloat16`。
- 読み込み秒数は、ダウンロード済みの状態からモデルを読み込むまでの時間。合成秒数は1文を合成し終わるまでの時間（1文目は初回の準備を含む）。
- メモリは0.2秒ごとに、プロセスの RSS と MPS のドライバが確保したメモリ（`torch.mps.driver_allocated_memory()`）を測り、それぞれの最大値を記録した。モデルの重みは MPS 側に載るので、RSS には含まれない。

## 結果（数値の表）

**速度とメモリ**

| 候補 | 動いたか | 読み込み（秒） | 合成の平均（秒/文） | 最大 RSS（GB） | 最大 MPS（GB） | ダウンロード容量 |
| --- | --- | --- | --- | --- | --- | --- |
| Qwen3-TTS 0.6B | MPS で動いた | 17.46 | 10.59 | 0.96 | 3.50 | 2.3GB |
| Qwen3-TTS 1.7B | MPS で動いた | 14.23 | 13.87 | 1.64 | 4.86 | 4.2GB |
| Kokoro-82M（jf_alpha） | MPS で動いた | 5.26 | 1.94 | 1.01 | 1.22 | 313MB（2つの声を含む） |
| Kokoro-82M（jf_gongitsune） | MPS で動いた | 5.01 | 1.11 | 1.30 | 1.22 | 同上 |

Kokoro の日本語には、別に UniDic の辞書（v3.1.0）のダウンロードが必要だった（スクリプトが自動で取得する）。

**文ごとの合成秒数（かっこ内は音声の長さ）**

| 文 | Qwen3-TTS 0.6B | Qwen3-TTS 1.7B | Kokoro jf_alpha | Kokoro jf_gongitsune |
| --- | --- | --- | --- | --- |
| 1 | 14.77（5.60） | 16.16（6.24） | 5.28（5.00） | 1.46（6.00） |
| 2 | 8.31（5.20） | 11.30（5.44） | 1.20（5.35） | 1.05（6.65） |
| 3 | 9.61（6.08） | 15.53（7.52） | 0.92（5.22） | 0.95（6.72） |
| 4 | 8.86（5.76） | 11.83（5.84） | 1.15（4.70） | 0.96（6.30） |
| 5 | 11.41（7.28） | 14.51（6.88） | 1.15（5.83） | 1.14（7.67） |

**聞き比べ（人が記入する）**

wav は `scripts/spike/out/spike01/<候補>/case<文>.wav`。各文で確かめる読み: 文2「ひゃくにじっこ」「じゅういちじ」、文3「きょう」「じょうずに」、文4「いちにち」「ぽんた」、文5「ふたり」「なかなおり」「ゆうひ」。

全体の印象:

| 候補 | 印象 |
| --- | --- |
| Qwen3-TTS 0.6B | 発音が不自然 |
| Qwen3-TTS 1.7B | 発音や間の取り方は自然だが、息継ぎが目立つ。重い |
| Kokoro jf_alpha | AI の合成音声らしさが強い |
| Kokoro jf_gongitsune | 声の調子と発音が自然。間の取り方は不自然だが、本文の書き方などで補えると判断した。比較的軽い |

採用した Kokoro jf_gongitsune の文ごとの結果:

| 文 | 誤読の数 | 不自然な区切り |
| --- | --- | --- |
| 1 | 0 | なし |
| 2 | 0 | なし |
| 3 | 0 | あり（「雨。ぽつぽつ、ざあざあ。」が続けて読まれ、間がない） |
| 4 | 0 | なし |
| 5 | 0 | なし |
| 問題のある文の数 | 1 / 5 | |

擬音や会話の前後の間は、本文の書き方（Task09: 擬音を句点で区切る）、分割合成と無音の長さの検証（Spike02）、会話文の前後での分割（Task12）で補う。各 Issue に追記済み。

## 結論

音声エンジンは Kokoro-82M（声 jf_gongitsune）だけを使い、Qwen3-TTS は使わない。

- 数値の基準（Mac で動かない、1文平均30秒超え）には、Qwen3-TTS のどちらも当てはまらなかった。Kokoro にしたのは、聞き比べで jf_gongitsune の声の調子と発音が最も自然で、読み込み約5秒、1文約1秒、GPU 側のメモリ約1.2GB と軽いという人の判断による。
- Qwen3-TTS は、0.6B は発音が不自然、1.7B は自然だが重く息継ぎが目立つ。Kokoro は CPU でも動くため、Qwen3-TTS を代わりのエンジンとして残す必要もない。エンジンを差し替えられる共通の形（`TTSEngine`）は残す。
- 判断の基準にあるとおり、Spike02 の結果（渡し方と分割）も見て最終判断する。Spike02 で jf_gongitsune の誤読や区切りが直らなければ見直す。

## 設計書への反映

- 音声合成: Qwen3-TTS を外し、Kokoro-82M（声 jf_gongitsune）だけにする。エンジンの自動選択（`auto` / `qwen` / `kokoro`）と「Kokoro に切り替える基準」は不要になる。
- 話し方の指示（`style`）は Kokoro が使わないので、読み聞かせの雰囲気は声の選択と本文の書き方で出す。
- Kokoro の日本語には UniDic の辞書が別に必要。初回のダウンロードの対象に加える。
