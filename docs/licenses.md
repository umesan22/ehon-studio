# 使う部品のライセンス

検討Issue: Spike05（#5）

## 条件

- リポジトリのライセンスは MIT。
- 依存（`pyproject.toml` と `package.json` に書く直接の依存）は MIT / Apache 2.0 / BSD のみ。
- 間接の依存は、GPL と LGPL がないことを確かめる。MPL-2.0 などは、この文書に書いたうえで許容する。例外として、Electron が同梱する FFmpeg（LGPL-2.1 を含む）は、別のファイルのまま入れ、ライセンス文とソースの場所を付けることで許容する。
- 音声合成は、音声を作るモデル（Kokoro-82M と声）、モデルを動かすコード、読みを音素にする misaki を MIT か Apache 2.0 に限る。misaki が使う日本語の解析の部品（fugashi、UniDic、pyopenjtalk）は、ほかの依存と同じく BSD まで許す。
- フォントは SIL OFL を許容する。

確認日はすべて 2026-12-07。ライセンスはリポジトリの LICENSE、Hugging Face のモデルカード、PyPI のメタデータで確かめた。

## 判定

| 部品 | 使う場所 | ライセンス | 判定 | 確認したURL |
| --- | --- | --- | --- | --- |
| FLUX.2 klein 4B（`black-forest-labs/FLUX.2-klein-4B`） | 画像生成のモデル | Apache 2.0 | 満たす | https://huggingface.co/black-forest-labs/FLUX.2-klein-4B |
| Qwen3 4B Instruct 2507（`Qwen/Qwen3-4B-Instruct-2507`） | 文章生成のモデル | Apache 2.0 | 満たす | https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507 |
| Kokoro-82M（`hexgrad/Kokoro-82M`、声 jf_gongitsune を含む） | 音声合成のモデル | Apache 2.0 | 満たす | https://huggingface.co/hexgrad/Kokoro-82M |
| kokoro（PyPI、0.9.4） | 音声合成のモデルを動かすコード | Apache 2.0。ただし必須の依存に GPL と LGPL を含む（下記） | **満たさない** | https://github.com/hexgrad/kokoro/blob/main/LICENSE |
| misaki（`misaki[ja]`、0.9.4） | 読みを音素にする | Apache 2.0 | 満たす | https://github.com/hexgrad/misaki/blob/main/LICENSE |
| cutlet | misaki の日本語の変換 | MIT | 満たす。misaki の中に `misaki/cutlet.py` として取り込まれていて、cutlet のパッケージは入らない | https://github.com/polm/cutlet/blob/main/LICENSE |
| fugashi | misaki の日本語の変換（MeCab） | MIT AND BSD-3-Clause（MeCab を含む） | 満たす | https://github.com/polm/fugashi/blob/main/LICENSE |
| unidic（PyPI） | UniDic の辞書を取得する | MIT | 満たす | https://github.com/polm/unidic-py/blob/master/LICENSE |
| UniDic（辞書） | fugashi が使う辞書。`python -m unidic download` で取得する | GPL / LGPL / BSD-3-Clause から選べる。unidic-py は BSD で配布している | 満たす（BSD） | https://github.com/polm/unidic-py/blob/master/LICENSE.unidic |
| pyopenjtalk（0.4.1） | misaki の日本語の変換。`misaki/ja.py` の先頭で読み込まれる | MIT。含まれる Open JTalk、hts_engine、naist-jdic は Modified BSD | 満たす（声のデータは下記）。Task22 で pyopenjtalk-plus に差し替え、入れない | https://github.com/r9y9/pyopenjtalk/blob/master/LICENSE.md |
| pyopenjtalk-plus（0.4.1.post10） | pyopenjtalk の代わり。同じ `pyopenjtalk` のモジュールを入れる | MIT。同梱の辞書は naist-jdic（Modified BSD）を元に UniDic-CSJ の語を足したもの | 満たす（声のデータは下記） | https://github.com/tsukumijima/pyopenjtalk-plus/blob/master/LICENSE.md |
| jaconv | misaki の日本語の変換 | MIT | 満たす | https://github.com/ikegami-yukino/jaconv/blob/master/LICENSE |
| mojimoji | misaki の日本語の変換 | Apache 2.0 | 満たす | https://github.com/studio-ousia/mojimoji/blob/master/LICENSE |
| SudachiPy（0.7.0） | 読み方生成の形態素解析 | Apache 2.0 | 満たす | https://github.com/WorksApplications/sudachi.rs/blob/develop/LICENSE |
| SudachiDict（`sudachidict_core`） | SudachiPy の辞書 | Apache 2.0。UniDic 由来の部分は BSD-3-Clause | 満たす | https://github.com/WorksApplications/SudachiDict/blob/develop/LEGAL |
| Pillow | 文字入れ | MIT-CMU（HPND 系の MIT 型） | 満たす | https://github.com/python-pillow/Pillow/blob/main/LICENSE |
| BudouX | 文字入れの改行位置 | Apache 2.0 | 満たす | https://github.com/google/budoux/blob/main/LICENSE |
| diffusers | 画像生成 | Apache 2.0 | 満たす | https://github.com/huggingface/diffusers/blob/main/LICENSE |
| transformers | 文章生成、Kokoro の部品（ALBERT） | Apache 2.0 | 満たす | https://github.com/huggingface/transformers/blob/main/LICENSE |
| PyTorch | モデルの実行 | BSD-3-Clause（同梱の部品は Apache 2.0、MIT、BSD-2-Clause、Zlib など） | 満たす | https://github.com/pytorch/pytorch/blob/main/LICENSE |
| FastAPI | 生成サーバー | MIT | 満たす | https://github.com/fastapi/fastapi/blob/master/LICENSE |
| React | 画面 | MIT | 満たす | https://github.com/facebook/react/blob/main/LICENSE |
| React Router（`react-router`、8.5.4） | 画面の切り替え | MIT | 満たす（確認日 2026-12-11） | https://github.com/remix-run/react-router/blob/main/LICENSE.md |
| Electron | デスクトップ版 | MIT | 満たす | https://github.com/electron/electron/blob/main/LICENSE |

## 条件を満たさない部品

### kokoro（PyPI のパッケージ）

kokoro 0.9.4 は、必須の依存に `misaki[en]` を持つ。さらに `kokoro/pipeline.py` の先頭で `from misaki import en, espeak` を実行するので、日本語だけで使っても英語用の部品が読み込まれる。英語用の部品には次のものが含まれる。

| 部品 | ライセンス | 確認したURL |
| --- | --- | --- |
| phonemizer-fork（phonemizer のフォーク） | GPL-3.0 以降 | https://github.com/bootphon/phonemizer/blob/master/LICENSE |
| espeakng-loader | MIT。ただし wheel に espeak-ng の本体（`libespeak-ng.dylib`）を同梱 | https://github.com/thewh1teagle/espeakng-loader/blob/main/LICENSE |
| espeak-ng | GPL-3.0 | https://github.com/espeak-ng/espeak-ng/blob/master/COPYING |
| num2words | LGPL-2.1 | https://github.com/savoirfairelinux/num2words/blob/master/COPYING |

**代わりの候補（採用）**: kokoro のパッケージは依存に入れない。モデルを動かすコード（kokoro 0.9.4 の `model.py`、`modules.py`、`istftnet.py`、`custom_stft.py`、Apache 2.0）を、LICENSE と変更点の記録を付けてアプリに取り込む。読みを音素にする処理は `misaki[ja]` の `misaki.ja.JAG2P` を直接使う。これらのファイルが読み込むのは torch、transformers、huggingface_hub、numpy と misaki の日本語の部品だけで、GPL と LGPL の部品は入らない。

kokoro-onnx（MIT）も検討したが、こちらも phonemizer と espeakng-loader を必須の依存に持つので、代わりにならない。

## 補足

- pyopenjtalk は、HTS の声のデータ `pyopenjtalk/htsvoice/mei_normal.htsvoice`（名古屋工業大学、CC BY 3.0）を同梱している。このアプリはこの声を使わない（Open JTalk の音声合成は呼ばない）が、インストールすると一緒に入る。pyopenjtalk 本体は MIT なので依存として許容し、このデータは使わないものとしてここに記録する。ライセンス: https://github.com/r9y9/pyopenjtalk/blob/master/pyopenjtalk/htsvoice/LICENSE_mei_normal.htsvoice
- pyopenjtalk 0.4.1 は PyPI にソースだけがあり、インストールのときに C++ のビルドが走る。Task22 で、ビルド済みの wheel がある派生版の `pyopenjtalk-plus` に差し替えた（確認日 2026-12-14）。
  - 差し替えの方法: `backend/pyproject.toml` の `[tool.uv] override-dependencies` で pyopenjtalk に決して真にならない条件（`sys_platform == 'never'`）を付けて外し、`models` のグループに `pyopenjtalk-plus` を足す。pyopenjtalk-plus は同じ名前のモジュール `pyopenjtalk` を入れるので、misaki はそのまま読み込める。
  - wheel の有無: pyopenjtalk-plus 0.4.1.post10 は Python 3.12 の wheel が macOS（universal2）、Windows（x64）、Linux（x64、arm64）にある。`pyopenjtalk-prebuilt` は最新の 0.3.0 でもソースだけなので候補から外した。
  - misaki で動くか: misaki 0.9.4 と pyopenjtalk-plus を入れた環境で、`import misaki.ja` と `JAG2P(version='pyopenjtalk')` の変換が動くことを確かめた。このアプリが使う標準の `JAG2P()` は pyopenjtalk を読み込むだけで呼ばない。
  - pyopenjtalk-plus の新しい依存は pydantic、sudachipy、sudachidict_core、typing-extensions で、どれもすでに入っている。
  - pyopenjtalk-plus の wheel にも声のデータ `mei_normal.htsvoice`（CC BY 3.0）が入っている。上の pyopenjtalk と同じく、使わないものとして許容する。
- misaki の日本語の変換は、標準（`JAG2P()`、`version='cutlet'`）では fugashi と UniDic を使う。pyopenjtalk の辞書は、`version='pyopenjtalk'` のときだけ取得される。

## 間接の依存

直接の依存から入る間接の依存を、PyPI と npm の登録情報で確かめた。GPL と LGPL のものはない。

- Python: fastapi、uvicorn、sudachipy、sudachidict_core、pillow、budoux、torch、diffusers、transformers、accelerate、huggingface_hub、misaki[ja]、numpy を `uv pip compile`（Python 3.12、Apple Silicon の Mac）で解決した67個。
- npm: react、react-dom、electron の依存を、npm の登録情報（各パッケージの最新版）でたどった16個。
- npm: react-router 8.5.4 の依存は `@remix-run/route-pattern`（0.22.1）と `cookie-es`（3.1.1）の2個で、どちらも MIT（`frontend/package-lock.json` で確認。確認日 2026-12-11）。

MIT / Apache 2.0 / BSD のほかに入るものは次のとおり。どれも GPL や LGPL ではなく、許容する。

| 部品 | ライセンス | 入る経路 |
| --- | --- | --- |
| certifi | MPL-2.0 | requests、httpx2（huggingface_hub がモデルの取得に使う） |
| tqdm | MPL-2.0 AND MIT | huggingface_hub、unidic |
| typing-extensions | PSF-2.0 | pydantic、torch など |
| regex | Apache-2.0 AND CNRI-Python | transformers、misaki |
| shellingham | ISC | typer（huggingface_hub のコマンド） |
| numpy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | torch、diffusers など |
| graceful-fs（npm） | BlueOak-1.0.0 | electron の取得に使う部品 |

### 画面の開発用の道具

この節の確認日は 2026-12-09。

`frontend/package-lock.json` の devDependencies（Vite、TypeScript、oxlint、Vitest、jsdom、Testing Library など）と、その間接の依存を確かめた。GPL と LGPL のものはない。どれも開発、テスト、ビルドのときだけ使い、配布物には入らない。

Storybook（`storybook`、`@storybook/react-vite`、どちらも 11.0.4、MIT）を足した。部品の見た目を確かめるためだけに使い、配布物には入らない。これで増えた間接の依存は78個で、`tslib`（0BSD）のほかはすべて MIT（`frontend/package-lock.json` で確認。確認日 2026-12-11）。

画面のスタイルを SCSS の CSS Modules で書くため、`sass`（1.109.0、MIT）と、CSS Modules の型を作る `happy-css-modules`（5.0.2、MIT）を足した。どちらも開発とビルドのときだけ使い、配布物には入らない。これで増えたパッケージは60個（直接の依存が2個、間接の依存が58個）。内訳は MIT が52個、ISC が5個（`common-path-prefix`、`icss-utils`、`postcss-modules-extract-imports`、`postcss-modules-scope`、`postcss-modules-values`）、BSD-3-Clause が1個（`source-map`）、BlueOak-1.0.0 が1個（`graceful-fs`）、CC0-1.0 が1個（`string-hash`）（`frontend/package-lock.json` で確認。確認日 2026-12-11）。

MIT / Apache 2.0 / BSD のほかに入るものは次のとおり。どれも GPL や LGPL ではなく、許容する。

| 部品 | ライセンス | 入る経路 |
| --- | --- | --- |
| lightningcss（と OS ごとの `lightningcss-*`） | MPL-2.0 | vite（CSS の変換） |
| graceful-fs | BlueOak-1.0.0 | happy-css-modules（enhanced-resolve） |
| lru-cache | BlueOak-1.0.0 | jsdom |
| picocolors | ISC | vite（postcss）、@testing-library/dom |
| saxes | ISC | jsdom |
| icss-utils、postcss-modules-extract-imports、postcss-modules-scope、postcss-modules-values | ISC | happy-css-modules（postcss-modules） |
| common-path-prefix | ISC | happy-css-modules（@file-cache/core） |
| string-hash | CC0-1.0 | happy-css-modules（postcss-modules） |
| tslib | 0BSD | WebAssembly 版の部品（`@oxc-resolver/binding-wasm32-wasi` など）の任意の依存 |

### デスクトップの開発用の道具

この節の確認日は 2026-12-15。

dmg と exe を作るために `electron-builder`（26.18.0、MIT。`desktop/node_modules/electron-builder` の `package.json` と `LICENSE` で確認）を `desktop/package.json` の devDependencies に足した。ビルドのときだけ使い、配布物には入らない（アプリの `app.asar` に入るのは `out/`、`build/icon.png`、`package.json` だけで、`node_modules` は入らない。実際のビルド結果で確認）。

これで増えたパッケージは267個（直接の依存が1個、間接の依存が266個）。`desktop/package-lock.json` と各パッケージの `package.json` の `license` を機械的に集めて確かめた。GPL と LGPL のものはない（`desktop/package-lock.json` 全体でも0個）。内訳は MIT が201個、ISC が33個、BSD-3-Clause が9個、BlueOak-1.0.0 が8個、BSD-2-Clause が5個、Apache-2.0 が5個、そのほかが6個。

MIT / Apache 2.0 / BSD のほかに入るものは次のとおり。どれも GPL や LGPL ではなく、許容する。

| 部品 | ライセンス | 入る経路 |
| --- | --- | --- |
| minimatch、semver、glob、which、yargs-parser など33個 | ISC | electron-builder と @electron/rebuild など |
| tar、minipass、chownr、sax、minimatch（10.x）、isexe、yallist | BlueOak-1.0.0 | electron-builder（app-builder-lib、@electron/rebuild など） |
| argparse | Python-2.0 | app-builder-lib（js-yaml） |
| sanitize-filename | WTFPL OR ISC（ISC を選ぶ） | builder-util |
| truncate-utf8-bytes | WTFPL | sanitize-filename |
| utf8-byte-length | WTFPL OR MIT（MIT を選ぶ） | truncate-utf8-bytes |
| type-fest | MIT OR CC0-1.0 | app-builder-lib（@electron/get、global-agent、serialize-error） |
| tslib | 0BSD | app-builder-lib（@peculiar/webcrypto、asn1js、pkijs） |

## 配布物に入る部品

dmg / exe には、画面、Electron、起動の仕組み、uv の本体を入れる。Python の本体、Python の部品、モデルは、初回起動のときに利用者の PC が取得する。

| 部品 | ライセンス | 判定 | 確認したURL |
| --- | --- | --- | --- |
| uv（同梱する実行ファイル） | Apache 2.0 または MIT（選べる） | 満たす | https://github.com/astral-sh/uv/blob/main/LICENSE-APACHE 、https://github.com/astral-sh/uv/blob/main/LICENSE-MIT |
| Python の本体（uv が取得する python-build-standalone） | ビルドの仕組みは MPL-2.0。中身の CPython は PSF-2.0、同梱のライブラリはそれぞれのライセンスで、配布物に全文が入っている。GPL の readline の代わりに libedit を使い、GPL の GDBM（`_gdbm`）は外してある（2023年以降の版） | 許容する（GPL なし） | https://github.com/astral-sh/python-build-standalone/blob/main/LICENSE 、https://github.com/astral-sh/python-build-standalone/blob/main/docs/running.rst |
| Electron 本体 | MIT | 満たす | https://github.com/electron/electron/blob/main/LICENSE |
| Electron に入る Chromium の部品 | BSD-3-Clause を中心に多数。一覧は Electron の配布物に入っている `LICENSES.chromium.html` | 許容する | https://github.com/electron/electron/releases |
| Electron に入る FFmpeg（`libffmpeg.dylib`、Windows は `ffmpeg.dll`） | LGPL-2.1 を含む（Chromium の FFmpeg のライセンスは bsd-2-clause、bsd-3-clause、isc、lgpl-2.1、mit） | 例外として許容する（下記の条件を守る） | https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/refs/heads/master/README.chromium |

Electron 45.6.1 で、FFmpeg が別のファイル（`libffmpeg.dylib`）になっていることを確かめた（リリースの `ffmpeg-v45.6.1-darwin-arm64.zip` の中身がこのファイル1つ）。Electron を使う限り FFmpeg は外せないので、例外として許容する。LGPL-2.1 の条件として、次の3つを守る。

- `libffmpeg.dylib`（Windows は `ffmpeg.dll`）を別のファイルのまま入れ、利用者が差し替えられる形にする。Electron の配布物はこの形なので、そのまま使う。
- LGPL-2.1 の全文を付ける。
- FFmpeg のソースの場所を書く。Electron が使う FFmpeg のソースは Chromium のリポジトリ（https://chromium.googlesource.com/chromium/third_party/ffmpeg/）で公開されている。

## 配布物に付けるライセンス表記

それぞれのライセンスは、配るときに次のものを付けることを求める。

| 対象 | 付けるもの |
| --- | --- |
| アプリ自体（MIT） | リポジトリの `LICENSE` |
| 取り込む kokoro の4ファイル（Apache 2.0） | Apache 2.0 の全文、元の著作権表示、変更したことの記録（Task12 の `backend/ehon/vendor/kokoro/LICENSE` と `README.md`） |
| フォント（SIL OFL 1.1） | `OFL.txt`（Task11 の `backend/ehon/assets/fonts/OFL.txt`）。フォントだけを単体で売らない |
| uv（Apache 2.0 または MIT） | どちらかの全文と著作権表示 |
| Electron と Chromium の部品、FFmpeg | Electron の配布物にある `LICENSE`（Electron）と `LICENSES.chromium.html`。FFmpeg は別ファイルのまま入れ、LGPL-2.1 の全文とソースの場所を付ける |
| 画面の npm の部品（React など、MIT など） | 各部品の著作権表示とライセンス文。ビルドで1つのファイルにまとめる |

Python の部品とモデルは、利用者の PC が PyPI と Hugging Face から直接取得し、こちらからは配らない。そのため、配布物にこれらのライセンス文を入れる義務はない。

## フォント

| フォント | ライセンス | 判定 | 確認したURL |
| --- | --- | --- | --- |
| M PLUS Rounded 1c | SIL OFL 1.1 | 採用する | https://github.com/coz-m/MPLUS_FONTS/blob/master/OFL.txt 、https://github.com/google/fonts/tree/main/ofl/mplusrounded1c |
| Noto Sans JP | SIL OFL 1.1 | 採用しない（丸ゴシックではない） | https://github.com/google/fonts/blob/main/ofl/notosansjp/OFL.txt |

同梱するのは M PLUS Rounded 1c の2つ。本文は `MPLUSRounded1c-Bold.ttf`、ふりがなは `MPLUSRounded1c-Regular.ttf` で描く。Google Fonts のリポジトリ（`ofl/mplusrounded1c/`）から取得し、OFL の全文を `OFL.txt` としてフォントと同じフォルダに置く。

## 結論

- 画像（FLUX.2 klein 4B）、文章（Qwen3 4B Instruct 2507）、音声（Kokoro-82M）の3つのモデルは、どれも Apache 2.0 で条件を満たす。
- kokoro のパッケージは、GPL-3.0（phonemizer-fork、espeak-ng）と LGPL-2.1（num2words）を必ず読み込むので使わない。モデルを動かすコードを取り込み、読みは `misaki[ja]` を直接使う。
- そのほかの部品は条件を満たす。
- Electron は FFmpeg（LGPL-2.1 を含む）を別のファイルとして同梱する。外せないので、別のファイルのまま入れ、ライセンス文とソースの場所を付けることで許容する。
- フォントは M PLUS Rounded 1c（SIL OFL 1.1）の Bold と Regular を同梱する。

## 設計書への反映

- 音声合成（Task12）: kokoro のパッケージを依存に入れず、モデルを動かすコードを取り込む。依存は `misaki[ja]`。
- 形態素解析、ふりがな（Task06）: SudachiPy と `sudachidict_core` は Apache 2.0 で、変更なし。
- 文字入れ（Task11）: 同梱するフォントは M PLUS Rounded 1c の Bold（本文）と Regular（ふりがな）。
- README（Task25）: 「ライセンス」の主要な部品の一覧は、この文書の「判定」の表から作る。
- Issue への反映（実施済み）: Task12（kokoro のパッケージを使わず4ファイルを `backend/ehon/vendor/kokoro/` に取り込む、合成の手順、依存に Spike05 を追加、受け入れ条件を追加）、Task11（フォントのファイルと `OFL.txt`）、Task25（選定理由の表に Kokoro のコードの取り込みとフォントの行を追加）、Task22（pyopenjtalk をビルドなしで入れる方法を決めることを追加、依存に Spike05 を追加）。`docs/issues.md` の Task12 と Task22 の依存に Spike05 を追加。
