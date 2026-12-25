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
from bot.__main__ import hourly, one_each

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
        data = {"title": title, "description": "Know Python.", "datePosted": "2026-12-20", "jobLocation": {"address": {"addressLocality": "US, TX, Austin", "addressCountry": "United States of America"}}}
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
    def test_own_reading_beats_the_student_list(self):
        job = lambda i, company, title, board: {"id": i, "company": company, "title": title, "board": board}
        jobs = {j["id"]: j for j in (
            job("a", "NVIDIA", "Compiler Intern - Summer 2027", "workday/nvidia.wd5"), job("b", "NVIDIA Corporation", "Compiler Intern (Summer 2027)", "community/x"), job("c", "Tesla", "Compiler Intern", "community/x"),
        )}
        self.assertEqual(set(one_each(jobs)), {"a", "c"})

    def test_hourly_pay(self):
        for text, pay in {
            "The hourly rate is $20 - $71 per hour.": "$20–$71/hr", "Pay: $32.50/hour": "$32/hr", "$25.00 USD to $30.00 USD an hour": "$25–$30/hr", "We raised $50 million": "", "$5 per hour": "", "Salary $80,000 per year": "",
        }.items():
            self.assertEqual(hourly(text), pay, text)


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
