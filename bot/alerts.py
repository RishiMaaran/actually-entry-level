"""Email alerts without a mail server: one GitHub issue per field. The bot comments with the day's new
internships, and GitHub mails the comment to everyone who subscribed to that issue."""

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

from . import render

THREADS = Path(__file__).parent.parent / "data" / "alerts.json"  # field -> issue number
MOST = 40


def prepare(new: list[dict], today: date, path: Path):
    """Save today's new internships per field. Older ads that a new source brings in are not news."""
    recent = (today - timedelta(days=7)).isoformat()
    jobs = [j for j in render.unique(render.listed(new)) if j["kind"] == "intern" and render.near(j) and j["posted"] >= recent]
    path.write_text(json.dumps({slug: [j for j in jobs if j["field"] == slug] for slug in render.FIELD_NAMES}, ensure_ascii=False))


def comment(slug: str, jobs: list[dict]) -> str:
    lines = []
    for job in jobs[:MOST]:
        about = " · ".join(filter(None, [render._where(job), job["pay"], render.fit(job)]))
        lines.append(f"- [{render._md(job['title'])}]({render._href(job['url'])}), {render._md(job['company'])}  \n  {render._md(about)}")
    more = f"\n\n…and {len(jobs) - MOST} more." if len(jobs) > MOST else ""
    plural = "" if len(jobs) == 1 else "s"
    return f"**{len(jobs)} new {render.FIELD_NAMES[slug]} internship{plural}**\n\n" + "\n".join(lines) + f"{more}\n\n[See the ones that take your year]({render.SITE}/?field={slug})"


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


if __name__ == "__main__":
    if os.environ.get("GH_TOKEN"):
        main(Path(sys.argv[1]))
