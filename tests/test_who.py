import unittest
from datetime import date

from bot.who import closes, gpa, read, who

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

    def title(self, title, expected, description="", company=""):
        self.assertEqual(read(title, description, TODAY, company=company)["who"], expected, title)

    def test_titles_for_graduate_students(self):
        for title in (
            "Data Science PhD Intern", "2027 Engineering Intern – MS/PhD – Infrastructure (Data Foundry)", "Summer Law Interns (Student Volunteer)", "Intern, Parkinson's Disease Research (PhD Only)",
            "2027 Summer MBA Internship", "JD Summer Intern", "Software Engineering Intern, Masters (Summer 2027)", "Master's Data Science Internship 2027 (USA)", "Summer 1L Legal Intern",
            "SEC Scholars Legal Program (1L, 2L, 3L, or LL.M.)", "Psychology Doctoral Intern", "Postdoc Research Intern", "Graduate Student Research Assistant Intern", "Robotics Intern (MS)",
        ):
            self.title(title, G)
            self.title(title, G, "<p>Be curious. Pursuing a bachelor's degree is a plus.</p><p>Open to students of all years.</p>")

    def test_titles_that_include_undergraduates(self):
        for title, expected in {
            "2027 Summer Intern, BS/MS, Software Engineer": 31, "2027 Summer Intern, BS/MS/PhD, Software Engineer": 31, "Research Intern (Undergrad or Masters)": 31, "Undergraduate/Graduate Research Intern": 31,
            "Software Engineer Intern, Undergrad": 15, "Computing Undergraduate Intern": 15, "Intern, Vascular Cell Biology (BS)": 15,
        }.items():
            self.title(title, expected)

    def test_an_mba_program_is_only_for_graduate_students(self):
        summer = "Join us during the summer of your penultimate year of university to build skills."
        must = "To be considered for this program, you must be pursuing an MBA degree, graduating between December 2027- June 2028."
        self.assertEqual(who("Banking Associate Summer Internship Program 2027", [summer, must], date(2026, 12, 25)), 16)
        self.assertTrue(who("Finance Intern", ["You must be pursuing a master's or bachelor's degree, graduating in May 2028."], date(2026, 12, 25)) & 4)

    def test_a_preferred_gpa_leaves_the_graduation_date_firm(self):
        for line, expected in (
            ("You are graduating between December 2028 and June 2029 and have a preferred GPA of 3.5 or above.", 2),
            ("Graduating between December 2028 and June 2029, with a minimum GPA of 3.2 preferred", 2),
            ("Graduating between December 2028 and June 2029 preferred", 0),
        ):
            with self.subTest(line=line):
                self.assertEqual(who("Summer Analyst", [line], date(2026, 12, 25)) & 15, expected)

    def test_a_degree_with_a_date_is_a_graduation(self):
        for line, expected in (
            ("Bachelors, Masters or equivalent degree in December 2028 or Spring 2029", 2),
            ("Completing an undergraduate degree between December 2028 - June 2029", 2),
            ("Pursuing a bachelor's degree in Finance. The internship starts in June 2027", 0),
            ("You hold a bachelor's degree in Spring Boot development since 2021", 0),
        ):
            with self.subTest(line=line):
                self.assertEqual(who("Summer Analyst", [line], date(2026, 12, 25)) & 15, expected & 15 or 0)

    def test_titles_that_only_look_like_a_degree(self):
        for title in (
            "Growth & Marketing Intern / New Graduate", "MS Office Support Intern", "Marketing Intern - Jackson, MS", "Intern, Microsoft Teams", "Summer College Interns (Student Non-Law Volunteer)", "Non-Law Student Volunteer", "Pre Grad Intern - Sam's",
            "Legal and HR Operations Co-Op (High School Summer Opportunity)", "Law Enforcement Intern", "Flight Control Law Intern", "Master Data Management & Governance Intern", "Scrum Master Intern",
            "Legal Intern", "Junior Software Developer Co-op", "Customer Care Internship - 2nd Shift", "Graduate Internship",
        ):
            self.title(title, 0)
        self.title("Legal Intern", G, "<li>Current law school students who will have completed their first year of school</li>")

    def test_titles_with_class_years(self):
        for title, expected in {
            "SWE Intern, Autonomy - Rising Freshmen, Sophomores & Juniors": F | SO, "SWE Intern, Autonomy - Rising Senior (Summer 2027)": J, "First-Year Engineering Intern": F, "Freshman Internship Program": F,
            "Undergrad Software Engineering Intern (Grad Year: Spring 2028)": J, "Class of 2028 Equity Research Intern": J, "Operations Internship (MBA / Upperclassman)": SO | J | SR | G,
        }.items():
            self.title(title, expected)

    def test_known_programs(self):
        self.title("Explore Program Engineering Intern (Summer 2027)", F | SO, company="Microsoft")
        self.title("First-Year Explore Program Engineering Intern (Summer 2027)", F, company="Microsoft")
        self.title("Explore Program Intern", 0, company="Contoso")
        self.title("Software Engineer Intern", 0, company="Microsoft")

    def test_years_counted_in_numbers(self):
        self.check("Second- or third-year Engineering undergraduate student", F | SO | J)
        self.check("Currently a third-year undergraduate student", J)
        self.check("Undergraduate students who have completed at least two years of college", SO | J | SR)
        self.check("Completed at least one year of a bachelor's program", 31)
        self.check("Currently enrolled as a 3rd-year student or below", F | SO | J)
        self.check("Currently a second or third year law student", G)
        self.check("Work alongside our first-year analysts at the university", 0)

    def test_every_year(self):
        self.check("Undergraduate and graduate students of all years are welcome to apply", 31)
        self.check("Half day work from home Fridays all year long", 0)

    def test_misleading_lines(self):
        self.check("We are unable to accept applications from first-year undergraduate students", 0)
        self.check("Full-time sophomore or junior college student with a 3.5 GPA or higher", F | SO | J)
        self.check("Recent graduates are based at our depot, 2030 Nannestad", 0)
        self.check("Masters or PhD students graduating in 2028", G)
        self.check("Enrolled in a graduate program by the start of employment and holds a bachelor's degree in physics", G)
        for completed in ("recently completed", "already completed", "completed"):
            self.check(f"Currently pursuing or {completed} a Bachelor’s or Master’s degree in Computer Science", 0)
        # "be" is not a B.E. degree.
        self.check("You will be a student who is pursuing a PhD in Physics", G)

    def test_lines_seen_in_the_sample(self):
        self.check("Junior, senior, or graduate standing in a Mechanical Engineering, Civil Engineering, Aerospace Engineering, or Engineering Mechanics program", SO | J | SR | G)
        self.check("Pursuing a degree in Engineering, Business, Product Management, or an MBA program.", 0)
        self.check("Master’s in Industrial Engineering or Supply Chain Management", G)
        self.check("Education Level: Undergraduate (Junior–Senior)", SO | J | SR)
        self.check("Rising seniors pursuing a degree in economics, real estate, finance, or a related quantitative field", J)
        self.check("Be actively enrolled in a US school of pharmacy", G)
        ad = [
            "Must be a current student in a Masters-level program in library science, records management/administration, museum studies, or related program.",
            "If you are currently enrolled in a master's or PhD program, please provide the transcript for your current program, not your undergraduate transcript",
        ]
        self.assertEqual(who("Archives Intern", ad, TODAY), G)

    def test_lines_seen_in_the_second_sample(self):
        self.check("Currently an undergraduate in the accounting program at an accredited university with an expected graduation date of December 2027 or June 2028", J)
        ad = ["Knowledge, Skills & Abilities Preferred", "Junior or Senior pursuing bachelor’s degree in a computer science related field"]
        self.assertEqual(who("Intern - Test Automation", ad, TODAY), 0)
        self.assertEqual(gpa(["Highly preferred candidates also have:", "GPA of 3.0 or higher"]), "3.0")
        self.assertEqual(read("Intern", "<p>Highly preferred candidates also have:</p><li>GPA of 3.0 or higher</li>", TODAY)["gpa"], "")
        self.assertEqual(gpa(["Successful applicants typically have a GPA of 3.7 or higher (based on a 4.0 scale)."]), "")

    def test_pharmacy_interns(self):
        for title in ("PHARMACY INTERN Toledo, OH", "PHARMACY/PHARMCST-INTERN", "Pharmacist Intern", "Pharmacy Student Intern - Nashville Division", "Pharmacy/Pharmacist Student/Intern", "GRADUATE INTERN PHARMACIST"):
            self.title(title, G)
        for title in ("Pharmacy Services Data Analytics Intern (Summer 2027)", "Pharmacy Consultant Internship", "Pharmacy Technician Intern"):
            self.title(title, 0)

    def test_several_lines(self):
        for lines, expected in (
            (["We place rising sophomores, juniors and seniors.", "Rising undergraduate junior or senior."], SO | J), (["Undergraduates: rising seniors", "Seniors graduating in May 2027"], J | SR),
            (["Preferred Qualifications:", "Currently a junior or senior undergraduate"], 0), (["Preferred Qualifications:", "Python", "Requirements:", "Currently a junior or senior undergraduate"], J | SR),
        ):
            self.assertEqual(who("Marketing Intern", lines, TODAY) & 15, expected, lines)

    def test_one_long_workday_line(self):
        ad = (
            "At Acme we build things that matter and we have done so for more than a hundred years in forty countries, with teams that care about each other and about the work"
            " Job Description Join our operations team for twelve weeks and work next to senior engineers on a real project that ships to customers before the end of the summer"
            " Minimum Qualifications Currently enrolled as a sophomore or junior in a bachelor's degree program Minimum GPA of 3.2 Ability to work on site in Ohio"
            " Preferred Qualifications Rising seniors with a GPA of 3.8 Experience with Python and with spreadsheets, databases or any other way of keeping numbers"
            " Benefits Housing stipend Posting End Date: 01/15/2027 Equal opportunity employer"
        )
        self.assertEqual(read("Operations Intern", ad, TODAY), {"who": SO | J, "gpa": "3.2", "closes": "2027-01-15"})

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
            (["Our internships are open until January 8, 2027 at 5:00 PM"], "2027-01-08"), (["Posting End Date: 2027-01-31"], "2027-01-31"), (["Applications accepted through 15 January 2027"], "2027-01-15"),
            (["Anticipated closing date: 1/20/2027"], "2027-01-20"), (["Applications will close on 8th February 2027"], "2027-02-08"), (["Application Window: 17th December - 31st December"], "2026-12-31"),
            (["Applications received by February 1, 2027 receive full consideration"], ""), (["Applications are reviewed on a rolling basis from 1 January 2027"], ""), (["Open until filled, starts June 1, 2027"], ""),
        ):
            self.assertEqual(closes(lines, TODAY), expected, lines)
