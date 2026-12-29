#!/usr/bin/env bash
set -euo pipefail
git add -- docs/gold-ny/state.json
git diff --cached --quiet && exit 0
git commit -m 'Record New York gold paper comparison' -- docs/gold-ny/state.json
for attempt in 1 2 3 4; do
  git pull --rebase origin main || exit 1
  if git push origin HEAD:main; then exit 0; fi
  sleep 2
done
echo 'Ledger write failed. Stop before taking another observation.' >&2
exit 1
