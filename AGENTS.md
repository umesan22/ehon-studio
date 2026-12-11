# ehon-studio

テーマを入力すると、絵本の1ページ（文章・挿絵・文字入れ・読み上げ）をすべてローカルで生成するアプリ。
Python（FastAPI）のバックエンド、React + TypeScript のフロント、Electron のデスクトップ版で構成する。

## 最初に読むもの

- GitHub の Issue: 作業の単位。必要な仕様はすべて Issue の本文にある（仕様の正本）
- docs/issues.md: Issue の ID（Spike01、Task01 など）と GitHub の番号の対応表
- docs/decisions/: 検討Issue の結論。Issue の本文と食い違うときはこちらが新しい

## 作業の進め方

- 作業は GitHub の Issue 1件単位で行う。着手前に Issue の本文、依存する Issue の状態、関連する docs/decisions/ の記録を読む
- Issue の「作るもの」「固定する仕様」に書かれた名前、パス、関数の形を変えない
- Issue の「やらないこと」に手を出さない。範囲外の改善に気づいたら PR の本文に書くだけにする
- 書かれていない判断が必要になったら、推測で進めずに質問する
- 1 Issue = 1 ブランチ = 1 PR。ブランチ名は issue/<ID小文字>-<短い英語名>
- PR の本文には Closes #<番号> と、実行した確認コマンドとその結果を書く

## 決まり

- Python 3.12 + uv。パッケージは backend/ehon/。整形と検査は ruff、テストは pytest
- Node 26 + npm。フロントは frontend/、デスクトップは desktop/
- モノレポ。backend/、frontend/、desktop/、docs/ を1つのリポジトリに置く
- 生成サーバーのポートは開発時 8765 固定。データは ./data/（Git に入れない）
- Python のテストは backend/tests/test_<モジュール名>.py。関数の引数と戻り値には必ず型を付ける
- 画面の部品は frontend/src/components/<名前>/、ページは frontend/src/pages/<名前>/ に1つずつフォルダを切り、中に <名前>.tsx、<名前>.module.scss、<名前>.test.tsx、<名前>.stories.tsx を置く。index.ts は置かない
- docs/design.md、docs/handoff.md、HANDOFF_ALL.md は手元だけの文書。コミットもプッシュもしない。Issue、PR、コード、README から参照しない
- コードの識別子とコメントは英語。画面の文言、Issue、PR、コミット文は日本語
- コミットは Conventional Commits の接頭辞（feat / fix / docs / test / chore）を付ける
- 依存の追加は Issue に書かれたものだけ。ライセンスは MIT / Apache 2.0 / BSD のみ
- 音声合成のモデルとライブラリは MIT か Apache 2.0 のものだけを使う
- data/、モデルのファイル、生成した画像や音声はコミットしない（samples/ を除く）

## テストと確認

- テストと CI は必ず EHON_FAKE_MODELS=1（ダミーのモデル）で動かす
- 本物のモデルをダウンロードする確認は行わない（検討Issue Spike01〜Spike04 を除く）。必要なコマンドを PR の「実機での確認が必要なこと」に書く
- バックエンドの確認（Task01 以降）: cd backend && uv run ruff format --check . && uv run ruff check . && uv run pytest
- フロントの確認（Task02 以降）: cd frontend && npm run lint && npm test && npm run build
- デスクトップの確認（Task21 以降）: cd desktop && npm run lint && npm test && npm run build
- CI（`.github/workflows/ci.yml`）は上の確認コマンドを PR ごとに実行する。結果は `ci-ok` で見る
- clone したら `git config core.hooksPath .githooks` で pre-commit（`.githooks/pre-commit`）を有効にする
- push の前に `pre-push-review` スキル（`.claude/skills/pre-push-review/`）を回す。回していない HEAD の push は Claude Code のフックが止める
- PR を出す前に、Issue の「受け入れ条件」をすべて自分で確認する
