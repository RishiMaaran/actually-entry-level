import unittest
from datetime import date

from bot.who import closes, gpa, who

TODAY = date(2026, 12, 24)
F, SO, J, SR, G = 1, 2, 4, 8, 16


class WhoTest(unittest.TestCase):
    def check(self, line, expected, title="Marketing Intern"):
        self.assertEqual(who(title, [line], TODAY), expected, line)

    def test_class_years(self):
        self.check("Must be a rising junior or senior majoring in Forestry", SO | J)
        self.check("Currently enrolled in a bachelor's program as a rising senior", J)
        self.check("Currently an undergraduate junior or senior", J | SR)
        self.check("Enrolled in a bachelor's degree program, freshman through junior", F | SO | J)

    def test_graduation_dates(self):
        self.check("Pursuing a bachelor's degree, graduating between December 2027 and June 2028", J)
        self.check("Currently enrolled in an undergraduate program, graduating in 2028 or later", F | SO | J)
        self.check("Pursuing a bachelor's degree with expected graduation in May 2029", SO)

    def test_graduate_students_only(self):
        self.check("Currently pursuing a PhD in Computer Science", G)
        self.check("Currently pursuing a Master's degree, graduating in 2028", G)
        self.check("Pursuing a BS, MS or PhD in Physics", 0)
        self.check("Currently enrolled in college or graduate school", 0)

    def test_vague_ads_say_nothing(self):
        for line in (
            "Work with senior engineers and junior analysts", "Rising juniors preferred", "Currently pursuing a degree in Finance", "You will present to senior leaders",
            "Sophomore $16.73 per hour, Junior/Senior $17.78 per hour", "Our summer 2027 program runs from June to August", "The company graduated from an accelerator in 2020",
        ):
            self.check(line, 0)

    def test_gpa(self):
        for line, expected in {
            "Minimum GPA of 3.4.": "3.4", "GPA of 3.2 or higher (on a 4.0 scale)": "3.2", "Minimum Grade Point Average of 3.0 out of 4.0": "3.0", "At least 3.25/4.0 GPA": "3.25",
            "GPA of 3.0 or greater is preferred": "", "Please include your GPA": "", "Strong GPA and 3 years of coursework": "",
        }.items():
            self.assertEqual(gpa([line]), expected, line)

    def test_closing_date(self):
        for lines, expected in (
            (["Application Deadline: 01/08/2027"], "2027-01-08"), (["Application Deadline:", "February 1, 2027"], "2027-02-01"), (["Apply by January 3rd to be considered."], "2027-01-03"),
            (["Priority Application Deadline: November 16, 2026."], ""), (["Work under tight deadline pressures."], ""), (["Applications close when filled"], ""),
        ):
            self.assertEqual(closes(lines, TODAY), expected, lines)
