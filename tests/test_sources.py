import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from bot import alerts, fetch, js, skills
from bot.__main__ import one_each, pay_in, unseen
from bot.fetch import _pay_ranges

BASE = "https://acme.wd5.myworkdayjobs.com/"


class Workday(unittest.TestCase):
    def setUp(self):
        self.pages = {
            "robots.txt": f"Sitemap: {BASE}Jobs/siteMap.xml\nSitemap: {BASE}Internal/siteMap.xml\nSitemap: {BASE}Secret/siteMap.xml\nUser-agent: *\nAllow: /Jobs/\nDisallow: /Secret/\n",
            "Jobs/siteMap.xml": "".join(f"<loc>{BASE}Jobs/job/US-TX-Austin/{name}</loc>" for name in ("Data-Intern_R1", "Senior-Engineer_R2")),
            "Jobs/job/US-TX-Austin/Data-Intern_R1": self.ad("Data Intern"),
        }
        self.asked = []
        self.enterContext(mock.patch.object(fetch, "get", self.get))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def ad(self, title):
        data = {"@type": "JobPosting", "title": title, "description": "Know Python.", "datePosted": "2026-12-20", "jobLocation": {"address": {"addressLocality": "US, TX, Austin", "addressCountry": "United States of America"}}}
        return f'<script type="application/ld+json">{json.dumps(data)}</script>'

    def get(self, url, ats="", tries=3, parse=json.loads):
        self.asked.append(url.removeprefix(BASE))
        if self.asked[-1] not in self.pages:
            raise fetch.Gone(url)
        return parse(self.pages[self.asked[-1]].encode())

    def test_reads_only_starter_jobs_on_allowed_sites(self):
        total, jobs = fetch.workday("acme.wd5", {})
        self.assertEqual((total, [(j["id"], j["title"], j["where"]) for j in jobs]), (2, [("wd-acme-R1", "Data Intern", "Austin, TX")]))
        self.assertEqual(self.asked, ["robots.txt", "Jobs/siteMap.xml", "Jobs/job/US-TX-Austin/Data-Intern_R1"])

    def test_ad_that_fell_off_a_full_sitemap_stays_until_it_is_gone(self):
        old = {"wd-acme-R9": {"id": "wd-acme-R9", "board": "workday/acme.wd5", "url": BASE + "Jobs/job/x/Old-Intern_R9", "rev": "old rules", "title": "Old Intern", "where": "", "us": True, "posted": "2026-12-01", "remote": False}}
        self.pages["Jobs/job/x/Old-Intern_R9"] = self.ad("Old Intern")
        ids = lambda: {j["id"] for j in fetch.workday("acme.wd5", old)[1]}
        self.assertEqual(ids(), {"wd-acme-R1"})  # a short sitemap is complete
        with mock.patch.object(fetch, "SITEMAP_FULL", 2):
            self.assertEqual(ids(), {"wd-acme-R1", "wd-acme-R9"})
            del self.pages["Jobs/job/x/Old-Intern_R9"]
            self.assertEqual(ids(), {"wd-acme-R1"})


class Merge(unittest.TestCase):
    def job(self, i, company, title, where="Austin, TX", board="community/x", **more):
        return {
            "id": i, "company": company, "title": title, "where": where, "board": board, "kind": "intern", "us": True, "remote": False, "verdict": "real", "stale": False,
            "posted": "2026-12-01", "who": 0, "gpa": "", "closes": "", "pay": "", "skills": [], "url": "https://e.com", "unpaid": False, "evidence": "", **more,
        }

    def left(self, *jobs):
        return set(one_each({j["id"]: j for j in jobs}))

    def test_own_reading_beats_the_student_list(self):
        self.assertEqual(self.left(
            self.job("a", "NVIDIA", "Compiler Intern - Summer 2027", board="workday/nvidia.wd5"), self.job("b", "NVIDIA Corporation", "Compiler Intern (Summer 2027)", pay="$50/hr", posted="2026-12-20"), self.job("c", "Tesla", "Compiler Intern"),
        ), {"a", "c"})

    def test_same_internship_written_twice(self):
        for one, two in (
            (("Attain Sports", "Summer 2027 Box Office Intern - Frederick Keys", "Frederick, MD"), ("Attain Sports", "Box Office Intern - Frederick Keys", "Frederick, MD")),
            (("Delta Dental", "Application Development Intern (Summer 2027)", "Okemos, MI"), ("Delta Dental", "Application Development Intern", "Okemos, MI")),
            (("Port Authority NY NJ", "Data Analytics & Business Intelligence Intern", "New York, NY"), ("Port Authority NY NJ", "Data Analytics and Business Intelligence Intern", "New York, NY")),
            (("General Dynamics Mission Systems", "Software Engineer Intern", "Dedham, MA"), ("General Dynamics Mission Systems, Inc.", "Software Engineer Intern", "Dedham, MA")),
            (("Neptune Medical", "FPGA & Embedded Vision Engineer Co-op", "Burlingame, California, United States"), ("Neptune Medical", "FPGA and Embedded Vision Engineer Co-op", "Burlingame, CA")),
            (("Astra", "Test Intern – Summer '27", "Boston, MA · Reno, NV"), ("Astra", "Test Intern [Summer 2027]", "Reno, NV")),
            (("EP Wealth", "Data Intern", "Torrance CA · Austin TX"), ("EP Wealth", "Data Intern (Summer 2027)", "Austin, TX · Torrance, CA")),
            (("ASM", "Intern, Product (AI/ML)", "US > Arizona > Phoenix"), ("ASM", "Product Intern, AI/ML", "Phoenix, AZ")),
            (("Samsung", "Design Intern", "201 Spear Street, San Francisco, CA, USA"), ("Samsung", "Design Intern", "San Francisco, CA")),
            (("Atalanta", "Data Intern", "Washington D.C."), ("Atalanta", "Data Intern", "Washington, DC")),
            (("ShyftLabs", "Data Intern", "Toronto, Ontario"), ("ShyftLabs", "Data Intern", "Toronto, Canada")),
            (("BEUMER Group", "AI Development Intern", "Somerset, NJ"), ("BEUMER Group", "AI Development Intern (Summer 2027)", "United States")),
        ):
            for boards in (("lever/x", "community/x"), ("community/x", "community/x")):
                with self.subTest(one=one, two=two, boards=boards):
                    self.assertEqual(len(self.left(self.job("a", *one, board=boards[0]), self.job("b", *two, board=boards[1]))), 1)

    def test_different_internships_stay(self):
        for one, two in (
            (("Astranis", "Avionics Intern (Spring 2027)"), ("Astranis", "Avionics Intern (Winter 2027)")),
            (("Figure", "Middleware Intern [Summer 2027]"), ("Figure", "Middleware Intern [Winter 2027]")),
            (("Acme", "Tax Intern Summer 2027"), ("Acme", "Tax Intern Summer 2028")),
            (("Acme", "Tax Intern"), ("Acme", "Tax Co-op")),
            (("Acme", "C Developer Intern"), ("Acme", "C++ Developer Intern")),
            (("Hearst", "News Intern", "Dallas, TX"), ("Hearst", "News Intern - Summer 2027", "Westbrook, ME")),
            (("Hearst", "News Intern", "Springfield, IL"), ("Hearst", "News Intern", "Springfield, MA")),
            (("Hearst", "News Intern", "New York"), ("Hearst", "News Intern", "New York, Seattle")),
            (("University of Miami", "Lab Intern"), ("University of Phoenix", "Lab Intern")),
        ):
            with self.subTest(one=one, two=two):
                self.assertEqual(self.left(self.job("a", *one[:3], posted="2026-12-20"), self.job("b", *two[:3])), {"a", "b"})
        self.assertEqual(self.left(self.job("a", "Acme", "Lab Intern", "Toronto, Canada", us=False, pay="$20/hr"), self.job("b", "Acme", "Lab Intern", "United States")), {"a", "b"})
        self.assertEqual(self.left(self.job("a", "Acme", "Lab Intern", who=8), self.job("b", "Acme", "Lab Intern", who=1)), {"a", "b"})

    def test_kept_copy_learns_that_it_is_in_the_us(self):
        jobs = one_each({"a": self.job("a", "Deeplocal", "Lab Intern", "Pittsburgh", "lever/x", us=False), "b": self.job("b", "Deeplocal", "Lab Intern", "Pittsburgh, PA")})
        self.assertEqual({i: j["us"] for i, j in jobs.items()}, {"a": True})

    def test_which_copy_is_kept(self):
        for better in ({"pay": "$20/hr"}, {"who": 4}, {"posted": "2026-12-20"}):
            with self.subTest(better=better):
                self.assertEqual(self.left(self.job("z", "Acme", "Lab Intern"), self.job("a", "Acme", "Lab Intern", **better)), {"a"})
        for hidden in ({"stale": True}, {"closes": "2020-01-05"}):
            with self.subTest(hidden=hidden):
                self.assertEqual(self.left(self.job("b", "Acme", "Lab Intern", pay="$20/hr", **hidden), self.job("a", "Acme", "Lab Intern")), {"a"})

    def test_ad_listed_yesterday_as_another_copy_is_not_news(self):
        before = {"old": self.job("old", "Delta Dental", "Application Development Intern", "Okemos, MI")}
        copy = self.job("copy", "Delta Dental", "Application Development Intern (Summer 2027)", "Okemos, Michigan", board="lever/delta")
        other = self.job("other", "Delta Dental", "Application Development Intern (Summer 2027)", "Boston, MA")
        self.assertEqual([j["id"] for j in unseen({"copy": copy, "other": other}, before)], ["other"])

    def test_pay_ranges_of_several_cities(self):
        span = lambda low, high, currency="USD": {"min_cents": low * 100, "max_cents": high * 100, "currency_type": currency, "title": "Hourly pay"}
        self.assertEqual(_pay_ranges([span(70, 70), span(60, 85), span(20, 30, "CAD")]), "$60–$85/hr")
        self.assertEqual(_pay_ranges([span(40, 50), span(90000, 120000)]), "$40–$50/hr")
        self.assertEqual(_pay_ranges([]), "")

    def test_pay(self):
        for text, pay in {
            "The hourly rate is $20 - $71 per hour.": "$20–$71/hr", "Pay: $32.50/hour": "$32.5/hr", "$25.00 USD to $30.00 USD an hour": "$25–$30/hr", "$25-30/hr": "$25–$30/hr",
            "USD 30.00 - 45.00 per hour": "$30–$45/hr", "Hourly pay range: $24.00-$30.00": "$24–$30/hr", "This role pays $22 hourly": "$22/hr", "Pay Range MD: $25.00 USD Hourly": "$25/hr",
            "The base pay range is $4,500 - $6,000 per month": "$4,500–$6,000/mo", "Pay: $1,200 per week": "$1,200/wk", "The salary range for this role is $85,000 - $110,000": "$85k–$110k",
            "Salary $80,000 per year": "$80k", "Base salary: $100K-$180K": "$100k–$180k", "<p>Pay range</p><p>$19—$28 USD per hour</p>": "$19–$28/hr", "Salary: $4,275 - $5,417 CAD/month": "CAD 4,275–CAD 5,417/mo",
            "Interns receive a stipend of $24/hour": "$24/hr", "Pay Rate: $55.00 per hour + relocation stipend": "$55/hr",
            "$20 - $30/hr (CAD)": "CAD 20–CAD 30/hr", "Add'l Incentive Compensation: Individuals can earn an annual incentive compensation range of $19,200 - $28,800": "",
            "We raised $50 million": "", "We have raised $500,000 in funding": "", "$5 per hour": "", "Pay: $27-29": "$27–$29/hr", "Pay: $27": "", "Compensation range: $7.25/hr–$19.00/hr": "$7.25–$19/hr",
            "Interns receive a stipend amount of $24/hour (stipends are taxed)": "$24/hr", "Pay includes a $20/hour housing stipend": "", "Paid internship plus a housing stipend of $3,000 per month": "", "A relocation bonus of $20,000 is paid": "",
            "Tuition reimbursement of $25,000 per year": "", "Compensation includes a sign-on bonus of $30,000": "", "Annual revenue of $90,000,000 and 40,000 employees": "", "100% company-paid medical, plus $100k life insurance": "",
            "The company pays $1,500 a month rent stipend": "", "You will manage a $250,000 annual budget": "",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(pay_in(text), pay)


class Skills(unittest.TestCase):
    CASES = {
        "Experience with Python, SQL and Tableau": {"Python", "SQL", "Tableau"}, "Knows C++ and Java": {"C++", "Java"}, "JavaScript, React.js": {"JavaScript", "React"},
        "We excel at what we do and react to change. Go to our site.": set(), "Proficient in Microsoft Excel and solidworks": {"Excel", "SolidWorks"}, "Performance evaluation": set(), "Python, R, MATLAB": {"Python", "R", "MATLAB"},
    }

    def test_names(self):
        for text, expected in self.CASES.items():
            self.assertEqual({skills.NAMES[i] for i in skills.read(text)}, expected, text)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_browser_finds_the_same(self):
        script = (js.DOCS / "skills.js").read_text() + f"console.log(JSON.stringify({json.dumps(list(self.CASES))}.map((t) => SKILLS.filter(([, s]) => new RegExp(s).test(t)).map(([n]) => n))))"
        said = json.loads(subprocess.run([shutil.which("node"), "-"], input=script, capture_output=True, text=True, check=True).stdout)
        self.assertEqual([set(s) for s in said], list(self.CASES.values()))


class Alerts(unittest.TestCase):
    def job(self, **more):
        return {
            "id": "1", "title": "Data Intern @all", "company": "Acme", "url": "https://e.com/1", "where": "Austin, TX", "us": True, "remote": False, "field": "data-ai", "kind": "intern", "verdict": "real", "years": 0, "evidence": "",
            "no_visa": False, "unpaid": False, "pay": "$30/hr", "skills": [], "who": 6, "gpa": "", "closes": "", "posted": "2026-12-23", "stale": False, "board": "lever/acme", "rev": "",
        } | more

    def test_one_mail_per_field_and_never_twice(self):
        path, sent = Path(self.enterContext(tempfile.TemporaryDirectory())) / "alerts.json", []
        alerts.prepare([self.job(), self.job(id="2", title="Old Intern", posted="2026-10-01"), self.job(id="3", title="Junior Analyst", kind="entry")], date(2026, 12, 24), path)
        with mock.patch("bot.grow._github", lambda *call: sent.append(call)), contextlib.redirect_stdout(io.StringIO()):
            alerts.main(path)
        self.assertEqual([call[:2] for call in sent], [("POST", f"issues/{json.loads(alerts.THREADS.read_text())['data-ai']}/comments")])
        body = sent[0][2]["body"]
        self.assertIn("1 new Data & AI internship**", body)
        self.assertIn("Austin, TX · $30/hr · Sophomores, juniors", body)
        self.assertNotIn("@all", body)  # must not ping strangers
        self.assertFalse(path.exists())
