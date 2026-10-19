#!/usr/bin/env bash
# Install the FarmGate agents into a Claude Code agents directory.
#
#   ./scripts/install.sh                      # install to ~/.claude/agents/
#   ./scripts/install.sh --project <path>     # install to <path>/.claude/agents/
#
# References are copied alongside so the agents can cite them.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${HOME}/.claude"

while [ $# -gt 0 ]; do
  case "$1" in
    --project) DEST="${2%/}/.claude"; shift 2 ;;
    -h|--help) grep '^#' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

mkdir -p "${DEST}/agents/references"
cp "${ROOT}/agents/"*.md "${DEST}/agents/"
cp "${ROOT}/references/"*.md "${DEST}/agents/references/"

n=$(ls -1 "${ROOT}/agents/"*.md | wc -l | tr -d ' ')
echo "✓ installed ${n} FarmGate agents + references into ${DEST}/agents/"
