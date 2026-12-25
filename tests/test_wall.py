import json
import re
import unittest
from html import unescape

from bot import wall


def ad(number, **changes):
    return {
        "id": f"gh-{number}", "title": f"Junior Developer {number}", "company": f"Company {number}", "url": f"https://example.com/{number}",
        "where": "Austin, TX", "us": True, "remote": False, "field": "software", "kind": "entry", "verdict": "fake", "years": 2,
        "evidence": "2+ years of experience", "no_visa": False, "unpaid": False, "pay": "", "posted": "2026-12-20", "stale": False,
        "board": "greenhouse/example", "rev": "", "who": 0, "gpa": "", "closes": "", "skills": [], **changes,
    }


def page(jobs):
    return wall.page(jobs)


def many(count, fakes, title, start=0):
    return [ad(start + i, title=f"{title} {i}", verdict="fake" if i < fakes else "real") for i in range(count)]


class Entries(unittest.TestCase):
    def test_text_from_ads_is_escaped(self):
        html = page([ad(1, title="Junior <script>alert(1)</script>", company="A\"><img src=x>", evidence="<b>2+ years</b> of 'experience'", url='https://example.com/?a="><i>')])
        for raw in ("<script>alert", "<img", "<b>2+", '"><i>'):
            self.assertNotIn(raw, html)
        self.assertIn("<mark>2+ years</mark>", html)
        data = json.loads(unescape(re.search(r'data-ad="([^"]*)"', html)[1]))
        self.assertEqual(data["line"], "<b>2+ years</b> of 'experience'")

    def test_link_must_be_a_web_address(self):
        self.assertNotIn("javascript:", page([ad(1), ad(2, url="javascript:alert(1)")]))

    def test_most_years_first_then_newest(self):
        html = page([ad(1), ad(2, years=8, evidence="8 years of experience"), ad(3, posted="2026-12-22"), ad(4, years=3, evidence="3 years of experience")])
        self.assertEqual(re.findall(r'<article id="gh-(\d)"', html), ["2", "4", "3", "1"])
        self.assertIn("asks for 8+ years</h1>", html)

    def test_marks_the_years_that_were_judged(self):
        self.assertIn("1 year of Go and <mark>three (3) years</mark> of", page([ad(1, years=3, evidence="1 year of Go and three (3) years of experience")]))

    def test_one_ad_is_enough_and_internships_count(self):
        html = page([ad(1, title="Finance Intern", kind="intern")])
        self.assertIn('id="gh-1"', html)
        self.assertIn("The title says “intern”. This ad asks for 2+ years.", unescape(html))

    def test_leaves_out_ads_that_are_not_sure(self):
        left_out = [
            ad(2, stale=True), ad(3, board="workday/example"), ad(4, board="community/list"), ad(5, verdict="unclear"), ad(6, verdict="real"),
        ]
        self.assertEqual(re.findall(r'<article id="gh-(\d)"', page([ad(1), *left_out])), ["1"])
        self.assertNotIn("<article", page(left_out))

    def test_says_ad_and_never_blames_the_company(self):
        words = re.sub(r"<[^>]+>", " ", page([ad(1), ad(2)])).lower()
        self.assertIn("job ad asks for", words)
        self.assertNotIn("this company", words)
        self.assertNotIn("these companies", words)


class Words(unittest.TestCase):
    def test_small_samples_are_hidden(self):
        jobs = many(50, 10, "Junior Tester") + many(50, 1, "New Grad Tester", 100) + many(49, 0, "Entry Level Tester", 200)
        self.assertEqual(wall.shares(jobs), [("junior", 10, 50), ("new grad", 1, 50)])
        html = page(jobs)
        self.assertIn("Search “new grad”, not “junior”", html)
        self.assertNotIn("“entry level”", html)
        self.assertNotIn('id="words"', page(many(50, 10, "Junior Tester") + many(49, 1, "New Grad Tester", 100)))

    def test_no_advice_the_numbers_do_not_support(self):
        self.assertNotIn("Search “new grad”", page(many(50, 1, "Junior Tester") + many(50, 5, "New Grad Tester", 100)))

    def test_counts_only_fresh_judged_us_ads(self):
        jobs = many(50, 5, "Junior Tester")
        extra = [ad(100, us=False), ad(101, stale=True), ad(102, verdict="unclear"), ad(103, board="workday/x"), ad(104, board="community/x")]
        self.assertEqual(wall.shares(jobs + extra), [("junior", 5, 50)])

    def test_a_few_ads_never_read_as_none(self):
        self.assertEqual([wall._percent(1, 205), wall._percent(0, 205), wall._percent(39, 173)], ["under 1%", "0%", "23%"])
