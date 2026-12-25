import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from bot.seasons import calendar, opens, update


def job(title="Data Intern (Summer 2027)", posted="2026-10-03", company="Acme", id="a", **more):
    return {"id": id, "title": title, "company": company, "url": "https://e.com/1", "where": "Austin, TX", "kind": "intern", "field": "data-ai", "posted": posted, "closes": "", "who": 0, "board": "lever/acme", **more}


class SeasonsTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "seasons.csv"

    def day(self, today, *jobs):
        update(list(jobs), date.fromisoformat(today), self.path)
        with self.path.open(newline="") as file:
            return [(r["role"], r["term"], r["first"], r["last"]) for r in csv.DictReader(file)]

    def test_new_open_and_gone(self):
        self.assertEqual(self.day("2026-10-04", job()), [("Data Intern", "summer 2027", "2026-10-03", "")])
        before = self.path.read_text()
        self.day("2026-10-05", job())
        self.assertEqual(self.path.read_text(), before)
        gone = [("Data Intern", "summer 2027", "2026-10-03", "2026-10-05")]
        self.assertEqual(self.day("2026-10-06"), gone)
        self.assertEqual(self.day("2026-10-07"), gone)
        # Back in the same season: open again, with its first date.
        self.assertEqual(self.day("2026-10-08", job(posted="2026-10-08")), [("Data Intern", "summer 2027", "2026-10-03", "")])

    def test_closing_is_never_before_opening(self):
        self.day("2026-10-04", job(posted="2026-10-04"))
        self.assertEqual(self.day("2026-10-04")[0][2:], ("2026-10-04", "2026-10-04"))

    def test_only_internships(self):
        self.assertEqual(self.day("2026-10-04", job("Junior Developer", kind="entry")), [])

    def test_two_cities_are_one_row(self):
        two = [job(id="b", posted="2026-10-09", who=4), job(id="a", where="Boston, MA", who=8)]
        self.assertEqual(self.day("2026-10-10", *two), [("Data Intern", "summer 2027", "2026-10-03", "")])
        self.assertIn(",12,", self.path.read_text())
        before = self.path.read_text()
        self.day("2026-10-10", *reversed(two))
        self.assertEqual(self.path.read_text(), before)
        self.assertEqual(self.day("2026-10-11", two[0])[0][3], "")  # one city closed, the role did not

    def test_reopened_next_year(self):
        self.day("2026-10-04", job())
        self.assertEqual(opens(self.path, "Acme", "Data Intern (Summer 2027)"), "")
        self.day("2027-03-02")
        self.assertEqual(opens(self.path, "Acme", "Data Intern (Summer 2027)"), "")
        self.assertEqual(opens(self.path, "Acme", "Data Intern"), "")
        rows = self.day("2027-09-21", job("Data Internship, Summer 2028", "2027-09-20", "Acme, Inc.", "z"))
        self.assertEqual([r[1:] for r in rows], [("summer 2027", "2026-10-03", "2027-03-01"), ("summer 2028", "2027-09-20", "")])
        for title in ("Data Internship, Summer 2028", "Data Intern"):
            self.assertEqual(opens(self.path, "Acme, Inc.", title), "Opened Oct 3, 2026 last time")
        self.assertEqual(opens(self.path, "Acme", "Data Intern (Fall 2028)"), "")
        self.assertEqual(opens(self.path, "Other", "Data Intern (Summer 2028)"), "")

    def test_renamed_season_opens_on_the_day_of_the_new_name(self):
        self.day("2026-10-04", job())
        renamed = job("Data Intern (Summer 2028)")  # the same ad, with its old date
        rows = [("Data Intern", "summer 2027", "2026-10-03", "2027-08-31"), ("Data Intern", "summer 2028", "2027-09-01", "")]
        self.assertEqual(self.day("2027-09-01", renamed), rows)
        self.assertEqual(self.day("2027-09-02", renamed), rows)

    def test_terms(self):
        for title, posted, role, term in (
            ("2028 Audit Summer Intern", "2026-11-05", "Audit Intern", "summer 2028"),
            ("R&D Intern (Fall 2026/Spring-Summer 2027)", "2026-09-05", "R&D Intern", "summer 2027"),
            ("Legal Intern", "2026-07-31", "Legal Intern", "summer 2026"),
            ("Legal Intern", "2026-08-01", "Legal Intern", "summer 2027"),
            ("Legal Intern - Fall", "2026-06-01", "Legal Intern", "fall 2026"),
            ("Spring Legal Intern", "2026-11-01", "Legal Intern", "spring 2027"),
            ("Tax Intern [Winter '27]", "2026-11-01", "Tax Intern", "winter 2027"),
            ("Software Engineering Intern, 2028 Grads", "2026-09-15", "Software Engineering Intern, Grads", "summer 2027"),
            ("Java Spring Boot Intern", "2026-09-15", "Java Spring Boot Intern", "summer 2027"),
            ("Data & AI - Summer 2027 - Intern (Summer 2027, Toronto)", "2026-09-15", "Data & AI - Intern (Toronto)", "summer 2027"),
            ("2027 Summer Intern - Hardware Test - 6426", "2026-09-15", "Intern - Hardware Test", "summer 2027"),
        ):
            with self.subTest(title=title, posted=posted):
                self.path.unlink(missing_ok=True)
                self.assertEqual(self.day("2026-12-24", job(title, posted))[0][:2], (role, term))

    def test_co_op_is_another_role(self):
        self.assertEqual(len(self.day("2026-10-04", job("Data Intern"), job("Data Co-op", id="b"), job("Data Internship", id="c"))), 2)

    def test_calendar(self):
        fall = job("Lab Intern", "2026-11-02", id="b")
        self.day("2026-11-03", job(), fall)
        self.assertEqual(calendar(self.path, date(2027, 9, 1)), [])  # both still open
        self.day("2027-03-02")
        self.assertEqual(calendar(self.path, date(2027, 3, 2)), [])  # closed, but this is still their season
        coming = calendar(self.path, date(2027, 9, 1))
        self.assertEqual([(r["role"], r["month"]) for r in coming], [("Data Intern", "October"), ("Lab Intern", "November")])
        self.day("2027-10-02", job("Data Intern (Summer 2028)", "2027-10-01"))
        self.assertEqual([r["role"] for r in calendar(self.path, date(2027, 10, 2))], ["Lab Intern"])

    def test_no_file_yet(self):
        self.assertEqual(opens(self.path, "Acme", "Data Intern"), "")
        self.assertEqual(calendar(self.path, date(2027, 9, 1)), [])


if __name__ == "__main__":
    unittest.main()
