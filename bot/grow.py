"""Find new company career pages without anyone maintaining a list."""

import csv
import html
import io
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from .fetch import AGENT, CLIENTS, Gone, get
from .render import REPO

UPSTREAM = "https://raw.githubusercontent.com/kalil0321/ats-scrapers/main/ats-companies/{}.csv"
HN = "https://hn.algolia.com/api/v1/"
_BOARD = re.compile(
    r"https?://(?:(?:job-)?boards(?:\.eu)?\.(greenhouse)\.io/(?:embed/job_board(?:/js)?\?for=)?|jobs\.(lever)\.co/|jobs\.(ashby)hq\.com/"
    r"|apply\.(workable)\.com/)([\w.%-]{2,80})", re.I
)
_SLUG = re.compile(r"[\w&-][\w .&-]{1,79}")
# Boards made for employees, referrals or tests; their names say so.
_PRIVATE = re.compile(
    r"\b(?:internal(?! medicine)|referrals?|unlisted|confidential|do not post|not advert\w*|archived|invite-only|private job board)\b|^hidden$|\bsandbox$", re.I
)
_PRIVATE_SLUG = re.compile(r"internal(?!-?med)|referral|unlisted|confidential", re.I)
# "Rubrik Job Board" is Rubrik. Left alone where cutting the label would not leave a company name.
_LABEL = re.compile(r"(?<!early)(?<!for)(?<!through)(?<!&)(?<!external)(?:\s*[-–|:(]\s*|\s+)(?:job board|careers? (?:page|site)|careers|website|linkedin)\)?$", re.I)
PER_COMMENT = 3  # boards one Hacker News comment may add


def boards_in(text: str) -> list[tuple[str, str]]:
    found = {}
    for match in _BOARD.finditer(html.unescape(text)):
        ats = next(filter(None, match.groups()[:-1])).lower()
        slug = urllib.parse.unquote(match[5]).rstrip(".")
        if _SLUG.fullmatch(slug) and slug.lower() not in ("embed", "api"):
            found[ats, slug] = None
    return list(found)


def answers(ats: str, slug: str) -> bool:
    """Whether this board exists. Raises when the API cannot say right now."""
    try:
        CLIENTS[ats](urllib.parse.quote(slug, safe=""), {})
    except Gone:
        return False
    except urllib.error.HTTPError as error:
        if error.code in (400, 422):  # not a name this API accepts
            return False
        raise
    return True


def label(ats: str, slug: str) -> str:
    """Anyone can open a board called "google", so a board a stranger linked shows where it is hosted."""
    return f"{slug} ({ats})"


def upstream(known):
    yield "usajobs", "all", "USAJOBS"  # one board: the whole federal government
    for ats in CLIENTS:
        # Workday, Oracle and employers' own sites cost too many requests for a full list: data/boards.csv has the chosen ones.
        if ats in ("usajobs", "workday", "oracle", "community", "sitemap", "oleeo"):
            continue
        try:
            request = urllib.request.Request(UPSTREAM.format(ats), headers={"User-Agent": AGENT})
            with urllib.request.urlopen(request, timeout=40) as response:
                rows = list(csv.DictReader(io.StringIO(response.read().decode())))
            for row in rows:
                slug, name = row["slug"].strip(), row["name"].strip()
                if not _PRIVATE.search(name) and not _PRIVATE_SLUG.search(slug):
                    yield ats, slug, _LABEL.sub("", name)
        except Exception as error:  # one missing list must not hide the others
            print(f"upstream {ats} failed: {type(error).__name__}: {error}")


def hacker_news(known):
    """Boards linked in the current "Who is hiring?" thread."""
    stories = get(HN + "search_by_date?tags=story,author_whoishiring&hitsPerPage=6")["hits"]
    thread = next(s["objectID"] for s in stories if "who is hiring" in s["title"].lower())
    page, pages = 0, 1
    while page < pages:
        result = get(f"{HN}search?tags=comment,story_{thread}&hitsPerPage=1000&page={page}")
        page, pages = page + 1, result["nbPages"]
        for comment in result["hits"]:
            for ats, slug in boards_in(comment.get("comment_text") or "")[:PER_COMMENT]:
                if (ats, slug.lower()) in known:
                    continue
                try:
                    if answers(ats, slug):
                        yield ats, slug, label(ats, slug)
                except Exception as error:
                    print(f"skip {ats}/{slug}: {type(error).__name__}: {error}")


def _github(method: str, path: str, body: dict | None = None):
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/{path}", method=method, data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json", "User-Agent": AGENT},
    )
    with urllib.request.urlopen(request, timeout=40) as response:
        return json.load(response)


def issues(known):
    """Boards people asked for through the "Add a company" form.

    An issue is answered and closed the day after its board was saved, so a run that stops halfway loses nobody.
    """
    if not os.environ.get("GH_TOKEN"):
        return
    saved = set(known)
    for issue in _github("GET", "issues?labels=add-company&state=open&per_page=100"):
        try:
            links = boards_in(issue["body"] or "")[:5]
            listed = [f"`{ats}/{slug}`" for ats, slug in links if (ats, slug.lower()) in saved]
            fresh = [(ats, slug) for ats, slug in links if (ats, slug.lower()) not in saved and answers(ats, slug)]
            if fresh:
                yield from [(ats, slug, label(ats, slug)) for ats, slug in fresh]
                continue
            reply = (
                f"Added {', '.join(listed)}. The bot reads Workable pages about every three weeks and all others every day."
                if listed
                else "No working Greenhouse, Lever, Ashby or Workable link found here. Those are the systems the bot can read. Open a new "
                "issue with a link that starts with `boards.greenhouse.io/`, `jobs.lever.co/`, `jobs.ashbyhq.com/` or `apply.workable.com/`."
            )
            _github("POST", f"issues/{issue['number']}/comments", {"body": reply})
            _github("PATCH", f"issues/{issue['number']}", {"state": "closed"})
        except Exception as error:  # one odd issue must not block the ones behind it
            print(f"issue {issue['number']} waits until tomorrow: {type(error).__name__}: {error}")


def discover(known: set[tuple[str, str]]):
    """New (ats, slug, name) rows. A source that is down is skipped until tomorrow."""
    for source in (upstream, hacker_news, issues):
        count = 0
        try:
            for ats, slug, name in source(known):
                if (ats, slug.lower()) not in known:
                    known.add((ats, slug.lower()))
                    count += 1
                    yield ats, slug, name
        except Exception as error:
            print(f"source {source.__name__} failed: {type(error).__name__}: {error}")
        print(f"{source.__name__}: {count} new boards")
