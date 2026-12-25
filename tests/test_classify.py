import unittest

from datetime import date

from bot.classify import claim, field, judge, no_visa, season_over, unpaid, wide
from bot.grow import boards_in


class Claim(unittest.TestCase):
    def test_titles(self):
        cases = {
            "Junior Software Engineer": "entry", "Entry-Level Analyst": "entry", "Jr. Designer": "entry", "New Grad SWE 2027": "entry",
            "Data Science Intern": "intern", "Engineering Co-op": "intern", "Software Engineer": None, "Senior Engineer": None,
            "Internal Audit Associate": None, "International Sales": None, "Early Career Recruiter": None, "Manager, Internship Programs": None,
            "Junior High Math Teacher": None, "Undergraduate Advisor": None, "Entry- Level Sales Agent": "entry",
            "Graduate Quantitative Developer": "entry", "MC Live (Open to fresh graduates!)": "entry", "Junior Recruitment Coordinator": "entry",
            "Staff Accountant - Entry Level": "entry", "Lead Generation Intern": "intern", "Corporate Recruiting & Sales Intern": "intern",
            "DVM Student Externship": "intern", "Internship Coordinator": None, "Full-Time Faculty, Graduate Program Chair (Business Faculty)": None,
            "Talent Pipeline – Master Level New Grads": None, "Sr Electrical Engineer I": None,
        }
        for title, expected in cases.items():
            self.assertEqual(claim(title), expected, title)

    def test_programs_for_high_school_pupils_are_not_listed(self):
        for title in (
            "HolderRISE High School Internship - Georgia", "High School Internship, Software Engineering (Summer 2027)", "High School Intern (AZ) - Machinist (US Persons)",
            "Summer High-school Intern Program (SHIP) - Boulder, CO", "Manufacturing Co-Op - High School Students - Spring 2027", "Legal and HR Operations Co-Op (High School Summer Opportunity)",
            "Emerging Talent Program - High School Manufacturing Fabrication Intern", "Spring 2027 High School Internship: Leasing Consultant - Phoenix, Arizona",
        ):
            self.assertIsNone(claim(title), title)
        for title in ("High School Outreach Intern", "High School Sports Marketing Intern", "Intern - High School or College Students"):
            self.assertEqual(claim(title), "intern", title)

    def test_seasons_that_are_over(self):
        today = date(2026, 12, 25)
        for title in ("Summer 2026 Intern – Pediatric Oncology Translational Research Lab", "Fall 2026 Marketing Intern", "2026 Summer Intern"):
            self.assertTrue(season_over(title, today), title)
        for title in (
            "Winter 2026–2027 Campaign Finance and Operations Intern", "R&D Intern (Fall 2026/Spring-Summer 2027)", "Robotics Mechanical Engineering Intern (Fall/Winter 2026)",
            "Product Intern (Fall 2026-27)", "Summer 2027 Intern (Class of 2026)", "Spring Boot Developer Intern 2026", "Software Intern",
        ):
            self.assertFalse(season_over(title, today), title)

    def test_titles_that_also_cover_experienced_people(self):
        for title in ("Corporate Development - Summer 2027 Graduate Student Associate", 
            "Journeyman/Junior CNO software developer", "Designer / Junior Designer - Plant 3D", "Software Engineer (Junior/Intermediate)", "(Junior) Account Executive",
            "Software Engineer, Early Career", "Experienced Apprentice Electrician", "Graduate Program (MBA Graduate)", "Jr. Sous Chef", "Junior Software Engineer (5+ YOE)",
        ):
            self.assertTrue(wide(title), title)
        for title in ("Junior Software Engineer", "Occupational Therapist - New Grad", "Entry-Level Auto Painter", "Jr. Accounting Analyst", "Junior Data/Policy Specialist"):
            self.assertFalse(wide(title), title)

    def test_fields(self):
        cases = {
            "Medical Technician": "health-science", "Office Support Assistant": "business", "Production/Process Engineering Intern": "engineering",
            "Mechanical/Biomedical Engineering Internship (2027 start)": "engineering", "Architectural Intern": "design", "Junior Solutions Architect": "software",
            "Entry-level Attorney (Criminal Defense)": "finance", "M&A Internship (July 2027)": "finance", "IT Support Technician": "software",
        }
        for title, expected in cases.items():
            self.assertEqual(field(title), expected, title)


class Judge(unittest.TestCase):
    def check(self, verdict, *lines):
        for line in lines:
            self.assertEqual(judge(line)[0], verdict, line)

    def test_plain_demands_are_fake(self):
        self.check(
            "fake",
            "3+ years of experience in sales", "Minimum of two (2) years of relevant experience", "2-4 years experience with SQL",
            "At least five years' professional experience", "&lt;ul&gt;&lt;li&gt;5+ yrs experience in Java&lt;/li&gt;&lt;/ul&gt;",
        )

    def test_real_demands_seen_in_postings(self):
        self.check(
            "fake",
            "Minimum 5+ years of non-internship professional Mechanical Design Engineering experience.", "3 years of experience in banking or regulatory accounting within banks.",
            "+4 years’ experience from an institution with high speed and work ethic e.g. management consulting, investment banking, top-tier corporate or start-up.",
            "3–5 years of experience at a production company or advertising agency.", "Experience: 2–3 Years", "~2 years relevant experience",
            "A bachelor's degree in a technical discipline and three (3) years of experience in software development/engineering.",
            "2+ year’s of post-graduate experience in a Quantity Surveying or Cost Management consultancy environment.",
        )

    def test_open_to_beginners_is_real(self):
        self.check(
            "real",
            "Candidates should have a bachelor’s degree in electrical engineering and zero to three years of experience.",
            "Zero to five years of relevant experience, including internships, cooperative education programs, undergraduate research, laboratory experience",
            "Entry-level to two years of relevant experience in apparel design, technical design, graphic design, or production design.",
            "Two years or less of relevant professional experience (internships and co-ops don't count toward this)",
            "Up to 4 years experience in a relevant role such as software or quant development, or similar", "You have between 0 and 2 years of experience",
            "0-2 years of experience with at least one programming language.<br>Four (4) years of relevant experience can substitute for a degree.",
            "including source code not older than 2 years; - does not apply if you have relevant professional gamedev experience",
        )

    def test_other_levels_in_the_same_posting(self):
        carvana = (
            "<p>We’re looking for Auto Painters with a minimum of 1 year of professional automotive painting experience.</p><h3>Not a match for this role?</h3><ul>"
            "<li>Mid-Level Painter (min 3 years professional experience): match/mix paint color</li>"
            "<li>Experienced Painter (min 5 years professional experience): painting (base coats, tri-coats, solid, metallic, and clear coats)</li></ul>"
        )
        self.assertEqual(judge(carvana), ("real", 1, ""))
        self.check(
            "unclear",
            "<p>E1</p><li>1+ years of relevant engineering experience.</li><p>E2</p><li>2+ years of relevant engineering experience.</li>",
            "<p>Professional Qualifications Registered Dietitian II:</p><li>Minimum of 3 years of experience practicing as a Registered Dietitian.</li>"
            "<p>Professional Qualifications Registered Dietitian III:</p><li>Minimum of 7 years of experience practicing as a Registered Dietitian.</li>",
        )
        self.check("fake", "<p>We need 5+ years of professional experience with Java.</p>")
        self.check("fake", "<p>We are looking for someone with at least 3 years of experience.</p>")
        for boast in ("We need interns. We have 20 years of experience in sales.", "We need you! Our founders have 10+ years of experience.", "We need 5+ years of our combined experience."):
            self.assertNotEqual(judge(f"<p>{boast}</p>")[0], "fake", boast)
        self.check("fake", "<li>Provide Tier III technical support, Level 2 and Level 3.</li><li>3+ years of experience supporting enterprise network and systems infrastructure.</li>")

    def test_school_and_internships_that_count_are_unclear(self):
        self.check(
            "unclear",
            "2 years of hands-on cloud, systems or infrastructure experience (internships, coursework, military service and home labs count)",
            "<li>5+ years of professional software development experience.</li><li>Internships and co-ops count.</li>", "3-5 Years IT-related education or experience",
            "2+ years of relevant industry, research, or graduate-level experience in GNSS, positioning, navigation, timing, or related fields.",
            "MSc (or BSc +3 years of experience) in Physics, Electrical Engineering, or a related field.",
        )

    def test_years_without_the_word_experience_are_not_listed(self):
        self.check(
            "unclear",
            "2+ years in a high-paced manufacturing environment.", "At least 3-5 years managing enterprise RedHat Unix/Linux solutions", "Years of experience: 3+",
            "24+ months of experience", "Experiencia: entre 2 y 5 años en roles comerciales, gestión de cuentas", "2+ Jahre Berufserfahrung als HR Business Partner",
        )
        self.check("real", "Paid sabbatical for every five years of service", "Named a best workplace for 5 years in a row", "Je hebt 0-2 jaar ervaring in een technische functie")

    def test_no_wage_is_neither_listed_nor_accused(self):
        self.check(
            "unclear",
            "Pay Structure: For outside sales: 100% commission (Paid training for 3 months);<br>Candidates must have at least 3 years of sales experience.",
            "This is a 100% commission-based summer internship with no fixed base compensation.", "Remote flexibility with competitive commission-based earnings.",
            "Income-earning possibilities based on performance",
        )
        self.check("real", "Competitive base salary + uncapped commission", "Base pay with uncapped commission potential.")

    def test_one_year_or_less_is_real(self):
        self.check("real", "0-2 years of experience", "1+ year of experience", "1 to 3 years of experience in retail", "No experience needed", "")

    def test_the_company_and_the_calendar_are_not_demands(self):
        for line in ("We have over 10 years of experience", "Our team has 12 years of combined experience", "Must be 18 years of age", "A 4-year degree", "Experience our culture for 2 years"):
            self.assertNotEqual(judge(line)[0], "fake", line)
        for line in (
            "Background Check Type: 10 Year Pre-Employment", "Ben Smith brings more than ten years of agency ownership experience",
            "Ready to get more product and founding experience in a few months than most people get in two years?", "You don't need 3 years of experience to apply",
            "You will work alongside engineers with 10+ years of experience", "Candidates with more than 3 years of experience will not be considered",
        ):
            self.assertNotEqual(judge(line)[0], "fake", line)

    def test_wishes_and_alternatives_are_unclear(self):
        self.check(
            "unclear",
            "2+ years of experience preferred", "Bachelor's degree or 4 years of experience",
            "<h3>Nice to have</h3><ul><li>3 years of experience with Go</li></ul>",
        )

    def test_wish_lists_and_alternatives_on_separate_lines(self):
        self.check(
            "unclear",
            "<p>Preferred Qualifications (Note: These are preferred and not required. We strongly encourage you to apply even if you don’t tick ALL of these boxes.):</p>"
            "<li>High school diploma or GED equivalent</li><li>2+ years of experience in shipping, receiving, logistics or warehouse coordination</li>",
            "<li>Bachelor’s degree in a relevant discipline</li><p>OR</p><li>3+ years of experience in land acquisition, real estate, or land/real estate sales</li>",
            "<li>At least 5 years of experience in eating disorder care;</li><li>OR current Certified Eating Disorder Specialist credential.</li>",
        )

    def test_a_new_heading_ends_the_wish_list(self):
        self.check("unclear", "<h3>Preferred</h3><ul><li>Knows Figma well enough</li><li>3 years of experience with Go</li></ul>")
        self.check("fake", "<h3>Preferred</h3><li>Knows Figma well enough</li><h3>Requirements</h3><li>3 years of experience with Go</li>")

    def test_hardest_requirement_wins_and_is_quoted(self):
        self.assertEqual(judge("<li>1+ years of experience in QA</li><li>4+ years of experience in Java</li>"), ("fake", 4, "4+ years of experience in Java"))


class Rest(unittest.TestCase):
    def test_visa(self):
        self.assertTrue(no_visa("We are unable to provide visa sponsorship for this role."))
        self.assertTrue(no_visa("Must be authorized to work without the need for sponsorship"))
        for line in (
            "U.S. Citizenship is required due to the nature of our work.", "Applicant for this intern position must be a (i) U.S. citizen or national",
            "Visa sponsorship for this role is currently not available.", "Please note that immigration sponsorship is not offered for this specific opening.",
            "William Blair is not currently hiring individuals for this position who now or in the future require sponsorship for employment visa status.",
            "Applicants must be permanently authorized to work in the US.",
            "Visa Sponsorship Available: No",
            "As such, US person status (including US citizens, U.S. permanent residents, individuals granted U.S. asylum status, or individuals admitted in U.S. refugee status) is a required qualification for this position.",
            "Because our employees are provided access to export-controlled items, our policy is to only hire “U.S. persons” who are permitted to have access to our technology without an export license.",
        ):
            self.assertTrue(no_visa(line), line)
        for line in (
            "Visa sponsorship is available.", "There is no limit on who we sponsor", "Not only do we sponsor H-1B, we pay for it", "We do not discriminate and we sponsor visas",
            "conditioned on authorization to receive controlled items without sponsorship for an export license.", "U.S. Citizenship Required: No",
            "Visa sponsorship policy was not provided.", "Applicants are not hired by location. Tell us if you require visa sponsorship.","We do sponsor visas! However, we aren't able to sponsor every candidate.",
        ):
            self.assertFalse(no_visa(line), line)

    def test_unpaid(self):
        for line in (
            "This is an unpaid internship; however, university credit may be available with prior approval.", "Compensation: Unpaid;", "This position is unpaid.",
            "This is a year long commitment, unpaid", "Our internship places are non-paid positions", "This internship can be remote or hybrid and is for course credit only.",
        ):
            self.assertTrue(unpaid(line), line)
        for line in (
            "After two years, enjoy up to three months away (unpaid) to rest", "Lunch: One-hour unpaid lunch break daily", "Some internships may be unpaid.",
            "Compensation: Paid and Unpaid Internships Available", "Part-Time, Volunteer or Unpaid Experience: Credit will be given for all experience", "Holidays are unpaid",
            "Interns are eligible for 5 days of sick leave and unpaid time off.",
        ):
            self.assertFalse(unpaid(line), line)

    def test_board_links(self):
        text = 'Apply: https:&#x2F;&#x2F;jobs.lever.co&#x2F;acme/123 or https://job-boards.greenhouse.io/foo. https://jobs.ashbyhq.com/Bar%20Inc https://evil.example/jobs.lever.co/x'
        self.assertEqual(set(boards_in(text)), {("lever", "acme"), ("greenhouse", "foo"), ("ashby", "Bar Inc")})


if __name__ == "__main__":
    unittest.main()
