# Contributing

The most useful help needs no code:

- [Report a wrong job](https://github.com/RishiMaaran/actually-entry-level/issues/new?template=wrong-verdict.yml): wrong year, wrong GPA, closed or listed twice.
- [Add a company](https://github.com/RishiMaaran/actually-entry-level/issues/new?template=add-company.yml) that uses Greenhouse, Lever, Ashby or Workable.

## Change the code

You need Python 3.12 or newer and nothing else.

```sh
python3 -m unittest discover tests
python3 -m bot
```

The second command reads the career pages due that day. It takes an hour or more, because it stays under each site's rate limit. For most changes the tests are enough.

- `bot/who.py` reads the class year, GPA and closing date.
- `bot/classify.py` reads the years of experience.
- `bot/fetch.py` reads the career pages.

If you change how ads are read, add a test with the line from a real ad. The bot rewrites the job tables and numbers in the README every day, so do not edit those by hand.

## Use the data

Free, no key, updated daily:

| File | What is in it |
|:--|:--|
| [`jobs.json`](https://rishimaaran.github.io/actually-entry-level/api/jobs.json) | Every job on the list |
| [`rejected.json`](https://rishimaaran.github.io/actually-entry-level/api/rejected.json) | Ads that want 2+ years, with the line that says so |
| [`companies.json`](https://rishimaaran.github.io/actually-entry-level/api/companies.json) | Score per company |
| [`feed.xml`](https://rishimaaran.github.io/actually-entry-level/feed.xml) | Feed for a reader, Slack or Discord. Each field page has its own |

```sh
curl -s https://rishimaaran.github.io/actually-entry-level/api/jobs.json |
  jq -r '.[] | select(.field == "software" and .remote) | "\(.company): \(.title) \(.url)"'
```

## Show your company's score

Replace `Stripe` with your name as it appears in `companies.json`. Write a space as `%20` and an apostrophe as `%5C%27`. The badge reads "no result" until the bot has judged one of your entry-level jobs.

```md
![real entry-level jobs](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Frishimaaran.github.io%2Factually-entry-level%2Fapi%2Fcompanies.json&query=%24%5B%27Stripe%27%5D.score&suffix=%25&label=real%20entry-level%20jobs&color=176b40)
```
