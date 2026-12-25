"""The wall: ads for starter jobs that ask for years of experience, in their own words.

Each entry is about one ad, never about a company. render.py puts these bodies inside <main>.
"""

import json
import re
from datetime import date
from html import escape
from itertools import groupby

from .classify import _ENTRY, _INTERN, _YEARS, _num

SAMPLE = 50  # judged ads a title word needs before its share means anything
WORDS = (
    ("junior", re.compile(r"\bjunior\b|\bjr\b", re.I)),
    ("new grad", re.compile(r"\bnew[\s-]?grad(?:uate)?s?\b", re.I)),
    ("entry level", re.compile(r"\bentry[\s-]*level\b", re.I)),
)

EXTENSION_PAGE = """<h1>Check a job ad without leaving the page</h1>
<p class="lead">The Chrome extension marks the line that asks for years of experience. On Greenhouse, Lever, Ashby and Workable job pages it shows up by itself. On most other sites, click its icon.</p>
<ol class="lead">
<li><a href="../extension.zip" download>Download the extension</a> and unzip it. Keep the folder, because Chrome reads it every time it starts.</li>
<li>Type <b>chrome://extensions</b> in the address bar and turn on <b>Developer mode</b>, top right.</li>
<li>Click <b>Load unpacked</b> and pick the <b>actually-entry-level</b> folder.</li>
</ol>
<p class="lead">The extension runs in your browser and sends nothing anywhere. It does not update by itself, so download it again when you want a newer one.</p>
<h2>Nothing to install</h2>
<p class="lead"><a href="../check/">Paste the ad into the checker</a> and you get the same answer. This also works on a phone, and for LinkedIn, which does not let extensions read its pages.</p>"""

# Pictures need JavaScript, so their buttons only show up when it runs.
_SCRIPT = """<script>
for (const entry of document.querySelectorAll(".wall article")) {
  const button = entry.querySelector("button"), said = entry.querySelector("output");
  button.hidden = false;
  button.addEventListener("click", async () => {
    said.textContent = await Sheet.share(JSON.parse(entry.dataset.ad));
  });
}
</script>"""


def _claimed(title):
    """The words that promise a starter job, as the title has them."""
    m = _INTERN.search(title) or _ENTRY.search(title)
    return m[0].lower().rstrip(".") if m else "starter job"


def _posted(job):
    day = date.fromisoformat(job["posted"])
    return f"{day:%b} {day.day}, {day.year}"  # with the year, because a shared picture outlives the ad


def _quote(job):
    line = job["evidence"]
    m = next((m for m in _YEARS.finditer(line) if _num(m[1]) == job["years"]), None)
    if not m:
        return f"“{escape(line)}”"
    years = m[0].rstrip()
    return f"“{escape(line[:m.start()])}<mark>{escape(years)}</mark>{escape(line[m.start() + len(years):])}”"


def _data(job):
    """What docs/sheet.js needs to draw the picture of this ad."""
    return {
        "title": job["title"], "company": f"{job['company']}, posted {_posted(job)}", "line": job["evidence"], "years": job["years"],
        "stamp": "Not entry-level", "tone": "no", "say": f"The title says “{_claimed(job['title'])}”. This ad asks for {job['years']}+ years.",
    }


def _attribute(data):
    return escape(json.dumps(data, ensure_ascii=False))


def sheet(job, hidden=False):
    """One marked-up ad, the same as Sheet.draw() in docs/sheet.js makes for an ad somebody pastes."""
    data = _data(job)
    return (
        f'<article class="sheet no"{" hidden" if hidden else ""} data-ad="{_attribute(data)}"><h2>{escape(job["title"])}</h2>'
        f'<p class="who">{escape(data["company"])}. <a href="{escape(job["url"])}" rel="nofollow noopener">Read the ad</a></p>'
        f'<p class="line">{_quote(job)}</p><div class="verdict"><p class="stamp">{data["stamp"]}</p><p>{escape(data["say"])}</p></div></article>'
    )


def _entry(job):
    title, key = escape(job["title"]), escape(job["id"])
    return (
        f'<article id="{key}" data-ad="{_attribute(_data(job))}"><h3><a href="{escape(job["url"])}" rel="nofollow noopener">{title}</a></h3>'
        f'<p class="who">{escape(job["company"])}, posted {_posted(job)}</p><blockquote class="line">{_quote(job)}</blockquote>'
        f'<p class="pass"><button type="button" aria-label="Share picture: {title}" hidden>Share picture</button>'
        f'<a href="#{key}" aria-label="Link to this ad: {title}">Link to this ad</a><output></output></p></article>'
    )


def ads(jobs):
    """Fresh ads that ask for 2+ years, the most years first."""
    from . import render  # here, because render imports this file

    # Workday ads arrive as one long line and the student list has no text, so neither is sure enough to quote.
    sure = (j for j in jobs if j["verdict"] == "fake" and not j["stale"] and not j["board"].startswith(("workday/", "community/")))
    newest = sorted(render.unique(sure), key=lambda j: j["posted"], reverse=True)
    return sorted(newest, key=lambda j: -j["years"])


def shares(jobs):
    """(word, ads asking for 2+ years, ads judged) for each title word with enough fresh US ads."""
    from . import render

    judged = render.unique(j for j in jobs if render.claims_entry(j) and j["us"] and not j["stale"] and j["verdict"] in ("real", "fake"))
    found = []
    for word, pattern in WORDS:
        verdicts = [j["verdict"] for j in judged if pattern.search(j["title"])]
        if len(verdicts) >= SAMPLE:
            found.append((word, verdicts.count("fake"), len(verdicts)))
    return found


def _percent(part, whole):
    share = 100 * part / whole
    return "under 1%" if 0 < share < 1 else f"{round(share)}%"


def _words(found):
    if len(found) < 2:  # one word alone compares with nothing
        return ""
    share = {word: part / whole for word, part, whole in found}
    better = "junior" in share and "new grad" in share and share["new grad"] < share["junior"]
    rows = "".join(f'<tr><th scope="row">“{word}”</th><td>{_percent(part, whole)}</td><td>{part:,} of {whole:,} ads</td></tr>' for word, part, whole in found)
    return (
        f'<section id="words"><h2>{"Search “new grad”, not “junior”" if better else "What each title word means"}</h2>'
        "<p>How many US job ads ask for 2 or more years, by the word in the title. Old ads and ads too vague to judge are not counted.</p>"
        f'<table><thead><tr><th scope="col">Title says</th><th scope="col">Ask for 2+ years</th><th scope="col">Counted</th></tr></thead><tbody>{rows}</tbody></table></section>'
    )


def page(jobs):
    from .render import REPO

    picks, words = ads(jobs), _words(shares(jobs))
    if not picks:
        return f"<h1>No fresh starter job ad asks for 2+ years today</h1>{words}"
    top = picks[0]
    count = f"It is one of {len(picks):,} ads for starter jobs and internships that ask for 2 or more years. " if len(picks) > 1 else ""
    groups = "".join(
        f"<section><h2>{years}+ years</h2>{''.join(map(_entry, group))}</section>" for years, group in groupby(picks, key=lambda j: j["years"])
    )
    return (
        f'<h1>This “{escape(_claimed(top["title"]))}” job ad asks for {top["years"]}+ years</h1>'
        f'<p class="lead">{count}Every quote comes from the ad it links to, and old ads do not count. A bot picked them, so some may be wrong: '
        f'<a href="https://github.com/{REPO}/issues/new?template=wrong-verdict.yml">report a mistake</a>. Fix the posting and it comes off after the bot reads it again.</p>'
        + ('<p class="lead"><a href="#words">Which word to search for instead</a></p>' if words else "")
        + f'<div class="wall">{groups}</div>{words}'
        + "".join(f'<script src="../{name}.js" defer></script>' for name in ("rules", "check", "sheet"))
        + _SCRIPT
    )
