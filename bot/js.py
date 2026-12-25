"""Export the rules in classify.py for the web page and the Chrome extension: python3 -m bot.js

The patterns live only in classify.py. docs/check.js holds the same steps as judge(), and tests/test_js.py compares the two.
"""

import json
import re
import shutil
import zipfile
from pathlib import Path

from . import classify, skills

ROOT = Path(__file__).resolve().parent.parent
DOCS, EXTENSION = ROOT / "docs", ROOT / "extension"
SHARED = ["rules.js", "check.js", "sheet.js", "sheet.css", *(f"fonts/{p.name}" for p in sorted((DOCS / "fonts").glob("*.woff2")))]
ZIP = DOCS / "extension.zip"

_W = r"\p{L}\p{N}_"  # Python's \w knows every alphabet, JavaScript's only a to z
_OUTSIDE = {r"\w": f"[{_W}]", r"\W": f"[^{_W}]", r"\b": f"(?:(?<=[{_W}])(?![{_W}])|(?<![{_W}])(?=[{_W}]))"}


def to_js(pattern: re.Pattern) -> list[str]:
    out, inside = [], False
    for part in re.findall(r"\\.|.", pattern.pattern, re.S):
        if part == "[" and not inside:
            inside = True
        elif part == "]":
            inside = False
        out.append((_W if part == r"\w" else part) if inside else _OUTSIDE.get(part, part))
    return ["".join(out), "gu" + ("i" if pattern.flags & re.I else "")]


def rules() -> str:
    found = {name.strip("_"): to_js(value) for name, value in vars(classify).items() if isinstance(value, re.Pattern)}
    body = json.dumps({"WORDS": classify._WORDS, "MAX_YEARS": classify.MAX_YEARS, "patterns": found}, ensure_ascii=False, indent=0)
    return f"// Made from bot/classify.py by `python3 -m bot.js`. Do not edit.\nglobalThis.RULES = {body};\n"


def skill_rules() -> str:
    return "// Made from bot/skills.py by `python3 -m bot.js`. Do not edit.\nglobalThis.SKILLS = " + json.dumps(list(zip(skills.NAMES, skills.SOURCES)), ensure_ascii=False, indent=0) + ";\n"


def main():
    (DOCS / "skills.js").write_text(skill_rules())
    (DOCS / "rules.js").write_text(rules())
    (EXTENSION / "fonts").mkdir(exist_ok=True)
    for name in SHARED:
        shutil.copyfile(DOCS / name, EXTENSION / name)
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as pack:
        for path in sorted(p for p in EXTENSION.rglob("*") if p.is_file()):
            # A fixed date, so the file only changes when the extension does.
            pack.writestr(zipfile.ZipInfo(f"actually-entry-level/{path.relative_to(EXTENSION)}"), path.read_bytes(), zipfile.ZIP_DEFLATED)


if __name__ == "__main__":
    main()
