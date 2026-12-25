"""Read who may apply to an internship: class years, minimum GPA and the closing date.

A wrong answer here hides a job from somebody who could have had it, so anything vague counts as "not said".
"""

import re
from datetime import date, timedelta

from .classify import to_lines

CLASSES = {"freshman": 1, "sophomore": 2, "junior": 4, "senior": 8, "grad": 16}  # what a student is today, before the summer
UNDERGRAD, GRAD, ALL = 15, 16, 31
NOTHING = {"who": 0, "gpa": "", "closes": ""}

_SOFT = re.compile(r"\bprefer\w*|\bideal(?:ly)?\b|\bpriority\b|\bnice to have\b|\ba plus\b|\bbonus\b|\bstrongly\b|\bnot required\b|\bencourag\w+|\bdesired\b|\bwelcome\b", re.I)
# "All class years are welcome" is an answer, not a wish.
_EVERY = re.compile(
    r"\b(?:students?|undergrad\w*|open to|from|applicants?)\b[^.;]{0,60}\b(?:all (?:class |academic |undergraduate |school |college )?(?:years|class levels|levels of (?:study|schooling))|any (?:class |academic |school )?(?:year|class level|level of study))\b(?! (?:of )?(?:experience|work))"
    r"|\ball (?:class |academic |undergraduate |school |college )?years (?:of (?:study|college|school) )?(?:are |is )?(?:welcome|encouraged|eligible|considered|accepted|may apply|can apply)\b"
    r"|\ball students, from first[- ]year\b", re.I
)
_PLACES = r"(freshm[ae]n|sophomores?|juniors?|seniors?)"
_CLASS = re.compile(rf"\b{_PLACES}\b", re.I)
# "Junior" and "senior" are also ranks at work, so they only count next to something about school.
_SCHOOL = re.compile(
    r"\b(?:rising|incoming|current(?:ly)?(?: an?)?|entering)\s+(?:college |undergraduate |university )?(?:freshm|sophomore|junior|senior)|\bfreshm[ae]n\b|\bsophomores?\b"
    r"|\b(?:juniors?|seniors?)(?:\s*(?:,|/|or|and|&)\s*)+(?:rising )?(?:juniors?|seniors?)\b(?! (?:engineer|leader|manage|staff|level|team|developer|analyst|associate|member|colleague|scientist|executive))"
    r"|\b(?:junior|senior)s?(?:,| or| and|/)+ ?(?:a )?grad(?:uate)?[ -](?:level )?students?\b|\bentering\b[^.;]{0,60}\bas an? (?:junior|senior)\b|\b(?:junior|senior)[ -](?:year|standing|status|class|level student)\b"
    r"|\bundergrad\w*\W{1,3}(?:juniors?|seniors?)\b", re.I
)
_AT_WORK = re.compile(r"\b(?:senior|junior)[ -](?:level )?(?:leader\w*|manage\w*|engineer\w*|staff|executive\w*|team\w*|developer\w*|analyst\w*|associate\w*|member\w*|scientist\w*|living|director\w*|colleague\w*|stakeholder\w*|housing|citizen\w*|vice)\b", re.I)
_RISING = re.compile(r"\b(?:rising|incoming|entering|will be)\b", re.I)
_CURRENT = re.compile(r"\bcurrent(?:ly)?\b|\bin (?:their|your) (?:freshman|sophomore)\b", re.I)
_UP = re.compile(r"\b(?:or|and) (?:above|higher|greater|beyond|later|up|older|more)\b|\bat least\b|\bminimum\b|\bcompleted\b|\bcompletion of\b", re.I)
_DOWN = re.compile(r"\bor (?:below|younger|lower|under)\b", re.I)
_THROUGH = re.compile(rf"{_PLACES}\s*(?:-|–|to|through|thru)\s*(?:rising )?{_PLACES}", re.I)
# "Third-year student" is a junior. "First-year analyst" is not a student.
_NTH = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "penultimate": 2, "fourth": 3, "4th": 3, "final": 3}
_ORDER = ["freshman", "sophomore", "junior", "senior"]
_NTH_WORD = rf"(?:{'|'.join(_NTH)})"
_NTH_YEAR = re.compile(
    rf"\b{_NTH_WORD}(?:[\s-]*(?:years?)?[\s-]*(?:,|/|&|-|–|\band\b|\bor\b|\bto\b|\bthrough\b)+[\s-]*{_NTH_WORD})*[\s-]*years?\b"
    r"(?!\s+(?:analyst|associate|teacher|employee|of (?:the )?(?:program|business|operation|experience|employment|work)|on the job|MBA|law|LL|J\.?D|ph\.?d|master|(?:of )?(?:graduate|medical|veterinary)))", re.I
)
_ENROLLED = re.compile(r"\bstudents?\b|\bundergrad|\bcollege\b|\buniversit|\bbachelor|\bdegree\b|\bstud(?:y|ies|ying)\b|\bschool\b|\bB\.?[SA]\b", re.I)
# "Completed at least two years of college": by the summer, as far as anyone can tell.
_DONE_NUMBER = {"one": 1, "two": 2, "three": 3, "1": 1, "2": 2, "3": 3, "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}
_DONE = re.compile(
    rf"\bcomplet\w+\W+(?:(?:of|at|least|a|an|the|your|their|minimum|full)\W+){{0,6}}({'|'.join(_DONE_NUMBER)})\b(?:\s*\(\d\))?[\s-]*(?:full |academic )?years?\b"
    rf"|\bat least ({'|'.join(_DONE_NUMBER)})(?:\s*\(\d\))? years? (?:of (?:undergraduate|college|university)\b|completed\b)", re.I
)
_PAY = re.compile(r"[$€£]\s?\d|\bper hour\b|/\s?h(?:ou)?r\b", re.I)

_STUDYING = re.compile(r"\b(?:enrolled|enrollment|pursuing|pursue|working toward?s?|students?|studying|candidates?|completing|(?:graduate|junior|senior) (?:standing|status)|currently an? under-?graduate)\b", re.I)
# A field of its own settles it: "Education Level: Undergraduate (Junior–Senior)".
_UNDERGRADS_ONLY = re.compile(r"^(?:education(?:al)? )?level ?: ?under-?grad\w*(?!.*(?<!under)(?<!under-)\bgrad)", re.I)
_UNDER = re.compile(
    r"\bunder-?grad\w*|\bbachelor|\bassociate'?’?s?['’]? degree|(?-i:\bB\.?\s?(?:S|A|Eng|Sc|BA|FA|Arch|Tech)\b|\bB\.E\b|\bBE/|^S\.,)|\b(?:four|4|two|2)[- ]year (?:college|degree|university|program|or\b)|\bcollege student|\bin college\b|\bcollege or\b|\bfreshm|\bsophomore", re.I
)
_OVER = re.compile(
    r"\bmaster(?:['’]?s)?\b(?! data| plan| schedul)|(?-i:\bM\.?\s?(?:S|A|Sc|BA)\b|\bM2\b|\bBac ?\+ ?5\b)|\bph\.?\s?d\b|\bdoctora\w+|(?<!recent )(?<!new )(?<!fresh )\bgraduate[- ](?:[\w-]+ ){0,2}(?:students?|degrees?|programs?|school)\b|\bgraduate[- ]level\b|(?<!under )(?<!under-)\bgraduate (?:standing|status)\b|\bschool of pharmacy\b|\bpharmacy (?:school|student)"
    r"|(?<!new )\bgrad students?\b|\bundergrad(?:uate)?s?(?: students?)?(?:,| or| and|/| &)+ ?graduates?\b|\badvanced degree|\bpost-?grad\w*|\blaw (?:student|school)|(?-i:\bJ\.?D\b|\b[123]Ls?\b)|\bveterinary (?:student|school)|\bDVM student", re.I
)
_ANY_DEGREE = re.compile(r"\bdegree\b|\bcollege\b|\buniversity\b", re.I)
_GRAD_TITLE = re.compile(r"(?<!new )\bgrad intern|\bph\.?d\b|\bmba\b|\bmaster['’]?s\b|\bgraduate (?:students?|intern)\b|\bdoctoral\b|\bpostgrad|\blaw (?:clerk|student)|\b[12]L\b", re.I)

# What the title says about degrees. Words that only look like one are taken out first.
_FALSE_FRIENDS = re.compile(
    r"\b(?:non|pre)[\s-]?law\b|\bpre[\s-]?grad(?:uate)?s?\b|\bcontrol laws?\b|\blaw enforcement\b|\b(?:scrum|web|station|harbou?r|brew|quiz|paint)[\s-]?masters?\b"
    r"|\bmaster[\s-]?(?:data|plan\w*|schedul\w*|control|electric\w*|brand)\b|\bMS[\s-](?:office|excel|teams|word|access|project|dynamics|sql|azure|365)\b"
    r"|\bJD(?:\.com|\s+(?:power|sports|edwards))\b|\bnew[\s-]?grad(?:uate)?s?\b", re.I
)
_DEGREE = r"(?:B\.?S\.?c?|B\.?A|B\.?Eng|M\.?S\.?c?|M\.?A|M\.?Eng|MBA|(?i:ph\.?\s?d|bachelor['’]?s?|master['’]?s?|undergrad(?:uate)?))\b\.?"
_WITH = r"\s*(?:[/&,+]|\bor\b|\band\b)\s*"
# MS is also Mississippi and Microsoft, so it needs another degree, brackets or a student beside it.
_OVER_TITLE = re.compile(
    rf"\bM\.?[SA]\b\.?(?={_WITH}{_DEGREE})|\b{_DEGREE}{_WITH}(?:M\.?[SA]\b|(?i:masters?)\b)|\(M\.?S\.?\)|(?<!, )\bM\.?S\.? (?i:students?|candidates?|degree|interns?(?:hip)?)\b"
    r"|\bJ\.?D\b|\b[123]Ls?\b|\bLL\.M\b"
    r"|(?i:\bph\.?\s?d\b|\bdoctora(?:l|te)\b|\bmaster['’]?s\b|\bmaster (?:students?|thesis|degree|level|interns?)\b|[/(]\s*master\s*\)|\bm\.?sc\b|\bm\.?eng\b|\bmba\b|\bpost-?\s?doc\w*"
    r"|\blaw (?:students?|clerks?|interns?(?:hips?)?|externs?(?:hips?)?|school)\b|(?<!under)(?<!under-)\bgraduate[\s-](?:students?|level|degree)\b|\(graduate\)|\bundergrad(?:uate)?s?\s*(?:/|&|and|or)\s*grad(?:uate)?s?\b"
    r"|\b(?:dvm|vmd|pharm\.?d)\b|\bveterinary students?\b|\bveterinarian (?:extern|intern)"
    # A pharmacy intern is a pharmacy student. "Pharmacy Technician Intern" and "Pharmacy Data Intern" are not.
    r"|\bpharm(?:acy|acist)(?:\s*/\s*pharm\w+)?(?:[\s,/-]+(?:student|grad(?:uate)?))*[\s,/-]+intern(?:ship)?s?\b|\bintern,? pharmacist\b|\bpharmacy student\b)"
)
_UNDER_TITLE = re.compile(
    rf"\bB\.?S\b|\bB\.?A\b(?={_WITH}{_DEGREE})|\b{_DEGREE}{_WITH}B\.?A\b|\(B\.?A\.?\)|(?i:\bunder-?\s?grad|\bbachelor|\bupperclass|\bunderclass|\bb\.?sc\b|\bb\.?tech\b|\bdegree\s*/\s*master)"
)
_CLASS_OF = re.compile(
    r"\bclass of 20[23]\d\b|\bgrad(?:uation)? (?:year|date)\b|\bgraduating\b|\b20[23]\d(?: [\w'’/]+)? graduates\b|\b20[23]\d graduate\s*(?:[)\],;]|$)", re.I
)
# "A degree in Engineering, Business, or an MBA program" takes any degree.
_EITHER = re.compile(r"\b(?:pursuing|enrolled in|working towards?) (?:an? )?degree\b[^.;]*\bor (?:an? )?(?:MBA|master)", re.I)
# Only the GPA is a wish in "You are graduating between December 2028 and June 2029 and have a preferred GPA of 3.5".
_WISHED_GPA = re.compile(r"(?:,|\band\b|\bwith\b)\s+(?:(?:and|have|has|with|an?|minimum|cumulative)\s+)*(?:(?:preferred|desired)\s+(?:minimum\s+|cumulative\s+)*GPA\b(?:[^.;,]|\.\d)*|GPA\b(?:[^.;,]|\.\d){0,30}\bpreferred\b)", re.I)
# Settles it, even when another line says "your penultimate year of university".
_ONLY_OVER = re.compile(r"\bmust (?:be )?(?:currently |actively )?(?:pursuing|pursue|enrolled in|working towards?) (?:an? )?(?:full[- ]time )?(?:MBA|master['’]?s|ph\.?\s?d|doctora\w+)\b(?!.*\bor (?:an? )?(?:related |equivalent |similar )?degree)", re.I)
# A requirement that is only the degree: "Master’s in Industrial Engineering or Supply Chain Management".
_BARE_DEGREE = re.compile(r"^(?:an? )?(?:master['’]?s|m\.?sc?\.?|ph\.?\s?d\.?|doctorate)(?: degree)?(?: candidates?)? (?:in|or)\b", re.I)
# Programs whose own official page says which years they take: company, title, classes. Nothing from guides or memory.
PROGRAMS = (
    # "a 1st or 2nd year full time enrolled bachelor student (Freshmen/Sophomore) during the academic term immediately
    # before their internship": https://careers.microsoft.com/v2/global/en/internship_eligibility (India takes other years)
    (re.compile(r"\bmicrosoft\b", re.I), re.compile(r"\bexplore\b(?!.*\bindia\b)", re.I), 3),
)

_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())} | {"winter": 12, "spring": 5, "summer": 7, "fall": 12, "autumn": 12}
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_WHEN = re.compile(rf"(?:\b(?:{_MONTH}|(winter|spring|summer|fall|autumn))(?: of)?,?\s+(?:\d{{1,2}},?\s+)?)?\b(20[23]\d)\b", re.I)
_GRADUATES = re.compile(r"\bclass of (?=20[23]\d)|\bgrad (?:year|date)\b|(?<!recent )(?<!fresh )(?<!new )(?<!rising )(?<!full-time )\bgraduat(?:e(?!\s*[,;)/])|es|ing|ion)\b(?! (?:degree|program|student|school|level|stud|intern|engineer))"
    # "Bachelor's degree in December 2028", but not "a degree in Finance. Starts June 2027".
    rf"|\bdegree,? (?:in|by|between|expected(?: in| by| between)?|to be completed (?:in|by|between)) (?=(?:early |late )?(?:{_MONTH}|winter|spring|summer|fall|autumn)(?: of)?,? 20[23]\d)", re.I)
_CLASS_YEAR = re.compile(r"\bclass of\W*$", re.I)
# "First-year students cannot apply" shuts the classes it names out.
_SHUT = re.compile(r"\b(?:unable to (?:accept|consider)|(?:cannot|not|can['’]t|won['’]t) (?:be )?(?:accept|consider|eligible|open to)\w*|ineligible)\b", re.I)
_ASIDE = re.compile(r"\bhall of fame\b|\((?:ex|e\.g|for example)\b[:.,]? [^)]*\bmeans\b", re.I)
_LATER = re.compile(r"\b(?:or|and) (?:later|after|beyond|onwards?)\b|\bno (?:earlier|sooner) than\b|\bafter\b|\bnot (?:be )?graduat\w+ (?:before|until)\b|\bat the earliest\b|\bnot before\b", re.I)
_BY = re.compile(r"\b(?:by|before|no later than|or (?:earlier|sooner|before))\b", re.I)

# Workday sends the whole ad as one line, so section names and glued sentences have to mark the breaks.
_BREAK = re.compile(
    r"(?<=[.;!?])(?<!\W[A-Z]\.)\s*(?=[A-Z•])|(?<=[a-z)])(?=[A-Z][a-z])|\s+[•·▪●]\s*|\s[*–-]\s(?=[A-Z])"
    r"|\s(?=(?:(?:Minimum|Basic|Required|Preferred|Additional|Desired|Key|Essential|Education|Job|Position) )*(?:Qualifications?|Requirements?|Responsibilities|Education|Eligibility|Nice to Have|Who You Are"
    r"|What You(?:['’]ll| Will)? (?:Do|Need|Bring|Have)|About (?:Us|You|the \w+)|Benefits|Compensation|Application Deadline|Posting End Date)\b)"
)
_GLUED = re.compile(r"(?<=;)\s+|(?<=[a-z0-9)]\.)(?=[A-Z][a-z])")
_WISH_HEAD = re.compile(
    r"^\W*(?:(?:preferred|bonus|additional preferred)(?: (?:but not required|qualif\w+|skills?|experiences?|education|requirements?|credentials?|knowledge|points?|background|competenc\w+)\b.*|\W*)|nice[\s-]to[\s-]haves?\b.*|pluses\W*"
    r"|(?:what|ways|how|things)\b.*\b(?:stand out|set you apart)\b.*|knowledge, skills (?:&|and) abilities preferred\W*|(?:highly |strongly )?preferred candidates\b.*:)$", re.I
)
_NEXT_HEAD = re.compile(r":$|\b(?:qualif|requir|responsib|about|benefit|compens|eligib|education|what|who|how|why|pay|salary|location|perks|details|logistics|duration)", re.I)

_GPA = re.compile(r"\b(?:GPA|grade point average)\b", re.I)
_SCORE = re.compile(r"(?<![\d./])([2-3]\.\d{1,2}|4\.0{1,2}|3)\b(?!\s*(?:scale|years?|-point|\+? hours))(?!\.\d)")
_OUT_OF = re.compile(r"(?:/|\bout of(?: a)?(?: possible)?|\bon an?)\s*[45](?:\.\d+)?(?: scale)?", re.I)

_CLOSES = re.compile(
    r"\bapplication deadline\b|\bdeadline (?:to apply|for applica\w+|date|is)\b|\bdeadline:|\bapply (?:by|before)\b|\bapplications? (?:close|closes|will close|are due|due|must be (?:received|submitted) (?:by|before))\b"
    r"|\b(?:closing|close) date\b|\baccepting applications (?:until|through)\b|\b(?:posting|position|job|requisition|(?:application )?window) (?:will |is (?:expected|anticipated|scheduled) to )?closes?\b"
    r"|\b(?:applications?|resumes?) (?:will be |are |is |must be |should be )?(?:being )?(?:accepted|submitted|received)(?: \w+){0,2} (?:until|through|by|before|no later(?: than)?)\b"
    r"|\b(?:posting|application|requisition|advert\w*)s? (?:period )?(?:end|expir\w+|expected (?:end|close)) ?(?:date)?\b|\b(?:anticipated|expected|estimated|projected) (?:posting |application )?(?:clos(?:e|ing)|end of posting)\b"
    r"|\b(?:open|active|posted|live|available to apply) (?:until|through)\b(?! (?:\w+ ){0,3}filled)|\bapply no later than\b|\bapplication window\s*:|\blast (?:day|date) to apply\b", re.I
)
# Month first, day first, in numbers as Americans write it, and ISO.
_DATE = re.compile(
    rf"\b{_MONTH}\s+(\d{{1,2}})(?!\d)(?:st|nd|rd|th)?(?:,?\s+(20\d\d))?|\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?:,?\s+(20\d\d))?|\b(\d{{1,2}})/(\d{{1,2}})/(20\d\d|\d\d)\b|\b(20\d\d)-(\d\d)-(\d\d)\b", re.I
)
_NOT_THE_END = re.compile(r"\bpriority\b|\brolling\b|\bextended\b|\bfull consideration\b|\breviewed\b", re.I)


def _lines(lines: list[str]) -> tuple[list[str], list[str]]:
    """Short lines, and the same without the sections that only list wishes."""
    short = []
    for line in lines:
        short += filter(None, (part.strip() for part in (_BREAK.split(line) if len(line) > 300 else _GLUED.split(line))))
    asked, wish = [], 0
    for line in short:
        if len(line) < 70 and _WISH_HEAD.search(line):
            wish = 12  # lines at most, in case the next heading is not recognised
        elif len(line) < 70 and _NEXT_HEAD.search(line):
            wish = 0
        if wish:
            wish -= 1
        else:
            asked.append(line)
    return short, asked


def _plain(line: str) -> str:
    """The line with "third-year student" and "upperclassman" turned into juniors and seniors."""
    line = re.sub(r"\bfrosh\b", "freshman", re.sub(r"\bunder-?class(?:m[ae]n|\w*)\b", "freshman or sophomore", re.sub(r"\bupper-?class(?:m[ae]n|\w*)\b", "junior or senior", line, flags=re.I), flags=re.I), flags=re.I)
    if not _ENROLLED.search(line) or (_OVER.search(line) and not _UNDER.search(line)):
        return line  # the second year of law school is no sophomore

    def name(m):
        return re.sub(rf"\b{_NTH_WORD}\b", lambda n: _ORDER[_NTH[n[0].lower()]], re.sub(r"[\s-]*\byears?\b", "", m[0], flags=re.I), flags=re.I) + " year"
    return _NTH_YEAR.sub(name, line)


def _done(line: str) -> int:
    """The classes that have finished the years of college a line asks for."""
    m = _DONE.search(line)
    if not m or not _ENROLLED.search(line) or (_OVER.search(line) and not _UNDER.search(line)):
        return 0
    return sum(1 << r for r in range(_DONE_NUMBER[(m[1] or m[2]).lower()] - 1, 4))


def _named(line: str) -> int:
    """The classes a line asks for, as students call themselves today."""
    if not _SCHOOL.search(line) or _PAY.search(line):
        return 0
    line = _AT_WORK.sub(" ", line)
    rank = lambda word: next(i for i, name in enumerate(_ORDER) if name[:6] == word.lower()[:6])
    found = {rank(m[1]) for m in _CLASS.finditer(line)}
    if not found:
        return 0
    for m in _THROUGH.finditer(line):
        found |= set(range(rank(m[1]), rank(m[2]) + 1))
    # "3.5 GPA or higher" is not "sophomore or higher".
    up = _UP.search(re.sub(r"\d\.\d+[^,;]{0,25}?\b(?:or|and) (?:above|higher|greater|better)\b|\b(?:minimum|at least)[^,;]{0,25}(?:GPA|\d\.\d+)", " ", line, flags=re.I))
    if up:
        found |= set(range(min(found), 4))
    elif _DOWN.search(line):
        found |= set(range(max(found)))
    first = _CLASS.search(line)
    if re.search(r"\bcomplet\w+ (?:of )?(?:at least |their |your |a )*(?:freshm|sophom|junior|senior)", line, re.I):
        pass  # "completed sophomore year" by the summer: a sophomore now
    elif _RISING.search(line[: first.end()]):
        found = {max(r - 1, 0) for r in found}
    elif not _CURRENT.search(line[: first.end()]):
        # "A junior or senior" may mean now or this summer. Take both.
        found |= {r - 1 for r in found if r}
    mask = sum(1 << r for r in found)
    return mask | GRAD if (up and not _UNDER.search(line)) or _OVER.search(line) else mask


def _graduating(line: str, today: date) -> int:
    """The classes whose graduation fits the dates in the line."""
    if not _GRADUATES.search(line):
        return 0
    # Dates of the internship itself often share the line.
    near = line[max(0, _GRADUATES.search(line).start() - 60) :][:240]
    dates = []
    for m in _WHEN.finditer(near):
        word = (m[1] or m[2] or "").lower()
        if word == "summer" and re.match(r"\s*(?:intern|program|analyst)", near[m.end() :], re.I):
            continue
        year, month = int(m[3]), _MONTHS.get(word[:3]) or _MONTHS.get(word)
        if _CLASS_YEAR.search(near[: m.start()]):
            month = 5
        dates += [(year, month)] if month else [(year, 1), (year, 12)]
    if not dates:
        return 0
    first, last = (y * 12 + m for y, m in (min(dates), max(dates)))
    if last < today.year * 12 + today.month:
        return 0
    if _LATER.search(near):
        last = 10**6
    elif _BY.search(near) and not re.search(r"\bbetween\b", near, re.I) and min(dates) == max(dates):
        first = 0
    summer = today.year + (today.month >= 8)
    may = {1: summer + 3, 2: summer + 2, 4: summer + 1, 8: summer}  # when each class graduates
    fits = sum(bit for bit, year in may.items() if first - 1 <= year * 12 + 5 <= last + 1)
    # "December 2027" belongs to nobody's May, so it fits the classes on both sides.
    return fits or sum(bit for bit, year in may.items() if min(abs(year * 12 + 5 - first), abs(year * 12 + 5 - last)) <= 7)


def _level(title: str, lines: list[str]) -> int:
    """Undergraduates, graduate students or both."""
    # "Enrolled in a graduate program and holds a bachelor's degree" is not open to undergraduates,
    # "pursuing or recently completed a bachelor's or master's degree" is.
    # "Provide the transcript for your current program, not your undergraduate transcript" asks for no undergraduate.
    lines = [re.sub(r"(?<!recently )(?<!already )(?<!\bor )\b(?:holds?|holding|completed) (?:an? )?bachelor['’]?s?\b|\bnot (?:your |the |an? )?under-?grad\w*", " ", line, flags=re.I) for line in lines]
    study = [line for line in lines if _STUDYING.search(line) and (_UNDER.search(line) or _OVER.search(line) or _ANY_DEGREE.search(line))]
    study = study or [line for line in lines if _BARE_DEGREE.search(line)]
    if any(_UNDERGRADS_ONLY.search(line) for line in lines):
        return UNDERGRAD
    under = any(_UNDER.search(line) for line in study) or any(_named(_plain(line)) for line in lines if not _SOFT.search(line))
    over = any(_OVER.search(line) for line in study)
    # "Rising seniors pursuing a degree in economics" has said which degree.
    plain = lambda line: _ANY_DEGREE.search(line) and not _UNDER.search(line) and not _OVER.search(line) and (not (named := _named(_plain(line))) or named & GRAD)
    if any(plain(line) or _EITHER.search(line) for line in study):
        return ALL
    if over and not under:
        firm = [line for line in study if _OVER.search(line) and not _SOFT.search(line)]
        return GRAD if firm else ALL
    if _GRAD_TITLE.search(_FALSE_FRIENDS.sub(" ", title)) and not under and not re.search(r"\bunder-?grad|\bbachelor|\bBS\b", title, re.I):
        return GRAD
    return UNDERGRAD if under and not over else ALL


def _from_title(title: str, today: date, company: str) -> tuple[int, int]:
    """What the title alone settles: (classes, or 0; who may apply when the ad names no class)."""
    title = _FALSE_FRIENDS.sub(" ", title)
    over, under = bool(_OVER_TITLE.search(title)), bool(_UNDER_TITLE.search(title))
    if over and not under:
        return GRAD, GRAD
    level = ALL if over else UNDERGRAD if under else 0
    named = _named(_plain(title + " student")) or (_graduating(title, today) if _CLASS_OF.search(title) else 0)
    if not named:
        named = next((mask for name, program, mask in PROGRAMS if name.search(company) and program.search(title)), 0)
    return named | GRAD if named and over else named, level


def who(title: str, lines: list[str], today: date, company: str = "") -> int:
    """Bits of CLASSES that may apply; 0 when the ad does not say."""
    named, titled = _from_title(title, today, company)
    if named:
        return named
    lines = _lines([_WISHED_GPA.sub("", line) for line in lines])[1]
    if not titled & UNDERGRAD and any(_ONLY_OVER.search(line) and not _UNDER.search(line) for line in lines):
        return GRAD
    level, masks, shut = titled or _level(title, lines), [], 0
    if level == GRAD:
        return GRAD
    for line in lines:
        if len(line) > 450 or _ASIDE.search(line):
            continue
        if _EVERY.search(line):
            return level
        if _SOFT.search(line):
            continue
        plain = _plain(line)
        classes, years = _done(line) or _named(plain), _graduating(line, today)
        if _SHUT.search(line):
            shut |= sum(1 << r for r, name in enumerate(_ORDER) if re.search(name[:6], plain, re.I)) or years
        elif classes or years:
            # "A second-year student graduating in 2029": both have to fit. When they cannot, one is misread.
            only = not classes and _OVER.search(line) and not _UNDER.search(line)  # "PhD students graduating in 2028"
            masks.append(GRAD if only else classes & years or classes | years)
            if classes and _DOWN.search(line):
                level &= UNDERGRAD
    # The ad may list one group at a time, so the lines add up. But a program for "sophomores to seniors" whose
    # opening asks for "a rising junior or senior" takes only those.
    allowed = 0
    for mask in {m & UNDERGRAD for m in masks}:
        if not any(m & UNDERGRAD and m & UNDERGRAD != mask and m & UNDERGRAD & mask == m & UNDERGRAD for m in masks):
            allowed |= mask
    allowed |= GRAD * any(m & GRAD for m in masks)
    allowed &= ~shut
    if not allowed:
        return titled
    # A date or a class says nothing about graduate students unless the ad mentions them.
    return allowed | GRAD if level == ALL else allowed & UNDERGRAD or titled


def gpa(lines: list[str]) -> str:
    """The lowest GPA the ad requires, or ''."""
    found = []
    for line in lines:
        # "Successful applicants typically have a GPA of 3.7" describes who gets in, not who may apply.
        if not _GPA.search(line) or _SOFT.search(line) or len(line) > 300 or re.search(r"\btypically\b", line, re.I):
            continue
        found += [float(m[1]) for m in _SCORE.finditer(_OUT_OF.sub(" ", line)) if abs(m.start() - _GPA.search(line).start()) < 60]
    return f"{min(found):.2f}".removesuffix("0") if found and min(found) < 4 else ""


def _day(m: re.Match, today: date) -> date:
    if m[10]:
        return date(int(m[10]), int(m[11]), int(m[12]))
    if m[7]:
        return date(int(m[9]) % 100 + 2000, int(m[7]), int(m[8]))
    month, day, year = _MONTHS[(m[1] or m[5]).lower()[:3]], int(m[2] or m[4]), int(m[3] or m[6] or 0)
    return date(year or today.year + (date(today.year, month, day) < today - timedelta(days=60)), month, day)


def closes(lines: list[str], today: date) -> str:
    """The last day to apply, or ''."""
    found = []
    lines = _lines(lines)[0]
    for i, line in enumerate(lines):
        m = _CLOSES.search(line)
        if not m or _NOT_THE_END.search(line):
            continue
        text = line[m.start() :][:120]
        if not re.search(r"\d", text) and i + 1 < len(lines) and len(text) < 40:
            text += " " + lines[i + 1][:60]
        try:
            # "January 3 - Application Deadline" has the date in front.
            dates = [_day(d, today) for d in _DATE.finditer(text)] or [_day(d, today) for d in _DATE.finditer(line) if len(line) < 90]
            # "Application window: 1 to 15 December" is the one wording that starts with the first day.
            found += dates if "window" in m[0].lower() else dates[:1]
        except ValueError:
            continue
    # Several dates usually mean several offices or rounds: the last one still takes applications.
    return max(found).isoformat() if found else ""


def read(title: str, description: str, today: date, company: str = "") -> dict:
    lines = to_lines(description)
    return {"who": who(title, lines, today, company), "gpa": gpa(_lines(lines)[1]), "closes": closes(lines, today)}
