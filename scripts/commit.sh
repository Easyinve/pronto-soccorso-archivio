#!/usr/bin/env bash
# Committa e pusha le modifiche in data/, riprovando se nel frattempo qualcun altro ha pushato.
set -euo pipefail
MSG="$1"
git config user.name "archivio-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add data
if git diff --cached --quiet; then
  echo "Nessun dato nuovo"
  exit 0
fi
git commit -q -m "$MSG"
for i in 1 2 3 4 5; do
  if git push -q; then exit 0; fi
  echo "Push rifiutato, riprovo ($i)"
  git pull -q --rebase -X theirs
  sleep $((i * 5))
done
exit 1
