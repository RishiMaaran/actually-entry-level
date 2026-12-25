import contextlib
import io
import json
import threading
import time
import unittest
from collections import Counter
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from bot import fetch, grow


class Api(BaseHTTPRequestHandler):
    """A job board API that misbehaves in the way its path names."""

    calls = Counter()

    def do_GET(self):
        Api.calls[self.path] += 1
        case = self.path.strip("/").split("-")[0]
        if case == "gone" or (case == "limited" and Api.calls[self.path] < 3) or case == "broken":
            self.send_response({"gone": 404, "limited": 429, "broken": 500}[case])
            self.send_header("Retry-After", "0")
            self.end_headers()
            return
        self.send_response(200)
        if case == "cut":
            self.send_header("Content-Length", "500")
        self.end_headers()
        with contextlib.suppress(OSError):  # the bot hung up
            for _ in range(20 if case == "drip" else 0):
                self.wfile.write(b" ")
                time.sleep(0.05)
            self.wfile.write(b"<html>moved</html>" if case == "html" else b'{"jobs": []}')

    def log_message(self, *args):
        pass


class FetchTest(unittest.TestCase):
    def setUp(self):
        Api.calls.clear()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Api)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/"
        real_sleep = time.sleep
        for patch in (
            mock.patch.object(fetch.time, "sleep", lambda s: real_sleep(min(s, 0.05))),
            mock.patch.dict(fetch.MIN_GAP, dict.fromkeys(fetch.MIN_GAP, 0)),
            mock.patch.dict(fetch._next, dict.fromkeys(fetch._next, 0.0)),
            mock.patch.dict(fetch._give_up_at),
            mock.patch.object(fetch, "_scan_ends", float("inf")),
            mock.patch.object(fetch, "FIRST_PAUSE", 0.1),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)

    def scan(self, slugs, ats="lever"):
        client = lambda slug, known: (1, fetch.get(self.url + slug, ats)["jobs"])
        with mock.patch.dict(fetch.CLIENTS, {ats: client}):
            return {board["slug"]: total for board, total, _ in fetch.scan([{"ats": ats, "slug": s} for s in slugs], {})}

    def test_one_bad_board_does_not_touch_the_others(self):
        with mock.patch.object(fetch, "ANSWER_LIMIT", 0.3):
            got = self.scan(["ok", "gone", "html", "cut", "broken", "drip", "ok2"])
        self.assertEqual(got, {"ok": 1, "gone": None, "html": -1, "cut": -1, "broken": -1, "drip": -1, "ok2": 1})

    def test_rate_limit_is_waited_out(self):
        self.assertEqual(self.scan(["limited"]), {"limited": 1})

    def test_retry_after_zero_still_pauses(self):
        started = time.monotonic()
        self.scan(["limited"])
        self.assertGreaterEqual(time.monotonic() - started, 0.3)  # 0.1, then 0.2

    def test_every_board_gets_one_day_per_round(self):
        round_ = fetch.DAYS_PER_ROUND["workable"]
        days = [date.fromordinal(date(2026, 12, 24).toordinal() + n) for n in range(round_)]
        for ats, times in (("workable", 1), ("lever", round_)):
            for slug in ("acme", "Globex", "initech-1"):
                self.assertEqual(sum(fetch.its_day({"ats": ats, "slug": slug}, day) for day in days), times)

    def test_silent_source_is_given_up(self):
        with mock.patch.object(fetch, "SILENCE_LIMIT", 0.2):
            got = self.scan(["broken"] + [f"broken-{n}" for n in range(200)])
        self.assertEqual(set(got.values()), {-1})
        self.assertLess(sum(Api.calls.values()), 60)

    def test_scan_stops_at_its_time_limit(self):
        with mock.patch.object(fetch, "SCAN_LIMIT", -1):
            self.assertEqual(self.scan(["ok"]), {"ok": -1})

    def test_unsafe_postings_are_cleaned(self):
        jobs = [{"title": "Junior \ud83d\x00Dev", "url": "https://a.example/1"}, {"title": "Junior Dev", "url": "javascript:alert(1)"}]
        self.assertEqual(fetch._clean(jobs), [{"title": "Junior Dev", "url": "https://a.example/1"}])

    def test_pay_says_per_what(self):
        self.assertEqual(fetch._money(8000, 8000, "USD", "1 MONTH"), "$8,000/mo")
        self.assertEqual(fetch._money(1, 1, "USD", "1 HOUR"), "")
        self.assertEqual(fetch._money(500, 700, "USD", "per-week-salary"), "$500–$700/wk")
        self.assertEqual(fetch._money(200, 200, "GBP", "1 DAY"), "£200/day")
        self.assertEqual(fetch._money(21.23, 27.24, "USD", "Per Hour"), "$21.23–$27.24/hr")
        self.assertEqual(fetch._money(60000, 70000, "USD", "Annual salary, 40 hour week"), "$60k–$70k")


FEDERAL = {
    "usajobsControlNumber": 1, "positionTitle": "Nursing Assistant", "positionOpeningStatus": "Accepting applications",
    "hiringpaths": [{"hiringPath": "The public"}], "payScale": "GS", "minimumGrade": "04", "salaryType": "Per Year",
    "minimumSalary": 40000, "maximumSalary": 50000, "hiringAgencyName": "Veterans Health Administration", "hiringDepartmentName": "VA",
    "positionlocations": [{"positionLocationCity": "Waco", "positionLocationState": "Texas", "positionLocationCountry": "United States"}],
    "positionOpenDate": "2026-12-01", "positionCloseDate": "2027-01-10",
}


class ClientTest(unittest.TestCase):
    def test_usajobs_keeps_only_starter_jobs_outsiders_can_get(self):
        rows = [
            FEDERAL,
            {**FEDERAL, "usajobsControlNumber": 2, "hiringpaths": [{"hiringPath": "Internal to an agency"}]},
            {**FEDERAL, "usajobsControlNumber": 3, "minimumGrade": "12"},
            {**FEDERAL, "usajobsControlNumber": 4, "positionOpeningStatus": "Job canceled"},
            {**FEDERAL, "usajobsControlNumber": 5, "minimumGrade": "00", "hiringpaths": [{"hiringPath": "Students"}]},
        ]
        pages = {"StartPosition": {"paging": {"next": "/page2"}, "data": rows[:3]}, "page2": {"data": rows[3:]}, "announcementtext": {"data": [{"duties": "Help."}]}}
        with mock.patch.object(fetch, "get", lambda url, ats: next(answer for key, answer in pages.items() if key in url)):
            total, jobs = fetch.usajobs("all", {})
        self.assertEqual(total, 4)
        self.assertEqual([(job["id"], job["kind"], job["country"]) for job in jobs], [("us-1", "entry", "United States"), ("us-5", "intern", "United States")])

    def test_unreadable_posting_keeps_its_old_verdict_and_is_asked_again(self):
        def get(url, ats):
            if "announcementtext" in url:
                raise TimeoutError
            return {"data": [FEDERAL, {**FEDERAL, "usajobsControlNumber": 2}]}

        with mock.patch.object(fetch, "get", get), contextlib.redirect_stdout(io.StringIO()):
            _, jobs = fetch.usajobs("all", {"us-1": {"rev": "2026-12-31"}})
        self.assertEqual([(job["id"], job["rev"], "description" in job) for job in jobs], [("us-1", "2026-12-31", False)])

    def test_workable_joins_the_places_of_one_posting(self):
        item = {"title": "Junior Analyst", "shortcode": "A1", "url": "https://apply.workable.com/j/A1", "published_on": "2026-12-01", "state": None}
        answer = {"jobs": [{**item, "city": "Toronto", "country": "Canada"}, {**item, "city": "Austin", "country": "United States"}]}
        with mock.patch.object(fetch, "get", lambda url, ats: answer):
            total, (job,) = fetch.workable("acme", {})
        self.assertEqual((total, job["where"], job["country"]), (1, "Toronto, Canada · Austin, United States", "United States"))


BASE = "https://acme.wd5.myworkdayjobs.com/"


class WorkdayTest(unittest.TestCase):
    def setUp(self):
        self.links, self.asked = [], []
        self.enterContext(mock.patch.object(fetch, "get", self.get))

    def get(self, url, ats="", tries=3, parse=json.loads):
        path = url.removeprefix(BASE)
        if path == "robots.txt":
            return f"Sitemap: {BASE}Jobs/siteMap.xml\nUser-agent: *\nAllow: /Jobs/\n"
        if path == "Jobs/siteMap.xml":
            return "".join(f"<loc>{BASE}Jobs/job/{link}</loc>" for link in self.links)
        self.asked.append(path.removeprefix("Jobs/job/"))
        data = {"@type": "JobPosting", "title": self.asked[-1].rsplit("/", 1)[-1].rsplit("_", 1)[0].replace("-", " "), "description": "Know Python.", "datePosted": "2026-12-20"}
        return f'<script type="application/ld+json">{json.dumps(data)}</script>'

    def on(self, today):
        clock = mock.Mock(wraps=date)
        clock.today.return_value = today
        return mock.patch.object(fetch, "date", clock)

    def test_internships_are_read_before_the_limit_cuts_in(self):
        self.links = ["Austin/Junior-Analyst_R1", "Austin/Senior-Engineer_R2", "Austin/Data-Intern_R3", "Austin/Entry-Level-Clerk_R4", "Austin/Design-Intern_R5"]
        with mock.patch.object(fetch, "NEW_PER_EMPLOYER", 3):
            fetch.workday("acme.wd5", {})
        self.assertEqual(self.asked, ["Austin/Data-Intern_R3", "Austin/Design-Intern_R5", "Austin/Junior-Analyst_R1"])

    def test_new_jobs_abroad_cost_no_page(self):
        abroad = ["India---Pune", "Toronto-ON-Canada", "CHN---Minhang", "Mexico---Mexico-City", "Hong-Kong", "Remote-United-Kingdom"]
        read = [
            "US-CA-Santa-Clara", "Quincy-Massachusetts", "Albuquerque-New-Mexico", "Mexico-MO", "Poland-OH", "Indiana---Indianapolis", "La-Canada", "China-Lake",
            "New-England", "USA---Remote", "Lebanon", "2-Locations", "Building-7", "Vancouver-Washington",
        ]
        self.links = [f"{place}/Data-Intern_R{n}" for n, place in enumerate(abroad + read)] + ["Data-Intern-India_R99"]
        total, jobs = fetch.workday("acme.wd5", {})
        self.assertEqual([link.split("/")[0] for link in self.asked], read + ["Data-Intern-India_R99"])
        self.assertEqual((total, len(jobs)), (len(self.links), len(read) + 1))

    def test_every_known_ad_is_read_again_within_four_visits(self):
        self.links = [f"Austin/Data-Intern_R{n}" for n in range(20)]
        old = {f"wd-acme-R{n}": {"id": f"wd-acme-R{n}", "board": "workday/acme.wd5", "url": f"{BASE}Jobs/job/{link}", "rev": "read", "title": "Data Intern", "where": "", "us": True, "posted": "2026-12-01", "remote": False} for n, link in enumerate(self.links)}
        for visit in range(fetch.REREAD_ROUNDS):
            with self.on(date.fromordinal(date(2026, 12, 24).toordinal() + visit * fetch.DAYS_PER_ROUND["workday"])):
                self.assertEqual(len(fetch.workday("acme.wd5", old)[1]), 20)
        self.assertEqual(sorted(self.asked), sorted(self.links))


# Trimmed from hdpc.fa.us2.oraclecloud.com, site CX_3001, on 2026-12-25.
ORACLE_SITES = {"items": [{"SiteNumber": "CX_3001", "SiteName": "Candidate Experience Site - Campus"}]}
ORACLE_ROWS = [
    {"Id": "155539", "Title": "2027 | Americas | New York City Area | FICC and Equities, Sales and Trading | Summer Analyst", "PostedDate": "2026-12-08",
     "PrimaryLocation": "New York, NY, United States", "PrimaryLocationCountry": "US", "secondaryLocations": []},
    {"Id": "151929", "Title": "Internal Audit, Financial Crime Compliance, Vice President, Salt Lake City", "PostedDate": "2026-12-24",
     "PrimaryLocation": "Salt Lake City, UT, United States", "PrimaryLocationCountry": "US", "secondaryLocations": []},
    {"Id": "168264", "Title": "2027 | APEJ | Singapore | Operations | Summer Analyst", "PostedDate": "2026-12-02",
     "PrimaryLocation": "Singapore", "PrimaryLocationCountry": "SG", "secondaryLocations": [{"Name": "Dallas, TX, United States", "CountryCode": "US"}]},
]
ORACLE_AD = {"items": [{"ExternalDescriptionStr": "<br>", "ExternalResponsibilitiesStr": "", "CorporateDescriptionStr": "<p>A nine to ten week summer internship.</p>"}]}


class OracleTest(unittest.TestCase):
    def setUp(self):
        self.asked, self.rows = [], ORACLE_ROWS
        self.enterContext(mock.patch.object(fetch, "get", self.get))

    def get(self, url, ats="", tries=3, parse=json.loads):
        if "CESites?" in url:
            return ORACLE_SITES
        if "RequisitionDetails?" in url:
            self.asked.append(url.split("Id=%22")[1].split("%22")[0])
            return ORACLE_AD
        offset = int(url.split("offset=")[1].split(",")[0])
        return {"items": [{"TotalJobsCount": len(self.rows), "requisitionList": self.rows[offset:offset + 2]}]}

    def test_starter_jobs_from_every_page_with_their_ads(self):
        total, jobs = fetch.oracle("hdpc.fa.us2%3ACX_3001", {})
        self.assertEqual((total, self.asked), (3, ["155539", "168264"]))
        first, second = jobs
        self.assertEqual(first["url"], "https://hdpc.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_3001/job/155539")
        self.assertEqual((first["where"], first["country"], first["posted"]), ("New York, NY, United States", "United States", "2026-12-08"))
        self.assertIn("nine to ten week", first["description"])
        self.assertEqual((second["where"], second["country"]), ("Singapore · Dallas, TX, United States", "United States"))

    def test_an_unchanged_ad_is_not_read_again(self):
        _, jobs = fetch.oracle("hdpc.fa.us2:CX_3001", {"or-hdpc-155539": {"rev": "2026-12-08"}, "or-hdpc-168264": {"rev": "2026-11-01"}})
        self.assertEqual((self.asked, ["description" in job for job in jobs]), (["168264"], [False, True]))

    def test_a_renamed_site_is_gone_and_an_empty_one_is_not(self):
        with self.assertRaises(fetch.Gone):
            fetch.oracle("hdpc.fa.us2:CampusHiring", {})
        self.rows = []
        self.assertEqual(fetch.oracle("hdpc.fa.us2:CX_3001", {}), (0, []))


class CommunityTest(unittest.TestCase):
    def read(self, today, years, posted=None):
        """The list as read on this day, when only the repos of these years exist."""
        self.asked = []
        stamp = int(datetime.combine(posted or today, datetime.min.time(), timezone.utc).timestamp())
        item = {"id": "a", "title": "Data Intern", "url": "https://e.com/1", "company_name": "Acme", "season": "Summer", "active": True, "date_posted": stamp}

        def get(url, ats):
            self.asked.append(int(url.split("/Summer")[1][:4]))
            if self.asked[-1] not in years:
                raise fetch.Gone(url)
            return [item]

        clock = mock.Mock(wraps=date)
        clock.today.return_value = today
        with mock.patch.object(fetch, "get", get), mock.patch.object(fetch, "date", clock):
            total, jobs = fetch.community("x", {})
        self.assertEqual(total, len(jobs))
        return [job["title"] for job in jobs]

    def test_the_year_follows_the_season(self):
        self.assertEqual((self.read(date(2027, 7, 31), {2027, 2028}), self.asked), (["Data Intern (Summer 2027)"], [2027]))
        self.assertEqual((self.read(date(2027, 8, 1), {2027, 2028}), self.asked), (["Data Intern (Summer 2028)"], [2028]))

    def test_last_years_list_serves_until_the_new_one_opens(self):
        # Its ads are for the summer it names, not for the next one.
        self.assertEqual((self.read(date(2027, 8, 1), {2027}), self.asked), (["Data Intern (Summer 2027)"], [2028, 2027]))
        with self.assertRaises(fetch.Gone):
            self.read(date(2027, 8, 1), set())

    def test_entries_older_than_300_days_are_dropped(self):
        today = date(2026, 12, 24)
        self.assertEqual(len(self.read(today, {2027}, date(2026, 2, 27))), 1)
        self.assertEqual(self.read(today, {2027}, date(2026, 2, 26)), [])


def posting(title, locality, region, country):
    data = {"@type": "JobPosting", "title": title, "datePosted": "2026-12-25", "description": "&lt;p&gt;Draw things.&lt;/p&gt;",
            "jobLocation": [{"address": {"addressLocality": locality, "addressRegion": region, "addressCountry": country}}]}
    return f'<script type="application/ld+json">{{"@type": "Organization"}}</script><script type="application/ld+json">{json.dumps(data)}</script>'


class SitemapTest(unittest.TestCase):
    BASE = "https://careers.acme.com/"

    def setUp(self):
        job = self.BASE + "job/R-97433"
        self.pages = {
            "robots.txt": "User-agent: *\nDisallow: /private/",
            "sitemap.xml": f"<loc>{self.BASE}sitemap-de.xml</loc><loc>{self.BASE}sitemap-en.xml</loc><loc>{self.BASE}sitemap-gone.xml</loc>",
            "sitemap-de.xml": f"<loc>{self.BASE}de/design-intern/job/R-97433</loc>",
            "sitemap-en.xml": f"<loc>{self.BASE}design-intern/job/R-97433</loc><loc>{self.BASE}caf\u00e9-manager/job/R-2</loc>"
                              f"<loc>{self.BASE}private/data-intern/job/R-3</loc><loc>https://elsewhere.com/data-intern/job/R-4</loc>",
            "design-intern/job/R-97433": posting("Design Intern", "Beaverton", "Oregon", "United States of America"),
        }
        self.asked, self.url = [], job
        self.enterContext(mock.patch.object(fetch, "get", self.get))

    def get(self, url, ats="", tries=3, parse=json.loads):
        self.asked.append(url.removeprefix(self.BASE))
        if self.asked[-1] not in self.pages:
            raise fetch.Gone(url)
        return parse(self.pages[self.asked[-1]].encode())

    def read(self, known={}):
        return fetch.sitemap("careers.acme.com%2Fsitemap.xml", known)

    def test_reads_each_starter_job_once_at_its_shortest_allowed_address(self):
        total, jobs = self.read()
        self.assertEqual((total, [(j["id"], j["url"], j["title"], j["where"], j["country"]) for j in jobs]), (2, [(
            "sm-careers.acme.com-R-97433", self.BASE + "design-intern/job/R-97433", "Design Intern", "Beaverton, Oregon", "United States of America",
        )]))
        self.assertEqual(jobs[0]["description"], "<p>Draw things.</p>")
        self.assertEqual([page for page in self.asked if "/job/" in page], ["design-intern/job/R-97433"])

    def test_a_known_ad_keeps_its_date_and_goes_when_closed_or_unlisted(self):
        key = "sm-careers.acme.com-R-97433"
        old = {key: {"id": key, "board": "sitemap/careers.acme.com/sitemap.xml", "rev": "old rules", "title": "Design Intern", "where": "Beaverton", "us": True, "posted": "2026-12-01", "remote": False}}
        self.assertEqual([j["posted"] for j in self.read(old)[1]], ["2026-12-01"])
        self.pages["design-intern/job/R-97433"] = "<p>This job is closed.</p>"
        self.assertEqual(self.read(old)[1], [])
        del self.pages["sitemap-de.xml"], self.pages["sitemap-en.xml"]
        self.assertEqual(self.read(old), (0, []))

    def test_a_site_that_is_gone_is_gone(self):
        del self.pages["sitemap.xml"]
        with self.assertRaises(fetch.Gone):
            self.read()

    def test_an_address_list_an_empty_block_and_a_jobs_path_are_read(self):
        ad = json.loads(posting("2028 Summer Financial Analyst", "NEW YORK", "New York", "United States of America").split('json">')[2].removesuffix("</script>"))
        ad["jobLocation"][0]["address"] = [ad["jobLocation"][0]["address"]]
        self.pages["sitemap-en.xml"] = f"<loc>{self.BASE}en/jobs/r-588577/2028-summer-financial-analyst/</loc>"
        self.pages["en/jobs/r-588577/2028-summer-financial-analyst/"] = f'<script type="application/ld+json"></script><script type="application/ld+json">{json.dumps(ad)}</script>'
        job = next(j for j in self.read()[1] if j["id"].endswith("r-588577"))
        self.assertEqual((job["where"], job["kind"]), ("NEW YORK, New York", "intern"))


class OleeoTest(unittest.TestCase):
    BASE = "https://acme.tal.net/"
    AD = BASE + "vx/candidate/so/pm/1/pl/2/opp/7-2028-Summer-Analyst-Program-Austin-TX/en-GB"

    def setUp(self):
        self.pages = {
            self.BASE + "robots.txt": "User-agent: *\nDisallow: /*/ats/\nCrawl-delay: 10",
            self.BASE + "candidate/jobboard/vacancy/2/adv/": f'''<a href="{self.BASE}vx/candidate/jobboard/vacancy/2/feed"><a href="{self.AD}">
                <a href="{self.BASE}vx/candidate/so/pm/1/pl/2/opp/8-Vice-President/en-GB">''',
            self.BASE + "vx/candidate/jobboard/vacancy/2/feed": f"<entry><id>{self.AD}</id><published>2026-12-01T05:00:00Z</published></entry>",
            self.AD: """<h1>Work here</h1><h1 class="section"> 2028 Summer Analyst Program &amp; More (Austin, TX)</h1>
                <span class="hform_lbl_text" >Location</span> <div role="definition" data-x="1" > Austin </div>    </div>
                <span class="hform_lbl_text" >Job description</span> <div role="definition"><p>Graduating in May 2029.</p></div></div>""",
        }
        self.enterContext(mock.patch.object(fetch, "get", self.get))

    def get(self, url, ats="", tries=3, parse=json.loads):
        if url not in self.pages:
            raise fetch.Gone(url)
        return parse(self.pages[url].encode())

    def test_reads_the_starter_ads_with_place_and_date(self):
        total, [job] = fetch.oleeo("acme%3A2", {})
        self.assertEqual((total, job["id"], job["title"], job["where"], job["country"], job["posted"], job["kind"]),
                         (2, "ol-acme-7", "2028 Summer Analyst Program & More (Austin, TX)", "Austin", "United States", "2026-12-01", "intern"))
        self.assertIn("Graduating in May 2029.", job["description"])

    def test_a_closed_ad_goes_and_a_maintenance_page_is_not_an_empty_board(self):
        old = {"ol-acme-7": {"id": "ol-acme-7", "board": "oleeo/acme:2", "rev": "old rules", "title": "2028 Summer Analyst", "where": "Austin", "us": True, "posted": "2026-11-01", "remote": False, "kind": "intern"}}
        self.assertEqual([j["posted"] for j in fetch.oleeo("acme:2", old)[1]], ["2026-11-01"])
        self.pages[self.AD] = "<h1>This opportunity is closed</h1>"
        self.assertEqual(fetch.oleeo("acme:2", old)[1], [])
        self.pages[self.BASE + "candidate/jobboard/vacancy/2/adv/"] = "Back soon"
        with self.assertRaises(ValueError):
            fetch.oleeo("acme:2", old)


class SummerAnalystTest(unittest.TestCase):
    def test_the_ways_banks_write_it(self):
        for title in ("Campus Recruiting – 2028 Investment Banking Summer Analyst – Chicago, IL", "2028 Summer Financial Analyst", "Technology Summer 2027 Analyst"):
            self.assertEqual(fetch._kind(title), "intern", title)
        self.assertIsNone(fetch._kind("2028 Investment Banking Summer Associate"))

    def test_banks_are_read_every_day(self):
        for day in range(1, 8):
            self.assertTrue(fetch.its_day({"ats": "workday", "slug": "pjtpartners.wd1"}, date(2026, 12, day)))


class WorkdayPlaceTest(unittest.TestCase):
    def test_a_place_escaped_twice_reads_as_text(self):
        ad = posting("Data Intern", "CAMBRIDGE-BBN05 ~ 10 &amp;amp; 50 Moulton St", "", "United States of America")
        with mock.patch.object(fetch, "get", lambda url, ats="", tries=3, parse=json.loads: parse(ad.encode())):
            self.assertEqual(fetch._workday_page("https://rtx.wd5.myworkdayjobs.com/x")["where"], "CAMBRIDGE-BBN05 ~ 10 & 50 Moulton St")


class GrowTest(unittest.TestCase):
    def discover(self, issues, known, client):
        sent = []

        def github(method, path, body=None):
            if method == "GET":
                return issues
            sent.append((path.split("/")[1], body))

        with (
            mock.patch.dict(grow.CLIENTS, dict.fromkeys(grow.CLIENTS, client)), mock.patch.object(grow, "_github", github),
            mock.patch.dict(grow.os.environ, GH_TOKEN="x"), contextlib.redirect_stdout(io.StringIO()),
        ):
            return list(grow.issues(known)), sent

    def test_issue_is_closed_only_after_its_board_was_saved(self):
        issue = [{"number": 7, "body": "https://jobs.lever.co/acme"}]
        self.assertEqual(self.discover(issue, set(), lambda slug, known: (1, [])), ([("lever", "acme", "acme (lever)")], []))
        added, sent = self.discover(issue, {("lever", "acme")}, None)
        self.assertEqual((added, len(sent)), ([], 2))

    def test_one_failing_issue_does_not_block_the_next(self):
        def client(slug, known):
            if slug == "down":
                raise TimeoutError
            return 1, []

        issues = [{"number": 1, "body": "https://jobs.lever.co/down"}, {"number": 2, "body": None}, {"number": 3, "body": "https://jobs.lever.co/acme"}]
        added, sent = self.discover(issues, set(), client)
        self.assertEqual([slug for _, slug, _ in added], ["acme"])
        self.assertEqual({path for path, _ in sent}, {"2"})

    def test_links_name_the_right_system_and_only_plain_slugs(self):
        text = "https://jobs.lever.co/greenhousefoods https://apply.workable.com/acme/j/A1 https://jobs.lever.co/%2e%2e%2fx https://jobs.lever.co/a%0Ab https://boards.greenhouse.io/embed/job_board/js?for=acme"
        self.assertEqual(grow.boards_in(text), [("lever", "greenhousefoods"), ("workable", "acme"), ("greenhouse", "acme")])


if __name__ == "__main__":
    unittest.main()
