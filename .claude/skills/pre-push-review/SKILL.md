---
name: pre-push-review
description: push の前に必ず回すレビュー。テストとリントを回し、origin/main からの差分を Sonnet にレビューさせ、指摘がなくなったら HEAD をレビュー済みとして記録する。記録がないと Claude Code のフックが git push を止める。
---

# pre-push-review

ユーザーから push の指示を受けたら、push の前にこの手順を回す。push とコミットは、これまでどおりユーザーの指示の範囲でだけ行う。

## 置き場所

記録は Git に入れない。場所は `git rev-parse --git-path` で求める（worktree でも正しい場所になる）。

- 判断の記録: `git rev-parse --git-path ehon-review/<ブランチ名>.json`（ブランチ名の `/` はそのままフォルダになる）
- レビュー済みの SHA: `git rev-parse --git-path ehon-review/reviewed-sha`
- 渡す資料の置き場: `git rev-parse --git-path ehon-review/work/`

## 手順

### 1. 準備

- 作業ツリーに未コミットの変更がないことを `git status --short` で確かめる。push されるのはコミットだけなので、レビューもコミットした内容に対して行う。
- `git fetch origin main` で比べる相手を新しくする。
- ブランチ名（`issue/<ID小文字>-<英語名>`）から Issue の ID を読み、`docs/issues.md` の表で番号を引く。引けないときは、ユーザーに Issue の番号を聞く。

### 2. 機械的な確認

フォルダがあるものだけ回す。ビルド（`npm run build`）は回さない（CI に任せる）。

- `backend/` があれば: `cd backend && uv run ruff format --check . ../scripts && uv run ruff check . ../scripts && uv run pytest`
- `backend/` がなければ: `uvx ruff@0.17.6 format --check scripts && uvx ruff@0.17.6 check scripts`
- `frontend/` があれば: `cd frontend && npm run lint && npm test`
- `desktop/` があれば: `cd desktop && npm run lint && npm test`
- `.githooks/pre-commit` を変えたブランチでは `bash -n .githooks/pre-commit`、`.claude/hooks/` を変えたブランチでは `bash -n` でそのスクリプトを確かめる。

push される履歴も確かめる（最終の差分には出ないものも、push すれば公開の履歴に残るため）。

- 途中のコミットで足したファイル: `git log --format= --name-only --diff-filter=A origin/main..HEAD | sort -u` に、`HANDOFF_ALL.md`、`docs/handoff.md`、`docs/design.md`、`data/` の下、`.env` がないこと。あれば履歴から取り除くまで push しない（取り除き方はユーザーに相談する）。
- コミット文: `git log --no-merges --format=%s origin/main..HEAD` のすべての行が `^(feat|fix|docs|test|chore)(\(.+\))?: ` で始まり、日本語を含むこと。
- ブランチ名が `issue/<ID小文字>-<英語名>` の形であること。

失敗したら直してコミットし（ユーザーの指示の範囲で）、手順 1 からやり直す。

### 3. Sonnet のレビュー

渡す資料を作る。

- `git diff origin/main...HEAD -- . ':(exclude)backend/uv.lock' ':(exclude)*package-lock.json'` を `work/diff.patch` に書く。
- `git diff --stat origin/main...HEAD` を `work/diff-stat.txt` に書く。
- 記録があれば、最後の回の `head` から今の HEAD までの差分（`git diff <head>..HEAD` に上と同じ除外を付けたもの）を `work/diff-since-last.patch` に書く。P16 と P17 はこれだけを見る。
- `gh issue view <番号> -R umesan22/ehon-studio --json title,body` の本文を `work/issue.md` に書く。
- 判断の記録があれば、そのまま渡す（ないときは「1回目」と伝える）。

Agent ツールで Sonnet のサブエージェント（`model: sonnet`）を1つ立て、次を伝える。

- `.claude/skills/pre-push-review/review-points.md` を読み、その観点と出力の形に従ってレビューすること。
- 差分は `work/diff.patch` と `work/diff-stat.txt`（2回目以降は `work/diff-since-last.patch` も）、Issue の本文は `work/issue.md`、前回までの判断の記録は `<記録のパス>`（あれば）。
- 読んでよいもの、記録の扱い、出力の形は review-points.md の「前提」と「出力の形」に従うこと。
- ファイルを書き換えないこと。コマンドは読むためにだけ使うこと。

### 4. 指摘の扱い

返ってきた指摘を、判断の記録と key の文字列で比べる。同じ key が複数の回にあるときは、最後の回の判断を使う。

2回目以降は、先に P16 と P17 の `status: "new"` の指摘を確かめる。`quote` の行が `work/diff-since-last.patch` の追加行（`+` で始まる行）にないものは数えず、その回の `skipped` に入れる（前回のあとに変わっていない行への新しい指摘で、毎回止まらないようにするため。Sonnet はこの決まりを守らないことがある）。


- 記録で `wontfix` の key: 飛ばす（Sonnet が出してしまっても数えない）。
- 記録で `fix` の key: `status` の値に関係なく、止める指摘として扱う（直っていない）。
- 記録にない key: 止める指摘として扱う。

止める指摘が1つでもあれば、push しない。

- 記録にない指摘ごとに `fix`（対応する）か `wontfix`（対応しない）を決める。`wontfix` には理由を書く。
- 判断を記録に足す（下の形）。
- `fix` のものを直してコミットし（ユーザーの指示の範囲で）、手順 1 からやり直す。

止める指摘がなくなったら、手順 5 へ進む。`unverified` は push を止めない。手順 6 で PR の本文に回す。

判断の記録の形:

```json
{
  "branch": "issue/task00b-pre-push-review",
  "issue": 40,
  "rounds": [
    {
      "round": 1,
      "head": "<その回にレビューした HEAD の SHA>",
      "findings": [
        {
          "key": "P01:path:target:kind",
          "point": "P01",
          "file": "path",
          "quote": "問題の行",
          "summary": "指摘の要約（1文）",
          "decision": "fix",
          "reason": "wontfix の場合は理由。fix の場合は直し方"
        }
      ],
      "skipped": ["この回に出たが wontfix として飛ばした key"],
      "unverified": ["この回の unverified"]
    }
  ]
}
```

### 5. レビュー済みの記録

- `git rev-parse HEAD` を `reviewed-sha` に書く。これで Claude Code のフック（`.claude/hooks/require-pre-push-review.sh`）が push を通す。
- レビューのあとにコミットを足したら HEAD が変わるので、もう一度この手順を回す。

### 6. PR の本文

PR の本文の「確認したこと」に次を書く。

- 手順 2 で回したコマンドと結果
- レビューの回数と、各回の指摘の数、飛ばした `wontfix` の指摘の数
- 指摘ごとの判断（`wontfix` は理由も）
- `unverified` として返ってきたものは「実機での確認が必要なこと」か「確認したこと」の注記に回す
