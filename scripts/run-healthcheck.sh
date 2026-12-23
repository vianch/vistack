#!/bin/sh
# Run one standing healthcheck headless and read-only. Keep a report only when the run
# printed something, so a quiet run leaves no file.
set -eu

usage="usage: run-healthcheck.sh <transcript-healthcheck|routine-healthcheck> <claude|codex>"
routine="${1:?$usage}"
host="${2:?$usage}"
case "$routine" in
  transcript-healthcheck | routine-healthcheck) ;;
  *) echo "unknown routine: $routine" >&2; exit 64 ;;
esac
case "$host" in
  claude | codex) ;;
  opencode)
    echo "opencode is refused: opencode run has no read-only option, and a healthcheck must not change anything; use claude or codex" >&2
    exit 64
    ;;
  *) echo "unknown host: $host" >&2; exit 64 ;;
esac

report_dir="${VISTACK_HEALTHCHECK_DIR:-$HOME/.vistack/healthchecks}"
instruction="Print the report, or print nothing when nothing is worth proposing."
output="$(mktemp)"
trap 'rm -f "$output"' EXIT
cd "$HOME"

case "$host" in
  claude)
    VISTACK_HOST=claude claude -p "/vistack:$routine $instruction" --permission-mode plan --output-format text \
      --model "${VISTACK_HEALTHCHECK_MODEL:-sonnet}" >"$output"
    ;;
  codex)
    VISTACK_HOST=codex codex exec --ephemeral --sandbox read-only --skip-git-repo-check -C "$HOME" \
      -o "$output" "\$vistack:$routine $instruction" >/dev/null
    ;;
esac

if grep -q '[^[:space:]]' "$output"; then
  mkdir -p "$report_dir"
  cp "$output" "$report_dir/$routine-$(date +%F).md"
fi
