"""Email alerts without a mail server: one GitHub issue per field. The bot comments with the day's new
internships, and GitHub mails the comment to everyone who subscribed to that issue. The issues are closed,
so they do not count as open problems. Subscribing and mailing work the same on a closed one."""

import json
import os
import sys
from datetime import date, timedelta
from html import escape
from pathlib import Path

from . import render
from .who import CLASSES

THREADS = Path(__file__).parent.parent / "data" / "alerts.json"  # field -> issue number
PEOPLE = {"freshman": "freshmen", "sophomore": "sophomores", "junior": "juniors", "senior": "seniors", "grad": "grad students"}
MOST_PER_YEAR = 12  # per heading in a GitHub comment, which may not pass 65,536 characters


def prepare(new: list[dict], today: date, path: Path):
    """Save today's new internships per field. Older ads that a new source brings in are not news."""
    recent = (today - timedelta(days=7)).isoformat()
    jobs = [j for j in render.unique(render.listed(new)) if j["kind"] == "intern" and render.near(j) and j["posted"] >= recent]
    fields = {slug: [j for j in jobs if j["field"] == slug] for slug in render.FIELD_NAMES}
    path.write_text(json.dumps(fields, ensure_ascii=False))


def _about(job: dict) -> str:
    return " · ".join(filter(None, [render._where(job), job["pay"], render.fit(job)]))


def comment(slug: str, jobs: list[dict]) -> str:
    """A job shows under every year it names, so nobody has to read past their own heading."""
    groups = [(PEOPLE[year].capitalize(), [j for j in jobs if j["who"] & bit]) for year, bit in CLASSES.items()]
    groups.append(("Doesn’t say which years", [j for j in jobs if not j["who"]]))
    parts = [f"**{len(jobs)} new {render.FIELD_NAMES[slug]} internship{'' if len(jobs) == 1 else 's'}**"]
    for heading, rows in groups:
        if rows:
            lines = [f"- [{render._md(j['title'])}]({render._href(j['url'])}), {render._md(j['company'])}  \n  {render._md(_about(j))}" for j in rows[:MOST_PER_YEAR]]
            more = [f"\n…and {len(rows) - MOST_PER_YEAR} more."] if len(rows) > MOST_PER_YEAR else []
            parts.append(f"### {heading}\n\n" + "\n".join(lines + more))
    return "\n\n".join([*parts, f"[See the ones that take your year]({render.SITE}/?field={slug})"])


def main(path: Path):
    from .grow import _github

    threads = json.loads(THREADS.read_text())
    for slug, jobs in json.loads(path.read_text()).items():
        if jobs and slug in threads:
            try:
                _github("POST", f"issues/{threads[slug]}/comments", {"body": comment(slug, jobs)})
                print(f"mailed {len(jobs)} {slug}")
            except Exception as error:  # one failed mail must not stop the others
                print(f"no mail for {slug}: {type(error).__name__}: {error}")
    path.unlink()  # so a second try the same day does not mail twice


def page() -> str:
    """What goes inside <main> on alerts/."""
    threads = json.loads(THREADS.read_text())
    feed = lambda path, name: (
        f'<td><button type="button" class="copy" data-link="{render.SITE}/{path}/feed.xml" aria-label="Copy feed link: {escape(name)}">Copy feed link</button></td>'
    )
    fields = "".join(
        f'<tr><th scope="row">{escape(name)}</th><td><a class="button" href="https://github.com/{render.REPO}/issues/{threads[slug]}" aria-label="Open on GitHub: {escape(name)}">Open on GitHub</a></td>{feed(slug, name)}</tr>'
        for slug, name in render.FIELD_NAMES.items() if slug in threads
    )
    label = lambda year: "Grad student" if year == "grad" else year.capitalize()
    years = "".join(f'<tr><th scope="row">{label(year)}</th>{feed(f"year/{year}", label(year))}</tr>' for year in CLASSES)
    return f"""<h1>New internships by email</h1>
<p class="lead">One email a day, only when there is something new in your field. GitHub sends it, so you need a free GitHub account.</p>
<ol class="lead"><li>Press <b>Open on GitHub</b> next to your field.</li><li>Press <b>Subscribe</b> there, on the right side (at the bottom on a phone).</li></ol>
<p class="lead">Each email lists the jobs by class year. We never see your address. To stop, press Unsubscribe in any email.</p>
<table class="alerts"><tbody>{fields}</tbody></table>
<h2>No GitHub account?</h2>
<p class="lead">Press <b>Copy feed link</b> above, or copy one for your year below. Then paste it at <a href="https://blogtrottr.com" rel="noopener">blogtrottr.com</a> with your email. That is a separate free service that turns feeds into emails. A feed reader works too.</p>
<table class="alerts"><tbody>{years}</tbody></table>
<p id="copied" role="status"></p>
<script>for(const b of document.querySelectorAll(".copy"))b.onclick=()=>navigator.clipboard.writeText(b.dataset.link).then(()=>{{b.textContent="Copied"}},()=>{{document.querySelector("#copied").textContent=b.dataset.link}})</script>"""


if __name__ == "__main__":
    if os.environ.get("GH_TOKEN"):
        main(Path(sys.argv[1]))
