#!/usr/bin/env bash
# Claude Code PreToolUse hook (Bash): stop `git push` unless the pre-push-review skill
# has reviewed the current HEAD. The skill writes the reviewed SHA to
# $(git rev-parse --git-path ehon-review/reviewed-sha).
# Pushes the user runs in their own terminal are not affected.

set -u

input="$(cat)"
command="$(printf '%s' "$input" | jq -r '.tool_input.command // empty')"

# `git push`, also with options before the subcommand (`git -C dir push`).
push_pattern='(^|[^[:alnum:]_./-])git([[:space:]]+-[^[:space:]]+([[:space:]]+[^-[:space:]][^[:space:]]*)?)*[[:space:]]+push([^[:alnum:]_-]|$)'
if ! printf '%s\n' "$command" | grep -qE "$push_pattern"; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
head="$(git rev-parse HEAD 2> /dev/null)" || exit 0
stamp="$(git rev-parse --git-path ehon-review/reviewed-sha)"
reviewed="$(cat "$stamp" 2> /dev/null || true)"

if [ "$head" != "$reviewed" ]; then
  {
    echo "Push stopped: HEAD ($head) has not passed the pre-push-review skill."
    echo "Run the pre-push-review skill (.claude/skills/pre-push-review/SKILL.md) first."
    echo "It records the reviewed SHA in $stamp."
  } >&2
  exit 2
fi
exit 0
