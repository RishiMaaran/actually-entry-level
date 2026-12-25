#!/usr/bin/env bash
# Push today's data, rebuild the site, cut the Monday release, tell search engines, check the site.
set -euo pipefail
cd "$(dirname "$0")"
today=$(jq -r .date docs/api/stats.json)
site=$(python3 -c 'from bot.render import SITE; print(SITE)')
# Exported because the rebase below writes commits too: the Actions runner has no git identity,
# and on a personal computer git would use the owner's name and time zone.
export TZ=UTC
# The owner is the author, so the daily update counts on his GitHub profile. The bot stays the committer.
export GIT_AUTHOR_NAME=Rishi GIT_AUTHOR_EMAIL="151056546+RishiMaaran@users.noreply.github.com"
export GIT_COMMITTER_NAME=entry-level-bot GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply.github.com"

git add README.md data docs
if git diff --cached --quiet; then
  echo "Nothing changed."
  exit 0
fi
git commit -qm "Jobs for $today"
# Someone may have pushed during the scan. Their commits stay; where both changed the same
# lines, the bot's fresh numbers win ("theirs" is the commit being replayed).
for try in 1 2 3; do
  git pull -q --rebase -X theirs || { git rebase --abort; exit 1; }
  git push -q && break
  [ "$try" -lt 3 ] || exit 1
  sleep 5
done

# Pushes made with the Actions token do not rebuild Pages, so ask for it.
gh api -X POST "repos/{owner}/{repo}/pages/builds" --silent

if [ "$(date -d "$today" +%u)" = 1 ] && ! gh release view "$today" >/dev/null 2>&1; then
  gh release create "$today" --title "Real entry-level jobs, week of $today" --notes-file report.md
fi

# After the site is online, so the links in the mail work. A failed mail must not fail the day.
if [ -e alerts.json ]; then python3 -m bot.alerts alerts.json || echo "Alerts failed."; fi

key=$(basename docs/indexnow-*.txt .txt)
grep -o '<loc>[^<]*' docs/sitemap.xml | sed 's/<loc>//' |
  jq -Rn --arg host "${site#https://}" --arg key "$key" --arg at "$site/$key.txt" \
    '{host: ($host | split("/")[0]), key: $key, keyLocation: $at, urlList: [inputs]}' |
  curl -sS -m 30 -o /dev/null -w 'IndexNow: %{http_code}\n' -H 'Content-Type: application/json' -d @- https://api.indexnow.org/indexnow ||
  echo "IndexNow did not answer. Search engines will find the changes later."

# A failed Pages build leaves the old site up without telling anyone, so look at the real thing.
for _ in {1..40}; do
  if [ "$(curl -fsS -m 30 "$site/api/stats.json?$RANDOM" | jq -r .date)" = "$today" ]; then
    echo "The site shows $today."
    [ -e problem.txt ] || exit 0
    cat problem.txt
    exit 3 # published, but the owner has to know
  fi
  sleep 30
done
echo "Pushed, but after 20 minutes the site still does not show $today."
exit 1
