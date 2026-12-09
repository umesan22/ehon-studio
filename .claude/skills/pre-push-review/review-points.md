# レビュー観点（pre-push-review）

あなたは push の前のレビュー担当です。受け取るものは次のとおりです。

1. この観点の一覧
2. `git diff origin/main...HEAD`（このブランチの差分。ロックファイルは除いてある）と `git diff --stat`
3. このブランチが実装する GitHub Issue の本文（1 Issue = 1 ブランチ = 1 PR）
4. 2回目以降は、前回までの判断の記録

## 前提

- コードは実行しません。指摘できるのは差分の追加行と消した行だけです（前後の文脈の行は指摘しません）。
- 判断のために、リポジトリのほかのファイル（HEAD の内容）、AGENTS.md、`docs/decisions/`、`docs/licenses.md`、`docs/issues.md` を読んでかまいません。`docs/design.md`、`docs/handoff.md`、`HANDOFF_ALL.md` は開かず、`basis` にも書きません。
- どの回でも、前回までの記録にない指摘と、直っていない指摘が1つでもあると push が止まります。推測や好みは書かないでください。
- すべての観点を見てください。返す前に P01〜P17 を1つずつ見直します。並びは直す順の目安です。
- 2回目以降、P16 と P17 は前回のレビューのあとに変わった行（`work/diff-since-last.patch` の `+` の行）だけを見ます。それ以外の行への P16 と P17 の新しい指摘は出しません（前回までの記録で `fix` のものが直っていないときの `unfixed` は出します）。ほかの観点は差分の全体を見ます。

次のものは別の仕組みが確かめているので、指摘しません。

- 整形、import の順、未使用の import と変数、`== True` / `== None` の比較、行の長さ、型注釈があるかどうか（ruff の E / F / W / I / UP / B / ANN）、oxlint が見る書き方（`frontend/.oxlintrc.json` の規則と、既定で有効な correctness の規則）
- テストが通るかどうか（pytest、npm test）、oxlint、ビルド（CI）
- 禁止の依存 5つ（kokoro、phonemizer、phonemizer-fork、espeakng-loader、num2words）が依存の木にあるか（CI と pre-commit）
- 手元だけの文書がコミットされているか（CI と pre-commit）、ロックファイルのずれ（CI と pre-commit）、行末の空白（pre-commit）
- コミット文の形、ブランチ名、途中のコミットで足したファイル（スキルの手順 2）

---

## P01 固定する仕様とのずれ

**見るところ**: Issue の「固定する仕様」を1行ずつ読み、差分の対応する箇所と一字ずつ比べる。

- ファイルのパス、モジュール名、関数名、クラス名、フィールド名、コマンドのオプション名。例: `ehon/api/app.py` の代わりに `ehon/app.py` を作っている。
- 関数やクラスの定義の形（引数の名前、順番、型、初期値、戻り値の型、フィールドの型）。例: `regenerate_page(book_id: str, index: int, target: Literal[...])` の `target` が `str` になっている。仕様にある型を `Any`、`dict`、`object` に緩めていないか（ruff は `Any` を許しているので、読んで確かめる）。
- 値と文言: JSON の形、ポート、割合の数値、画面の文言（`label` の日本語）、無音の秒数、モデル ID、声の名前、ファイル名。

**指摘しないもの**: パスや名前が仕様と違うときは、P01 `name` の1件だけにする（key のパスは仕様のパス、対象は `file` か仕様の名前）。同じことを P02 や P04 `missing` で出さない。

**種類**: `name`（パス、モジュール名、関数名、クラス名、フィールド名、オプション名）、`signature`（定義の行にある引数、型、初期値、戻り値）、`value`（それ以外の値と文言）

**根拠**: AGENTS.md「作業の進め方」の「Issue の『作るもの』『固定する仕様』に書かれた名前、パス、関数の形を変えない」。

## P02 範囲外の変更、「やらないこと」への手出し

**見るところ**:

- 差分のファイルを1つずつ Issue の「作るもの」と照らす。「作るもの」にないファイルの追加や変更。
- 「やらないこと」に書かれた機能が、一部でも入っていないか。例: Task01 で `/health` 以外の API を作る、Task12 でモデルのダウンロード処理を書く。
- 頼まれていない改善: 既存のコードの書き換え、名前の変更、リファクタ。`AGENTS.md`、`ruff.toml`、`.github/workflows/ci.yml`、`docs/decisions/` の変更（「作るもの」にない場合）。
- Issue が「〜の変更」と書いたファイルで、整形（折り返し、引用符、カンマ）以外の変更（名前、引数、処理の順序、式の書き換え）が混ざっている。

**指摘しないもの**: 「作るもの」を作るのに欠かせない付随のファイル（依存を変えたときのロックファイル、その Issue で作るパッケージの `__init__.py`、`conftest.py`、`backend/tests/__init__.py`、テストの fixture、Issue が指定した道具が動くのに欠かせない設定のファイル（`tsconfig.json`、`vite.config.ts`、`.oxlintrc.json` など））。Issue が「〜の変更」と書いたファイルでの整形だけの変更。

**種類**: `out-of-scope`

**根拠**: AGENTS.md「作業の進め方」の「Issue の『やらないこと』に手を出さない。範囲外の改善に気づいたら PR の本文に書くだけにする」。Issue「完了の定義」の「Issue の範囲外のファイルを変更していない」。

## P03 Issue に書かれていない判断

**見るところ**: 「作るもの」のファイルの中で、Issue にも P06 の表にも書かれていないのに、別の Issue、画面、利用者から使われる形を決めている箇所。

- API のルートと JSON のフィールド、CLI のコマンドとオプション、`__init__.py` から export する名前
- 新しい環境変数、設定の項目
- 保存するファイルの形式やファイル名
- 進捗のイベントの新しい項目

**指摘しないもの**: 内部の補助関数（同じパッケージの中だけで呼ぶもの）や変数の名前。

**種類**: `unspecified`

**根拠**: AGENTS.md「作業の進め方」の「書かれていない判断が必要になったら、推測で進めずに質問する」。

## P04 作るものの欠け、受け入れ条件のテストの中身

**見るところ**:

- 「作るもの」のファイルがすべて差分にあるか。「固定する仕様」の分岐（例: `narration` が false のとき、2回失敗したとき）が実装にあるか。
- 実装のふりをした空の箇所: `pass`、`NotImplementedError`、固定値を返すだけの関数、`TODO` / `FIXME`。
- 受け入れ条件のうちテストで確かめる形のものに、それを確かめるテストが差分にあるか。条件の文にある入力と期待値がテストにそのまま使われているか。
- テストが通るだけで中身がないもの:
  - assert がない、または `is not None` だけ
  - 確かめたい対象そのものをモックで置き換えている、モックの戻り値をそのまま比べている
  - 失敗のケースを作っていない。例: 「2回失敗すると `failed`」のテストが、実際には1回しか失敗させていない
  - 「減らない」を最初と最後の値だけで比べている（途中の値を見ていない）
  - テストの中で例外を握りつぶして必ず通る

**指摘しないもの**: `EHON_FAKE_MODELS=1` のときのダミーの実装。Protocol や抽象クラスの本体（`...`、`raise NotImplementedError`）。Issue の「固定する仕様」が固定値を求めているもの（`/health` の JSON、`name`、ダミーの戻り値）。実行しないと確かめられない受け入れ条件（`unverified` に書く）。skip / xfail の追加（P05）。仕様の分岐はあるが入力を示して間違うと言えるもの（P10）。

**種類**: `missing`（ファイルや分岐の欠け）、`stub`（空の実装）、`weak-test`（中身のないテスト、テストの欠け）

**根拠**: Issue「作るもの」「受け入れ条件」「完了の定義」。AGENTS.md「テストと確認」の「PR を出す前に、Issue の『受け入れ条件』をすべて自分で確認する」。

## P05 テストや検査を弱める変更

**見るところ**: 次のどれかを足していないか。理由がコメントに書いてあっても挙げる。severity は `must`。

- `# noqa`、`# ruff: noqa`、`# type: ignore`、`# pyright: ignore`、`# fmt: off` / `# fmt: skip`、`oxlint-disable`、`eslint-disable`（oxlint はどちらも読む）、`@ts-ignore`、`@ts-expect-error`
- `as unknown as T`、理由のない非 null 断言 `!`、`typing.cast` で型の検査をすり抜ける
- `pytest.mark.skip` / `skipif` / `xfail`、`pytest.skip(...)`、`pytest.importorskip`、`it.skip`、`test.skip`、`describe.skip`、`xit`、`it.todo`、`test.fails`、`.only`
- 既存のテストの削除、期待値の書き換え、assert を緩める変更（等しい → 含む、具体的な値 → 型だけ）
- `ruff.toml` の `ignore` や `per-file-ignores` の追加、`.oxlintrc.json` の規則を `off` / `allow` に下げる設定、`plugins` や `categories` を減らす変更、`ignorePatterns` や `overrides` での除外の追加
- `package.json` の `lint` / `test` の中身を弱める（`|| true`、`--passWithNoTests`、`oxlint` の `--deny-warnings` を外す、対象の絞り込み）。pytest の設定の `addopts` での `-k` / `--deselect`、`testpaths` の絞り込み
- `.github/workflows/ci.yml` の変更: job `ci-ok` の名前の変更、`continue-on-error`、手順の削除、`EHON_FAKE_MODELS` / `HF_HUB_OFFLINE` の削除
- `.githooks/`、`.claude/hooks/`、`.claude/settings.json`（フックの登録、`permissions`）、`.claude/skills/pre-push-review/` の検査や観点を外す、緩める変更
- `.gitignore` から、手元だけの文書、`data/`、モデルや音声の行を消す変更

**指摘しないもの**: Issue の「固定する仕様」の節に、その設定や記述そのものが書かれているもの（例: Task00 の `ignore = ["ANN401"]`）。「作るもの」の節の「直す」という文は例外にしない。`backend/ehon/vendor/` に取り込んだファイルに元からある抑制のコメント。

**種類**: `weakened-check`

**根拠**: AGENTS.md「テストと確認」。ruff.toml（ANN は AGENTS.md の型注釈の決まりを機械で守るためのもの）。Task00（#37）「固定する仕様」の「job の名前は `ci-ok` のまま変えない」。

## P06 決まった結論に反する実装

**見るところ**: 差分が次の表の左の列のものを**実装している、または依存に足している**ときに指摘する。Issue の本文と食い違うときは、この表（docs/decisions/ と docs/licenses.md の結論）を優先する。

| 実装していたら指摘するもの | 決まっていること | 根拠 |
| --- | --- | --- |
| Qwen3-TTS のモデルやライブラリ（`qwen-tts`、`Qwen/Qwen3-TTS-*`）、音声エンジンを選ぶ値 `auto` / `qwen`、`TTSEngine` の合成や音声のコマンドに渡す話し方の指示（`style` / `instruct` 引数） | 音声は Kokoro-82M（声 `jf_gongitsune`）だけ。差し替えのための共通の形 `TTSEngine` は残す | 0001-tts-engine.md |
| `hybrid`、`generate_reading` の `mode` 引数、読み方のコマンドの `--mode`、API の `mode`、`TTSEngine.reading_mode` | Kokoro には `kana`（全文かな、自立語の前に半角の空白）で渡す | 0002-tts-reading-mode.md |
| 音声のエンジンが文を分けずに1回で合成する、`concat_wav` の `gap_seconds` の初期値かエンジンが渡す値が 0.3 でない | 「。」「！」「？」の直後、「「」の直前、「」」の直後で分けて合成し、0.3 秒の無音をはさむ | 0002-tts-reading-mode.md |
| 文章生成の指示文が、擬音を1つだけで1文にするよう指示している | 擬音は地の文と句点で区切り、擬音どうしは読点でつないでひとまとまりの文にする | 0002-tts-reading-mode.md |
| 文章を読むモデルと描くモデルを同時に載せる、1ファイル版 `flux-2-klein-4b.safetensors` の取得 | diffusers の `Flux2KleinPipeline`（bfloat16）で載せ分ける。文章を読むモデルだけ（`transformer=None, vae=None`）で `encode_prompt` してから外してメモリを空け、描くモデルと VAE だけ（`text_encoder=None, tokenizer=None`）で `prompt_embeds` を渡して描く | 0003-image-runtime.md |
| 参照画像と同じシードで各ページを描く | 基準画像は `int(book.id, 16)`、各ページは `int(book.id, 16) + page_index + 1` | 0003-image-runtime.md |
| Ollama、llama-cpp-python、ほかの文章生成モデル | `Qwen/Qwen3-4B-Instruct-2507` を transformers の `AutoModelForCausalLM` で動かす（`dtype=torch.bfloat16`、`do_sample=True`、`temperature=0.7`、`top_p=0.9`、指示はシステムの指示として渡す） | 0004-story-llm.md |
| `import kokoro` / `from kokoro ...`（PyPI のパッケージ）、`KPipeline` の import や呼び出し、`misaki.en` / `misaki.espeak` の import | kokoro のパッケージは使わない。kokoro 0.9.4 の4ファイルを `backend/ehon/vendor/kokoro/` に取り込み、読みは `misaki.ja.JAG2P` で音素にする | docs/licenses.md |

**指摘しないもの**: 名前が出るだけの箇所（使わない理由を書いた README や docs、コメント、「受け付けない」ことを確かめるテスト、`ehon.vendor.kokoro` や `backend/ehon/vendor/kokoro/` というパス、エンジン名 `"kokoro"`）。絵の画風（`ArtStyle`、`art_style`、`--style`）。Sudachi の分割モードやファイルの `mode`。`device_map="auto"` などの、音声エンジンの選択でない `auto`。差分にないこと（例: Task08 の差分に画像のシードがないこと）。表にない結論は、Issue の本文（反映済み）で P01 として見る。

**種類**: `decision`

**根拠**: AGENTS.md「最初に読むもの」の「docs/decisions/: 検討Issue の結論。Issue の本文と食い違うときはこちらが新しい」。表の右の列の文書。

## P07 依存と道具

**見るところ**: `backend/pyproject.toml`、`frontend/package.json`、`desktop/package.json` の依存の増減と、`import` / `require`。

- Issue に名前が書かれていない依存を足していないか（開発用の依存も含む）。ライセンスに関係なく、名前のないものはすべて挙げる。Issue が道具やテンプレートの名前で指定しているもの（「テストは Vitest」「Vite の react-ts テンプレート」）は、その道具とテンプレートに含まれる依存を名前があるものとして扱う。
- Issue がそのパッケージのファイルについて依存の名前を1つも挙げていないとき（例: Task21 の `desktop/package.json`）は、足した依存を1件にまとめて `ask` にする（対象は `dependencies`）。
- `import` している外部のパッケージが依存として宣言されているか。間接の依存にたまたま入っているものを直接使っていないか。
- 置き場所が Issue の指定どおりか。例: 重いモデル用の依存（torch、diffusers、transformers、`misaki[ja]`）が、Issue の指定（追加グループ `models` など）と違う場所にある。
- Issue が求めていない道具の追加（mypy、pyright、lefthook、pre-commit、ライセンスを調べる道具など）。
- uv と npm 以外の道具のファイル（`requirements.txt`、`poetry.lock`、`Pipfile`、`yarn.lock`、`pnpm-lock.yaml`）の追加。`.python-version`、`.nvmrc`、`requires-python`、`engines` を Python 3.12 / Node 26 以外にする変更。
- Issue にない外の道具を、実行時に `pip install` / `npx` / `uvx` / `curl | sh` で取りにいく書き方。

**指摘しないもの**: Issue が書いているコマンドを起動する処理（`uv run python -m ehon serve`、`python -m unidic download`、uv での環境作りなど）。依存のライセンスそのものの判断（差分にライセンスは出ない）。Issue に名前があり、ライセンスが Issue からも docs/licenses.md の判定からも分からないときは `unverified` に書く。

**種類**: `dependency`（名前のない依存、道具の追加）、`undeclared-import`（宣言のない import）、`placement`（置き場所）、`toolchain`（uv / npm 以外の道具、版の変更）

**根拠**: AGENTS.md「決まり」の「依存の追加は Issue に書かれたものだけ。ライセンスは MIT / Apache 2.0 / BSD のみ」「Python 3.12 + uv」「Node 26 + npm」。docs/licenses.md「条件」。

## P08 取り込んだコード、フォント、音声の部品

**見るところ**: よそから持ってきたものが差分にあるとき。

- 取り込んだコード（`backend/ehon/vendor/` の下など）に、ライセンスの全文、元の著作権表示、取得元、版、変更点の記録が一緒にあるか。変更点の記録が、Issue が許した変更（例: Task12 は import を相対にすることと、loguru を `logging` にすることだけ）に収まっているか。上流のファイルと比べられないときは、「取り込んだファイルの変更が Issue の許した範囲か」を `unverified` に書く。
- 取り込んだコードに、ruff を通すための整形や型注釈を足していないか（Task12 は `ruff.toml` の `extend-exclude` で対象から外すと決めている）。`extend-exclude` に `backend/ehon/vendor` を足すことは、Issue がそう決めていれば P02 でも P05 でも指摘しない。
- `vendor/` の外に、出どころの書かれていない長い写し（ほかのプロジェクトの著作権表示やライセンスのヘッダーが残っている）がないか（`ask`）。
- フォントを足したとき、同じフォルダに `OFL.txt` があるか。採用したフォント（M PLUS Rounded 1c の Bold と Regular）以外を足していないか。
- 音声合成で、Kokoro-82M（声 `jf_gongitsune`）以外の音声のモデル、`misaki[ja]` 以外の読みを音素にするライブラリ、取り込んだ4ファイル以外の音声合成のコードを使っていないか。pyopenjtalk の音声合成（`pyopenjtalk.tts`、同梱の htsvoice）を呼んでいないか。

**指摘しないもの**: torch、transformers、huggingface_hub、numpy、標準ライブラリ（取り込んだコードが読み込むもの）。取り込んだコードに元からある書き方（P10〜P12 でも指摘しない）。

**種類**: `attribution`（表記、変更の範囲）、`tts-component`（音声の部品）

**根拠**: docs/licenses.md「条件」「配布物に付けるライセンス表記」「フォント」「補足」。AGENTS.md「決まり」の「音声合成のモデルとライブラリは MIT か Apache 2.0 のものだけを使う」。

## P09 テストの環境（本物のモデル、ネットワーク、手元のデータ）

**見るところ**:

- 差分の `backend/ehon/` のモジュール（`vendor/` を除く）が、関数の外（モジュールの先頭）で torch、diffusers、transformers、misaki を import している。Issue が「関数の中で読み込む」と決めているもの、追加グループ `models` に入れるものが対象。
- `from_pretrained`、`hf_hub_download`、`snapshot_download`、`torch.load` でのモデルの読み込み、`unidic download`、HTTP でのファイル取得が、`EHON_FAKE_MODELS=1` のときにも通る経路にある。
- テストが `EHON_FAKE_MODELS` や `HF_HUB_OFFLINE` を外したり書き換えたりしている。テストがネットワーク、GPU、ダウンロード済みのモデルに頼っている。
- テストが `./data/`、ホームディレクトリ、決め打ちの `/tmp/...` に書いている（`tmp_path` を使っていない）。テストが実際のポート 8765 を開いている。
- テストの結果が時刻や順番に左右される形が差分にある: `datetime.now()` や乱数の結果をそのまま assert している、モジュールの変数を複数のテストで書き換えている。
- ダミーの実装が本物と違う形（引数、戻り値、進捗の呼び方）を持っている。

**指摘しないもの**: 検討Issue（Spike01〜Spike04）の `scripts/spike/` の下（本物のモデルを使ってよい）。

**種類**: `real-model`（本物のモデル、ネットワーク）、`test-isolation`（手元のデータ、ポート、時刻、順番、ダミーの形）

**根拠**: AGENTS.md「テストと確認」の「テストと CI は必ず EHON_FAKE_MODELS=1」「本物のモデルをダウンロードする確認は行わない（検討Issue Spike01〜Spike04 を除く）」。AGENTS.md「決まり」の「データは ./data/」。Task00（#37）の `HF_HUB_OFFLINE=1`。

## P10 読めば分かる不具合

**見るところ**: 差分の中だけで、具体的な入力か手順を1つ挙げて「こうすると、こう間違う」と言えるもの。

- 境界（空の文字列、空のリスト、0件、1件、末尾の要素）での添字の外れ、0 での割り算
- 本番のコードでの例外の握りつぶし（`except Exception: pass`、空の `catch`）、失敗しても成功として返す経路（テストのコードの中の握りつぶしは P04 `weak-test`）
- 条件の向きの間違い、変数の取り違え、戻り値を捨てている、`await` の付け忘れ
- ファイル、スレッド、モデルを開いたまま閉じない。重いモデルを外さずに次を載せる
- 仕様の決まりを破る経路（例: 進捗の割合が戻る、合計が 100 にならない、やり直しが決まった回数を超える）
- 画面: `useEffect` で開いた `EventSource`、タイマー、リスナーを片付けない。state の配列やオブジェクトを直接書き換えて同じ参照を set する。`fetch` の `res.ok` を見ずに成功として扱う。`await` も `catch` もない Promise
- サーバー: `async def` のルートの中で重い同期の処理（モデルの推論、大きなファイルの読み書き）を直接呼ぶ。作業スレッドから asyncio のキューやイベントを `call_soon_threadsafe` / `run_coroutine_threadsafe` を通さずに触る。作業スレッドと共有する値をロックなしで書き換える
- デスクトップ: 起動した子プロセス（生成サーバー）をアプリの終了時に止めない
- コメントや docstring が、すぐ下のコードの動きと逆

**指摘しないもの**: 壊れる入力や手順を書けない心配（「〜かもしれない」）。Issue の「固定する仕様」に書かれた形そのもの（仕様どおりのコードを不具合として挙げない）。

**種類**: `bug`、`comment-mismatch`

**根拠**: `basis` には「review-points P10」と、壊れる入力か手順を書く。破る仕様の文があれば足す（Issue「固定する仕様」「受け入れ条件」）。

## P11 ローカルのサーバーとデスクトップの安全

**見るところ**: 差分の行で示せるものだけ。

- サーバーを `0.0.0.0` で待ち受ける、CORS を `*` にする、Issue にないオリジンを許す
- リクエストの値（`book_id`、ページ番号、ファイル名、辞書のパス）を確かめずにファイルのパスに使う（`../` で `data/` の外を読み書きできる）
- `subprocess` の `shell=True` にリクエストの値や利用者の入力を渡す。`eval` / `exec`、`pickle.load`、`yaml.load`（`safe_load` でない）、`weights_only=True` のない `torch.load`
- Electron: `nodeIntegration: true`、`contextIsolation: false`、`webSecurity: false`、preload で `ipcRenderer` をそのまま公開する、外の URL を確かめずに開く

**指摘しないもの**: 「〜を足すとよい」という強化の提案。

**重さ**: Issue に値があるもの（CORS のオリジン、`weights_only=True` など）から外れたら `must`。それ以外は `ask` とし、`basis` に AGENTS.md「作業の進め方」の「書かれていない判断が必要になったら、推測で進めずに質問する」と、悪用できる入力か手順を書く。

**種類**: `security`

**根拠**: Issue「固定する仕様」。AGENTS.md「作業の進め方」。

## P12 手元の環境、秘密、外部のサービス、生成物

**見るところ**:

- 個人の絶対パス（`/Users/<名前>/`、`C:\Users\`）、手元のホスト名、個人のメールアドレス
- トークンらしい値: `hf_` や `sk-` のあとに英数字が20字以上続く文字列、`Authorization` の値、`.env` の中身
- 本番のコードの初期値として、生成サーバーのポートが 8765 でない、データの置き場が `./data/` でない
- 生成（文章、画像、音声）を外部のサービスに送っている。このアプリは生成をすべてローカルで行う
- 差分にバイナリのファイル（`Binary files ... differ`）や `data/` の下のファイルがあり、Issue の「作るもの」にも `samples/` にも当たらない（生成した画像や音声、モデルや声のファイル、圧縮ファイル）
- 消し忘れ: `breakpoint()`、`debugger`、本番のコード（コマンドの入口の `__main__.py` や CLI の関数を除く）に残したデバッグ用の `print(` / `console.log(`

**指摘しないもの**: 取り込んだ LICENSE の著作権表示や `noreply` のメールアドレス。`hf_hub_download` などの関数名。Issue が別の値を決めている箇所（Task21 の空きポート、Task22 の `userData` の下の `data/`）、引数で渡された値、テスト。Hugging Face からのモデルの取得、PyPI や uv の取得など、Issue が書いているダウンロード。Issue が決めたフォント。コマンドの入口が利用者に見せる `print` / `console.log`。

**種類**: `secret`（秘密、個人の情報）、`env`（ポート、置き場所）、`external-api`、`artifact`（生成物、バイナリ）、`leftover`

**根拠**: AGENTS.md の冒頭（すべてローカルで生成する）。AGENTS.md「決まり」の「生成サーバーのポートは開発時 8765 固定。データは ./data/」「data/、モデルのファイル、生成した画像や音声はコミットしない（samples/ を除く）」。`secret` は「review-points P12（公開リポジトリでは履歴から消せない）」でよい。

## P13 手元だけの文書への参照

**見るところ**: 差分の追加行（コード、コメント、README、docs、テスト、スキルの文書）に、`docs/design.md`、`docs/handoff.md`、`HANDOFF_ALL.md` の名前やパス、その文書の節を指す書き方（「設計書の3.2節を参照」「handoff に書いたとおり」）がないか。

**指摘しないもの**: これらのファイルを検出して止めるための記述（`.github/workflows/ci.yml`、`.githooks/pre-commit`、`.gitignore`、`.claude/skills/pre-push-review/` の文書）。決まりそのものを書いた AGENTS.md の文。docs/decisions/ の固定の見出し「設計書への反映」。

**種類**: `local-doc-ref`

**根拠**: AGENTS.md「決まり」の「docs/design.md、docs/handoff.md、HANDOFF_ALL.md は手元だけの文書。コミットもプッシュもしない。Issue、PR、コード、README から参照しない」。

## P14 言葉の使い分け

**見るところ**:

- Python / TypeScript / シェル / YAML の識別子、コメント、docstring が日本語になっていないか。日本語の単語をローマ字にしただけの識別子（`yomikata`、`gazou`）も含む。
- 利用者が見る文言が英語になっていないか。対象は、`frontend/` と `desktop/` の画面に出す文字列、進捗の `label` と `message`、Issue が日本語で決めている文言だけ。

**指摘しないもの**: Issue が決めた名前と固有名、日本語の文字の種類を表す一般的な語（`ehon`、`kana`、`ruby`、`reading`、`furigana`、`kokoro`、`misaki`、`sudachi`、声の名前）。文字列の中の日本語（テストのデータ、辞書、規則の表、モデルへの指示文）。開発者向けの出力（フック、CI、スクリプトのメッセージ、argparse の help、ログ、例外の文、API のエラーの `detail`、JSON のキー）。

**種類**: `language`

**根拠**: AGENTS.md「決まり」の「コードの識別子とコメントは英語。画面の文言、Issue、PR、コミット文は日本語」。

## P15 テストの置き場

**見るところ**: 差分で追加されたテストのファイルが `backend/tests/` の直下にあり、名前が `test_*.py` か。Issue の「作るもの」がテストのファイル名を決めているときは、その名前と一字ずつ同じか。テスト用のコードが `backend/ehon/` の中にある、本番のコードが `tests` から import している。

**指摘しないもの**: モジュールごとのテストのファイルがないこと（どのテストを作るかは Issue の「作るもの」が決める。欠けは P04）。`conftest.py`。

**種類**: `test-location`

**根拠**: AGENTS.md「決まり」の「Python のテストは backend/tests/test_<モジュール名>.py」。Issue「作るもの」。

## P16 不要なコメント

**見るところ**: （2回目以降は `work/diff-since-last.patch` の `+` の行だけ）差分で追加したコメントと docstring のうち、消しても読み手が失うものがないもの。挙げた形に当たると言い切れないときは出さない。

- コードの動きを言い換えただけのコメント。例: `count += 1  # increment count`、`for page in pages:` の上の `# loop over pages`、`return result  # return the result`、`setLoading(true)` の上の `// set loading to true`。
- 関数やクラスの名前と引数を言い換えただけの docstring。例: `def load_book(book_id: str) -> Book:` の `"""Load a book."""`。
- コメントにしたまま残したコード（古い実装、試した書き方）。
- 変更の経緯や作業の記録だけを書いたコメント。例: `# fixed: ...`、`# changed from X to Y`、`# previously ...`、理由や値の説明のない `# for Task12`。経緯はコミット文と PR の本文に書くもの。
- 区切りや飾りだけの行（`# ----`、`// === helpers ===`）。

**指摘しないもの**:
- 理由や制約を説明するコメント（なぜその値か、なぜその順番か、上流の不具合への対処）。決まりの出どころとして Issue や `docs/decisions/` を指すコメント。
- 名前だけでは分からない単位、範囲、前提、戻り値の意味を書いた docstring。モジュールの先頭の docstring。実行時に使われる docstring（FastAPI のルート、argparse の `description=__doc__`）。テスト関数の docstring。
- 道具が読むコメント（`/// <reference ...>`、`// @vitest-environment`、`/* @vite-ignore */`、shebang、`# fmt:`、`# pragma:`）。Issue が指定したテンプレートが生成したファイルに元からあるコメント。
- 抑制のコメントの理由（P05）。ライセンスのヘッダー、取り込んだコード、`scripts/spike/` の下。コードの動きと逆のコメント（P10 `comment-mismatch`）。

**種類**: `restating-comment`（言い換えだけのコメントと docstring）、`commented-out-code`、`history-comment`（経緯、作業の記録）、`noise-comment`（区切り、飾り）

**根拠**: 「review-points P16」と、そのコメントが言い換えている先のコード。

## P17 無駄な書き方

**見るところ**: （2回目以降は `work/diff-since-last.patch` の `+` の行だけ）差分で追加したコードのうち、同じ動きをもっと短く、意図がはっきり分かる書き方に、その場で置き換えられるもの。挙げた形に当たると言い切れないときは出さない。

- TypeScript / JavaScript:
  - 空の配列を作って `for` / `forEach` で `push` している → `map`、`filter`、`flatMap`
  - 数値を `let` に `for` / `forEach` で足している → `reduce`
  - 1つを探す、あるかを確かめるために `for` で回して `break` / フラグを使っている → `find`、`findIndex`、`some`、`every`、`includes`
  - `.filter(...)[0]` → `find`、`.filter(...).length > 0` → `some`、`indexOf(x) !== -1` → `includes`
  - 添字を使わないのに `for (let i = 0; i < a.length; i++)` で回している、結果を使わない `map`（副作用のためだけ）→ `for...of`
  - 空のオブジェクトを作ってループで詰めている → `Object.fromEntries`。`Object.keys(o)` で回して `o[k]` を読む → `Object.entries`
  - `if (x) { return true } else { return false }`、`x ? true : false` → `Boolean(x)`（`x` の型が `boolean` なら `x`）。型が `boolean` と分かる値の `x === true` → `x`
  - `new Promise` で Promise を返す関数を包み直す、`.then((x) => x)`
- React:
  - props や state から計算できる値を `useState` と `useEffect` で写している → 描画の中で計算する
  - 同じ値を2つの state に持っている
- Python:
  - 空のリストや辞書を作って `for` で `append` / 代入している → 内包表記
  - `for i in range(len(xs)):` で `xs[i]` を読んでいる → `for x in xs`、`enumerate`、`zip`
  - フラグとループで探している → `any`、`all`、`next(...)`、`in`
  - 合計、最大、最小を手で数えている → `sum`、`max`、`min`
  - `if cond: return True` / `else: return False`（`cond` が比較や `isinstance` など bool になる式のとき）→ `return cond`。型が `list` / `dict` / `str` / `tuple` と分かる値の `len(xs) == 0` → `not xs`
  - `for k in d.keys()` → `for k in d`。`if k in d: v = d[k]` / `else: v = default` → `d.get(k, default)`
  - `open` して `read` / `write` するだけ → `Path.read_text` / `write_text`。パスを文字列の連結で組み立てる → `Path` の `/`
  - Pydantic のモデルを項目ごとに写して辞書や JSON を作る → `model_dump()`、`model_dump_json()`、`model_validate()`
  - ループの中で文字列を `+=` で伸ばす → `"".join(...)`
  - `collections.Counter` や `itertools` で済む数え上げ、組み合わせを手で書いている
- 共通:
  - 本番のコード（テストを除く）の同じファイルの中で、名前や定数だけが違う5行以上のまとまりを3回以上書き写している。直し方が同じファイルの中の補助関数1つで済むものだけ
  - 差分で足した、モジュールの中だけで使う関数（`_` で始まる、export していない）で、差分のどこからも呼ばれないもの。`return` / `raise` の後に書かれた届かない行
  - 引数をそのまま別の関数に渡して結果を返すだけの包み、`try` で捕まえてそのまま投げ直すだけの `except` / `catch`

**指摘しないもの**:
- ループのほうがはっきりする場合（1回のループで複数の結果を作る、途中で副作用のある処理を順に行う、`await` を順番に行う必要がある）。読みにくくなる複雑な畳み込み。numpy の配列や torch の Tensor への `len(...) == 0`。`try` の中の `return await`。
- Protocol、抽象クラス、ダミーの実装が、共通の形に合わせるために受けて使わない引数や固定の戻り値。フレームワークが呼ぶ関数（FastAPI のルート、`Depends`、pytest の fixture、React や Electron のイベントの処理、`main`）。後の Issue が使う、export した関数。
- Issue の「固定する仕様」が書き方を決めているもの。直すのに「作るもの」にないファイルの追加や、差分で触っていない行の書き換えが要るもの（P02 に当たる）。
- 冒頭の一覧にあるもの（ruff と oxlint が見るもの）。取り込んだコード、`scripts/spike/` の下。

**種類**: `verbose-loop`（ループと配列、辞書、オブジェクトの詰め直し）、`verbose-expr`（真偽値、条件、包み直し、標準ライブラリやライブラリの機能の書き直し）、`redundant-state`（React の写した state）、`duplicate`（書き写し）、`dead-code`（呼ばれない、届かない、何もしない）

**根拠**: 「review-points P17」と、置き換えた後の書き方（1〜2行）を `fix` に書く。

---

## 観点が重なるとき

同じ問題が2つの観点に当たるときは、次の順で先に当たったもの1つだけで出す。

1. P06 の表に当たる → P06
2. 依存の増減、import、道具 → P07
3. 検査を弱める変更（`# noqa`、skip、`ruff.toml`、ci.yml、フック、スキル）→ P05
4. `0.0.0.0`、CORS、パスの確かめ、Electron の設定 → P11
5. 取り込んだコード → P08
6. Issue の「固定する仕様」に書かれた名前、形、値と違う → P01
7. 「作るもの」にないファイルの変更、「やらないこと」の機能 → P02
8. 「作るもの」のファイルの中で、Issue が決めていない外から見える形を足した → P03
9. 不具合（P10）と、不要なコメントや無駄な書き方（P16、P17）の両方に当たる → P10
10. 日本語のコメントが P16 にも当たる → P16（消せば済む）
11. それ以外は番号の小さいほう

## 出力の形

出力は次の JSON だけにする。```json の囲み1つで返し、前置きや感想は書かない。

```json
{
  "findings": [
    {
      "key": "P01:backend/ehon/pipeline/page.py:regenerate_page:signature",
      "status": "new",
      "point": "P01",
      "severity": "must",
      "file": "backend/ehon/pipeline/page.py",
      "line": 42,
      "quote": "def regenerate_page(book_id: str, index: int, target: str) -> Page:",
      "problem": "target の型が str になっている。",
      "basis": "Issue「固定する仕様」: regenerate_page(book_id: str, index: int, target: Literal[\"image\", \"text\", \"audio\", \"all\"])",
      "fix": "target の型を Literal[...] にする。"
    }
  ],
  "unverified": [
    "受け入れ条件「サーバー起動後、curl localhost:8765/health が JSON を返す」（実行が必要）"
  ]
}
```

- **key**: `<観点>:<パス>:<対象>:<種類>`。
  - `<対象>` は次の順で選ぶ。(1) 差分に出てくる名前（関数名、クラス名、設定のキー、依存の名前）をそのまま。(2) 名前がなければ次の語だけ: `module-top`（ファイルの先頭、docstring、ファイル全体にかかるもの）、`ci-config`（`.github/workflows` の設定）、`file`（ファイルの欠けや、ファイルそのものの問題）。
  - P16 と P17 の `<対象>` は、その行を含む関数、クラス、コンポーネントの名前（関数の外なら `module-top`）。
  - 観点、対象、種類がすべて同じで別の問題があるときだけ、`<対象>` を `<名前>#<語>` にする（種類が違えば key はもう違うので付けない）（例: `test_a#noqa`、`test_a#skip`）。`<語>` は `quote` に出てくる語をそのまま使う。
  - `<種類>` は、その観点の「種類」に書いた語からだけ選ぶ。
  - 行番号は入れない（直すと行がずれるため）。
  - 2回目以降、前回までの記録にある指摘と同じファイルの同じ問題なら、自分で key を作らず、記録の key をそのまま使う。
- **status**:
  - `new`: 前回までの記録にない指摘。
  - `unfixed`: 前回までの記録で判断が `fix` なのに、差分でまだ直っていない指摘。記録と同じ key で出す。
  - 前回までの記録で判断が `wontfix` の指摘は出さない。判断が `fix` で直っている指摘も出さない。
- **point**: P01〜P17 のどれか1つ（「観点が重なるとき」の順で決める）。
- **severity**:
  - `must`: Issue か AGENTS.md の文字どおりの文に反している。または、壊れる入力か手順を1つ書ける。
  - `ask`: 反しているかどうかを決める文が Issue にも AGENTS.md にもなく、人が決める。当たるのは、P07 の依存の名前を挙げていない Issue、P08 の出どころの書かれていない写し、P11 の Issue に値がないもの、P16 と P17 だけ。迷ったら `must`（P16 と P17 は、迷ったら出さない）。
  - どちらでも push は止まる。直す順番を決めるための区別。
- **file** と **line**: `file` は差分の新しい側のパス。`line` は、`quote` の1行目が新しい側で何行目か（ハンクの見出し `@@ -a,b +c,d @@` の `c` から数える）。消した行への指摘、欠けの指摘、ファイル全体の指摘では null。
- **quote**: 問題の行を差分からそのまま1〜3行写す。消した行への指摘では `-` の行を写す。欠けの指摘では、Issue の該当の文を写す。写せない指摘は出さない。
- **problem**: 何がどう違うかを1〜2文で。同じファイルの中の同じ問題は1件にまとめ、場所を並べる（P16 と P17 は同じ関数の中だけまとめる）。ファイルが違えば別の指摘にする。置き換えで一緒に消える式（ループを `some` にすれば消える `found ? true : false` など）は同じ件に含める。
- **basis**: 決まりの出どころと、その文（「AGENTS.md『決まり』: 依存の追加は Issue に書かれたものだけ」のように、文書名、節、文）。P10、P12 の `secret`、P16、P17 は、各観点の「根拠」に書いた形でよい。書けない指摘は出さない。
- **fix**: 直し方を1文で。範囲外の変更なら「この変更を外し、PR の本文に書く」。
- **unverified**: 入れてよいのは次の2つだけ。1つ1行で、末尾に「（実行が必要）」か「（資料がない）」を付ける。push は止めない。
  - 実行しないと確かめられない受け入れ条件と、Issue の「実機での確認」の節の項目
  - 渡されていない資料がないと判断できないこと（ライセンスが Issue からも docs/licenses.md の判定からも分からない依存、上流と比べられない取り込んだコードなど）
  - 差分の行を示せる問題は、ここではなく `findings` に書く。
- 指摘がないときは `"findings": []` を返す。無理に探して埋めない。

## 報告しないもの

1. 冒頭の「指摘しません」の一覧にあるもの。
2. 好みの問題: 名前の付け方の好み（仕様で決まった名前は除く）、関数の分け方、P16 と P17 に挙げていない書き方の別案、「もっと読みやすくできる」だけの指摘、別のライブラリのほうがよい。コメントが少ないこと。
3. Issue の範囲を広げる提案: テストやエラー処理の追加、共通化（P17 `duplicate` に当たるものを除く）、将来の拡張、性能の改善、別の設計。Issue が求めていない追加を差分がしているときは、「観点が重なるとき」の順で P02 か P03 として出す。
4. 差分に出てこない箇所の問題。差分の変更が原因で壊れるものは除く。
5. 壊れる入力や手順を示せない推測。
6. 実行しないと分からないこと（速度、メモリ、本物のモデルの出力の質、外部のアクションやパッケージの版が実在するか）。受け入れ条件に当たるものだけ `unverified` に書く。
7. Issue の仕様そのものへの異論。P06 の表と食い違うときだけ、P06 として出す。
8. PR の本文（渡されていないため）。
9. 前回までの記録で `wontfix` とした指摘。
10. `basis` か `quote` を書けない指摘。
