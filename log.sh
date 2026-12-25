#!/usr/bin/env bash
# Write today's line in data/runs.csv: date and how the newest daily update of that day went.
set -euo pipefail
cd "$(dirname "$0")"
export TZ=UTC
# Same names as in publish.sh.
export GIT_AUTHOR_NAME=Rishi GIT_AUTHOR_EMAIL="151056546+RishiMaaran@users.noreply.github.com"
export GIT_COMMITTER_NAME=entry-level-bot GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply.github.com"
today=$(date +%F)
log=data/runs.csv

for try in 1 2 3 4 5; do
  # Start from what is online each time, so a push from the daily update can never conflict.
  if git fetch -q origin main && git reset -q --hard FETCH_HEAD; then
    result=$(gh run list -w daily.yml --created "$today" -L 1 --json status,conclusion \
      --jq '.[0] | if . == null then "did not run" elif .status == "completed" then .conclusion else "still running" end') || result=unknown
    [ -e "$log" ] || echo "date,daily_update" >"$log"
    # An answer we already have is better than none.
    if [ "$result" = unknown ] && grep -q "^$today," "$log"; then exit 0; fi
    sed -i "/^$today,/d" "$log"
    echo "$today,$result" >>"$log"
    git add "$log"
    if git diff --cached --quiet; then
      echo "Already written: $result."
      exit 0
    fi
    git commit -qm "Daily update on $today: $result"
    git push -q origin HEAD:main && exit 0
  fi
  sleep $((try * 10))
done
exit 1
