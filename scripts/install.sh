#!/usr/bin/env bash
# Install the FarmGate agents into a Claude Code agents directory.
#
#   ./scripts/install.sh                      # install to ~/.claude/agents/
#   ./scripts/install.sh --project <path>     # install to <path>/.claude/agents/
#
# References are copied alongside, and each copied agent's "references/<file>.md"
# links are rewritten to the ABSOLUTE install path so they resolve no matter what
# working directory the session runs in. The source files in this repo are left
# untouched (relative), so clone + install is repeatable.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${HOME}/.claude"

while [ $# -gt 0 ]; do
  case "$1" in
    --project) DEST="$(cd "${2%/}" && pwd)/.claude"; shift 2 ;;
    -h|--help) grep '^#' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

AGENTS_DEST="${DEST}/agents"
REFS_DEST="${AGENTS_DEST}/references"
mkdir -p "${REFS_DEST}"

cp "${ROOT}/agents/"*.md "${AGENTS_DEST}/"
cp "${ROOT}/references/"*.md "${REFS_DEST}/"

# Stamp the absolute references path into the copied agents. BSD and GNU sed both
# accept -i with a backup suffix; remove the backup after.
for f in "${AGENTS_DEST}/"farmgate-*.md; do
  sed -i.bak "s|references/|${REFS_DEST}/|g" "$f"
  rm -f "${f}.bak"
done

n=$(ls -1 "${ROOT}/agents/"*.md | wc -l | tr -d ' ')
echo "✓ installed ${n} FarmGate agents into ${AGENTS_DEST}/"
echo "  references stamped to ${REFS_DEST}/"
