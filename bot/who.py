"""Read who may apply to an internship: class years, minimum GPA and the closing date.

A wrong answer here hides a job from somebody who could have had it, so anything vague counts as "not said".
"""

import re
from datetime import date, timedelta

from .classify import to_lines

CLASSES = {"freshman": 1, "sophomore": 2, "junior": 4, "senior": 8, "grad": 16}  # what a student is today, before the summer
UNDERGRAD, GRAD, ALL = 15, 16, 31
NOTHING = {"who": 0, "gpa": "", "closes": ""}

_SOFT = re.compile(r"\bprefer\w*|\bideal(?:ly)?\b|\bpriority\b|\bnice to have\b|\ba plus\b|\bbonus\b|\bstrongly\b|\bor equivalent\b|\bnot required\b|\ball (?:class )?years\b|\bencouraged\b|\bdesired\b|\bwelcome\b", re.I)
_PLACES = r"(freshm[ae]n|sophomores?|juniors?|seniors?)"
_CLASS = re.compile(rf"\b{_PLACES}\b", re.I)
# "Junior" and "senior" are also ranks at work, so they only count next to something about school.
_SCHOOL = re.compile(
    r"\b(?:rising|incoming|current(?:ly)?(?: an?)?|entering)\s+(?:college |undergraduate |university )?(?:freshm|sophomore|junior|senior)|\bfreshm[ae]n\b|\bsophomores?\b"
    r"|\b(?:juniors?|seniors?)(?:\s*(?:,|/|or|and|&)\s*)+(?:rising )?(?:juniors?|seniors?)\b(?! (?:engineer|leader|manage|staff|level|team|developer|analyst|associate|member|colleague|scientist|executive))"
    r"|\b(?:junior|senior)[ -](?:year|standing|status|class|level student)\b", re.I
)
_AT_WORK = re.compile(r"\b(?:senior|junior)[ -](?:level )?(?:leader\w*|manage\w*|engineer\w*|staff|executive\w*|team\w*|developer\w*|analyst\w*|associate\w*|member\w*|scientist\w*|living|director\w*|colleague\w*|stakeholder\w*|housing|citizen\w*|vice)\b", re.I)
_RISING = re.compile(r"\b(?:rising|incoming|entering|will be)\b", re.I)
_CURRENT = re.compile(r"\bcurrent(?:ly)?\b", re.I)
_UP = re.compile(r"\b(?:or|and) (?:above|higher|greater|beyond|later|up|older|more)\b|\bat least\b|\bminimum\b|\bcompleted\b|\bcompletion of\b", re.I)
_THROUGH = re.compile(rf"{_PLACES}\s*(?:-|–|to|through|thru)\s*(?:rising )?{_PLACES}", re.I)
_PAY = re.compile(r"[$€£]\s?\d|\bper hour\b|/\s?h(?:ou)?r\b", re.I)

_STUDYING = re.compile(r"\b(?:enrolled|enrollment|pursuing|pursue|working toward?s?|students?|studying|candidates?|completing)\b", re.I)
_UNDER = re.compile(r"\bunder-?grad\w*|\bbachelor|\bassociate'?’?s?['’]? degree|\bB\.?\s?(?:S|A|E|Eng|Sc|BA|FA|Arch)\b\.?|\b(?:four|4|two|2)[- ]year (?:college|degree|university|program)|\bcollege student|\bin college\b|\bcollege or\b|^S\.,|\bfreshm|\bsophomore", re.I)
_OVER = re.compile(r"\bmaster(?:['’]?s)?\b(?! data| plan| schedul)|\bM\.?\s?(?:S|A|Eng|Sc|BA)\b\.?|\bph\.?\s?d\b|\bdoctora\w+|\bgraduate (?:student|degree|program|school)|\bpost-?grad\w*|\blaw (?:student|school)|\bJ\.?D\b\.?|\b[123]Ls?\b", re.I)
_ANY_DEGREE = re.compile(r"\bdegree\b|\bcollege\b|\buniversity\b", re.I)
_GRAD_TITLE = re.compile(r"\bph\.?d\b|\bmba\b|\bmaster['’]?s\b|\bgraduate (?:student|intern)|\bdoctoral\b|\bpostgrad|\blaw (?:clerk|student)|\b[12]L\b", re.I)

_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())} | {"winter": 1, "spring": 5, "summer": 7, "fall": 12, "autumn": 12}
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_WHEN = re.compile(rf"(?:\b(?:{_MONTH}|(winter|spring|summer|fall|autumn))(?: of)?,?\s+(?:\d{{1,2}},?\s+)?)?\b(20[23]\d)\b", re.I)
_GRADUATES = re.compile(r"\bgraduat(?:e|es|ing|ion)\b(?! (?:degree|program|student|school|level|stud))", re.I)
_LATER = re.compile(r"\b(?:or|and) (?:later|after|beyond|onwards?)\b|\bno (?:earlier|sooner) than\b|\bafter\b|\bnot (?:be )?graduat\w+ (?:before|until)\b|\bat the earliest\b|\bnot before\b", re.I)
_BY = re.compile(r"\b(?:by|before|no later than|or (?:earlier|sooner|before))\b", re.I)

_GPA = re.compile(r"\b(?:GPA|grade point average)\b", re.I)
_SCORE = re.compile(r"(?<![\d./])([2-3]\.\d{1,2}|4\.0{1,2}|3)\b(?!\s*(?:scale|years?|-point|\+? hours))(?!\.\d)")
_OUT_OF = re.compile(r"(?:/|\bout of(?: a)?(?: possible)?|\bon an?)\s*[45](?:\.\d+)?(?: scale)?", re.I)

_CLOSES = re.compile(
    r"\bapplication deadline\b|\bdeadline (?:to apply|for applica\w+|date|is)\b|\bdeadline:|\bapply (?:by|before)\b|\bapplications? (?:close|closes|will close|are due|due|must be (?:received|submitted) (?:by|before))\b"
    r"|\b(?:closing|close) date\b|\baccepting applications (?:until|through)\b|\b(?:posting|position|job|requisition) (?:will )?closes?\b", re.I
)
_DATE = re.compile(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(20\d\d))?|\b(\d{{1,2}})/(\d{{1,2}})/(20\d\d|\d\d)\b", re.I)


def _named(line: str) -> int:
    """The classes a line asks for, as students call themselves today."""
    if not _SCHOOL.search(line) or _PAY.search(line):
        return 0
    line = _AT_WORK.sub(" ", line)
    order = ["freshm", "sophom", "junior", "senior"]
    rank = lambda word: order.index(word.lower()[:6])
    found = {rank(m[1]) for m in _CLASS.finditer(line)}
    if not found:
        return 0
    for m in _THROUGH.finditer(line):
        found |= set(range(rank(m[1]), rank(m[2]) + 1))
    up = _UP.search(line)
    if up:
        found |= set(range(min(found), 4))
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
    study = [line for line in lines if _STUDYING.search(line) and (_UNDER.search(line) or _OVER.search(line) or _ANY_DEGREE.search(line))]
    under = any(_UNDER.search(line) for line in study) or any(_named(line) for line in lines if not _SOFT.search(line))
    over = any(_OVER.search(line) for line in study)
    if any(_ANY_DEGREE.search(line) and not _UNDER.search(line) and not _OVER.search(line) for line in study):
        return ALL
    if over and not under:
        firm = [line for line in study if _OVER.search(line) and not _SOFT.search(line)]
        return GRAD if firm else ALL
    if _GRAD_TITLE.search(title) and not under and not re.search(r"\bunder-?grad|\bbachelor|\bBS\b", title, re.I):
        return GRAD
    return UNDERGRAD if under and not over else ALL


def who(title: str, lines: list[str], today: date) -> int:
    """Bits of CLASSES that may apply; 0 when the ad does not say."""
    level, masks = _level(title, lines), []
    for line in lines:
        if len(line) > 450 or _SOFT.search(line):
            continue
        for mask in (_named(line), _graduating(line, today)):
            if mask:
                masks.append(mask)
    if level == GRAD:
        return GRAD
    if not masks:
        return 0
    allowed = 0
    for mask in masks:  # several lines: the ad may list one group at a time
        allowed |= mask
    # A date or a class says nothing about graduate students unless the ad mentions them.
    return allowed | GRAD if level == ALL else allowed & UNDERGRAD


def gpa(lines: list[str]) -> str:
    """The lowest GPA the ad requires, or ''."""
    found = []
    for line in lines:
        if not _GPA.search(line) or _SOFT.search(line) or len(line) > 300:
            continue
        found += [float(m[1]) for m in _SCORE.finditer(_OUT_OF.sub(" ", line)) if abs(m.start() - _GPA.search(line).start()) < 60]
    return f"{min(found):.2f}".removesuffix("0") if found and min(found) < 4 else ""


def closes(lines: list[str], today: date) -> str:
    """The last day to apply, or ''."""
    found = []
    for i, line in enumerate(lines):
        m = _CLOSES.search(line)
        if not m or re.search(r"\bpriority\b|\brolling\b|\bextended\b", line, re.I):
            continue
        text = line[m.start() :][:120]
        if not re.search(r"\d", text) and i + 1 < len(lines) and len(text) < 40:
            text += " " + lines[i + 1][:60]
        d = _DATE.search(text)
        if not d:
            continue
        try:
            if d[1]:
                month, day, year = _MONTHS[d[1].lower()[:3]], int(d[2]), int(d[3] or 0)
                if not year:
                    year = today.year + (date(today.year, month, day) < today - timedelta(days=60))
            else:
                month, day, year = int(d[4]), int(d[5]), int(d[6]) % 100 + 2000
            found.append(date(year, month, day))
        except ValueError:
            continue
    # Several dates usually mean several offices or rounds: the last one still takes applications.
    return max(found).isoformat() if found else ""


def read(title: str, description: str, today: date) -> dict:
    lines = to_lines(description)
    return {"who": who(title, lines, today), "gpa": gpa(lines), "closes": closes(lines, today)}
