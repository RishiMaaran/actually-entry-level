"""The daily run: find boards, read them, judge the postings, rewrite the pages."""

import csv
import hashlib
import json
import random
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import alerts, classify, render, skills, who
from .fetch import DAYS_PER_ROUND, its_day, scan
from .grow import discover

ROOT = Path(__file__).parent.parent
API = ROOT / "docs" / "api"
BOARDS = ROOT / "data" / "boards.csv"
BLOCKED = ROOT / "data" / "blocked.csv"  # boards to leave out for good: companies that asked, mass-posted ads, boards that are not public or have dead links
HISTORY = ROOT / "data" / "history.csv"
RULES = ROOT / "data" / "rules.sha256"
PROBLEM = ROOT / "problem.txt"  # what publish.sh reports after the rest is online
ALERTS = ROOT / "alerts.json"  # what bot/alerts.py mails out after the site is online
STALE_DAYS = 90  # open longer than this: probably a ghost job
DEAD_AFTER = 7  # days a board may be missing before it is only checked on Sundays

_STATES = "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC"
_US = re.compile(
    rf"\bUnited States\b|\bAny SpaceX Site\b|\bU\.?S\.?A?\b|,\s*(?:{_STATES})\b|\b(?:New York|NYC|San Francisco|Bay Area|Los Angeles|Chicago|Boston|Seattle|Austin|Denver|Atlanta"
    r"|Miami|Houston|Dallas|Philadelphia|San Diego|Palo Alto|Mountain View|California|Texas|Florida|Massachusetts|Illinois|Colorado|Washington|Virginia|Ohio|Michigan|Pennsylvania|North Carolina|Arizona|Minnesota|Utah|Tennessee|Maryland|New Jersey)\b"
)
# Countries, plus the big cities of those whose two-letter code is also a state ("Berlin, DE", "Bogota, CO").
_NOT_US = re.compile(
    r"\b(?:Canada|India|Indonesia|Israel|Germany|Deutschland|United Kingdom|UK|Mexico|Brazil|Australia|Ireland|Poland|Spain|France|Colombia|Argentina|Morocco|Albania|Panama|Gabon|Moldova|Montenegro"
    r"|Berlin|Munich|München|Hamburg|Frankfurt|Cologne|Köln|Stuttgart|Düsseldorf|Dusseldorf|Leipzig|Dresden|Heidelberg|Karlsruhe|Nuremberg|Hannover|Bonn|Aachen"
    r"|(?:New )?Delhi|Mumbai|Bengaluru|Bangalore|Hyderabad|Chennai|Pune|Gurgaon|Gurugram|Noida|Kolkata|Ahmedabad|Kochi|Jaipur"
    r"|Bogot[aá]|Medell[ií]n|Cali|Barranquilla|Tel Aviv(?:-Yafo)?|Jerusalem|Haifa|Herzliya|Ramat Gan|Petah Tikva|Jakarta|Bandung|Surabaya|Bali|Denpasar"
    r"|Buenos Aires|C[oó]rdoba|Rosario|Mendoza|Toronto|Vancouver(?!, WA)|Montr[eé]al|Ottawa|Calgary|Edmonton|Waterloo|Winnipeg|Qu[eé]bec|Casablanca|Rabat|Tirana|Chi[sș]in[aă]u|Podgorica)\b"
)


# How federal postings say that only US citizens and nationals can apply, or that others are a last resort...
_FEDERAL_CLOSED = re.compile(
    r"\bbe (?:an? |all )?(?:U\.?\s?S\.?|United States|American) (?:citizen|national)|\| U\.?S\.? citizen \||\bcitizens? of the United States\b"
    r"|\b(?:U\.?\s?S\.?|United States) citizenship(?! and immigration)|\bcitizenship (?:is )?required\b"
    r"|\bmay apply: (?:U\.?S\.?|United States) citizens|\bnon-?\s?citizens? may (?:only )?be appoint", re.I
)
# ...and how the few exceptions open the job to others.
_FEDERAL_OPEN = re.compile(
    r"\binternational students on valid visas may\b|\bforeign national who meets\b|\bnon-?\s?U\.?S\.? citizens must have resided\b"
    r"|\bcitizens, permanent residents,? and legal residents\b", re.I
)


def is_us(job) -> bool:
    if job.get("country"):
        return job["country"] in ("US", "USA", "United States", "United States of America")
    # Each place on its own: "New York, NY · Berlin, DE" is also a US job.
    return any(_US.search(place) and ("United States" in place or not _NOT_US.search(place)) for place in re.split(r"[·;|]", job["where"]))


def is_stale(title, posted, today) -> bool:
    """A year in the title says more than the posting date: "Summer 2027 Intern" opens a year ahead."""
    year = max(map(int, re.findall(r"(?<!\d)20\d\d(?!\d)", title)), default=None)
    if year and year >= (today + timedelta(days=120)).year:  # in December, this year's jobs are not upcoming
        return False
    if year and year < today.year:
        return True
    return (today - date.fromisoformat(posted)).days > STALE_DAYS


def _iso(text) -> str:
    m = re.match(r"\d{4}-\d\d-\d\d", text or "")
    return m[0] if m else ""


_HOURLY = re.compile(r"\$\s?(\d{2,3}(?:\.\d+)?)(?:\s?USD)?(?:\s*(?:-|–|—|to|and)\s*\$?\s?(\d{2,3}(?:\.\d+)?))?(?:\s?USD)?\s*(?:per|an|/|a)\s?-?\s?(?:hour|hr)\b", re.I)


def hourly(text) -> str:
    """An hourly wage named in the ad itself, for the systems that have no pay field."""
    found = [(float(m[1]), float(m[2] or m[1])) for m in _HOURLY.finditer(text)]
    found = [f for f in found if 10 <= f[0] <= f[1] <= 200]
    if not found:
        return ""
    low, high = round(min(f[0] for f in found)), round(max(f[1] for f in found))
    return f"${low}/hr" if low == high else f"${low}–${high}/hr"


def one_each(jobs: dict) -> dict:
    """Without the student list's copies of ads the bot has read itself."""
    def key(job):
        company = re.sub(r"\b(?:inc|llc|ltd|corp|corporation|co|company|technologies|technology|group|usa|us)\b|[^a-z0-9]", "", job["company"].lower())
        title = re.sub(r"\b(?:20\d\d|summer|intern(?:ship)?s?|co-?op)\b|[^a-z0-9]", "", job["title"].lower())
        return company[:12], title
    own = {key(j) for j in jobs.values() if not j["board"].startswith("community")}
    return {i: j for i, j in jobs.items() if not j["board"].startswith("community") or key(j) not in own}


def record(job, board, old, today) -> dict:
    """The published fields of one posting. Descriptions are read, judged and thrown away."""
    if "description" in job:
        verdict, years, evidence = classify.judge(job["description"])
        if board["ats"] == "usajobs":
            text = " ".join(classify.to_lines(job["description"]))
            no_visa = bool(_FEDERAL_CLOSED.search(text)) and not _FEDERAL_OPEN.search(text)
        else:
            no_visa = job.get("no_visa") or classify.no_visa(job["description"])
        pay = job.get("pay", "") or hourly(job["description"])
        unpaid = pay == "Unpaid" or classify.unpaid(job["description"])
        judged = {"verdict": verdict, "years": years, "evidence": evidence, "no_visa": no_visa, "unpaid": unpaid, "pay": pay, "skills": skills.read(job["description"])}
    else:
        judged = {key: old[key] for key in ("verdict", "years", "evidence", "no_visa", "unpaid", "pay", "skills")}
    title = " ".join(job["title"].split())
    claim = classify.claim(title)
    kind = claim or job.get("kind")
    if board["ats"] == "usajobs":
        judged |= {"who": 0, "gpa": "", "closes": _iso(job["rev"])}  # the government lists its own closing dates
    elif "description" in job:
        judged |= who.read(title, job["description"], today) if kind == "intern" else who.NOTHING
    else:
        judged |= {key: old[key] for key in who.NOTHING}
    if judged["verdict"] == "fake" and (not claim or classify.wide(title)):
        # The title did not promise a starter job: a federal one is known by its pay grade, and "Junior/Mid"
        # covers experienced people too. So it cannot go on the wall.
        judged |= {"verdict": "unclear", "years": 0, "evidence": ""}
    posted = job["posted"] or today.isoformat()
    return {
        "id": job["id"], "title": title, "company": " ".join((job["company"] or board["name"]).split()), "url": job["url"],
        "where": " ".join(job["where"].split()), "us": is_us(job), "remote": bool(job.get("remote") or re.search(r"\bremote\b", f"{job['where']} {title}", re.I)),
        "field": classify.field(title), "kind": kind, **judged, "posted": posted,
        # The government closes its own postings, so an old federal one is still open.
        "stale": board["ats"] != "usajobs" and is_stale(title, posted, today), "board": f"{board['ats']}/{board['slug']}", "rev": job["rev"],
    }


def load() -> dict:
    return {job["id"]: job for path in ("jobs", "rejected", "other") if (API / f"{path}.json").exists() for job in json.loads((API / f"{path}.json").read_text())}


def save(jobs):
    split = {"jobs": [], "rejected": [], "other": []}
    for job in sorted(jobs, key=lambda j: j["id"]):
        split["rejected" if job["verdict"] == "fake" else "jobs" if job["verdict"] == "real" and not job["stale"] else "other"].append(job)
    for name, rows in split.items():
        # One posting per line keeps the daily diff to what changed.
        (API / f"{name}.json").write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]\n")


def main():
    today = datetime.now(timezone.utc).date()
    API.mkdir(parents=True, exist_ok=True)
    with BOARDS.open(newline="") as file:
        # "open" is how many openings the board had when it was last read.
        boards = [{**row, "fails": int(row["fails"]), "open": int(row.get("open") or 0)} for row in csv.DictReader(file)]
    page = lambda b: f"{b['ats']}/{b['slug']}"
    new = [{"ats": a, "slug": s, "name": n, "fails": 0, "open": 0} for a, s, n in discover({(b["ats"], b["slug"].lower()) for b in boards})]
    waiting = {page(b) for b in boards if not its_day(b, today)}  # new boards are read right away
    boards += new
    with BLOCKED.open(newline="") as file:
        blocked = {f"{row['ats']}/{row['slug']}".lower() for row in csv.DictReader(file)}
    boards = [b for b in boards if f"{b['ats']}/{b['slug']}".lower() not in blocked]

    before = {i: j for i, j in load().items() if j["board"].lower() not in blocked}
    # New rules mean every posting has to be read again, so none counts as unchanged.
    rules = hashlib.sha256(Path(classify.__file__).read_bytes() + Path(who.__file__).read_bytes() + Path(skills.__file__).read_bytes()).hexdigest()
    same_rules = RULES.exists() and RULES.read_text().strip() == rules
    known = before if same_rules else {i: {**j, "rev": "old rules"} for i, j in before.items()}
    # A dead board is only tried on Sundays, or on its own day if it is read less than daily anyway.
    due = [b for b in boards if page(b) not in waiting and (b["fails"] < DEAD_AFTER or today.weekday() == 6 or b["ats"] in DAYS_PER_ROUND)]
    random.shuffle(due)  # if the scan runs out of time, it is not the same boards that miss out every day
    jobs, unreadable, gone, read = {}, set(), [], []
    for board, total, found in scan(due, known):
        if total is None:
            gone.append(board)
        elif total < 0:
            unreadable.add(page(board))
        else:
            read.append((board, total))
            for job in found:
                try:
                    row = record(job, board, known.get(job["id"]), today)
                    json.dumps(row, ensure_ascii=False).encode()  # half an emoji cannot be saved
                except Exception as error:  # one odd posting must not stop the day
                    print(f"skip posting {job['id']}: {type(error).__name__}: {error}")
                else:
                    jobs[job["id"]] = row
    # A job board system that is mostly unreadable, or lost a large part of its postings overnight,
    # is broken: it keeps all its old postings while the others go on. Boards that wait for their day
    # are left out of the comparison, or losing all of today's share would look like a small loss.
    system = lambda job: job["board"].split("/")[0]
    asked, failed = Counter(b["ats"] for b in due), Counter(name.split("/")[0] for name in unreadable)
    had = Counter(system(j) for j in before.values() if j["board"] not in waiting)
    have = Counter(system(j) for j in {**{i: j for i, j in before.items() if j["board"] in unreadable}, **jobs}.values())
    broken = {ats for ats in asked | had if failed[ats] > 0.2 * asked[ats] or had[ats] - have[ats] > max(20, 0.4 * had[ats])}
    if "--accept" in sys.argv:
        broken = set()
    # A board that timed out or waits for its day keeps its postings too. If the rules changed, an
    # empty "rev" makes the bot read them again as soon as the board answers.
    kept = {i: j if same_rules else {**j, "rev": ""} for i, j in before.items() if j["board"] in unreadable | waiting or system(j) in broken}
    jobs = {**kept, **jobs}
    for board, total in read:
        board["fails"] = 0
        if board["ats"] not in broken:
            board["open"] = total
    for board in gone:
        if board["ats"] not in broken:  # an outage must not write its boards off
            board["fails"] += 1
            board["open"] = 0
    hiring, opened = sum(b["open"] > 0 for b in boards), sum(b["open"] for b in boards)
    print(f"read {len(read)} boards, {len(gone)} gone, {len(unreadable)} unreadable, {len(waiting)} wait for their day, {opened} openings, {len(jobs)} claim to be entry-level")
    PROBLEM.unlink(missing_ok=True)
    if broken:
        problem = "Too much went missing from " + ", ".join(
            f"{ats} ({failed[ats]} of {asked[ats]} boards unreadable, {had[ats]} postings before, {have[ats]} now)" for ats in sorted(broken)
        ) + ". Its old postings stay up. If the drop is real, run the workflow once with \"accept\" ticked."
        if sum(asked[ats] for ats in asked if ats not in broken) < 0.1 * len(due):
            sys.exit(problem + " Nothing else could be read, so nothing was changed.")
        print(problem)
        PROBLEM.write_text(problem + "\n")

    jobs = one_each(jobs)
    rows = list(jobs.values())
    alerts.prepare([j for i, j in jobs.items() if i not in before], today, ALERTS)
    stats = {"date": today.isoformat(), "boards": hiring, "openings": opened, **render.summary(rows)}
    save(rows)
    RULES.write_text(rules + "\n")
    with BOARDS.open("w", newline="") as file:
        writer = csv.DictWriter(file, ["ats", "slug", "name", "fails", "open"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(boards, key=lambda b: (b["ats"], b["slug"].lower())))
    past = [line for line in HISTORY.read_text().splitlines()[1:] if not line.startswith(stats["date"])] if HISTORY.exists() else []
    HISTORY.write_text("\n".join([",".join(stats), *past, ",".join(map(str, stats.values()))]) + "\n")
    publish(rows, stats, today)


def publish(rows, stats, today):
    table = render.companies(rows)
    render.readme(ROOT / "README.md", rows, stats, table)
    render.site(ROOT / "docs", (ROOT / "bot" / "page.html").read_text(), rows, stats, table)
    (ROOT / "report.md").write_text(render.report(rows, stats, table, today))


if __name__ == "__main__":
    main()
