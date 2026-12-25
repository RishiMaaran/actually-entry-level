"""Turn the job records into the README, the site, the feeds and the weekly report."""

import csv
import hashlib
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote

from .classify import FIELDS, claim

OWNER = "RishiMaaran"  # the only place to change it: the README links follow on the next run
REPO = f"{OWNER}/actually-entry-level"
SITE = f"https://{OWNER.lower()}.github.io/actually-entry-level"
FIELD_NAMES = {slug: name for slug, name, _ in FIELDS}
README_ROWS = 12
FIELD_ROWS = 100
OLD_DAYS = 90
WALL_MINIMUM = 3  # postings a company needs before it can be ranked
YEARS = ((1, "Freshman", "freshmen"), (2, "Sophomore", "sophomores"), (4, "Junior", "juniors"), (8, "Senior", "seniors"), (16, "Grad student", "grad students"))
YEAR_FEEDS = {1: "freshman", 2: "sophomore", 4: "junior", 8: "senior", 16: "grad"}
YEAR_TAGS = ((1, "Fr"), (2, "So"), (4, "Jr"), (8, "Sr"), (16, "Gr"))
# The words that fit in "Who has ... internships for a sophomore".
IN_WORDS = {"software": "software", "data-ai": "data & AI", "design": "design", "finance": "finance", "marketing": "marketing", "sales": "sales", "engineering": "engineering", "health-science": "health", "business": "business"}


def _plain(name):
    return re.sub(r"[^\w&+]+", " ", name.lower().replace("'", "").replace("’", "")).strip()


# Companies most students know, with the file of their logo and the colour of their tile. "top" ones are household names.
with (Path(__file__).parent.parent / "data" / "known.csv").open(newline="") as _file:
    _rows = list(csv.DictReader(_file))
KNOWN = {_plain(row["name"]): (row["logo"], 1 if row["top"] == "1" else 2) for row in _rows}
# One name per logo, the shortest: "Sony Music" for "Sony Music Entertainment Internship Program (US)".
BRANDS = {row["logo"]: [row["name"], row["color"], f"{row['logo']}.{row['mark']}"] for row in sorted(_rows, key=lambda r: -len(r["name"])) if row["logo"]}


# Control characters break the feeds; direction marks flip the text after them.
_UNSAFE = re.compile("[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff\ufffe\uffff]")
_ANYWHERE = re.compile(r"\b(?:fully|100|remote|anywhere|worldwide|global|north america|americas|work from home|first|friendly|only|or|in|the|world|location|flexible|virtual|home|office|based)\b|[\W\d_]", re.I)


def _clip(text, size):
    return text if len(text) <= size else text[: size - 1].rstrip(" ·,;") + "…"


_STREET = re.compile(r"^\s*\d+[\w-]* .*?,\s*(?:(?:suite|ste|floor|unit|bldg|building)\b[^,]*,\s*)*(?=[^\s,\d][^,\d]{2,},)", re.I)


def _city(place):
    """The city of a full address: "201 Spear Street, San Francisco, CA" and "TUCSON-M02 ~ 1151 E Hermans Rd ~ BLDG M02, AZ"."""
    site = re.match(r"\s*(?:[A-Z]{2}-[A-Z]{2}-)?([A-Z][A-Z .]{3,}?)-[^~]*~.*?(, [A-Z]{2})?\s*$", place)
    if site:
        return site[1].title() + (site[2] or "")
    return re.sub(r"(?<=[A-Za-z]) \d{5}(?:-\d{4})?\s*$", "", _STREET.sub("", place)).strip()


def _clean(job):
    """Postings are written by strangers: every page, feed and table gets its text through here."""
    text = {key: _UNSAFE.sub("", job[key]) for key in ("title", "company", "where", "pay", "evidence", "url")}
    if job.get("unpaid"):
        text["pay"] = "Unpaid"
    text["where"] = re.sub(r"\s*\|\s*-?\d+\.\d+", "", text["where"])  # map coordinates after a city
    text["where"] = " · ".join(map(_city, text["where"].replace("\u200b", "").split(" · ")))
    if text["title"].isupper():
        text["title"] = re.sub(r"[A-Z]{5,}", lambda m: m[0].capitalize(), text["title"])
    return {**job, **text, "title": _clip(text["title"], 120), "company": _clip(text["company"], 60)}


def near(job):
    """Open to someone in the US: a US location, or remote without naming another country."""
    return job["us"] or (job["remote"] and not _ANYWHERE.sub("", job["where"]))


def season(today: date):
    """The summer people are applying for: from August on, next year's."""
    return today.year + (today.month >= 8)


def known(job):
    """(logo, rank): rank 1 is a household name, 2 is well known, 3 is everyone else."""
    return KNOWN.get(_plain(job["company"]), ("", 3))


def for_summer(job, year):
    return job["kind"] == "intern" and re.search(r"\bsummer\b", job["title"], re.I) and str(year) in job["title"]


def federal(job):
    return job["board"].startswith("usajobs")


def unique(jobs):
    """One job per company and title: the same role in 12 cities counts once. US and remote first, then newest."""
    groups = defaultdict(list)
    safe = (_clean(j) for j in jobs if re.match(r"https?://", j["url"], re.I))
    for job in sorted(safe, key=lambda j: (near(j), j["posted"], j["id"]), reverse=True):
        groups[known(job)[0] or job["company"].lower(), job["title"].lower()].append(job)
    return [{**group[0], "also": group[1:]} for group in groups.values()]


def spread(rows, size, each=3):
    """The first `size` rows, where a company gets more than `each` only if there is room left over."""
    seen, first, rest = defaultdict(int), [], []
    for job in rows:
        who = known(job)[0] or job["company"]  # Sony Music and Sony Music Global share a logo
        seen[who] += 1
        (first if seen[who] <= each else rest).append(job)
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
    names = [many for bit, _, many in YEARS if job.get("who", 0) & bit]
    people = "Any year" if len(names) == 5 else "Grad students only" if names == ["grad students"] else ", ".join(names).capitalize()
    return " · ".join(filter(None, [people, job.get("gpa") and f"{job['gpa']} GPA", job.get("closes") and f"Closes {_day(job['closes'])}"]))


def naming(jobs, bit):
    """Internships open in the US or remote whose ad names this class year. The home page counts the same ones."""
    return unique(j for j in listed(jobs) if j["kind"] == "intern" and near(j) and j.get("who", 0) & bit)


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
    """Ads that take undergraduates first, then other ads that name a year, then the newest."""
    lines = ["| Company | Job | Where | Pay | Who can apply | Posted |", "|:--|:--|:--|:--|:--|:--|"]
    for job in sorted(jobs, key=lambda j: (j.get("who", 0) & 15 > 0, bool(j.get("who")), j["posted"]), reverse=True):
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


def _years_md(jobs):
    return " · ".join(f"[{one.replace(' ', '\u00a0')}]({SITE}/?year={bit}) ({len(naming(jobs, bit)):,})" for bit, one, _ in YEARS)


def readme(path: Path, jobs, stats, table):
    year = season(date.fromisoformat(stats["date"]))
    summer = [j for j in unique(j for j in listed(jobs) if near(j)) if for_summer(j, year)]
    sections = []
    for slug, name in sorted(FIELD_NAMES.items(), key=lambda f: -sum(j["field"] == f[0] for j in summer)):
        rows = sorted((j for j in summer if j["field"] == slug), key=lambda j: known(j)[1])
        if rows:
            sections.append(f"### {name}\n\n{_readme_table(spread(rows, README_ROWS, 2))}\n\n**[All {len(rows):,} {name} internships for summer {year} →]({SITE}/?field={slug}&summer={year})**")
    jump = " · ".join(f"[{name}](#{re.sub(r'[^a-z -]', '', name.lower()).replace(' ', '-')})" for name in (part.split("\n")[0][4:] for part in sections))
    sections.insert(0, f"## Summer {year} internships\n\n**{len(summer):,} open in the US or remote.** Jump to: {jump}")
    blocks = {
        "NUMBERS": f"**{stats['listed']:,} jobs today**, picked from {stats['openings']:,} openings on {stats['boards']:,} career pages. Updated {stats['date']}.",
        "AGE": f"**{stats['old_share']}%** of the junior, new-grad and intern jobs on company pages were posted more than 90 days ago. They may be always-open ads or forgotten ones, so the list leaves them out, unless the title names an upcoming year, such as “Summer {date.fromisoformat(stats['date']).year + 1}”.",
        "SHARE": f"**{stats['fake_share']}%** of the “entry-level” and “junior” jobs we could judge ask for 2 or more years of experience.",
        "YEARS": _years_md(jobs),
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


def feed(title, url, jobs, page=None):
    """`page` is where a reader lands, for feeds that have no page of their own."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entries = "".join(
        f"<entry><id>{escape(j['url'])}</id><title>{escape(j['company'])}: {escape(j['title'])}</title><link href=\"{escape(j['url'])}\"/>"
        f"<updated>{j['posted']}T00:00:00Z</updated><summary>{escape(' · '.join(filter(None, [_where(j, 90), j['pay']])))}</summary></entry>\n"
        for j in jobs
    )
    return (
        f'<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom"><id>{url}</id><title>{escape(title)}</title>'
        f'<link href="{escape(page or url)}"/><link rel="self" href="{url}feed.xml"/><updated>{now}</updated><author><name>Actually Entry-Level</name></author>\n{entries}</feed>\n'
    )


def _logo_html(job, root):
    logo = known(job)[0]
    if logo:
        _, color, mark = BRANDS[logo]
        return f'<img class="logo" style="background:{color}" src="{root}logos/{mark}" width="44" height="44" alt="" loading="lazy">'
    letter = re.search(r"\w", job["company"])
    return f'<span class="logo" aria-hidden="true">{escape(letter[0].upper() if letter else "?")}</span>'


def _years_html(who):
    tags = "".join(f'<i{" class=\"in\"" if who & bit else ""}>{tag}</i>' for bit, tag in YEAR_TAGS)
    return f'<span class="pips" role="img" aria-label="Open to: {escape(fit({"who": who}))}">{tags}</span>'


def _row_html(job, root=""):
    """The first paint and field pages share the layout of row() in docs/app.js."""
    spot = _where(job, 70)
    rules = [
        job["pay"] and f"<b>{escape(job['pay'])}</b>",
        job.get("closes") and f"Closes {_day(job['closes'])}",
        job.get("gpa") and f"{escape(str(job['gpa']))} GPA",
        job["remote"] and "remote" not in spot.lower() and "Remote",
        job["no_visa"] and ("US citizens only" if federal(job) else "No visa sponsorship"),
        job["board"].startswith("community/") and "From a student list",
    ]
    facts = (_years_html(job["who"]) if job.get("who") else "") + "".join(f"<span>{t}</span>" for t in rules if t)
    more = "".join(f'<a href="{escape(j["url"])}" rel="nofollow noopener">{escape(_where(j, 70) or j["title"])}</a>' for j in job["also"])
    return (
        f'<li>{_logo_html(job, root)}<div class="job"><p>{escape(job["company"])}</p><a class="t" href="{escape(job["url"])}" rel="nofollow noopener">{escape(job["title"])}</a>'
        f'<p class="dim">{escape(spot)}</p></div><p class="facts">{facts}</p><time datetime="{job["posted"]}">{_day(job["posted"])}</time>'
        f"{f'<details><summary>{len(job["also"])} more posting{"s" * (len(job["also"]) > 1)}</summary>{more}</details>' if more else ''}</li>"
    )


def _page(template, root, version, title, description, path, body):
    nav = "".join(f'<a href="{root}{slug}/">{escape(name)}</a>' for slug, name in FIELD_NAMES.items())
    values = {"TITLE": escape(title), "DESCRIPTION": escape(description), "URL": f"{SITE}/{path}", "ROOT": root, "NAV": nav, "BODY": body, "SITE": SITE, "REPO": REPO, "VERSION": version}
    values["KIND"] = "plain" if path else "home"
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m[1]], template)


def _tile_html(roles):
    """The first paint of the wall. tile() in docs/app.js draws the same thing."""
    logo = known(roles[0])[0]
    name, color, mark = BRANDS.get(logo, (roles[0]["company"], "", ""))
    size = "xl" if len(roles) >= 40 else "wide" if len(roles) >= 15 else ""
    look = f'style="background:{color}" data-ink="{"dark" if _light(color) else "light"}"' if color else ""
    picture = f'<img src="logos/{mark}" alt="">' if mark else ""
    return f'<li class="tile {size}" {look}><a href="#at={quote(logo or roles[0]["company"], safe="")}">{picture}<b>{escape(name)}</b><span class="n">{len(roles)}</span></a></li>'


def _light(color):
    """White text would be hard to read on it. light() in docs/app.js is the same sum."""
    parts = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    red, green, blue = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue > 0.29


def _home(first, year, updated):
    def pick(name, label, choices):
        return f'<select name="{name}" aria-label="{label}">{"".join(f"""<option value="{value}">{escape(text)}</option>""" for value, text in choices)}</select>'

    def order(value, text, extra=""):
        return f'<label{extra}><input type="radio" name="sort" value="{value}"{"" if value else " checked"}>{text}</label>'

    firms = defaultdict(list)
    for job in first:
        firms[known(job)[0] or job["company"]].append(job)
    wall = sorted(firms.values(), key=lambda roles: (known(roles[0])[1], -len(roles)))
    return f"""<form id="filters" role="search">
<h1 class="ask">Who has {pick("field", "Field", (("", "any"), *IN_WORDS.items()))} {pick("kind", "Job type", (("intern", "internships"), ("entry", "first jobs"), ("", "internships or first jobs")))} for {pick("year", "Your class year", (("", "anyone"), (1, "a freshman"), (2, "a sophomore"), (4, "a junior"), (8, "a senior"), (16, "a grad student")))} {pick("place", "Location", (("us", "in the US"), ("remote", "working remotely"), ("", "anywhere")))}</h1>
<p id="count" aria-live="polite">{len(first):,} internships at {len(firms):,} companies</p><p id="note" class="note">Updated {_day(updated)}</p>
<section id="ten" aria-labelledby="tenhead" hidden><div class="tenhead"><h2 id="tenhead"></h2><p id="tensaid" role="status"></p></div><ol></ol><button id="tenmore" type="button" hidden>Give me 10 more</button></section>
<p id="nudge">Pick what you want and your year up there, and get the 10 to apply to today.</p>
<div class="controls"><input type="search" name="q" placeholder="Job, company or city" aria-label="Search jobs, companies or cities" autocomplete="off">
<details class="only"><summary>Filters<span id="on"></span></summary><div>
<label id="sure" hidden><input type="checkbox" name="sure" value="1">Only ads that name my year</label>
<label><input type="checkbox" name="summer" value="{year}">Summer {year} only</label>
<label><input type="checkbox" name="pay" value="1">Shows pay</label>
<label><input type="checkbox" name="visa" value="1">Hide jobs that rule out sponsorship</label>
<label>My GPA <input type="number" name="gpa" min="0" max="4" step="0.01" placeholder="3.2" inputmode="decimal"></label>
</div></details><div class="order"><div role="radiogroup" aria-label="Order">{order("", "Most openings")}{order("pay", "Best pay")}{order("closes", "Closing soon")}{order("newest", "Just posted")}{order("match", "Fits my résumé", " hidden")}</div>
<button id="openme" type="button" aria-expanded="false" aria-controls="me">Match my résumé</button><button type="reset" hidden>Start over</button></div></div></form>
<div class="own-tools"><h1>Saved jobs</h1><p>Kept in this browser only. <a href="#">Back to the wall</a></p></div>
<section id="me" class="panel" aria-label="Your résumé" hidden>
<div><p>Your résumé stays in this browser.</p><div class="acts"><label class="button" for="cv">Choose a PDF</label><input type="file" id="cv" accept=".pdf,.txt,application/pdf,text/plain"></div>
<textarea id="cvtext" aria-label="Résumé text" placeholder="Or paste your résumé or skills here"></textarea>
<div class="acts"><button type="button" class="go" id="readcv">Find my skills</button><span id="cvsaid" role="status"></span></div></div>
<div><h2>Your skills</h2><div id="chips"></div><div class="acts"><input id="addskill" list="skillnames" placeholder="Add a skill" aria-label="Add a skill"><button type="button" id="clearme" hidden>Clear all</button></div><datalist id="skillnames"></datalist></div></section>
<section id="results"><noscript><p class="note">The wall needs JavaScript. Browse by field at the bottom of this page.</p></noscript>
<p id="learn" class="note" hidden></p>
<ol id="wall" class="wall-of">{"".join(map(_tile_html, wall[:48]))}</ol>
<ol id="jobs" class="jobs"></ol>
<button id="more" type="button" hidden>Show more</button></section>
<dialog id="firm" aria-labelledby="firmname"><div class="top"><img alt="" hidden><h2 id="firmname" tabindex="-1" autofocus></h2><button type="button" id="shut" aria-label="Close">Close</button></div><ol class="jobs"></ol></dialog>"""


def site(docs: Path, template: str, jobs, stats, table):
    # Both build on this module, so they can only be loaded once it is ready.
    from . import alerts
    from . import wall as marked

    pages = {}
    here = unique(listed(jobs))
    (docs / "search.json").write_text(_search(here))
    (docs / "brands.js").write_text("// Made from data/known.csv by bot/render.py. Do not edit.\nglobalThis.BRANDS = " + json.dumps(BRANDS, ensure_ascii=False, separators=(",", ":")) + ";\n")
    # In every address below, so a browser never mixes today's page with yesterday's script or jobs.
    parts = sorted(path for path in docs.iterdir() if path.suffix in (".js", ".css") or path.name == "search.json")
    version = hashlib.sha256(b"".join(path.read_bytes() for path in parts)).hexdigest()[:8]
    year = season(date.fromisoformat(stats["date"]))
    open_here = [j for j in here if near(j)]
    # The wildest ones first.
    ads = sorted(wall(table), key=lambda r: (-r[1]["worst"]["years"], r[0]))[:12]
    examples = "".join(marked.sheet(row["worst"], i > 0) for i, (_, row) in enumerate(ads))
    no_ads = "" if ads else " hidden"
    pages["extension/"] = (
        "The Chrome extension: check a job ad in one click",
        "Stamps entry-level job ads that ask for 2+ years of experience. Free, open source, and nothing leaves your browser.",
        marked.EXTENSION_PAGE,
    )
    scripts = lambda *names: "".join(f'<script src="{name}.js?v={version}" defer></script>' for name in names)
    pages["check/"] = (
        "Is that entry-level job actually entry-level?",
        "Paste a job ad and see the line that asks for years of experience. Free, and nothing leaves your browser.",
        f"""<div class="desk"><div><h1>Paste a job ad. See if it’s really entry-level.</h1>
<p class="lead">You get a stamp, and the line that gives it away. Nothing you paste leaves your browser.</p>
<form id="tool" hidden><textarea id="ad" aria-label="Job ad" placeholder="Paste the whole ad here, title first"></textarea><div class="acts"><button class="go">Check it</button><a href="../extension/">Get it as a Chrome extension</a></div></form><noscript><p>The checker needs JavaScript.</p></noscript></div>
<div><div id="paper" aria-live="polite">{examples}</div><div class="acts"><button id="share"{no_ads}>Share picture</button><button id="save"{no_ads}>Save picture</button><button id="next"{no_ads}>Another real one</button><span id="said" class="small" role="status"></span></div></div></div>
<p><a href="../wall/">See every ad on the wall</a></p>{scripts("../rules", "../check", "../sheet", "../tool")}""",
    )
    pages["alerts/"] = (
        "Get emailed new internships",
        "One email a day with the new internships in your field. Free, and you can stop any time.",
        alerts.page(),
    )
    first = [j for j in open_here if j["kind"] == "intern"]
    pages[""] = (
        f"Who has Summer {year} internships for your year",
        f"Browse {len(first):,} US and remote internships. Pick your class year and the ads that want a different one disappear. Pay, GPA requirements and deadlines where listed.",
        _home(first, year, stats["date"]) + scripts("brands", "goals", "skills", "app"),
    )
    for slug, name in FIELD_NAMES.items():
        rows = [j for j in here if j["field"] == slug]
        pages[f"{slug}/"] = (
            f"{name}: real entry-level jobs",
            f"{len(rows):,} entry-level {name.lower()} jobs and internships from company career pages. The bot leaves out the ones that ask for 2+ years of experience. Updated {stats['date']}.",
            f"""<h1>{escape(name)}</h1><p class="lead">{len(rows):,} entry-level jobs and internships. The bot left out the ones that ask for 2+ years. US and remote first. Updated {_day(stats['date'])}.</p><p class="links"><a href="../?field={slug}&amp;kind=">Search and filter</a><a href="feed.xml">RSS</a></p><ol class="jobs">{''.join(_row_html(job, "../") for job in spread(sorted(rows, key=lambda j: (not near(j), known(j)[1])), FIELD_ROWS))}</ol>"""
            + (f'<p>These are the first {FIELD_ROWS}. <a href="../?field={slug}&amp;kind=&amp;place=">See all {len(rows):,}</a></p>' if len(rows) > FIELD_ROWS else ""),
        )
    pages["wall/"] = (
        "“Entry-level” jobs that want 2+ years of experience",
        "Ads for starter jobs and internships that ask for 2 or more years of experience, quoted from the ads themselves.",
        marked.page(jobs),
    )
    for path, (title, description, body) in pages.items():
        folder = docs / path
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(_page(template, "../" * path.count("/"), version, title, description, path, body))
        if path not in ("wall/", "extension/", "check/", "alerts/"):
            rows = [j for j in here if j["kind"] == "intern" and near(j) and (not path or j["field"] == path[:-1])]
            rows = spread(sorted(rows[:400], key=lambda j: j["posted"], reverse=True), 60)
            (folder / "feed.xml").write_text(feed(title, f"{SITE}/{path}", rows))
    # GitHub shows this for any address that does not exist, however deep, so its links start at the top.
    lost = '<h1>This page doesn’t exist</h1><p class="lead">The job or page may have moved. <a href="{0}/">See who has internships for your year</a></p>'.format(SITE)
    (docs / "404.html").write_text(_page(template, f"{SITE}/", version, "Page not found", "This page does not exist.", "404.html", lost))
    for bit, _, many in YEARS:
        path = f"year/{YEAR_FEEDS[bit]}/"
        (docs / path).mkdir(parents=True, exist_ok=True)
        rows = spread(sorted(naming(jobs, bit), key=lambda j: j["posted"], reverse=True), 60)
        (docs / path / "feed.xml").write_text(feed(f"Internships that name {many}", f"{SITE}/{path}", rows, f"{SITE}/?year={bit}"))
    urls = "".join(f"<url><loc>{SITE}/{path}</loc><lastmod>{stats['date']}</lastmod></url>" for path in pages)
    (docs / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')
    (docs / "api" / "companies.json").write_text(_lines({n: {k: r[k] for k in ("real", "fake", "score")} for n, r in sorted(table.items())}))
    (docs / "api" / "stats.json").write_text(json.dumps(stats, indent=1) + "\n")


def _search(rows):
    """What the search box needs and nothing else: api/jobs.json is several times larger."""
    place = lambda j: [j["posted"], j["url"], j["where"], j["pay"], near(j) | j["remote"] << 1 | j["no_visa"] << 2 | federal(j) << 3 | j["board"].startswith("community/") << 4, j.get("who", 0), j.get("gpa", ""), j.get("closes", ""), j.get("skills", [])]
    return "[\n" + ",\n".join(
        json.dumps([j["title"], j["company"], j["field"], j["kind"], [place(k) for k in (j, *j["also"])], *(known(j) if known(j)[1] < 3 else ())], ensure_ascii=False, separators=(",", ":")) for j in rows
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
