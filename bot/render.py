"""Turn the job records into the README, the site, the feeds and the weekly report."""

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote

from .classify import _YEARS, _num, FIELDS, claim

OWNER = "RishiMaaran"  # the only place to change it: the README links follow on the next run
REPO = f"{OWNER}/actually-entry-level"
SITE = f"https://{OWNER.lower()}.github.io/actually-entry-level"
FIELD_NAMES = {slug: name for slug, name, _ in FIELDS}
README_ROWS = 20
FIELD_ROWS = 100
OLD_DAYS = 90
WALL_MINIMUM = 3  # postings a company needs before it can be ranked


# Control characters break the feeds; direction marks flip the text after them.
_UNSAFE = re.compile("[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff\ufffe\uffff]")
_ANYWHERE = re.compile(r"\b(?:fully|100|remote|anywhere|worldwide|global|north america|americas|work from home|first|friendly|only|or|in|the|world|location|flexible|virtual|home|office|based)\b|[\W\d_]", re.I)


def _clip(text, size):
    return text if len(text) <= size else text[: size - 1].rstrip(" ·,;") + "…"


def _clean(job):
    """Postings are written by strangers: every page, feed and table gets its text through here."""
    text = {key: _UNSAFE.sub("", job[key]) for key in ("title", "company", "where", "pay", "evidence", "url")}
    if job.get("unpaid"):
        text["pay"] = "Unpaid"
    text["where"] = re.sub(r"\s*\|\s*-?\d+\.\d+", "", text["where"])  # map coordinates after a city
    return {**job, **text, "title": _clip(text["title"], 120), "company": _clip(text["company"], 60)}


def near(job):
    """Open to someone in the US: a US location, or remote without naming another country."""
    return job["us"] or (job["remote"] and not _ANYWHERE.sub("", job["where"]))


def season(today: date):
    """The summer people are applying for: from August on, next year's."""
    return today.year + (today.month >= 8)


def for_summer(job, year):
    return job["kind"] == "intern" and re.search(r"\bsummer\b", job["title"], re.I) and str(year) in job["title"]


def federal(job):
    return job["board"].startswith("usajobs")


def unique(jobs):
    """One job per company and title: the same role in 12 cities counts once. US and remote first, then newest."""
    groups = defaultdict(list)
    safe = (_clean(j) for j in jobs if re.match(r"https?://", j["url"], re.I))
    for job in sorted(safe, key=lambda j: (near(j), j["posted"], j["id"]), reverse=True):
        groups[job["company"].lower(), job["title"].lower()].append(job)
    return [{**group[0], "also": group[1:]} for group in groups.values()]


def spread(rows, size, each=3):
    """The first `size` rows, where a company gets more than `each` only if there is room left over."""
    seen, first, rest = defaultdict(int), [], []
    for job in rows:
        seen[job["company"]] += 1
        (first if seen[job["company"]] <= each else rest).append(job)
    return (first + rest)[:size]


def claims_entry(job):
    """Federal jobs are entry-level by pay grade, not by title, so they do not count towards the scores."""
    # Workday ads arrive as one long line and the student list has no text, so neither is sure enough to name a company.
    return job["kind"] == "entry" and claim(job["title"]) == "entry" and not job["board"].startswith(("workday/", "community/"))


def companies(jobs):
    """Per-company score over full-time titles that claim to be entry-level. Old ads count neither way."""
    table = defaultdict(lambda: {"real": 0, "fake": 0, "worst": None, "ads": set()})
    for job in unique(j for j in jobs if claims_entry(j) and j["verdict"] in ("real", "fake") and not j["stale"]):
        row = table[job["company"]]
        row[job["verdict"]] += 1
        if job["verdict"] == "fake":
            # Without the company name, so sister companies that post the same ad can be matched.
            row["ads"].add((job["title"].lower().replace(job["company"].lower(), ""), job["evidence"].lower()))
            if not row["worst"] or job["years"] > row["worst"]["years"]:
                row["worst"] = job
    return {
        name: {**row, "score": round(100 * row["real"] / (row["real"] + row["fake"]))}
        for name, row in table.items()
    }


def wall(table):
    rows = [(name, row) for name, row in table.items() if row["fake"] and row["real"] + row["fake"] >= WALL_MINIMUM]
    shown, picks = set(), []
    for name, row in sorted(rows, key=lambda r: (-r[1]["fake"], r[1]["score"], r[0])):
        if not row["ads"] <= shown:  # an ad shared by sister companies shows once
            picks.append((name, row))
            shown |= row["ads"]
    return picks


def summary(jobs):
    entry = unique(j for j in jobs if claims_entry(j))
    count = lambda verdict: sum(j["verdict"] == verdict for j in entry)
    judged = count("real") + count("fake")
    # Age by posted date alone: a "Summer 2027" title stays listed however old it is, but it still counts as old here.
    # The newest date of each role, so a role that was posted again counts as new.
    today, newest = datetime.now(timezone.utc).date(), {}
    for job in jobs:
        if claim(job["title"]):
            key = job["company"].lower(), job["title"].lower()
            newest[key] = max(newest.get(key, ""), job["posted"])
    old = sum((today - date.fromisoformat(day)).days > OLD_DAYS for day in newest.values())
    return {
        "titles": len(newest), "old": old, "old_share": round(100 * old / len(newest)) if newest else 0,
        "claimed": len(entry), "real": count("real"), "fake": count("fake"), "unclear": count("unclear"),
        "fake_share": round(100 * count("fake") / judged) if judged else 0,
        "listed": len(unique(listed(jobs))), "interns": len(unique(j for j in listed(jobs) if j["kind"] == "intern")),
    }


def listed(jobs):
    # A day of slack: a deadline at midnight in California is the next day here.
    open_until = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    return [j for j in jobs if j["verdict"] == "real" and not j["stale"] and (j.get("closes") or "9") >= open_until]


def fit(job):
    """Who may apply, in words: "Sophomores, juniors · 3.0 GPA · Closes Jan 8"."""
    names = [name for name, bit in (("freshmen", 1), ("sophomores", 2), ("juniors", 4), ("seniors", 8), ("grad students", 16)) if job.get("who", 0) & bit]
    people = "Any year" if len(names) == 5 else "Grad students only" if names == ["grad students"] else ", ".join(names).capitalize()
    return " · ".join(filter(None, [people, job.get("gpa") and f"{job['gpa']} GPA", job.get("closes") and f"Closes {_day(job['closes'])}"]))


def _md(text):
    """Text that GitHub shows as typed: no formatting, no links and no @mentions of strangers."""
    text = re.sub(r"([|\[\]<>*_`\\~])", r"\\\1", text.replace("&", "&amp;")).strip()
    return re.sub(r"[@#]|:(?=//)|www(?=\.)", lambda m: m[0] + "\u200b", text, flags=re.I)


def _href(url):
    return quote(url, safe=":/?#@!$&'*+,;=%~")


def _where(job, size=42):
    text = job["where"] or ("Remote" if job["remote"] else "")
    return _clip(text, size)


def _day(iso):
    day = date.fromisoformat(iso)
    year = "" if day.year == datetime.now(timezone.utc).year else f", {day.year}"
    return f"{day:%b} {day.day}{year}"


def _tags(job):
    return " ".join(filter(None, ["🌍" if job["remote"] else "", "🚫" if job["no_visa"] else ""]))


def _readme_table(jobs):
    lines = ["| Company | Job | Where | Pay | Who can apply | Posted |", "|:--|:--|:--|:--|:--|:--|"]
    for job in jobs:
        title = _md(job["title"])
        lines.append(
            f"| {_md(job['company'])} | [{title}]({_href(job['url'])}) {_tags(job)} "
            f"| {_md(_where(job))}{f" +{len(job['also'])} more" if job['also'] else ""} | {_md(job['pay'])} | {_md(fit(job))} | {_day(job['posted'])} |"
        )
    return "\n".join(lines)


def _wall_md(rows):
    lines = ["| Company | “Entry-level” jobs that want 2+ years | In their own words |", "|:--|:--|:--|"]
    for name, row in rows:
        worst = row["worst"]
        lines.append(f"| {_md(name)} | **{row['fake']}** of {row['fake'] + row['real']} | [{_md(worst['title'])}]({_href(worst['url'])}): “{_md(worst['evidence'])}” |")
    return "\n".join(lines)


def readme(path: Path, jobs, stats, table):
    year = season(date.fromisoformat(stats["date"]))
    summer = [j for j in unique(j for j in listed(jobs) if near(j)) if for_summer(j, year)]
    sections = []
    for slug, name in sorted(FIELD_NAMES.items(), key=lambda f: -sum(j["field"] == f[0] for j in summer)):
        rows = [j for j in summer if j["field"] == slug]
        if rows:
            sections.append(f"### {name}\n\n{_readme_table(spread(rows, README_ROWS, 2))}\n\n**[All {len(rows):,} {name} internships for summer {year} →]({SITE}/?field={slug}&summer={year})**")
    jump = " · ".join(f"[{name}](#{re.sub(r'[^a-z -]', '', name.lower()).replace(' ', '-')})" for name in (part.split("\n")[0][4:] for part in sections))
    sections.insert(0, f"## Summer {year} internships\n\n**{len(summer):,} open in the US or remote.** Jump to: {jump}")
    blocks = {
        "NUMBERS": f"**{stats['listed']:,} jobs today**, picked from {stats['openings']:,} openings on {stats['boards']:,} career pages. Updated {stats['date']}.",
        "AGE": f"**{stats['old_share']}%** of the junior, new-grad and intern jobs on company pages were posted more than 90 days ago. They may be always-open ads or forgotten ones, so the list leaves them out, unless the title names an upcoming year, such as “Summer {date.fromisoformat(stats['date']).year + 1}”.",
        "SHARE": f"**{stats['fake_share']}%** of the “entry-level” and “junior” jobs we could judge ask for 2 or more years of experience.",
        "JOBS": "\n\n".join(sections),
        "WALL": _wall_md(wall(table)[:10]),
    }
    text = path.read_text()
    for name, body in blocks.items():
        text, hits = re.subn(rf"(<!-- {name} -->).*?(<!-- /{name} -->)", lambda m: f"{m[1]}\n{body}\n{m[2]}", text, flags=re.S)
        assert hits == 1, f"README lost its {name} block"
    text = re.sub(r"(?<=github\.com/)[\w-]+(?=/actually-entry-level)", OWNER, text)
    text = re.sub(r"(?<=//)[\w-]+(?=\.github\.io/actually-entry-level)|(?<=%2F%2F)[\w-]+(?=\.github\.io%2F)", OWNER.lower(), text)
    path.write_text(text)


def bar(stats):
    """How long starter jobs have been open, as an SVG. It paints its own background, so it reads on GitHub's dark theme too."""
    split = 440 - 440 * stats["old"] / (stats["titles"] or 1)
    old = stats["old_share"]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 148" width="480" role="img" aria-label="Of {stats['titles']:,} junior, new-grad and intern jobs on company pages, {old}% were posted more than 90 days ago">
<style>text{{font:17px Arial,Helvetica,sans-serif;fill:#111}}.b{{font-size:25px;font-weight:700}}.bg{{fill:#fff;stroke:#111}}</style>
<rect class="bg" x=".5" y=".5" width="479" height="147"/>
<text x="20" y="32">{stats['titles']:,} junior, new-grad and intern jobs</text>
<rect x="20" y="48" width="{max(split - 2, 0):.1f}" height="34" fill="#1a7f4b"/><rect x="{split + 22:.1f}" y="48" width="{max(438 - split, 0):.1f}" height="34" fill="#d1483a"/>
<text class="b" x="20" y="112">{100 - old}%</text><text class="b" x="460" y="112" text-anchor="end">{old}%</text>
<text x="20" y="134">posted in the last 90 days</text><text x="460" y="134" text-anchor="end">older than 90 days</text>
</svg>
"""


def feed(title, url, jobs):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entries = "".join(
        f"<entry><id>{escape(j['url'])}</id><title>{escape(j['company'])}: {escape(j['title'])}</title><link href=\"{escape(j['url'])}\"/>"
        f"<updated>{j['posted']}T00:00:00Z</updated><summary>{escape(' · '.join(filter(None, [_where(j, 90), j['pay']])))}</summary></entry>\n"
        for j in jobs
    )
    return (
        f'<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom"><id>{url}</id><title>{escape(title)}</title>'
        f'<link href="{url}"/><link rel="self" href="{url}feed.xml"/><updated>{now}</updated><author><name>Actually Entry-Level</name></author>\n{entries}</feed>\n'
    )


def _row_html(job):
    """The first paint and field pages share the layout of row() in docs/app.js."""
    spot = _where(job, 70)
    offer = [
        job["pay"] and f"<b>{escape(job['pay'])}</b>",
        job.get("closes") and f"Closes {_day(job['closes'])}",
        f'<time datetime="{job["posted"]}">{_day(job["posted"])}</time>',
    ]
    rules = [
        escape(fit({"who": job.get("who")})) if job.get("who") else "",
        job.get("gpa") and f"{escape(str(job['gpa']))} GPA",
        job["remote"] and "remote" not in spot.lower() and "Remote",
        job["no_visa"] and ("US citizens only" if federal(job) else "No visa sponsorship"),
        job["board"].startswith("community/") and "Not read by us",
    ]
    facts = "".join(f'<p class="facts">{"".join(f"<span>{t}</span>" for t in column if t)}</p>' for column in (offer, rules))
    more = "".join(f'<a href="{escape(j["url"])}" rel="nofollow noopener">{escape(_where(j, 70) or j["title"])}</a>' for j in job["also"])
    return (
        f'<li><div class="job"><a class="t" href="{escape(job["url"])}" rel="nofollow noopener">{escape(job["title"])}</a>'
        f'<p>{escape(job["company"])}{f""" · <span class="dim">{escape(spot)}</span>""" if spot else ""}</p></div>{facts}'
        f"{f'<details><summary>{len(job["also"])} more posting{"s" * (len(job["also"]) > 1)}</summary>{more}</details>' if more else ''}</li>"
    )


def _sheet(name, job, hidden):
    """One marked-up ad from the wall. docs/sheet.js draws the same thing for an ad somebody pastes."""
    line = job["evidence"]
    m = next((m for m in _YEARS.finditer(line) if _num(m[1]) == job["years"]), None)
    quoted = f"{escape(line[:m.start()])}<mark>{escape(m[0].rstrip())}</mark>{escape(line[m.start() + len(m[0].rstrip()):])}" if m else escape(line)
    says = f"The title says starter job. The ad wants {job['years']} years."
    data = {"title": job["title"], "company": name, "line": line, "years": job["years"], "stamp": "Not entry-level", "tone": "no", "say": says}
    return (
        f'<article class="sheet"{" hidden" if hidden else ""} data-ad="{escape(json.dumps(data, ensure_ascii=False))}"><h2>{escape(job["title"])}</h2>'
        f'<p class="who">{escape(name)} · <a href="{escape(job["url"])}" rel="nofollow noopener">the ad</a></p>'
        f'<p class="line">“{quoted}”</p><p class="stamp no">Not entry-level</p><p class="pen">{says}</p></article>'
    )


def _page(template, depth, title, description, path, body, poster=""):
    root = "../" * depth
    nav = "".join(f'<a href="{root}{slug}/">{escape(name)}</a>' for slug, name in FIELD_NAMES.items())
    values = {"TITLE": escape(title), "DESCRIPTION": escape(description), "URL": f"{SITE}/{path}", "ROOT": root, "NAV": nav, "BODY": body, "SITE": SITE, "REPO": REPO}
    values.update(KIND="split" if poster else "plain", POSTER=poster)
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m[1]], template)


def _home(first, year, updated):
    def radio(name, value, text, checked=False):
        return f'<label><input form="filters" type="radio" name="{name}" value="{value}"{" checked" if checked else ""}><span class="word">{escape(text)}</span></label>'

    years = ((1, "Freshman"), (2, "Sophomore"), (4, "Junior"), (8, "Senior"), (16, "Grad student"))
    options = "".join(f'<option value="{slug}">{escape(name)}</option>' for slug, name in FIELD_NAMES.items())
    poster = f"""<div class="pick-year">
<h1>Internships you can actually apply for</h1>
<p class="guide">Pick your year <span>Ads that name it</span></p>
<div class="years" role="radiogroup" aria-label="Your class year">
{''.join(radio("year", bit, name) for bit, name in years)}{radio("year", "", "Show all", True)}
</div>
<button class="under" id="openme" type="button" aria-expanded="false" aria-controls="me"><span><span class="full">Match my </span>résumé</span></button>
</div>
<div class="own-tools"><h1>My jobs</h1><p>Saved on this browser</p><a class="under" href="#">Back to search</a></div>"""
    ranked = spread([j for j in first if j.get("who")], 60, each=1)
    if len(ranked) < 60:
        ranked += spread([j for j in first if not j.get("who")], 60 - len(ranked), each=1)
    body = f"""<section id="me" class="panel" aria-label="Your résumé" hidden>
<div><p>Your résumé stays in this browser.</p><div class="acts"><label class="button" for="cv">Choose a PDF</label><input type="file" id="cv" accept=".pdf,.txt,application/pdf,text/plain"></div>
<textarea id="cvtext" aria-label="Résumé text" placeholder="Or paste your résumé or skills here"></textarea>
<div class="acts"><button type="button" class="go" id="readcv">Find my skills</button><span id="cvsaid" role="status"></span></div></div>
<div><h2>Your skills</h2><div id="chips"></div><div class="acts"><input id="addskill" list="skillnames" placeholder="Add a skill" aria-label="Add a skill"><button type="button" id="clearme" hidden>Clear all</button></div><datalist id="skillnames"></datalist></div></section>
<form id="filters" role="search">
<div class="find"><input type="search" name="q" placeholder="Job, company or city" aria-label="Search jobs, companies or cities" autocomplete="off">
<div class="pick kind" role="radiogroup" aria-label="Job type">{radio("kind", "intern", "Internships", True)}{radio("kind", "entry", "First jobs")}{radio("kind", "", "Both")}</div></div>
<div class="controls"><select name="field" aria-label="Field"><option value="">All fields</option>{options}</select>
<select name="place" aria-label="Location"><option value="us">US + remote</option><option value="remote">Remote only</option><option value="">Anywhere</option></select>
<details class="only"><summary>Filters<span id="on"></span></summary><div>
<label id="sure" hidden><input type="checkbox" name="sure" value="1">Only ads that name my year</label>
<label><input type="checkbox" name="summer" value="{year}">Summer {year} only</label>
<label><input type="checkbox" name="pay" value="1">Shows pay</label>
<label><input type="checkbox" name="visa" value="1">Hide jobs that rule out sponsorship</label>
<label>My GPA <input type="number" name="gpa" min="0" max="4" step="0.01" placeholder="3.2" inputmode="decimal"></label>
</div></details><button type="reset" hidden>Reset</button></div></form>
<section id="results"><noscript><style>.pick-year>:not(h1),#filters,.sort{{display:none}}</style>Search needs JavaScript. Browse by field at the bottom of this page.</noscript>
<div class="head"><div><h2 id="count" aria-live="polite">{len(first):,} internships</h2><span class="updated">Updated {_day(updated)}</span><p id="note" class="note" hidden></p></div>
<select class="sort" name="sort" form="filters" aria-label="Order"><option value="">Year listed first</option><option value="newest">Newest</option><option value="closes">Closing soon</option><option value="match" hidden disabled>Best match</option></select></div>
<p id="learn" class="note" hidden></p>
<ol id="jobs" class="jobs">{"".join(map(_row_html, ranked))}</ol>
<button id="more" type="button" hidden>Show more</button></section>"""
    return poster, body


def site(docs: Path, template: str, jobs, stats, table):
    pages = {}
    here = unique(listed(jobs))
    year = season(date.fromisoformat(stats["date"]))
    open_here = [j for j in here if near(j)]
    # The wildest ones first.
    ads = sorted(wall(table), key=lambda r: (-r[1]["worst"]["years"], r[0]))[:12]
    examples = "".join(_sheet(name, row["worst"], i > 0) for i, (name, row) in enumerate(ads))
    no_ads = "" if ads else " hidden"
    pages["extension/"] = (
        "The Chrome extension: check a job ad in one click",
        "Stamps entry-level job ads that ask for 2+ years of experience. Free, open source, and nothing leaves your browser.",
        """<h1>The Chrome extension</h1><p class="lead">On job pages hosted by Greenhouse, Lever, Ashby and Workable, the stamp shows up in the corner by itself. On other sites, click the icon and it reads the page you’re on. On LinkedIn, copy the ad and paste it in, because LinkedIn doesn’t allow extensions to touch its pages.</p>
<p><a class="button" href="../extension.zip" download>Download the extension</a></p><h2>Install it</h2><ol class="lead"><li>Unzip the file.</li><li>Open <b>chrome://extensions</b> and turn on <b>Developer mode</b>, top right.</li><li>Click <b>Load unpacked</b> and pick the <b>actually-entry-level</b> folder.</li></ol>
<p class="lead">It isn’t in the Chrome Web Store yet, so it won’t update by itself. It sends nothing anywhere: the rules run in your browser.</p>""",
    )
    scripts = lambda *names: "".join(f'<script src="{name}.js" defer></script>' for name in names)
    pages["check/"] = (
        "Is that entry-level job actually entry-level?",
        "Paste a job ad and see the line that asks for years of experience. Free, and nothing leaves your browser.",
        f"""<div class="desk"><div><h1>Paste a job ad. See if it’s really entry-level.</h1>
<p class="lead">You get a stamp, and the line that gives it away. Nothing you paste leaves your browser.</p>
<form id="tool" hidden><textarea id="ad" aria-label="Job ad" placeholder="Paste the whole ad here, title first"></textarea><div class="acts"><button class="go">Check it</button><a href="../extension/">Get it as a Chrome extension</a></div></form><noscript><p>The checker needs JavaScript.</p></noscript></div>
<div><div id="paper" aria-live="polite">{examples}</div><div class="acts"><button id="share"{no_ads}>Share picture</button><button id="save"{no_ads}>Save picture</button><button id="next"{no_ads}>Another real one</button><span id="said" class="small" role="status"></span></div></div></div>
<p><a href="../wall/">See every company on the wall</a></p>{scripts("../rules", "../check", "../sheet", "../tool")}""",
    )
    threads = json.loads((Path(__file__).parent.parent / "data" / "alerts.json").read_text())
    options = "".join(
        f'<tr><th scope="row">{escape(name)}</th><td><a class="button" href="https://github.com/{REPO}/issues/{threads[slug]}">Email me</a></td><td><button type="button" class="copy" data-link="{SITE}/{slug}/feed.xml">Copy feed link</button></td></tr>'
        for slug, name in FIELD_NAMES.items() if slug in threads
    )
    pages["alerts/"] = (
        "Get emailed new internships",
        "One email a day with the new internships in your field. Free, and you can stop any time.",
        f"""<h1>Get new internships by email.</h1><p class="lead">One email a day, only on days with something new in your field.</p>
<ol class="lead"><li>Press <b>Email me</b> next to your field. It opens a page on GitHub.</li><li>Press <b>Subscribe</b> there, on the right side (at the bottom on a phone).</li></ol>
<p class="lead">GitHub sends the emails, so you need a free GitHub account and we never see your address. To stop, press Unsubscribe in any email.</p>
<table class="alerts"><tbody>{options}</tbody></table><p id="copied" class="small" role="status"></p>
<h2>No GitHub account?</h2><p class="lead">Press <b>Copy feed link</b>, then paste it at <a href="https://blogtrottr.com" rel="noopener">blogtrottr.com</a> with your email. It’s a separate free service that turns feeds into emails.</p>
<script>for(const b of document.querySelectorAll(".copy"))b.onclick=()=>navigator.clipboard.writeText(b.dataset.link).then(()=>{{b.textContent="Copied"}},()=>{{document.querySelector("#copied").textContent=b.dataset.link}})</script>""",
    )
    first = [j for j in open_here if j["kind"] == "intern"]
    poster, body = _home(first, year, stats["date"])
    pages[""] = (
        f"Summer {year} internships you can actually apply for",
        f"Browse {len(first):,} US and remote internships. Pick your class year to see ads that name it first, with pay, GPA requirements and deadlines where listed.",
        body + scripts("skills") + '<script src="app.js?v=poster" defer></script>',
    )
    for slug, name in FIELD_NAMES.items():
        rows = [j for j in here if j["field"] == slug]
        pages[f"{slug}/"] = (
            f"{name}: real entry-level jobs",
            f"{len(rows):,} entry-level {name.lower()} jobs and internships from company career pages. The bot leaves out the ones that ask for 2+ years of experience. Updated {stats['date']}.",
            f"""<h1>{escape(name)}</h1><p class="lead">{len(rows):,} entry-level jobs and internships. The bot left out the ones that ask for 2+ years. US and remote first. Updated {_day(stats['date'])}.</p><p class="links"><a href="../?field={slug}&amp;kind=">Search and filter</a><a href="feed.xml">RSS</a></p><ol class="jobs read">{''.join(map(_row_html, spread(rows, FIELD_ROWS)))}</ol>"""
            + (f'<p>These are the first {FIELD_ROWS}. <a href="../?field={slug}&amp;kind=&amp;place=">See all {len(rows):,}</a></p>' if len(rows) > FIELD_ROWS else ""),
        )
    offenders = "".join(
        f"<tr><th scope=\"row\">{escape(name)}</th><td>{row['fake']} of {row['fake'] + row['real']}</td><td><a href=\"{escape(row['worst']['url'])}\" rel=\"nofollow noopener\">{escape(row['worst']['title'])}</a><q>{escape(row['worst']['evidence'])}</q></td></tr>"
        for name, row in wall(table)[:100]
    )
    pages["wall/"] = (
        "“Entry-level” jobs that want 2+ years of experience",
        "Companies with the most entry-level titles that ask for years of experience, quoted from their own postings.",
        f"""<h1>These “entry-level” jobs want 2+ years.</h1><p class="lead">{stats['fake_share']}% of the postings titled “entry-level”, “junior” or “new grad” that we could judge require 2 or more years of experience. These companies have the most, not counting old ads. Every quote is from the linked posting. A bot picked them, so some may be wrong: <a href="https://github.com/{REPO}/issues/new?template=wrong-verdict.yml">report a mistake</a>. Fix the posting and the bot takes you off after it reads the page again.</p>
<table><thead><tr><th>Company</th><th>Want 2+ years</th><th>In their own words</th></tr></thead><tbody>{offenders}</tbody></table>""",
    )
    for path, (title, description, body) in pages.items():
        folder = docs / path
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(_page(template, path.count("/"), title, description, path, body, "" if path else poster))
        if path not in ("wall/", "extension/", "check/", "alerts/"):
            rows = [j for j in here if j["kind"] == "intern" and near(j) and (not path or j["field"] == path[:-1])]
            rows = spread(sorted(rows[:400], key=lambda j: j["posted"], reverse=True), 60)
            (folder / "feed.xml").write_text(feed(title, f"{SITE}/{path}", rows))
    urls = "".join(f"<url><loc>{SITE}/{path}</loc><lastmod>{stats['date']}</lastmod></url>" for path in pages)
    (docs / "age.svg").write_text(bar(stats))
    (docs / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')
    (docs / "search.json").write_text(_search(here))
    (docs / "api" / "companies.json").write_text(_lines({n: {k: r[k] for k in ("real", "fake", "score")} for n, r in sorted(table.items())}))
    (docs / "api" / "stats.json").write_text(json.dumps(stats, indent=1) + "\n")


def _search(rows):
    """What the search box needs and nothing else: api/jobs.json is several times larger."""
    place = lambda j: [j["posted"], j["url"], j["where"], j["pay"], near(j) | j["remote"] << 1 | j["no_visa"] << 2 | federal(j) << 3 | j["board"].startswith("community/") << 4, j.get("who", 0), j.get("gpa", ""), j.get("closes", ""), j.get("skills", [])]
    return "[\n" + ",\n".join(
        json.dumps([j["title"], j["company"], j["field"], j["kind"], [place(k) for k in (j, *j["also"])]], ensure_ascii=False, separators=(",", ":")) for j in rows
    ) + "\n]\n"


def _lines(mapping):
    return "{\n" + ",\n".join(f"{json.dumps(k, ensure_ascii=False)}:{json.dumps(v)}" for k, v in mapping.items()) + "\n}\n"


def report(jobs, stats, table, today: date):
    """Notes for the Monday release, which GitHub sends to everyone watching the repo."""
    week = [j for j in unique(j for j in listed(jobs) if near(j)) if (today - date.fromisoformat(j["posted"])).days <= 7]
    paid = spread([j for j in week if j["pay"] not in ("", "Unpaid")] or week, 15, 2)
    return (
        f"**{len(week):,} new real entry-level openings** in the US or remote this week. {stats['listed']:,} open worldwide.\n\n"
        f"**{stats['old_share']}%** of junior, new-grad and intern jobs on company pages went up more than 90 days ago.\n\n### Fresh, with pay listed\n\n{_readme_table(paid)}\n\n"
        f"### This week's wall\n\n{_wall_md(wall(table)[:5])}\n\n[Search everything]({SITE}/)\n"
    )
