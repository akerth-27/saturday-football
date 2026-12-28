# Saturday Football

Builds a five-tab NFL and college dashboard, a short email that links to it, and an audit report every weekend. For entertainment purposes only.

- `MASTER_INSTRUCTIONS.md`: the project prompt, with every default at the top
- `model_spec.md`: every formula, constant and data source
- `config/settings.json`: the one place to change a default

## Run it

    pip install -r requirements.txt
    export ODDS_API_KEY=... CFBD_API_KEY=...
    python run.py                        # fetch, build, validate
    python run.py --no-fetch             # rebuild after editing inputs/
    python run.py --no-fetch --publish   # final build; records the picks if it passes

Results land in `out/`. Exit code 0 means every check passed. Any other code means do not post the page or send the email. Scheduled runs add `--game-day` to each command. It builds the main edition on its day: Saturday, or Sunday when that Saturday has no regular-season or playoff college game. On other days it builds an edition only if the Bengals, Bears or Ohio State play, and otherwise stops with exit code 3.

| Key | Where to get it | Without it |
|---|---|---|
| `ODDS_API_KEY` | the-odds-api.com | No lines, so no priced picks |
| `CFBD_API_KEY` | collegefootballdata.com/key | SRS, CORE and opening lines read N/A. SP+ and FPI come from ESPN instead |

To check an edition on its own: `python validate_run.py`. Add `--check-url` to confirm the live page opens without a login.

## Post it

1. Put these files in a **public** GitHub repository. Pages is free only for public ones.
2. Under Settings, Pages, choose GitHub Actions as the source.
3. Set `dashboard_url` in `config/settings.json` to the Pages address.

Each change to `out/` on `main` starts `.github/workflows/saturday.yml`. It validates the edition again, deploys only a pass, and confirms the public page shows the new edition. `tools/post_edition.py <pull request>` posts a scheduled edition: it merges a pull request that holds only edition files once its check passes, and waits until the page is live. The email goes out after that. Pull requests get the same validation without a deploy. Keep `out/weekly_snapshot.json` in the commit, because the validator reads it. The keys are not needed on GitHub, because the weekly run fetches the data before it pushes.

`xavier/index.html` is a one-off Xavier basketball test page, posted beside the dashboard at `/xavier/`. It is one hand-made file. No run builds, checks or updates it, and nothing links to it.

`christmas-eve/index.html` is another one-off page, for the three games on December 24, 2026, posted at `/christmas-eve/`. It uses the same lines and model as the dashboard. No run builds, checks or updates it, and its bets are not in the season record.

`christmas-day/index.html` is the third one-off page, for the three NFL games on December 25, 2026, posted at `/christmas-day/`. It uses the same lines and model as the dashboard. The weekly runs do not build, check or update it, and its bets are not in the season record.

`nfl-saturday/index.html` is the fourth one-off page, for the two NFL games on December 26, 2026, posted at `/nfl-saturday/`. It uses the same lines and model as the dashboard. The weekly runs do not build, check or update it, and its bets are not in the season record.

`playoff/index.html` is the fifth one-off page, for the four college playoff quarterfinals on December 30, 2026 and January 1, 2027, posted at `/playoff/`. It uses the same lines and model as the dashboard. The weekly runs do not build, check or update it, and its bets are not in the season record.

## Update each week

- `inputs/overrides.json`: college roster flags, confirmed quarterbacks, roofs, Ohio State's status
- `inputs/podcast_notes.json`: notes from this week's episode descriptions
- `inputs/editorial.json`: overviews, previews and alerts. Ignored unless `for_slate` matches the slate date

## SP+ and FPI without the CFBD key

FPI loads by itself from ESPN's ratings feed. ESPN's SP+ article is on a site this environment cannot reach, so load it after `python run.py`:

1. Read the page at `sp_plus_url` in `config/settings.json` with a page reader that returns raw HTML, such as Firecrawl with `formats: ["rawHtml"]` and `maxAge: 0`. Save the result to a file.
2. `python tools/import_sp_plus.py data/raw page.html`, then `python run.py --no-fetch`.

If the page is more than `ratings_max_age_days` old, or its table has changed, nothing is loaded and SP+ reads N/A. If ESPN moves the article, search for its new address and update `sp_plus_url`. Never type ratings in by hand.

## Without the odds key

Claude can pull DraftKings (Ohio) lines through a connected data catalogue, save them as JSON, and load them with `python tools/import_connector_data.py data/raw export.json`, then `python run.py --no-fetch`. That gives one sportsbook, so consensus lines read N/A. A later fetch without a key deletes those lines, so load them after fetching.

## Other tools

- `python tools/make_sample.py`: rebuilds the dummy-data sample
- `python tools/backtest.py`: re-tests the model against past closing lines (also needs `pandas` and `pyarrow`)
- `python -m pytest -q`: runs the tests
