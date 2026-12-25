import contextlib
import io
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from bot import __main__ as bot, render
from bot.__main__ import is_stale, record


class StaleTest(unittest.TestCase):
    def test_year_in_title(self):
        december, june = date(2026, 12, 24), date(2026, 6, 1)
        for title, posted, today, stale in (
            ("Summer 2027 Intern", "2026-05-01", december, False),
            ("New Grad 2026/2027", "2026-05-01", december, False),
            ("Summer 2026 Intern", "2026-05-01", december, True),
            ("Summer 2026 Intern", "2026-12-20", december, True),  # posted this week, but that summer is over
            ("Winter 2026-2027 Intern", "2026-12-07", december, False),
            ("Summer 2026 Intern", "2026-01-05", june, False),
            ("Summer 2025 Intern", "2026-12-20", december, True),
            ("Junior Developer", "2026-05-01", december, True),
            ("Junior Developer", "2026-12-20", december, False),
            ("Junior Developer (req 120271)", "2026-05-01", december, True),
            ("Summer 2027 Intern", "2026-02-27", december, False),  # 300 days
            ("Summer 2027 Intern", "2026-02-26", december, True),
            ("Summer 2027 Intern", "2023-05-01", december, True),
        ):
            with self.subTest(title=title, posted=posted, today=today):
                self.assertEqual(is_stale(title, posted, today), stale)


class WeeklyTest(unittest.TestCase):
    """main() over several days, with made-up boards and no network."""

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "data").mkdir()
        (root / "data" / "blocked.csv").write_text("ats,slug\n")
        paths = {"API": "docs/api", "BOARDS": "data/boards.csv", "BLOCKED": "data/blocked.csv", "HISTORY": "data/history.csv", "RULES": "data/rules.sha256", "PROBLEM": "problem.txt", "ALERTS": "alerts.json", "SEASONS": "data/seasons.csv"}
        for name, path in paths.items():
            self.enterContext(mock.patch.object(bot, name, root / path))
        self.enterContext(mock.patch.object(bot, "discover", lambda known: []))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def day(self, today, answer):
        """Run one day; answer(board) gives the titles on that board. Returns (boards read, postings, stats)."""
        asked = []

        def scan(boards, known):
            for board in boards:
                asked.append(board["slug"])
                titles = answer(board)
                yield board, len(titles), [
                    {"id": f"{board['slug']}-{title}", "title": title, "url": "https://e.com", "where": "", "company": "", "posted": today.isoformat(), "rev": "", "description": "Hi."}
                    for title in titles
                ]

        clock = mock.Mock(now=lambda zone: datetime(today.year, today.month, today.day))
        with mock.patch.object(bot, "scan", scan), mock.patch.object(bot, "datetime", clock), mock.patch.object(bot, "publish") as publish:
            bot.main()
        return asked, bot.load(), publish.call_args[0][1]

    def test_posting_stays_until_its_board_is_read_again(self):
        bot.BOARDS.write_text("ats,slug,name,fails\nworkable,acme,Acme,0\nlever,other,Other,0\n")
        today, jobs = date(2026, 12, 21), {}
        while "acme-Junior Cook" not in jobs:
            asked, jobs, stats = self.day(today, lambda board: ["Junior Cook"])
            today += timedelta(days=1)
        only_other = lambda board: ["Junior Cook"] if board["slug"] == "other" else []
        for _ in range(bot.DAYS_PER_ROUND["workable"] - 1):
            bot.RULES.write_text("changed")  # new rules must not lose the boards that wait
            asked, jobs, stats = self.day(today, only_other)
            self.assertEqual(asked, ["other"])
            self.assertIn("acme-Junior Cook", jobs)
            self.assertEqual((stats["boards"], stats["openings"]), (2, 2))
            self.assertFalse(bot.PROBLEM.exists())
            today += timedelta(days=1)
        asked, jobs, stats = self.day(today, only_other)
        self.assertCountEqual(asked, ["acme", "other"])
        self.assertNotIn("acme-Junior Cook", jobs)
        self.assertEqual((stats["boards"], stats["openings"]), (1, 1))

    def test_new_board_is_read_on_the_day_it_is_added(self):
        for i in range(7):  # whatever its day of the week is
            bot.BOARDS.write_text("ats,slug,name,fails\nlever,other,Other,0\n")
            with mock.patch.object(bot, "discover", lambda known: [("workable", "acme", "Acme")]):
                asked, jobs, stats = self.day(date(2026, 12, 21) + timedelta(days=i), lambda board: ["Junior Cook"])
            self.assertCountEqual(asked, ["acme", "other"])
            self.assertIn("acme-Junior Cook", jobs)

    def test_a_source_that_often_refuses_keeps_its_jobs_and_the_day_stays_green(self):
        bot.BOARDS.write_text("ats,slug,name,fails\n" + "".join(f"{ats},{ats}{i},N{i},0\n" for ats in ("lever", "workday") for i in range(200)))
        today = date(2026, 12, 21)
        with mock.patch.dict(bot.DAYS_PER_ROUND, {"workday": 1}):
            self.day(today, lambda board: ["Junior Cook"])
            _, jobs, _ = self.day(today + timedelta(days=1), lambda board: ["Junior Cook"] if board["ats"] == "lever" else [])
        self.assertEqual(len(jobs), 400)
        self.assertFalse(bot.PROBLEM.exists())

    def test_losing_all_of_todays_share_is_noticed(self):
        bot.BOARDS.write_text("ats,slug,name,fails\n" + "".join(f"lever,l{i},L{i},0\n" for i in range(20)) + "".join(f"workable,w{i},W{i},0\n" for i in range(30 * bot.DAYS_PER_ROUND["workable"])))
        today, total = date(2026, 12, 21), 20 + 30 * bot.DAYS_PER_ROUND["workable"]
        for _ in range(bot.DAYS_PER_ROUND["workable"]):
            asked, jobs, stats = self.day(today, lambda board: ["Junior Cook"])
            today += timedelta(days=1)
        self.assertEqual(len(jobs), total)
        asked, jobs, stats = self.day(today, lambda board: ["Junior Cook"] if board["ats"] == "lever" else [])
        self.assertEqual((len(jobs), stats["openings"]), (total, total))
        self.assertIn("workable", bot.PROBLEM.read_text())


class PlaceTest(unittest.TestCase):
    def test_a_street_address_shows_as_its_city(self):
        for where, city in (
            ("201 Spear Street, San Francisco, CA, USA", "San Francisco, CA, USA"),
            ("1111 Metropolitan Avenue, Suite 250, \u200bCharlotte, North Carolina 28204", "Charlotte, North Carolina"),
            ("TUCSON-M02 ~ 1151 E Hermans Rd ~ BLDG M02, AZ", "Tucson, AZ"),
            ("US-MA-CAMBRIDGE-BBN05 ~ 10 & 50 Moulton St ~ MOULTON B5, MA", "Cambridge, MA"),
            ("49 Forest Road Monroe, NY, 10950", "49 Forest Road Monroe, NY, 10950"),
            ("MY-10-SUBANG-001 ~ Mukim Damansara ~ JALAN LAPANGAN", "MY-10-SUBANG-001 ~ Mukim Damansara ~ JALAN LAPANGAN"),
            ("New York, NY · Berlin, DE", "New York, NY · Berlin, DE"),
        ):
            with self.subTest(where=where):
                self.assertEqual(" · ".join(map(render._city, where.replace("\u200b", "").split(" · "))), city)

    def test_which_places_are_in_the_us(self):
        for where, expected in {
            "Austin, TX": True, "Flexible - Any SpaceX Site": True, "New York, NY · Berlin, DE": True, "Miami": True,
            "Paris Office": False, "Munich HQ": False, "Berlin, DE": False, "Lagos": False, "": False,
        }.items():
            self.assertEqual(bot.is_us({"where": where}), expected, where)


class FederalTest(unittest.TestCase):
    def record(self, ats, description):
        job = {"id": "x", "title": "Office Clerk", "url": "https://e.com", "where": "", "company": "", "posted": "2026-01-05", "rev": "", "kind": "entry"}
        return record({**job, "description": description}, {"ats": ats, "slug": "all", "name": "A"}, None, date(2026, 12, 24))

    def test_citizens_only_when_the_posting_says_so(self):
        for text, no_visa in (
            ("Six months of general experience.", False),
            ("Work for U.S. Citizenship and Immigration Services.", False),
            ("You must be a U.S. Citizen to apply for this job.", True),
            ("Must be U.S. Citizen or U.S. National.", True),
            ("Non-citizens may only be appointed when it is not possible to recruit qualified citizens in accordance with VA Policy.", True),
            ("Must be a U.S. Citizen or U.S National. International students on valid visas may participate if they meet applicable requirements.", False),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.record("usajobs", text)["no_visa"], no_visa)
        self.assertFalse(self.record("lever", "Help the team.")["no_visa"])

    def test_old_federal_posting_is_still_open(self):
        self.assertFalse(self.record("usajobs", "")["stale"])
        self.assertTrue(self.record("lever", "")["stale"])
        job = {"id": "x", "title": "Student Trainee 2027", "url": "https://e.com", "where": "", "company": "", "posted": "2024-01-05", "rev": "", "kind": "entry", "description": ""}
        self.assertFalse(record(job, {"ats": "usajobs", "slug": "all", "name": "A"}, None, date(2026, 12, 24))["stale"])


if __name__ == "__main__":
    unittest.main()
