"""Remember when each internship opened and closed, one season after another, in data/seasons.csv.

One line per company, role and target term. An empty "last" means the role is still open, so a line only changes on
the day something happens to it.
"""

import csv
import re
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from . import render  # the module, not its names: render may import this file too

COLUMNS = ["company", "role", "term", "field", "who", "first", "last"]
LATE = timedelta(days=30)  # some boards are only read every three weeks, so a posting can be this old when it is first seen

# The name rules follow bot/__main__.py, where one_each uses them to find copies of an ad.
_LEGAL = re.compile(r"\b(?:incorporated|inc|llc|llp|lp|ltd|limited|plc|gmbh|corp|corporation|co|company|holdings?|technologies|technology|group|usa|us|the)\b")
_SEASON = re.compile(r"\b(summer|winter|spring(?! ?boot)|fall|autumn)(?![a-z])(?:\s*['’]?(\d\d)\b)?|(?<!\d)20(\d\d)\b|['’](\d\d)\b", re.I)
_KIND = re.compile(r"\b(?:(intern)(?:ship)?s?|co-?op)\b", re.I)
_GRADUATES = re.compile(r"\bclass of 20\d\d\b|\b20\d\d (?:[\w'’/]+ )?grad\w*", re.I)  # when they finish school, not when they work
_NUMBER = re.compile(r"#?\b[a-z]{0,2}-?\d{4,}(?:\.\d+)?\b", re.I)  # "R-20374" is another number next year
_EMPTY = re.compile(r"[(\[](?:[\s,;:/&|–—-]|\b(?:or|and)\b)*[)\]]")
_NEXT_YEAR = {"winter": 3, "spring": 4, "fall": 10}  # from this month on, an ad without a year means next year's


def _words(text) -> str:
    text = re.sub(r"['’]|&|\s\+\s|\band\b", lambda m: "" if m[0] in "'’" else " ", text)
    return " ".join(re.findall(r"[^\W_]+(?:\+\+|#)?", text))  # C, C++ and C# are different jobs


def _role(title) -> str:
    """The title as it could read in any year: "Data Intern (Summer 2027)" is "Data Intern"."""
    text = _EMPTY.sub(" ", _NUMBER.sub(" ", _SEASON.sub(" ", title)))
    text = re.sub(r"(?:\s+[,;:/&|–—-]+(?=\s)){2,}", " -", text)  # "Data - Summer 2027 - Intern" had two
    text = re.sub(r"(?<=[(\[])[\s,;:/&|–—-]+|\s+(?=[)\],])", "", text)
    return " ".join(text.split()).strip(" ,;:/&|–—-") or "Internship"


def _named(title) -> tuple:
    """(season, year) as the title says it. Without a season it is a summer one; without a year that is 0."""
    found = list(_SEASON.finditer(_GRADUATES.sub(" ", title)))
    seasons = [m[1].lower().replace("autumn", "fall") if m[1] else "" for m in found]
    years = [int("20" + (m[2] or m[3] or m[4])) if m[2] or m[3] or m[4] else 0 for m in found]
    season = "summer" if "summer" in seasons else next(filter(None, seasons), "summer")
    at = seasons.index(season) if season in seasons else len(found)
    # "Fall 2026/Summer 2027" is about 2027, "2028 Audit Summer Intern" about 2028.
    return season, next(filter(None, years[at:]), 0) or max(years, default=0)


def _year(season, day: date) -> int:
    """The year an ad from this day hires for, if it does not say."""
    return render.season(day) if season == "summer" else day.year + (day.month >= _NEXT_YEAR[season])


def _who(company, role) -> tuple:
    """What stays the same about a role from year to year. A co-op is not the internship of the same name."""
    kinds = [m[1] for m in _KIND.finditer(role)]
    company, role = company.lower(), role.lower()
    return _words(_LEGAL.sub(" ", company)) or company, _words(_KIND.sub(" ", role)), bool(kinds) and not any(kinds)


def _read(path) -> dict:
    """{(company and role, season): {year: row}}"""
    rows = defaultdict(dict)
    if Path(path).exists():
        with open(path, newline="", encoding="utf-8") as file:
            for row in csv.DictReader(file):
                season, year = row["term"].split()
                rows[_who(row["company"], row["role"]), season][int(year)] = row
    return rows


@lru_cache(maxsize=1)
def _cached(path, changed):
    return _read(path)


def update(jobs: list[dict], today: date, path: Path) -> None:
    """Add today's new internships and close the ones that are gone. `jobs` is every posting, old ones too."""
    rows = _read(path)
    before = {key: set(years) for key, years in rows.items()}
    open_now = defaultdict(list)
    for job in jobs:
        if job["kind"] == "intern":
            season, year = _named(job["title"])
            year = year or _year(season, date.fromisoformat(job["posted"]))
            open_now[(_who(job["company"], _role(job["title"])), season), year].append(job)
    for (key, year), ads in open_now.items():
        ads.sort(key=lambda j: j["id"])
        who = 0
        for ad in ads:
            who |= ad["who"]
        first = min(min(ad["posted"] for ad in ads), today.isoformat())
        # Last year's ad with a new year in its title keeps its old date. The role was already watched,
        # so an ad that is new here but has an old date opened again today.
        if first < (today - LATE).isoformat() and any(y < year for y in before.get(key, ())):
            first = today.isoformat()
        row = rows[key].setdefault(year, {"company": ads[0]["company"], "role": _role(ads[0]["title"]), "term": f"{key[1]} {year}", "first": first})
        row |= {"field": ads[0]["field"], "who": who, "first": min(row["first"], first), "last": ""}
    yesterday = (today - timedelta(days=1)).isoformat()
    for key, years in rows.items():
        for year, row in years.items():
            if not row["last"] and (key, year) not in open_now:
                row["last"] = max(row["first"], yesterday)
    lines = [(*key[0], year, key[1], row) for key, years in rows.items() for year, row in years.items()]
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(line[-1] for line in sorted(lines, key=lambda line: line[:-1]))


def opens(path, company, title) -> str:
    """When this role opened the last time around: "Opened Oct 3, 2025 last time". Empty if that is not known."""
    if not Path(path).exists():
        return ""
    season, year = _named(title)
    years = _cached(path, Path(path).stat().st_mtime_ns).get((_who(company, _role(title)), season), {})
    this = year or max(years, default=0)  # an ad without a year is the newest one
    # An older ad that is still up has not had its season yet.
    past = [y for y, row in years.items() if y < this and row["last"]]
    if not past:
        return ""
    day = date.fromisoformat(years[max(past)]["first"])
    return f"Opened {day:%b} {day.day}, {day.year} last time"


def calendar(path, today: date) -> list[dict]:
    """Last season's roles that have not opened again, in the order they opened."""
    coming = []
    for (_, season), years in _read(path).items():
        now = _year(season, today)
        row = years.get(now - 1)
        # One that opened and closed again this season is over, not coming up.
        if row and max(years) < now and all(r["last"] for r in years.values()):
            coming.append({**row, "who": int(row["who"]), "month": f"{date.fromisoformat(row['first']):%B}"})
    return sorted(coming, key=lambda row: (row["first"], row["company"].lower(), row["role"].lower()))
