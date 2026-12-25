"""Decide whether a posting claims to be entry-level, and whether it really is.

Precision beats recall here: a company is only called out when a required line
plainly asks for 2+ years. Anything ambiguous becomes "unclear" and is listed nowhere.
"""

import html
import re

MAX_YEARS = 1  # the most experience a job may ask for and still count as entry-level

_ENTRY = re.compile(
    r"\bentry[\s-]*level\b|\bnew[\s-]?grad(?:uate)?s?\b|\b(?:recent|fresh) (?:college )?grad(?:uate)?s?\b"
    r"|\b(?:university|college) grad(?:uate)?s?\b|\bgraduate (?:program(?:me)?|scheme|trainee|software|role)\b"
    r"|(?<!post-)(?<!post )\bgraduate (?:[\w&/-]+ ){0,3}(?:engineer|developer|analyst|consultant|associate|designer|accountant|trader)\b"
    r"|\bearly[\s-]career\b|\bjunior\b|\bjr\b\.?|\bapprentice(?:ship)?\b|\btrainee\b",
    re.I,
)
_INTERN = re.compile(r"\b(?:intern|extern)(?:ship)?s?\b|\bco-?op\b|\bworking student\b|\bsummer analyst\b", re.I)
# Programs for high school pupils are not internships a college student can get. "High School Outreach Intern" is one.
_PUPILS = re.compile(
    r"\bhigh[\s-]?school(?:ers?)?\b(?!\s*(?:/|&|\bor\b|\band\b))(?!\s+(?:sports?|athletics?|outreach|recruit\w*|admissions?|partnerships?|programs?|education|relations|coach\w*|teach\w*|grad\w*|diploma|equivalen\w*)\b)", re.I
)
_COLLEGE = re.compile(r"\bcollege\b|\buniversity\b|\bundergrad", re.I)
# When a season is over, as (years after the one in the title, month). "Winter 2026" may run into spring 2027.
_SEASON_END = {"spring": (0, 6), "summer": (0, 9), "fall": (0, 12), "autumn": (0, 12), "winter": (1, 4)}
_SEASON = re.compile(r"\b(spring(?! ?boot)|summer|fall|autumn|winter)\b", re.I)
_SEASON_YEAR = re.compile(r"(?<!\d)20(\d\d)(?:\s*[-–—/]\s*(\d\d))?(?!\d)")
_GRADUATION_YEAR = re.compile(r"\bclass of 20\d\d\b|\b20\d\d (?:[\w'’/]+ )?grad\w*", re.I)
_NOT_ENTRY = re.compile(
    r"\b(?:senior|sr|staff|principal|lead|director|head|vp|vice president|manager|mentor|coach|teacher|instructor|supervisor"
    r"|mid|mid[\s-]?level|expression of interest|talent (?:pool|community|network|pipeline)|general application|postdoc\w*"
    r"|chair|professor|faculty|dean)\b"
    r"|\bjunior (?:high|college|achievement|olympics)\b|\bintern(?:al|ational)\b.*\bco-?op\b|\bco-?op (?:bank|store|market)",
    re.I,
)
# Words from _NOT_ENTRY that mean something else in these names.
_HARMLESS = re.compile(r"\blead gen(?:eration)?\b|\bmid[\s-]market\b|\bhead start\b|\bsenior living\b|\bstaff accountant\b", re.I)
# People who hire starters, unless the title says they are one.
_HIRING = re.compile(r"\b(?:recruit\w*|talent|coordinator)\b", re.I)
_HIRED = re.compile(r"\bentry[\s-]*level\b|\bjunior\b|\bjr\b|\b(?:recruit\w*|talent|coordinator)\b.*\bintern\b", re.I)
# Titles that also cover a higher rank, so asking for years breaks no promise.
_WIDE = re.compile(
    r"\([^)]*\b(?:junior|jr)\b\.?\)|\b(?:junior|jr)\b\.?\s*(?:/|\||\bor\b|\bto\b|-|–)\s*(?:mid|intermediate|medior|senior|journeyman|regular)"
    r"|\b(?:mid|intermediate|medior|journeyman)\b|/\s*(?:junior|jr)\b|\bearly[\s-]career\b|\bapprentice(?:ship)?\b|\bexperienced\b|\bmba\b|\bgraduate student\b|\bph\.?d\b"
    r"|\b(?:junior|jr)\b\.? (?:sous|asm\b|partner\b|officer\b)|\d\s*\+?\s*(?:years?|yrs?|yoe)\b",
    re.I,
)

_WORDS = dict(zip("zero one two three four five six seven eight nine ten".split(), range(11)))
_NUM = r"(\d{1,2}|" + "|".join(_WORDS) + r")(?:\s*\(\s*\d{1,2}\s*\))?"
_YEARS = re.compile(
    rf"(?<![\d.,/$€£-])\b{_NUM}\s*(?:\+|-?\s?plus\b|or more\b)?\s*(?:(?:-|–|—|~|to\b|or\b|and\b)\s*{_NUM}\s*\+?\s*)?"
    r"(?:or more\s+|full\s+|plus\s+)?(?:years?|yrs?|yoe)\b['’]?",
    re.I,
)
_EXPERIENCE = re.compile(r"\bexperience\b|\bexp\b|\byoe\b|\btrack record\b|\bbackground\b(?! (?:check|investigation|screen))", re.I)

# What stands right before the number decides what the number means.
_CAP = re.compile(
    r"(?:\bup to|\b(?:less|fewer|more|older) than|\bunder|\bmax(?:imum)?(?: of)?|\bentry[\s-]level to|\bthrough)"
    r"(?: about| around)?\W*$",
    re.I,
)
_CALENDAR = re.compile(r"\b(?:within(?: the)?|after|every|first|last|past|next|previous|coming|nearly|almost)\W*$", re.I)
_PLAIN_START = re.compile(
    r"^(?:[\w&/,.'’()\s-]{1,60}:)?\W*(?:(?:o|a|an|the|you|you['’]ve|you['’]ll|have|has|having|bring|bringing|possess(?:es)?|with|must|minimum|min|at|least|of"
    r"|between|around|about|approximately|approx|roughly|proven|demonstrated|required|got|gained)\b\W*)*$",
    re.I,
)
_DEMAND = re.compile(
    r"\bmust\b|\brequir\w+|\bminimum\b|\bat least\b|\bshould (?:have|possess)\b|\bneeds?\b|\byou(?:['’]ve| have| bring)\b"
    r"|\b(?:looking for|seeking)\b|\bcandidates? (?:with|has|have)\b|\b(?:degree|bachelor['’]?s?|diploma)\b[^.;]*\b(?:and|with|plus)\b",
    re.I,
)
# "Years" of something other than work.
_NOT_WORK = re.compile(
    r"\bdegree|\bcollege\b|\buniversity\b|\bschool\b|\bprogram(?:me)?\b|\bcontract\b|\bcommitment\b|\bterm\b|\brotation|\bold\b|\bof age\b|\bstudy\b|\bstudies\b"
    r"|\blicen[sc]e\b|\bdriving\b|\bin a row\b|\brunning\b|\bago\b|\bof service\b|\bresiden",
    re.I,
)
# Asks for years in a field without the word "experience".
_BARE = re.compile(r"^\s*(?:relevant|related|professional|hands-on|of|in|as|at|with|working|\w+ing)\b", re.I)
# Wishes, alternatives, and years that school or internships can fill.
_SOFT = re.compile(
    r"\bprefer\w*|\bnice[\s-]to[\s-]have|\bbonus\b|\bideal(?:ly)?\b|\bdesir\w+|\ba plus\b|\basset\b|\badvantage\w*|\bvalued\b|\bvaluable\b"
    r"|\boptional\b|\bhelpful\b|\bwelcomed?\b|\bin lieu\b|\bequivalent\b|\bsubstitut\w+|\btypically\b|\bcounts?\b|\bcommensurate\b|\bapplicable\b"
    r"|(?<!non-)(?<!non )\b(?:intern(?:ship)?s?|co-?ops?|coursework|academic|capstone|volunteer|bootcamp|home labs?|(?:personal|school|class) projects?)\b"
    r"|\beducation\b|\bgraduate-level\b|\?$|\bdegree\b.*\bor\b|\bor\b.*\bdegree\b|\bor (?:an? )?(?:applicants?|bachelor|master|bsc|msc|ph\.?d|certifi\w+|portfolio|demonstrated)|(?<!post-)\bgraduat\w+ (?:in|by|within|between)\b"
    r"|\blevels?\b.*\b(?:ii|iii|2|3)\b|\bsenior\b|\bmentor\w*|\bpay (?:is|range|rate|band)\b|[$€£]\s?\d",
    re.I,
)
_OR_BEFORE = re.compile(r"\b(?:or|and/or)\b[^.;:]{0,25}$", re.I)
# The line after the demand can still open it up.
_FILLED = re.compile(r"^or\b|\b(?:intern(?:ship)?s?|co-?ops?|coursework|(?:academic|personal|school) projects?)\b.*\b(?:counts?|counted|included?|accepted|considered|qualify)\b", re.I)
_NEGATED = re.compile(r"\b(?:not|no|never|without|instead|waived?|if you have)\b|n['’]t\b", re.I)
# The company, or somebody already working there.
_BRAG = re.compile(
    r"\b(?:our|we|we['’]ve|us|founded|founders?|combined|collective|company|firm|team (?:has|with|of)|clients?|leader in|industry leader|brings|alongside|reporting to|led by"
    r"|gain|gives you|promoted|over the|for (?:over|more than|nearly|almost)|history|heritage|anniversary)\b",
    re.I,
)
_BRAG_START = re.compile(r"\b(?:our|we|we['’]ve|founded|combined|collective|heritage|anniversary)\b", re.I)
_NO_NEED = re.compile(r"\bno (?:\w+ ){0,3}experience (?:is )?(?:needed|required|necessary)\b|\b(?:recent|new) grad\w* (?:are )?(?:welcome|encouraged)\b", re.I)

_PREF_HEAD = re.compile(
    r"prefer|nice[\s-]to[\s-]have|bonus|plus|ideal|desir|stand out|extra|even better|good to have|asset|optional|advantage|not required|even if you don", re.I
)
_HEAD = re.compile(r"requir|qualif|must|what you|you have|you bring|who you|minimum|basic|skills|about|benefits|offer|responsib|the role|looking for", re.I)
# One posting describing several levels: the years may belong to another one.
_OTHER_ROLES = re.compile(r"\bnot (?:quite )?(?:a|the right|the) (?:match|fit)\b|\bother (?:roles|opportunities|openings|positions)\b", re.I)
_OTHER_LEVEL = re.compile(r"^[^:(]{3,70}\(\s*min|^(?:mid|senior|experienced|intermediate|journeyman)\b[^:(]{0,50}[:(]", re.I)
_RANK = re.compile(r"\b[A-Z][a-z]+ (I{1,3}|IV)\b(?!\s*(?:degree|clearance))|\b(?:[Ll]evel|[Tt]ier|[Gg]rade) ([1-4])\b|^[A-Z]{1,2}([1-4]):?$")

_FOREIGN = re.compile(
    r"(?<![\d.,-])(\d{1,2})\s*\+?\s*(?:(?:-|–|à|a|bis|tot|y|e|o|ou)\s*\d{1,2}\s*\+?\s*)?(?:ans|ann[ée]es|jahren?|jaar|años?|anos?|anni|lata?|let)\b", re.I
)
_FOREIGN_EXPERIENCE = re.compile(r"exp[ée]rien|experi[êe]n|erfahrung|esperienza|ervaring|doświadcz", re.I)
_FOREIGN_CAP = re.compile(r"(?:weniger als|bis zu|moins de|jusqu['’]à|hasta|até|menos de|meno di|fino a|tot|minder dan|máximo|0\s*(?:-|–|à|a|bis|tot))\s*$", re.I)
_ODD_YEARS = re.compile(r"\byears?['’]?(?: of)?(?: \w+)? experience(?: required)?\s*[:–-]\s*(?:[2-9]|1\d)|\b(?:2[4-9]|[3-9]\d)\s*\+?\s*months['’]?\b.{0,40}\bexperience", re.I)

_COMMISSION = re.compile(
    r"\b100\s?% commission|\bcommission[\s-]only\b|\b(?:solely|entirely|purely|strictly) (?:on )?commission|\bcommission[\s-]based (?:earnings|role|position|pay|compensation)"
    r"|\bcompensation is commission[\s-]based|\bno base (?:pay|salary)|\bincome[\w\s-]{0,30} based on performance\b|\bperformance[\s-]based income\b",
    re.I,
)
_NOT_FOR_BEGINNERS = re.compile(r"\bnot an? (?:entry[\s-]level|junior)\b", re.I)
_BASE_PAY = re.compile(r"\b(?<!no )base (?:pay|salary|wage)|\bplus\b.*\bcommission|\b(?:not|never)\b|n['’]t\b", re.I)

_NO_SPONSOR = re.compile(
    r"\b(?:not|unable to|cannot|can['’]t|won['’]t|don['’]t|doesn['’]t)\b(?:(?!discriminat|\bonly\b|\bwait\b|\bhesitate|\blimit|\bobligated|\bbut\b|\band we\b)[^.\n]){0,70}\bsponsor(?!ed (?:by|event))\w*"
    r"|\bno (?:[\w-]+ ){0,3}sponsorship\b|\bwithout (?:(?:the )?need for )?[^.\n]{0,60}\bsponsorship\b(?! for an? export)"
    r"|\bnot (?:currently |presently |be |able to |going to )*(?:hir|consider|accept|interview|employ)\w*\b[^.\n]{0,120}\brequir\w* (?:[\w-]+ ){0,4}sponsorship\b"
    r"|\bsponsorship\b(?! policy)[^.\n]{0,45}\b(?:not|un)\s?(?:be )?(?:currently )?(?:available|offered|provided|possible|supported)\b"
    r"|\bsponsorship (?:is )?(?:available|offered|provided) ?: ?no\b",
    re.I,
)
_SPONSORS = re.compile(r"\bwe (?:do |can |will |happily |gladly )?sponsor\b|\bwill sponsor\b|\bsponsorship (?:is )?available\b", re.I)
_US = r"(?:u\.?\s?s\.?|united states|american)"
_CITIZENS = re.compile(
    rf"\bmust be (?:either )?(?:an? )?(?:\(\w\) )?(?:an? )?{_US} (?:citizen|person|national)|\bonly {_US} citizens\b"
    r"|\bcitizenship(?: \(?or [\w\s/-]{1,40}| and [\w\s/-]{1,30})? (?:is |are )?(?:required|mandatory)\b(?!: no\b)|\brequires? (?:\w+\.? ){0,2}citizenship\b"
    r"|\bmust be permanently (?:authori[sz]ed|eligible) to work\b|\bonly (?:hire|employ)s? [\x22“'‘]?u\.?s\.? persons?\b"
    r"|\bu\.?s\.? person status\b[^\n]{0,220}\bis (?:a )?requir",
    re.I,
)
_EQUAL = re.compile(r"\bregardless\b|\bdiscriminat|\bwithout regard\b", re.I)

_JOB = r"(?:intern\w*|externship|position|role|placement|opportunity|co-?op|program(?:me)?|commitment|volunteer\w*)"
_UNPAID = re.compile(
    rf"\b(?:unpaid|non-paid)\b(?=[\w\s,/-]{{0,25}}\b{_JOB}s?\b)|\b{_JOB}s?(?: \w+){{0,3}}\s*(?:,|\(|-|–)?\s*(?:unpaid|non-paid)\b"
    r"|\b(?:compensation|pay|salary|type)\s*:\s*(?:\w+ )?(?:\()?unpaid\b"
    r"|\b(?:exclusively for|only for) (?:college |school |academic )?(?:course )?credit\b|\b(?:course|school|college|academic) credit only\b|\bfor credit only\b",
    re.I,
)
_STILL_PAID = re.compile(r"\b(?:unpaid|parental|medical|family) leave\b|\btime (?:off|away)\b|\bholidays?\b|\blunch\b|\bbreaks?\b|\bdays off\b|\bsome (?:\w+ ){0,3}(?:are|may be) unpaid\b|\bmay be unpaid\b|\bpaid (?:and|or|/) ?unpaid\b|\b(?<!travel )stipend\b|\bnot (?:an? )?unpaid\b|\bunpaid (?:work )?experience\b|\bvolunteer or unpaid\b", re.I)


def claim(title: str) -> str | None:
    """'intern', 'entry', or None when the title does not claim to be a starter job."""
    title = _HARMLESS.sub(" ", title[:300])
    if _PUPILS.search(title) and not _COLLEGE.search(title):
        return None
    if _NOT_ENTRY.search(title) or (_HIRING.search(title) and not _HIRED.search(title)):
        return None
    if _INTERN.search(title):
        return "intern"
    return "entry" if _ENTRY.search(title) else None


def season_over(title: str, today) -> bool:
    """True when every season the title names has ended: "Fall 2026", but not "Winter 2026-2027"."""
    title = _GRADUATION_YEAR.sub(" ", title[:300])
    seasons = [_SEASON_END[m[1].lower()] for m in _SEASON.finditer(title)]
    years = [2000 + int(year) for m in _SEASON_YEAR.finditer(title) for year in m.groups() if year]
    if not seasons or not years:
        return False
    later, month = max(seasons)
    return (today.year, today.month) >= (max(years) + later, month)


def wide(title: str) -> bool:
    """True when the title also covers people with experience ("Junior/Mid", "Early Career"), so it can never be 'fake'."""
    return bool(_WIDE.search(title[:300]))


def _lines(raw: str) -> list[tuple[str, bool]]:
    """(text, is it a bullet) per sentence, from HTML that Greenhouse escapes once."""
    if "&lt;" in raw and "<" not in raw:
        raw = html.unescape(raw)
    raw = re.sub(r"<li\b[^>]*>", "\n• ", raw, flags=re.I)
    raw = re.sub(r"<(?:br|/?(?:p|div|li|ul|ol|h\d|tr|section|table))\b[^>]*>", "\n", raw, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", raw)).replace("\xa0", " ").replace("\u200b", "")
    lines, bullet = [], False
    for line in text.split("\n"):
        line = line.strip()
        if line in ("•", ""):  # <li><p>text</p></li>
            bullet = bullet or line == "•"
            continue
        bullet = bullet or line[0] in "•·*-–●▪"
        # Sentences, so one "preferred" does not excuse the whole paragraph. "U.S. Citizen" is not two.
        for part in re.split(r"(?<=[.;!?])(?<!\W[A-Z]\.)\s+(?=[A-Z])", line):
            part = re.sub(r"\s+", " ", part.strip(" \t•·*-–●▪"))
            if part:
                lines.append((part, bullet))
        bullet = False
    return lines


def to_lines(raw: str) -> list[str]:
    return [text for text, _ in _lines(raw)]


def _num(token: str) -> int:
    return int(token) if token.isdigit() else _WORDS[token.lower()]


# "We" is usually a boast ("We have 20 years of experience"), but not in "We need 5+ years".
_WE_ASK = re.compile(r"(?:^|[.;:]\s)\W*we (?:need|require|ask for|are looking for someone with)\s+(?:at least\s+|a minimum of\s+|minimum\s+)?$", re.I)


def _weigh(line: str, m: re.Match) -> str:
    """What one "N years" means for the applicant: 'demand', 'unclear', 'none' (open to beginners) or '' (something else)."""
    low, before, after = _num(m[1]), line[: m.start()], line[m.end() :]
    near = re.split(r"[.;]", after)[0][:110]
    works = _EXPERIENCE.search(near) or re.search(r"\b(?:experience|exp|background(?! (?:check|investigation|screen)))\b[^.;]{0,45}$", before, re.I) or "yoe" in m[0].lower()
    if _CAP.search(before) and not re.search(r"\b(?:not|no) less than\W*$", before, re.I) or re.match(r"\s*(?:or|and) (?:less|under|fewer|below)\b", after, re.I):
        # "More than 3 years" only caps when it says "no more than".
        if not re.search(r"\bmore than\W*$", before, re.I) or re.search(r"\b(?:no|not) more than\W*$", before, re.I):
            return "" if not works else "unclear" if re.search(r"\bminimum\b", before, re.I) else "none"
    if re.search(r"\b[01]\.\d\s*(?:-|–|to)\s*$", before):  # "1.5 to 2 years"
        low = 0
    if low > MAX_YEARS and _CALENDAR.search(before):
        return ""
    if low <= MAX_YEARS:
        return ("none" if low == 0 else "one") if works else ""
    start = bool(_PLAIN_START.search(before))
    if not works:
        firm = m[2] or re.search(r"\+|plus|or more", m[0]) or re.search(r"\b(?:minimum|min|at least)\b", before, re.I)
        return "unclear" if start and firm and _BARE.search(after) and not _NOT_WORK.search(near[:60]) else ""
    gap = near[: _EXPERIENCE.search(near).start()] if _EXPERIENCE.search(near) else near[:30]
    if _NOT_WORK.search(gap):
        return "unclear"
    asks = _WE_ASK.search(before)
    if not (start or asks or _DEMAND.search(before) or re.search(r"\b(?:required|minimum|is a must)\b", near, re.I)):
        return "unclear"
    if _SOFT.search(line) or _NEGATED.search(line) or _OR_BEFORE.search(before) or (_BRAG_START if start else _BRAG).search(after if asks else line):
        return "unclear"
    return "demand"


def judge(description: str) -> tuple[str, int, str]:
    """(verdict, years, evidence); verdict is 'real', 'fake' or 'unclear'."""
    lines = _lines(description)
    years, evidence = 0, ""
    unclear = beginners = welcome = set_aside = preferred = other_roles = False
    ranks = {m[1] or m[2] or m[3] for line, _ in lines if len(line) < 5 or line.endswith(":") or _YEARS.search(line) for m in _RANK.finditer(line)}
    for i, (line, bullet) in enumerate(lines):
        if _COMMISSION.search(line) and not _BASE_PAY.search(line):
            set_aside = True  # no wage: neither a job to list nor a claim to test
        set_aside = set_aside or bool(_NOT_FOR_BEGINNERS.search(line))
        welcome = welcome or bool(_NO_NEED.search(line))
        other_roles = other_roles or bool(_OTHER_ROLES.search(line))
        found = [m for m in _YEARS.finditer(line) if _num(m[1]) <= 15]
        if not found:
            if line.endswith(":") or (not bullet and len(line) < 90):
                if _PREF_HEAD.search(line) and (line.endswith(":") or len(line.split()) <= 9 or _PREF_HEAD.match(line)):
                    preferred = True
                elif line.endswith(":") or (_HEAD.search(line) and not line.endswith(".")):
                    preferred = False
            foreign = _FOREIGN_EXPERIENCE.search(line) and any(
                2 <= int(m[1]) <= 10 and not _FOREIGN_CAP.search(line[: m.start()]) for m in _FOREIGN.finditer(line)
            )
            unclear = unclear or bool(foreign or _ODD_YEARS.search(line))
            continue
        if _OTHER_LEVEL.search(line):
            unclear = unclear or not other_roles
            continue
        alternative = (i + 1 < len(lines) and _FILLED.search(lines[i + 1][0])) or re.search(r"\bor\W*$", line, re.I)
        alternative = alternative or (i and re.search(r"\bor\W*$", lines[i - 1][0], re.I))
        meanings = [_weigh(line, m) for m in found]
        for m, meaning in zip(found, meanings):
            low = _num(m[1])
            if meaning == "one":
                years = max(years, low)
            elif meaning == "none":
                # "Bachelor's and 2 years, or Master's and 0-1 years" is not open to everyone.
                beginners, welcome = beginners or "unclear" not in meanings, True
            elif meaning == "unclear" or (meaning and (preferred or other_roles or alternative or len(line) > 400)):
                unclear = True
            elif meaning and low > years:
                years, evidence = low, _clip(line, m.start())
    if evidence and not (beginners or welcome or set_aside) and len(ranks) < 2:
        return "fake", years, evidence
    # "0-2 years" settles what the vaguer lines leave open.
    return ("unclear" if set_aside or evidence or (unclear and not beginners) else "real"), min(years, MAX_YEARS), ""


def _clip(line: str, at: int, size: int = 180) -> str:
    """The part of the line around the number."""
    if len(line) <= size:
        return line
    start = max(0, min(at - size // 3, len(line) - size))
    return ("…" if start else "") + line[start : start + size].strip() + ("…" if start + size < len(line) else "")


def no_visa(description: str) -> bool:
    """True when the posting turns down people who need a visa."""
    lines = [line for line in to_lines(description) if not _EQUAL.search(line)]
    if any(_CITIZENS.search(line) for line in lines):
        return True
    return any(_NO_SPONSOR.search(line) for line in lines) and not any(_SPONSORS.search(_NO_SPONSOR.sub("", line)) for line in lines)


def unpaid(description: str) -> bool:
    """True when the posting plainly says the job itself is unpaid."""
    return any(_UNPAID.search(line) and not _STILL_PAID.search(line) for line in to_lines(description))


FIELDS = [
    ("software", "Software", r"(?:solutions?|network|systems?|enterprise) architect|software|developer|full[\s-]?stack|front[\s-]?end|back[\s-]?end|\bweb\b|mobile|\bios\b|android|devops|\bsre\b|\bqa\b|test engineer|programmer|firmware|embedded|cloud|platform|security|cyber|\b(?-i:IT)\b|technology|computer"),
    ("data-ai", "Data & AI", r"\bdata\b|machine learning|\bml\b|\bai\b|analytics|scientist|research|statistic|quant"),
    ("design", "Design & Creative", r"\bux\b|\bui\b|^(?!.*(?:engineer|mechanic|electric|\bcad\b)).*(?:design|creative|video|photo|artist|\bart\b|animat|editor|content|writer|copy|produc(?:er|tion)|architect)"),
    ("finance", "Finance & Legal", r"financ|account|audit|\btax\b|invest|bank|trading|trader|equity|credit|treasury|actuar|legal|\blaw\b|attorney|counsel\b|litigat|m&a|comptab|contab|compliance|risk|payroll|fund\b|wealth"),
    ("marketing", "Marketing & Media", r"market|social media|brand|communicat|\bpr\b|public relations|growth|\bseo\b|media|community|\bevent|advertis"),
    ("sales", "Sales & Support", r"sales|account executive|business development|\bbdr\b|\bsdr\b|customer|client|support(?! (?:assistant|clerk|technician|services? (?:assistant|specialist)))|success|partnership|retail"),
    ("engineering", "Hardware & Engineering", r"engineer|mechanic|electric|hardware|manufactur|robot|civil|structural|aerospace|chemical|cad\b|weld|construct|field|installer|^(?!.*(?:medical|health|nursing|dental|pharmacy|veterinary|\blab|rehab)).*technician"),
    ("health-science", "Health & Science", r"nurs(?:e|ing)|radiolog|respirat|rehab|\b(?:rn|lpn|cna)\b|physician|dietit|psych|counselor|clinic|medical|health|pharm|biolog|\blab\b|laborator|therap|dental|veterinar|care\b|chemist|scien|optom|optic"),
    ("business", "Business & Operations", r""),
]
_FIELDS = [(slug, re.compile(pattern, re.I)) for slug, _, pattern in FIELDS]


def field(title: str) -> str:
    return next(slug for slug, pattern in _FIELDS if pattern.search(title))
