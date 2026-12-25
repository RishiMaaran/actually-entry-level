"""The page and the extension must judge like the bot does."""

import json
import shutil
import subprocess
import unittest
import zipfile
from unittest import mock

from bot import classify, js
from tests import test_classify

RUN = """
const said = DATA.map(([kind, text]) => kind === "claim" ? Check.claim(text) : (({verdict, years, evidence}) => [verdict, years, evidence])(Check.judge(text)));
console.log(JSON.stringify(said));
"""


def plain(raw):
    """The text as a browser would copy it, one bullet or sentence per line."""
    return "\n".join(("• " if bullet else "") + text for text, bullet in classify._lines(raw))


def ask(data, runtime):
    script = "".join((js.DOCS / name).read_text() for name in ("rules.js", "check.js")) + f"const DATA = {json.dumps(data)};" + RUN
    return json.loads(subprocess.run([runtime, "-"], input=script, capture_output=True, text=True, check=True).stdout)


class Same(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_every_case_of_the_bot(self):
        asked = []

        def note(kind, real):
            return lambda text: asked.append((kind, text)) or real(text)

        with mock.patch.object(test_classify, "judge", note("judge", classify.judge)), mock.patch.object(test_classify, "claim", note("claim", classify.claim)):
            for case in (test_classify.Judge, test_classify.Claim):
                unittest.defaultTestLoader.loadTestsFromTestCase(case).run(unittest.TestResult())
        self.assertGreater(len(asked), 80)
        said = ask([(kind, plain(text) if kind == "judge" else text) for kind, text in asked], shutil.which("node"))
        for (kind, text), answer in zip(asked, said):
            expected = classify.claim(text) if kind == "claim" else list(classify.judge(text))
            self.assertEqual(answer, expected, text)

    def test_copies_are_current(self):
        self.assertEqual((js.DOCS / "rules.js").read_text(), js.rules(), "run python3 -m bot.js")
        self.assertEqual((js.DOCS / "skills.js").read_text(), js.skill_rules(), "run python3 -m bot.js")
        with zipfile.ZipFile(js.ZIP) as pack:
            for name in js.SHARED:
                self.assertEqual((js.DOCS / name).read_bytes(), (js.EXTENSION / name).read_bytes(), "run python3 -m bot.js")
            for path in js.EXTENSION.rglob("*"):
                if path.is_file():
                    self.assertEqual(pack.read(f"actually-entry-level/{path.relative_to(js.EXTENSION)}"), path.read_bytes(), "run python3 -m bot.js")
