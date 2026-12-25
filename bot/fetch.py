"""Clients for public job sources that need no key: Greenhouse, Lever, Ashby, Workable, Oracle Recruiting, USAJOBS,
Workday, Oleeo, and employers' own career sites.

Oracle documents its career site endpoints in "REST API for Oracle Fusion Cloud HCM" (Recruiting CE Job Requisitions).
Workable lists its endpoint at help.workable.com ("Troubleshooting API issues"). USAJOBS publishes
its announcements for reuse: developer.usajobs.gov/guides/terms-of-service. The company lists and
the shape of the Workable answer come from github.com/kalil0321/ats-scrapers (MIT, see NOTICE).

Workday has no public API. The bot reads what each employer's robots.txt offers to every crawler: the
sitemap, and the JobPosting data on the job page. Employers that forbid robots, such as Amazon, come
from the yearly student list at github.com/vanshb03 (MIT, see NOTICE), without the ad's text.

A few employers run a career site of their own, such as Disney, Nike and Citi. It is read the same way: the sitemap
its robots.txt allows, and the JobPosting data on each job page.

Oleeo (tal.net) runs the student job boards of several banks. Its robots.txt opens the boards and the ads to crawlers
that wait ten seconds between requests. Moelis is left out because its terms of use forbid automated reading.
"""

import gzip
import html
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from .classify import claim
from .render import REPO, season

AGENT = f"actually-entry-level-bot (+https://github.com/{REPO})"
WORKERS = {"greenhouse": 4, "ashby": 4, "lever": 1, "workable": 2, "usajobs": 1, "workday": 2, "oracle": 2, "community": 1, "sitemap": 2, "oleeo": 1}
# Seconds between requests. api.lever.co/robots.txt asks for one per second;
# Greenhouse answers 429 to short bursts above roughly ten per second;
# Workable documents 10 requests per 10 seconds, but blocked us after about 370 boards at one per second
# and about 500 at one per three seconds. Workday refuses one request in five at 1.5 seconds and half at one.
# Oracle publishes no limit and its career hosts have no robots.txt, so one request a second across all employers.
MIN_GAP = {"greenhouse": 0.25, "ashby": 0.2, "lever": 1.0, "workable": 3.0, "usajobs": 1.0, "workday": 2.5, "oracle": 1.0, "community": 1.0, "sitemap": 1.0, "oleeo": 10.0}
# Read each board once in this many days: about 285 Workable boards and 67 Workday employers a day.
DAYS_PER_ROUND = {"workable": 21, "workday": 7}
# Banks whose summer analyst ads open and close within weeks: Guggenheim, Houlihan Lokey, Piper Sandler, PJT Partners.
DAILY = {"guggenheim.wd1", "hl.wd1", "pipersandler.wd501", "pjtpartners.wd1"}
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


def _days(ats: str, slug: str) -> int:
    return 1 if slug in DAILY else DAYS_PER_ROUND.get(ats, 1)


def its_day(board: dict, today: date) -> bool:
    """Whether this board is read today. The others keep the postings they have."""
    days = _days(board["ats"], board["slug"])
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


def get(url: str, ats: str = "", tries: int = 3, parse=json.loads):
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
            answer = parse(body)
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


# Banks also write "2028 Summer Financial Analyst", "Summer 2028 Analyst" and "Campus Recruiting - 2028 ... Summer Analyst".
_SUMMER_ANALYST = re.compile(r"\bsummer (?:20\d\d )?(?:financial )?analyst\b", re.I)


def _kind(title: str):
    return "intern" if _SUMMER_ANALYST.search(title) else claim(title)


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


def _pay_ranges(ranges: list[dict]) -> str:
    """Greenhouse lists one range per city or degree. Together, unless they are an hour's pay and a year's."""
    if not ranges:
        return ""
    first = ranges[0]
    same = [r for r in ranges if r["currency_type"] == first["currency_type"]]
    low, high = min(r["min_cents"] or 0 for r in same) / 100, max(r["max_cents"] or 0 for r in same) / 100
    if not low or high > 5 * low:
        low, high = (first["min_cents"] or 0) / 100, (first["max_cents"] or 0) / 100
    return _money(low, high, first["currency_type"], first.get("title"))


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
            job["pay"] = _pay_ranges(detail.get("pay_input_ranges") or [])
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


ORACLE_PAGE = 200  # the most one request returns
_INTERNAL_ONLY = re.compile(r"\binternal (?:use|applicants|candidates|associates)\b|\binternal only\b", re.I)
_TAG_ONLY = re.compile(r"<[^>]*>")
_TAG = re.compile(r"<[^>]*>|&nbsp;|\s")


def _oracle_ad(text: dict) -> str:
    """Some employers leave the job's own fields blank, such as "<br>", and write the ad in the two "about" fields."""
    for parts in (
        (("About the role", "ExternalDescriptionStr"), ("Responsibilities", "ExternalResponsibilitiesStr"), ("Qualifications", "ExternalQualificationsStr")),
        (("About the program", "CorporateDescriptionStr"), ("About the team", "OrganizationDescriptionStr")),
    ):
        found = [f"<h3>{heading}</h3>{text[part]}" for heading, part in parts if _TAG.sub("", text.get(part) or "")]
        if found:
            return "\n".join(found)
    return ""


def oracle(slug: str, known: dict):
    """One career site of one employer on Oracle Recruiting Cloud. The slug is "host:site", as in "hdpc.fa.us2:CX_3001"."""
    host, _, site = urllib.parse.unquote(slug).partition(":")
    base = f"https://{host}.oraclecloud.com"
    api = f"{base}/hcmRestApi/resources/latest/recruitingCE"
    # An unknown site is not an error: Oracle answers with another site's jobs, whose links would not open.
    sites = get(f"{api}Sites?onlyData=true&limit=200", "oracle")["items"]
    if site.lower() not in (str(s["SiteNumber"]).lower() for s in sites):
        raise Gone(slug)
    items, offset, total = {}, 0, 1
    while offset < total:
        finder = f"findReqs;siteNumber={site},limit={ORACLE_PAGE},offset={offset},sortBy=POSTING_DATES_DESC"
        answer = get(f"{api}JobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations&finder={finder}", "oracle")["items"][0]
        total, rows = answer["TotalJobsCount"], answer["requisitionList"]
        if not rows:
            break
        items.update((row["Id"], row) for row in rows)  # a new posting shifts the pages, so one can come twice
        offset += len(rows)
    jobs = []
    for number, item in items.items():
        title = html.unescape(item["Title"])
        if not claim(title) or _INTERNAL_ONLY.search(title):
            continue
        more = item.get("secondaryLocations") or []
        countries = [item.get("PrimaryLocationCountry") or "", *(p.get("CountryCode") or "" for p in more)]
        job = {
            "id": f"or-{host.split('.')[0]}-{number}", "title": title, "url": f"{base}/hcmUI/CandidateExperience/en/sites/{site}/job/{number}",
            "where": " · ".join(dict.fromkeys(filter(None, [item.get("PrimaryLocation"), *(p.get("Name") for p in more)]))),
            "country": "United States" if "US" in countries else countries[0], "company": "",
            "posted": _day(item.get("PostedDate")), "rev": item.get("PostedDate") or "",
        }
        old = known.get(job["id"])
        if not old or old["rev"] != job["rev"]:
            key = urllib.parse.quote(f'"{number}"')
            detail = _reread(job, old, f"{api}JobRequisitionDetails?expand=all&onlyData=true&finder=ById;Id={key},siteNumber={site}", "oracle")
            text = next(iter(detail["items"]), None) if detail else None
            if text is None:
                if old and old["rev"] == job["rev"]:
                    jobs.append(job)
                continue
            job["description"] = _oracle_ad(text)
        jobs.append(job)
    return len(items), jobs


_POSTING = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S)
_STUDENT_SITE = re.compile(r"intern(?!al|ation)|student|campus|universit|early.?car|graduate|college|futureforce", re.I)
_CLOSED_SITE = re.compile(r"internal|employee|referral|alumni|contingent|private|confidential|sandbox|preview|test\b", re.I)
SITES_PER_EMPLOYER = 6
NEW_PER_EMPLOYER = 60  # new ads read per visit to one employer; the rest wait for the next visit
SITEMAP_FULL = 100  # Workday cuts most sitemaps here, so a posting that is not in it can still be open
REREAD_ROUNDS = 4  # a known ad is read again on every fourth visit to its employer
_STATE_NAMES = (
    "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland"
    "|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma"
    "|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|Wisconsin|Wyoming"
)
_STATE_CODES = "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC|PR"
# "Mexico MO" is in Missouri and "Berlin DE" could be Delaware, so any sign of a state counts as the US.
_MAYBE_US = re.compile(rf"\b(?:(?i:United States|USA|Puerto Rico|{_STATE_NAMES})|US|{_STATE_CODES})\b")
# Left out because US towns carry the name alone: Lebanon, Jordan, Peru, Cuba, Malta, Jamaica, Panama, Turkey.
_ABROAD = re.compile(
    r"\b(?i:(?<!La )Canada|Mexico|India|China(?! Lake| Grove)|Hong Kong|Taiwan|Japan|(?:South )?Korea|Singapore|Malaysia|Indonesia|Thailand|Vietnam|Philippines|Pakistan|Bangladesh"
    r"|Sri Lanka|Australia|New Zealand|United Kingdom|UK|(?<!New )England|Ireland|Germany|Deutschland|France|Spain|Portugal|Italy|Netherlands|Belgium|Luxembourg|Switzerland"
    r"|Austria|Poland|Czech(?:ia| Republic)|Slovakia|Hungary|Romania|Bulgaria|Serbia|Croatia|Greece|Ukraine|Denmark|Sweden|Norway|Finland|Israel|Egypt|Morocco|Nigeria|Kenya"
    r"|South Africa|Saudi Arabia|United Arab Emirates|UAE|Qatar|Kuwait|Brazil|Brasil|Argentina|Chile|Colombia|Costa Rica)\b"
    r"|^(?:CHN|DEU|GBR|FRA|ITA|JPN|KOR|MEX|BRA|POL|SGP|TWN)\b"
)


def _workday_place(text: str) -> str:
    """'US, CA, Santa Clara' and 'USA - MA - Lexington' become 'Santa Clara, CA'."""
    m = re.match(r"(?:US|USA|United States(?: of America)?)\s*[-,–|]\s*([A-Z]{2})\s*[-,–|]\s*([^|]+)$", text.strip())
    return f"{m[2].strip()}, {m[1]}" if m else text.strip()


def _abroad(url: str) -> bool:
    """Whether the address says the job is in another country: /job/India---Pune/Data-Intern_R1."""
    place, _, title = urllib.parse.unquote(url.split("/job/", 1)[-1]).partition("/")
    place = re.sub(r"[-_\s]+", " ", place).strip()
    return bool(title and _ABROAD.search(place) and not _MAYBE_US.search(place))


def _unescaped(text: str) -> str:
    """Some employers escape a place twice: "10 &amp;amp; 50 Moulton St"."""
    return html.unescape(html.unescape(text))


def _text(body: bytes) -> str:
    return body.decode("utf-8", "replace")


def _job_posting(url: str, ats: str) -> tuple[dict, list[dict]] | None:
    """The JobPosting data employers publish for search engines and its addresses, or None when the ad is closed."""
    for block in _POSTING.findall(get(url, ats, parse=_text)):
        if not block.strip():  # BMO leaves one empty
            continue
        data = json.loads(block, strict=False)
        for posting in data if isinstance(data, list) else [data]:
            if posting.get("@type") == "JobPosting":
                places = posting.get("jobLocation") or []
                addresses = [p.get("address") or {} for p in (places if isinstance(places, list) else [places])]
                return posting, [a for address in addresses for a in (address if isinstance(address, list) else [address])]
    return None


def _posting_fields(data: dict, places: list[str], countries: list[str]) -> dict:
    us = next((c for c in countries if c in ("US", "USA", "United States", "United States of America")), "")
    return {
        "title": html.unescape(data["title"]), "where": " · ".join(dict.fromkeys(filter(None, places))), "country": us or next(filter(None, countries), ""),
        "posted": _day(data.get("datePosted")), "remote": data.get("jobLocationType") == "TELECOMMUTE", "description": html.unescape(data.get("description") or ""),
    }


def _workday_page(url: str) -> dict | None:
    found = _job_posting(url, "workday")
    if not found:
        return None
    data, places = found
    return _posting_fields(data, [_workday_place(_unescaped(p.get("addressLocality") or "")) for p in places], [p.get("addressCountry") or "" for p in places])


def _read_before(before: dict) -> dict:
    """A posting whose page is not read this time, as it was published."""
    return {"title": before["title"], "kind": before.get("kind"), "where": _unescaped(before["where"]), "country": "United States" if before["us"] else "Abroad", "posted": before["posted"], "remote": before["remote"]}


def workday(slug: str, known: dict):
    tenant = urllib.parse.unquote(slug)  # "nvidia.wd5"
    base = f"https://{tenant}.myworkdayjobs.com/"
    rules = urllib.robotparser.RobotFileParser()
    text = get(base + "robots.txt", "workday", parse=_text)
    rules.parse(text.splitlines())
    maps = [m for m in re.findall(r"(?im)^sitemap:\s*(\S+)", text) if m.startswith(base) and rules.can_fetch(AGENT, m) and not _CLOSED_SITE.search(m[len(base):])]
    maps.sort(key=lambda m: not _STUDENT_SITE.search(m[len(base):]))
    links, full = {}, False
    for sitemap in maps[:SITES_PER_EMPLOYER]:
        found = re.findall(r"<loc>([^<]+)", get(sitemap, "workday", parse=_text))
        full = full or len(found) >= SITEMAP_FULL
        for link in map(html.unescape, found):
            number = link.rsplit("_", 1)[-1]
            if link.startswith(base) and "/job/" in link and rules.can_fetch(AGENT, link):
                links.setdefault(f"wd-{tenant.split('.')[0]}-{number}", link)
    old = {i: j for i, j in known.items() if j["board"] == f"workday/{tenant}"}
    # The address holds the title, so only starter jobs cost a page. Internships come before the day's limit cuts in.
    new = {}
    for key, link in links.items():
        name = urllib.parse.unquote(link.rsplit("/", 1)[-1].rsplit("_", 1)[0]).replace("-", " ")
        if key not in old and (kind := _kind(name)) and not _abroad(link):
            new[key] = kind
    fresh = sorted(new, key=lambda key: new[key] != "intern")[:NEW_PER_EMPLOYER]
    # Counted in visits: most employers are always read on the same weekday, so counting days would never reach most ads.
    visit = date.today().toordinal() // _days("workday", tenant) % REREAD_ROUNDS
    jobs = []
    for key in fresh + [key for key in old if full or key in links]:
        before = old.get(key)
        url = links.get(key) or before["url"]
        job = {"id": key, "url": url, "company": "", "rev": "read"}
        if before and before["rev"] == "read" and zlib.crc32(key.encode()) % REREAD_ROUNDS != visit:
            jobs.append(job | _read_before(before))
            continue
        try:
            page = _workday_page(url)
        except Gone:
            continue
        except SourceDown:
            raise
        except Exception as error:  # one broken page must not lose the employer
            print(f"skip posting {key}: {type(error).__name__}: {error}")
            continue
        if page and (kind := _kind(page["title"])):
            jobs.append(job | page | {"kind": kind})
    return len(links), jobs


SITEMAPS_PER_SITE = 20  # an index can list one sitemap per language
SITE_REREAD_DAYS = 7  # a known ad is read again once in this many days


def sitemap(slug: str, known: dict):
    """An employer's own career site. The slug is its sitemap without the scheme, as in "careers.nike.com/sitemap.xml"."""
    slug = urllib.parse.unquote(slug)
    host = slug.partition("/")[0]
    base = f"https://{host}/"
    rules = urllib.robotparser.RobotFileParser()
    try:
        rules.parse(get(base + "robots.txt", "sitemap", parse=_text).splitlines())
    except Gone:  # no robots.txt forbids nothing
        rules.parse([])
    maps, links = [f"https://{slug}"], {}
    for number, address in enumerate(maps):  # an index adds its sitemaps to the list while it is walked
        if number >= SITEMAPS_PER_SITE:
            break
        if not rules.can_fetch(AGENT, address):
            continue
        try:
            text = get(address, "sitemap", parse=_text)
        except Gone:
            if not number:
                raise
            continue
        for link in map(html.unescape, re.findall(r"<loc>\s*([^<\s]+)", text)):
            if not link.startswith(base):
                continue
            if link.endswith(".xml"):
                if link not in maps:
                    maps.append(link)
            elif re.search(r"/jobs?/", link) and rules.can_fetch(AGENT, link):
                link = urllib.parse.quote(link, safe=":/?&=#%+,;@!$'()*")  # some addresses hold accented letters
                parts = urllib.parse.urlsplit(link).path.strip("/").split("/")
                code = max(parts, key=lambda part: sum(c.isdigit() for c in part))  # "10167279", "R-97433"
                key = f"sm-{host}-{code}"
                if any(c.isdigit() for c in code) and (key not in links or len(link) < len(links[key])):  # the address without a language
                    links[key] = link
    old = {i: j for i, j in known.items() if j["board"] == f"sitemap/{slug}"}
    # The address holds the title, so only starter jobs cost a page. Internships come before the day's limit cuts in.
    new = {}
    for key, link in links.items():
        name = urllib.parse.unquote(max(urllib.parse.urlsplit(link).path.split("/"), key=len)).replace("-", " ")
        if key not in old and (kind := _kind(name)):
            new[key] = kind
    today = date.today().toordinal() % SITE_REREAD_DAYS
    jobs = []
    for key in sorted(new, key=lambda key: new[key] != "intern")[:NEW_PER_EMPLOYER] + [key for key in old if key in links]:
        before = old.get(key)
        job = {"id": key, "url": links[key], "company": "", "rev": "read"}
        if before and before["rev"] == "read" and zlib.crc32(key.encode()) % SITE_REREAD_DAYS != today:
            jobs.append(job | _read_before(before))
            continue
        try:
            found = _job_posting(links[key], "sitemap")
            if not found:
                continue
            data, places = found
            names = []
            for place in places:
                town, state = _unescaped(place.get("addressLocality") or ""), _unescaped(place.get("addressRegion") or "")
                names.append(", ".join(filter(None, (town, "" if state == town else state))))
            countries = [c.get("name", "") if isinstance(c := p.get("addressCountry") or "", dict) else c for p in places]
            page = _posting_fields(data, names, countries)
        except Gone:
            continue
        except SourceDown:
            raise
        except Exception as error:  # one broken page must not lose the employer
            print(f"skip posting {key}: {type(error).__name__}: {error}")
            if before:  # keep it and ask again tomorrow
                jobs.append(job | {"rev": before["rev"]} | _read_before(before))
            continue
        if kind := _kind(page["title"]):
            if before:  # some sites stamp today's date on every ad
                page["posted"] = before["posted"]
            jobs.append(job | page | {"kind": kind})
    return len(links), jobs


_FIELD = re.compile(r'<span class="hform_lbl_text"\s*>(.*?)</span>.*?role="definition"[^>]*>(.*?)</div>\s*</div>', re.S)
_IN_STATE = re.compile(rf",\s*(?:{_STATE_CODES})\b")


def oleeo(slug: str, known: dict):
    """One job board of one employer on Oleeo. The slug is "host:board", as in "jefferies:2"."""
    slug = urllib.parse.unquote(slug)
    host, _, board = slug.partition(":")
    base = f"https://{host}.tal.net/"
    rules = urllib.robotparser.RobotFileParser()
    rules.parse(get(base + "robots.txt", "oleeo", parse=_text).splitlines())
    address = f"{base}candidate/jobboard/vacancy/{board}/adv/"
    if not rules.can_fetch(AGENT, address):
        raise Gone(slug)
    page = get(address, "oleeo", parse=_text)
    if "/candidate/jobboard/" not in page:  # an error or maintenance page is not an empty board
        raise ValueError("no job board on the page")
    links = {}
    for link, number in re.findall(r'href="([^"]+/opp/(\d+)-[^"]+)"', page):
        link = html.unescape(link)
        if link.startswith(base) and rules.can_fetch(AGENT, link):
            links.setdefault(f"ol-{host}-{number}", link)
    old = {i: j for i, j in known.items() if j["board"] == f"oleeo/{slug}"}
    # The address holds the title, so only starter jobs cost a page.
    name = lambda link: re.sub(r"[-_]+", " ", urllib.parse.unquote(link.split("/opp/", 1)[1].split("/")[0]))
    new = [key for key, link in links.items() if key not in old and _kind(name(link))]
    dates = {}
    feed = re.search(rf'href="([^"]+/vacancy/{re.escape(board)}/feed)"', page)  # most boards have one, and only it has the dates
    if new and feed and feed[1].startswith(base) and rules.can_fetch(AGENT, feed[1]):
        try:
            dates = dict(re.findall(r"<id>[^<]+/opp/(\d+)-.*?<published>(\d{4}-\d\d-\d\d)", get(feed[1], "oleeo", parse=_text), re.S))
        except SourceDown:
            raise
        except Exception as error:  # the ads are worth more than their dates
            print(f"skip dates of {slug}: {type(error).__name__}: {error}")
    today = date.today().toordinal() % SITE_REREAD_DAYS
    jobs = []
    for key in new[:NEW_PER_EMPLOYER] + [key for key in old if key in links]:
        before = old.get(key)
        job = {"id": key, "url": links[key], "company": "", "rev": "read"}
        if before and before["rev"] == "read" and zlib.crc32(key.encode()) % SITE_REREAD_DAYS != today:
            jobs.append(job | _read_before(before))
            continue
        try:
            ad = get(links[key], "oleeo", parse=_text)
            title = next(t for t in (html.unescape(_TAG_ONLY.sub("", h)).strip() for h in re.findall(r"<h1[^>]*>(.*?)</h1>", ad, re.S)) if _kind(t))
        except Gone:
            continue
        except SourceDown:
            raise
        except StopIteration:  # closed, or no longer a starter job
            continue
        except Exception as error:  # one broken page must not lose the employer
            print(f"skip posting {key}: {type(error).__name__}: {error}")
            if before:  # keep it and ask again tomorrow
                jobs.append(job | {"rev": before["rev"]} | _read_before(before))
            continue
        fields = [(html.unescape(label).strip(), value.strip()) for label, value in _FIELD.findall(ad)]
        places = [html.unescape(_TAG_ONLY.sub(" ", value)).strip() for label, value in fields if label.lower() in ("city", "location")]
        jobs.append(job | {
            "title": title, "kind": _kind(title), "where": " · ".join(dict.fromkeys(filter(None, places))), "country": "United States" if _IN_STATE.search(title) else "",
            "posted": before["posted"] if before else dates.get(key.rsplit("-", 1)[1], ""), "description": "\n".join(f"<h3>{label}</h3><p>{value}</p>" for label, value in fields),
        })
    return len(links), jobs


COMMUNITY = "https://raw.githubusercontent.com/vanshb03/Summer{}-Internships/HEAD/.github/scripts/listings.json"
COMMUNITY_DAYS = 300  # some entries are still marked active years after they were posted


def community(slug: str, known: dict):
    year = season(date.today())
    try:
        listed = get(COMMUNITY.format(year), "community")
    except Gone:  # next summer's list opens some time after August; until then the ads are for this one's
        year -= 1
        listed = get(COMMUNITY.format(year), "community")
    oldest = (date.today() - timedelta(days=COMMUNITY_DAYS)).isoformat()
    items = [i for i in listed if i.get("active") and i.get("is_visible", True) and _day(i["date_posted"] * 1000) >= oldest]
    jobs = []
    for item in items:
        title = item["title"].strip()
        if item.get("season") == "Summer" and not re.search(r"20\d\d", title):
            title += f" (Summer {year})"
        jobs.append({
            "id": f"cm-{item['id']}", "title": title, "url": item["url"], "where": " · ".join(item.get("locations") or []), "company": item["company_name"], "kind": "intern",
            "posted": _day(item["date_posted"] * 1000), "rev": str(item.get("date_updated") or ""), "description": "",
            "no_visa": item.get("sponsorship") in ("Does Not Offer Sponsorship", "U.S. Citizenship is Required"),
        })
    return len(items), jobs


CLIENTS = {"workday": workday, "community": community, "greenhouse": greenhouse, "lever": lever, "ashby": ashby, "workable": workable, "oracle": oracle, "usajobs": usajobs, "sitemap": sitemap, "oleeo": oleeo}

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
