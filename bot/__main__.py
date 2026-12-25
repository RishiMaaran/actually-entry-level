"""The daily run: find boards, read them, judge the postings, rewrite the pages."""

import csv
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import alerts, classify, render, seasons, skills, who
from .fetch import _money, DAYS_PER_ROUND, its_day, scan
from .grow import discover

ROOT = Path(__file__).parent.parent
API = ROOT / "docs" / "api"
BOARDS = ROOT / "data" / "boards.csv"
BLOCKED = ROOT / "data" / "blocked.csv"  # boards to leave out for good: companies that asked, mass-posted ads, boards that are not public or have dead links
SEASONS = ROOT / "data" / "seasons.csv"  # when each internship opened and closed, for next year
HISTORY = ROOT / "data" / "history.csv"
RULES = ROOT / "data" / "rules.sha256"
PROBLEM = ROOT / "problem.txt"  # what publish.sh reports after the rest is online
ALERTS = ROOT / "alerts.json"  # what bot/alerts.py mails out after the site is online
STALE_DAYS = 90  # open longer than this: probably a ghost job
OLDEST = 300  # too old even for a title that names an upcoming year
# Workday turns most of GitHub's computers away, and "sitemap" is a handful of employers, where one bad day looks like a collapse.
OFTEN_REFUSES = {"workday", "sitemap"}  # a day without these is normal and not a broken run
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
    age = (today - date.fromisoformat(posted)).days
    if age > OLDEST or classify.season_over(title, today):
        return True
    year = max(map(int, re.findall(r"(?<!\d)20\d\d(?!\d)", title)), default=None)
    if year and year >= (today + timedelta(days=120)).year:  # in December, this year's jobs are not upcoming
        return False
    if year and year < today.year:
        return True
    return age > STALE_DAYS


def _iso(text) -> str:
    m = re.match(r"\d{4}-\d\d-\d\d", text or "")
    return m[0] if m else ""


_NUMBER = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s?(k\b)?"
_SIGN = r"(?:(?:US|CA?)?[$€£]|\b(?:USD|CAD|EUR|GBP)\b\s?\$?)"
_CODE = r"(?:\s?(USD|CAD|EUR|GBP)\b)?"
_PER = r"(?:\s*\(?(?:/\s?(?:per )?|\b(?:per|an?|each)\b[ -]?)\s?(hour|hr|week|wk|bi-?weekly|month|mo|year|yr|annum)\b\.?|\s*[/,(]?\s?(hourly|weekly|bi-?weekly|monthly|annually|annual|yearly)\b)?"
_AMOUNT = re.compile(rf"({_SIGN})\s?{_NUMBER}{_CODE}{_PER}(?:\s*(?:-|–|—|to\b|and\b)\s*{_SIGN}?\s?{_NUMBER}{_CODE}{_PER})?", re.I)
_PAY_CUE = re.compile(r"\b(?:pay|pays|(?<!-)paid|salary|(?<!incentive )compensation|wages?|remuneration|(?:hourly|monthly|weekly|base|program) (?:rate|range))\b", re.I)
_PERIOD = re.compile(r"\b(?:hourly|weekly|monthly|annual(?:ly|ized)?|yearly)\b", re.I)
# Money that is not the wage: extras before or after the amount, and what a company earned, raised or manages.
_NOT_PAY = re.compile(
    r"\b(?:stipends?|bonus(?:es)?|allowances?|reimburs\w*|tuition|housing|rent|relocat\w*|401|insurance|rais(?:ed|ing)|revenues?|funding|valuation|sales|assets|budgets?|donat\w*|equity|stock|commissions?|differentials?|premiums?"
    r"|referrals?|scholarships?|coverage|lifetime|fees?|costs?|sav(?:e|ings)|bill(?:ed|ing)|overtime|experienced|senior|per diem|meals?|vouchers?|OTE|up to|minimum wage|contribut\w*|match(?:ing)?|earning potential|incentives?|typically|clients?|customers?)\b", re.I
)
_AFTER_NOT_PAY = re.compile(r"^[\s(,-]{0,3}(?:[mb]n?\b|(?:SGD|AUD|NZD|HKD|MXN)\b|million|billion|trillion|%|(?!plus|and|with)(?:[\w-]+ ){0,2}(?:stipends?|bonus(?:es)?|allowances?|reimbursement|differentials?|funding|raised|OTE|commissions?|insurance)\b|(?:paid )?training|\(training|per (?:point|visit|day|semester|unit)|for (?:housing|rent|meals|relocation|travel))", re.I)
_LIKELY = {"hour": (7.25, 200), "week": (200, 7000), "biweek": (500, 14000), "month": (500, 25000), "year": (18000, 500000)}  # outside of this it is something else


def _period(text) -> str:
    text = (text or "").lower()
    return "hour" if text[:1] == "h" else "biweek" if text[:2] == "bi" else "week" if text[:1] == "w" else "month" if text[:1] == "m" else "year" if text else ""


def pay_in(text) -> str:
    """The pay named in the ad itself, for the systems that have no pay field. Extras and company figures do not count."""
    found, last = [], ""
    for line in classify.to_lines(text):
        for m in _AMOUNT.finditer(line):
            sign, low, low_k, code, per, per_ly, high, high_k, high_code, high_per, high_ly = m.groups()
            before = line[: m.start()][-120:]
            if len(re.findall(r"\w+", before)) < 4 and not _PAY_CUE.search(before) and len(last) < 90:
                before = f"{last} {before}"  # "Pay range:" on a line of its own
            cues = list(_PAY_CUE.finditer(before))
            period = _period(high_per or high_ly or per or per_ly)
            about, rest = before[cues[-1].start() :] if cues else before, line[m.end() :]
            if period == "hour":  # "a stipend of $24/hour (stipends are taxed)" is a wage
                about, rest = about.replace("stipend", ""), rest.replace("(stipends", "(")
            if _NOT_PAY.search(about) or _AFTER_NOT_PAY.match(rest):
                continue
            if not cues and period != "hour":
                continue
            low, high = float(low.replace(",", "")), float((high or low).replace(",", ""))
            if high_k and not low_k and low < 1000:  # "$100-120K"
                low_k = high_k
            low, high = low * (1000 if low_k else 1), high * (1000 if high_k or (low_k and not m[7]) else 1)
            if not period:
                said = _PERIOD.findall(before)
                # "Compensation ranges from $34 to $48" can only be an hour.
                period = _period(said[-1]) if said else "year" if low >= 20000 else "hour" if m[7] and 12 <= low < high <= 120 else ""
            if period and _LIKELY[period][0] <= low <= high <= min(_LIKELY[period][1], 5 * low):
                sign = sign.upper()
                after = re.match(r"[\s(]{1,2}(USD|CAD|EUR|GBP)\b", line[m.end() :])  # "$20 - $30/hr (CAD)"
                currency = high_code or code or (after and after[1]) or ("CAD" if sign[0] == "C" else "EUR" if "€" in sign else "GBP" if "£" in sign else sign[:3] if sign[0] in "EG" else "USD")
                found.append((period, currency.upper(), low, high))
        last = line
    if not found:
        return ""
    period, currency = found[0][:2]
    same = [f for f in found if f[:2] == (period, currency)]
    return _money(min(f[2] for f in same), max(f[3] for f in same), currency, {"biweek": "bi-week"}.get(period, period))


_STATE_CODES = dict(zip(
    "alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada"
    "|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming|district of columbia".split("|"),
    _STATES.lower().split("|"),
))
_PROVINCES = {"ontario", "on", "quebec", "québec", "qc", "british columbia", "bc", "alberta", "ab"}
_REGIONS = {*_STATE_CODES.values(), *_PROVINCES, *"canada|united kingdom|uk|england|ireland|germany|france|netherlands|spain|italy|switzerland|poland|israel|india|japan|china|australia|brazil|mexico".split("|")}
_LEGAL = re.compile(r"\b(?:incorporated|inc|llc|llp|lp|ltd|limited|plc|gmbh|corp|corporation|co|company|holdings?|technologies|technology|group|usa|us|the)\b")
_SEASON = re.compile(r"\b(summer|winter|spring|fall|autumn)\b(?:\s*['’]?(\d\d)\b)?|\b20(\d\d)\b|['’](\d\d)\b")
_KIND = re.compile(r"\b(?:(intern)(?:ship)?s?|co-?op)\b")
_VAGUE = re.compile(r"\bunited states(?: of america)?\b|\busa?\b|\bu\.s\.(?:a\.)?|\b(?:remote|hybrid|on-?site|in-?office|(?:multiple|various|several) locations|locations?|flexible|anywhere|virtual|hq|headquarters|corporate|hub|office|nationwide)\b")


def _words(text) -> str:
    text = re.sub(r"['’]|&|\s\+\s|\band\b", lambda m: "" if m[0] in "'’" else " ", text)
    return " ".join(re.findall(r"[^\W_]+(?:\+\+|#)?", text))  # C, C++ and C# are different jobs


def _places(where) -> set:
    """(city, state and country) for each place that names one: nothing for "Remote" or "United States"."""
    found = set()
    where = re.sub(rf"\b({_STATES})\b *-", r"\1, ", re.sub(rf"(?<=\w) ({_STATES})(?=$|\W)", r", \1", where.replace("D.C.", "DC")))  # "Torrance CA", "IL-Bloomington"
    for place in re.split(r"[·;|]|\bor\b", where.lower()):
        for text in (re.sub(r"\(.*?\)", " ", place), re.sub(r"[()]", ",", place)):  # "Austin (HQ)", but also "USA (Austin)"
            parts = list(filter(None, map(_words, re.split(r"[,>]| [-–] ", _VAGUE.sub(" ", text)))))
            if parts:
                break
        else:
            continue
        if len(parts) > 2 and re.match(r"\d+ ", parts[0]):  # "201 Spear Street, San Francisco, CA"
            del parts[0]
        state = lambda part: part in _STATE_CODES.values() or (part in _STATE_CODES and part not in ("new york", "washington"))
        if len(parts) > 1 and state(parts[0]):  # "CA, Santa Clara"
            parts = [parts[1], parts[0], *parts[2:]]
        city = "" if state(parts[0]) else {"new york city": "new york", "nyc": "new york", "sf": "san francisco", "montréal": "montreal"}.get(parts[0], parts[0])
        rest = {_STATE_CODES.get(part, part) for part in (parts[1:] if city else parts)}
        found.add((city, frozenset(rest | {"canada"} if rest & _PROVINCES else rest)))
    return found


def _ad(job):
    """What two copies of an ad share: (company and role), (seasons, years, intern or co-op), places."""
    company, title = job["company"].lower(), job["title"].lower()
    seasons = list(_SEASON.finditer(title))
    named = (
        frozenset(m[1].replace("autumn", "fall") for m in seasons if m[1]), frozenset(m[2] or m[3] or m[4] for m in seasons if m[2] or m[3] or m[4]),
        frozenset(m[1] or "co-op" for m in _KIND.finditer(title)),
    )
    return (_words(_LEGAL.sub(" ", company)) or company, _words(_KIND.sub(" ", _SEASON.sub(" ", title)))), named, _places(job["where"])


def _covers(big, small) -> bool:
    """The place is the same or wider. "New York, Seattle" is two cities, so only a state or country may be missing."""
    (big_city, big_rest), (city, rest) = big, small
    if not city:
        return bool(rest & big_rest)
    return city == big_city and (not (rest and big_rest) or bool(rest & big_rest)) and rest - big_rest <= _REGIONS


def _inside(small, big) -> bool:
    """Every place of one ad is also in the other."""
    return all(any(_covers(b, s) for b in big) for s in small)


def _by_role(jobs) -> dict:
    """Internships with their _ad, grouped by company and role."""
    groups = defaultdict(list)
    for job in jobs:
        if job["kind"] == "intern":
            key, named, places = _ad(job)
            groups[key].append((job, named, places))
    return groups


def _apart(a, b) -> bool:
    """Both ads name a season, year or kind and neither includes the other: "Spring 2027" and "Winter 2027"."""
    return any(x and y and not (x <= y or y <= x) for x, y in zip(a, b))


def _other_years(a, b) -> bool:
    return bool(a["who"] and b["who"] and not a["who"] & b["who"])


def one_each(jobs: dict) -> dict:
    """One record per internship. A copy only goes when the kept one has all its places, so no city gets lost."""
    jobs = dict(jobs)
    for group in _by_role(jobs.values()).values():
        if len(group) == 1:
            continue
        # With a spring and a summer ad, one without a season could be either, so it cannot stand in for them.
        clash = any(_apart(a[1], b[1]) for i, a in enumerate(group) for b in group[:i])
        group.sort(key=lambda ad: (
            not ad[0]["board"].startswith("community/"), bool(render.listed([ad[0]])), len(ad[2]),
            sum(map(bool, (*ad[1], *(ad[0][key] for key in ("who", "gpa", "closes", "pay", "skills"))))), ad[0]["posted"], ad[0]["id"],
        ), reverse=True)
        kept = []
        for job, named, places in group:
            same = next((
                k for k, k_named, k_places in kept if all(y <= x or not (x or clash) for x, y in zip(k_named, named)) and _inside(places, k_places) and not _other_years(k, job)
                and (k["us"] or not job["us"] or places or not k_places)  # "United States" is vague, but it is not covered by Toronto
            ), None)
            if not same:
                kept.append((job, named, places))
                continue
            del jobs[job["id"]]
            if job["us"]:  # "Pittsburgh" alone does not say so, "Pittsburgh, PA" does
                jobs[same["id"]] = {**jobs[same["id"]], "us": True}
    return jobs


def unseen(jobs: dict, before: dict) -> list:
    """Today's new jobs, without the ones that were listed yesterday as another copy."""
    listed = _by_role(render.listed(before.values()))

    def seen(job):
        key, named, places = _ad(job)
        return any(
            not _apart(named, b_named) and (_inside(places, b_places) or _inside(b_places, places)) and not _other_years(job, b)
            for b, b_named, b_places in listed.get(key, [])
        )
    return [j for i, j in jobs.items() if i not in before and not seen(j)]


def record(job, board, old, today) -> dict:
    """The published fields of one posting. Descriptions are read, judged and thrown away."""
    if "description" in job:
        verdict, years, evidence = classify.judge(job["description"])
        if board["ats"] == "usajobs":
            text = " ".join(classify.to_lines(job["description"]))
            no_visa = bool(_FEDERAL_CLOSED.search(text)) and not _FEDERAL_OPEN.search(text)
        else:
            no_visa = job.get("no_visa") or classify.no_visa(job["description"])
        pay = job.get("pay", "") or pay_in(job["description"])
        unpaid = pay == "Unpaid" or classify.unpaid(job["description"])
        judged = {"verdict": verdict, "years": years, "evidence": evidence, "no_visa": no_visa, "unpaid": unpaid, "pay": pay, "skills": skills.read(job["description"])}
    else:
        judged = {key: old[key] for key in ("verdict", "years", "evidence", "no_visa", "unpaid", "pay", "skills")}
    title, company = " ".join(job["title"].split()), " ".join((job["company"] or board["name"]).split())
    claim = classify.claim(title)
    kind = claim or job.get("kind")
    if board["ats"] == "usajobs":
        # The government lists its own closing dates. Of the years, only what the title says is sure: "Law Clerk (2L)".
        judged |= {"who": who.who(title, [], today, company) if kind == "intern" else 0, "gpa": "", "closes": _iso(job["rev"])}
    elif "description" in job:
        judged |= who.read(title, job["description"], today, company=company) if kind == "intern" else who.NOTHING
    else:
        judged |= {key: old[key] for key in who.NOTHING}
    if judged["verdict"] == "fake" and (not claim or classify.wide(title)):
        # The title did not promise a starter job: a federal one is known by its pay grade, and "Junior/Mid"
        # covers experienced people too. So it cannot go on the wall.
        judged |= {"verdict": "unclear", "years": 0, "evidence": ""}
    posted = job["posted"] or today.isoformat()
    return {
        "id": job["id"], "title": title, "company": company, "url": job["url"],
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
        if broken - OFTEN_REFUSES:
            PROBLEM.write_text(problem + "\n")

    jobs = one_each(jobs)
    rows = list(jobs.values())
    alerts.prepare(unseen(jobs, before), today, ALERTS)
    stats = {"date": today.isoformat(), "boards": hiring, "openings": opened, **render.summary(rows)}
    save(rows)
    seasons.update(rows, today, SEASONS)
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
