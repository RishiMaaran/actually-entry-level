"""Clients for public job APIs that need no key: Greenhouse, Lever, Ashby, Workable and USAJOBS.

Workable lists its endpoint at help.workable.com ("Troubleshooting API issues"). USAJOBS publishes
its announcements for reuse: developer.usajobs.gov/guides/terms-of-service. The company lists and
the shape of the Workable answer come from github.com/kalil0321/ats-scrapers (MIT, see NOTICE).
"""

import gzip
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

from .classify import claim
from .render import REPO

AGENT = f"actually-entry-level-bot (+https://github.com/{REPO})"
WORKERS = {"greenhouse": 4, "ashby": 4, "lever": 1, "workable": 2, "usajobs": 1}
# Seconds between requests. api.lever.co/robots.txt asks for one per second;
# Greenhouse answers 429 to short bursts above roughly ten per second;
# Workable documents 10 requests per 10 seconds, but blocked us after about 370 boards at one per second
# and about 500 at one per three seconds.
MIN_GAP = {"greenhouse": 0.25, "ashby": 0.2, "lever": 1.0, "workable": 3.0, "usajobs": 1.0}
DAYS_PER_ROUND = {"workable": 21}  # read each board once in this many days: about 285 a day, well under the block
FIRST_PAUSE = 10  # seconds to hold after a 429, doubled each time
ANSWER_LIMIT = 120  # seconds one answer may take in total, however slowly it drips in
SILENCE_LIMIT = 15 * 60  # an API that gave no usable answer for this long is down for today
SCAN_LIMIT = 3 * 3600  # the whole run has 4 hours on GitHub
_next = dict.fromkeys(WORKERS, 0.0)
_locks = {ats: threading.Lock() for ats in WORKERS}
_give_up_at = dict.fromkeys(WORKERS, float("inf"))
_scan_ends = float("inf")


class Gone(Exception):
    """The board or posting no longer exists."""


class SourceDown(Exception):
    """This API stopped answering, or the scan ran out of time."""


def its_day(board: dict, today: date) -> bool:
    """Whether this board is read today. The others keep the postings they have."""
    days = DAYS_PER_ROUND.get(board["ats"], 1)
    return zlib.crc32(board["slug"].lower().encode()) % days == today.toordinal() % days


def _turn(ats: str):
    """Wait until this API may be asked again."""
    with _locks[ats]:
        while (delay := _next[ats] - time.monotonic()) > 0:  # a 429 can push it back during the sleep
            time.sleep(delay)
        now = time.monotonic()
        if now > min(_give_up_at[ats], _scan_ends):
            raise SourceDown(ats)
        _next[ats] = now + MIN_GAP[ats]


def _answered(ats: str):
    if ats and _give_up_at[ats] != float("inf"):
        _give_up_at[ats] = time.monotonic() + SILENCE_LIMIT


def _read(response) -> bytes:
    ends, parts = time.monotonic() + ANSWER_LIMIT, []
    while part := response.read1(1 << 16):
        parts.append(part)
        if time.monotonic() > ends:
            raise TimeoutError(f"answer took over {ANSWER_LIMIT} seconds")
    if response.length:
        raise http.client.IncompleteRead(b"", response.length)
    return b"".join(parts)


def get(url: str, ats: str = "", tries: int = 3):
    limited = 0
    attempt = 0
    while True:
        if ats:
            _turn(ats)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(request, timeout=40) as response:
                body = _read(response)
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            answer = json.loads(body)
            _answered(ats)
            return answer
        except urllib.error.HTTPError as error:
            if error.code in (404, 410):
                _answered(ats)
                raise Gone(url) from None
            if error.code == 429:
                # Being told to slow down is not a failure of this board, so it gets more patience.
                limited += 1
                if limited > (1 if _scan_ends == float("inf") else 6):  # only the scan has time to wait it out
                    raise
                # Workable answers "Retry-After: 0" while it keeps blocking, so never go below our own pause.
                retry_after = error.headers.get("Retry-After", "")
                wait = min(300, max(FIRST_PAUSE * 2 ** (limited - 1), int(retry_after) if retry_after.isdigit() else 0))
                if ats:
                    _next[ats] = max(_next[ats], time.monotonic() + wait)  # hold every worker on this API, not just this one
                else:
                    time.sleep(wait)
                continue
            attempt += 1
            if attempt == tries or error.code not in (500, 502, 503, 504):
                raise
            time.sleep(5 * 2 ** (attempt - 1))
        except (OSError, ValueError, EOFError, http.client.HTTPException, zlib.error):
            attempt += 1
            if attempt == tries:
                raise
            time.sleep(3 * 2 ** (attempt - 1))


def _day(value) -> str:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, timezone.utc).date().isoformat()
    return (value or "")[:10]


# Checked in this order: "Annual salary, 40 hour week" is a yearly figure.
_PER = [(r"year|annual", ""), (r"hour", "/hr"), (r"bi-?week", " every 2 weeks"), (r"week", "/wk"), (r"month", "/mo"), (r"\bday\b|daily", "/day")]


def _money(low, high, currency, interval) -> str:
    if not low and not high:
        return ""
    sign = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency, f"{currency} " if currency else "")

    def short(n):
        return f"{sign}{n / 1000:.0f}k" if n >= 10000 else f"{sign}{n:,g}"

    text = "–".join(dict.fromkeys(short(n) for n in (low, high) if n))
    per = next((label for pattern, label in _PER if re.search(pattern, interval or "", re.I)), None)
    top = max(low or 0, high or 0)
    if per is None:
        per = "/hr" if top < 300 else ""
    return "" if per == "/hr" and top < 5 else text + per  # "$1/hr" is a form filled in to get past it


def _reread(job: dict, old: dict | None, url: str, ats: str):
    """The posting's own page, or None to go without: gone, or unreadable today."""
    try:
        return get(url, ats)
    except Gone:
        return None
    except SourceDown:
        raise
    except Exception as error:  # one broken posting must not lose the rest of its board
        print(f"skip posting {job['id']}: {type(error).__name__}: {error}")
        if old:
            job["rev"] = old["rev"]  # keep yesterday's verdict and ask again tomorrow
        return None


def greenhouse(slug: str, known: dict):
    base = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    total = 0
    jobs = []
    for item in get(base, "greenhouse")["jobs"]:
        total += 1
        if not claim(item["title"]):
            continue
        job = {
            "id": f"gh-{item['id']}", "title": item["title"], "url": item["absolute_url"],
            "where": (item.get("location") or {}).get("name") or "", "company": "",
            "posted": _day(item.get("first_published") or item.get("updated_at")), "rev": item.get("updated_at") or "",
        }
        old = known.get(job["id"])
        if not old or old["rev"] != job["rev"]:
            detail = _reread(job, old, f"{base}/{item['id']}?pay_transparency=true", "greenhouse")
            if detail is None:
                if old and old["rev"] == job["rev"]:
                    jobs.append(job)
                continue
            job["description"] = detail.get("content") or ""
            pay = next(iter(detail.get("pay_input_ranges") or []), None)
            if pay:
                job["pay"] = _money((pay["min_cents"] or 0) / 100, (pay["max_cents"] or 0) / 100, pay["currency_type"], pay.get("title"))
        jobs.append(job)
    return total, jobs


def lever(slug: str, known: dict):
    items = get(f"https://api.lever.co/v0/postings/{slug}?mode=json", "lever")
    jobs = []
    for item in items:
        if not claim(item["text"]):
            continue
        parts = [item.get("description") or ""]
        for block in item.get("lists") or []:
            parts.append(f"<h3>{block.get('text') or ''}</h3>{block.get('content') or ''}")
        parts.append(item.get("additional") or "")
        where = item.get("categories") or {}
        pay = item.get("salaryRange") or {}
        jobs.append({
            "id": f"lv-{item['id']}", "title": item["text"], "url": item["hostedUrl"],
            "where": " · ".join(where.get("allLocations") or [where.get("location") or ""]),
            "country": item.get("country") or "", "company": "", "posted": _day(item.get("createdAt")), "rev": "",
            "remote": item.get("workplaceType") == "remote", "description": "\n".join(parts),
            "pay": _money(pay.get("min"), pay.get("max"), pay.get("currency"), pay.get("interval")),
        })
    return len(items), jobs


def ashby(slug: str, known: dict):
    items = [i for i in get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true", "ashby")["jobs"] if i.get("isListed", True)]
    jobs = []
    for item in items:
        if not claim(item["title"]):
            continue
        tiers = (item.get("compensation") or {}).get("summaryComponents") or []
        pay = next((c for c in tiers if c.get("compensationType") == "Salary"), {})
        places = [item.get("location") or ""] + [p.get("location") or "" for p in item.get("secondaryLocations") or []]
        address = (item.get("address") or {}).get("postalAddress") or {}
        jobs.append({
            "id": f"as-{item['id']}", "title": item["title"], "url": item["jobUrl"],
            "where": " · ".join(filter(None, places)), "country": address.get("addressCountry") or "", "company": "",
            "posted": _day(item.get("publishedAt")), "rev": "", "remote": item.get("workplaceType") == "Remote",
            "description": item.get("descriptionHtml") or item.get("descriptionPlain") or "",
            "pay": _money(pay.get("minValue"), pay.get("maxValue"), pay.get("currencyCode"), pay.get("interval")),
        })
    return len(items), jobs


def workable(slug: str, known: dict):
    items = {}
    # A posting with several places is listed once per place.
    for item in get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true", "workable")["jobs"]:
        items.setdefault(item["shortcode"], []).append(item)
    jobs = []
    for code, copies in items.items():
        item = copies[0]
        if not claim(item["title"]):
            continue
        places = [", ".join(filter(None, (c.get("city"), c.get("state"), c.get("country")))) for c in copies]
        countries = [c.get("country") or "" for c in copies]
        jobs.append({
            "id": f"wk-{code}", "title": item["title"], "url": item["url"], "where": " · ".join(dict.fromkeys(filter(None, places))),
            "country": "United States" if "United States" in countries else countries[0], "company": "",
            "posted": _day(item.get("published_on")), "rev": "", "remote": bool(item.get("telecommuting")),
            "description": item.get("description") or "",
        })
    return len(items), jobs


_STARTER_GRADES = ("1", "2", "3", "4", "5")  # GS-5 is where a new graduate starts
_STUDENT_PATHS = {"Students", "Recent graduates"}


def usajobs(slug: str, known: dict):
    """Every federal opening that is taking applications: one board for the whole government."""
    base = "https://data.usajobs.gov"
    page = f"/api/historicjoa?StartPositionCloseDate={datetime.now(timezone.utc):%m-%d-%Y}"
    items = {}
    while page:
        answer = get(base + page, "usajobs")
        items.update((i["usajobsControlNumber"], i) for i in answer["data"] if i["positionOpeningStatus"] == "Accepting applications")
        page = (answer.get("paging") or {}).get("next")  # the last page has no "paging"
    jobs = []
    for number, item in items.items():
        title = item["positionTitle"]
        paths = {path["hiringPath"] for path in item["hiringpaths"] or []}
        if not paths & {"The public", *_STUDENT_PATHS}:
            continue  # only for people who already work there
        by_grade = item["payScale"] == "GS" and (item["minimumGrade"] or "").lstrip("0") in _STARTER_GRADES
        if not (claim(title) or by_grade or paths <= _STUDENT_PATHS):
            continue
        places = list(dict.fromkeys(
            ", ".join(filter(None, (p["positionLocationCity"], p["positionLocationState"], p["positionLocationCountry"])))
            for p in item["positionlocations"] or []
        ))
        unpaid = item["salaryType"] == "Without Compensation"
        job = {
            "id": f"us-{number}", "title": title, "url": f"https://www.usajobs.gov/job/{number}",
            "kind": "intern" if claim(title) == "intern" or paths == {"Students"} else "entry",  # recent graduates get a real job
            "where": " · ".join(places[:3]) + (f" · {len(places) - 3} more" if len(places) > 3 else ""),
            "country": "United States" if any(p["positionLocationCountry"] == "United States" for p in item["positionlocations"] or []) else "Abroad",
            "company": item["hiringAgencyName"] or item["hiringDepartmentName"] or "", "posted": _day(item["positionOpenDate"]),
            "rev": item["positionCloseDate"] or "", "pay": "Unpaid" if unpaid else _money(item["minimumSalary"], item["maximumSalary"], "USD", item["salaryType"]),
        }
        old = known.get(job["id"])
        if not old or old["rev"] != job["rev"]:
            detail = _reread(job, old, f"{base}/api/historicjoa/announcementtext?USAJOBSControlNumbers={number}", "usajobs")
            text = next(iter(detail["data"]), None) if detail else None
            if text is None:
                if old and old["rev"] == job["rev"]:
                    jobs.append(job)
                continue
            job["description"] = "\n".join(f"<p>{text[part]}</p>" for part in (
                "summary", "duties", "requirements", "requirementsConditionsOfEmployment", "requirementsQualifications", "requirementsEducation",
            ) if text.get(part))
        jobs.append(job)
    return len(items), jobs


CLIENTS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "workable": workable, "usajobs": usajobs}

# Control characters and half emoji, which neither XML nor UTF-8 can hold.
_UNPRINTABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def _clean(jobs: list[dict]) -> list[dict]:
    """Boards are written by strangers: keep web links only, and text every output can store."""
    return [
        {key: _UNPRINTABLE.sub("", value) if isinstance(value, str) else value for key, value in job.items()}
        for job in jobs if re.match(r"https?://", job["url"], re.I)
    ]


def scan(boards: list[dict], known: dict):
    """Yield (board, total, jobs) per board; total is None when it is gone, -1 when it could not be read."""
    global _scan_ends
    now = time.monotonic()
    _scan_ends = now + SCAN_LIMIT
    _give_up_at.update(dict.fromkeys(WORKERS, now + SILENCE_LIMIT))
    down = set()

    def one(board):
        ats = board["ats"]
        try:
            total, jobs = CLIENTS[ats](urllib.parse.quote(board["slug"], safe=""), known)
            return board, total, _clean(jobs)
        except Gone:
            return board, None, []
        except SourceDown:
            if ats not in down:
                down.add(ats)
                print(f"{ats} stopped answering or time ran out: its remaining boards wait until tomorrow")
            return board, -1, []
        except Exception as error:  # one broken board must not stop the other 14,000
            print(f"skip {ats}/{board['slug']}: {type(error).__name__}: {error}")
            return board, -1, []

    pools = {ats: ThreadPoolExecutor(count) for ats, count in WORKERS.items()}
    futures = [pools[board["ats"]].submit(one, board) for board in boards]
    for future in futures:
        yield future.result()
    for pool in pools.values():
        pool.shutdown()
