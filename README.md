# Saturday Football

Builds a four-tab NFL and college dashboard, an email digest and an audit report every Saturday. For entertainment with friends.

- `MASTER_INSTRUCTIONS.md`: the project prompt, with every default at the top
- `model_spec.md`: every formula, constant and data source
- `config/settings.json`: the one place to change a default

## Run it

    pip install -r requirements.txt
    export ODDS_API_KEY=... CFBD_API_KEY=...
    python run.py                        # fetch, build, validate
    python run.py --no-fetch             # rebuild after editing inputs/
    python run.py --no-fetch --publish   # final build; records the picks if it passes

Results land in `out/`. Exit code 0 means every check passed. Any other code means do not post the page or create the email draft.

| Key | Where to get it | Without it |
|---|---|---|
| `ODDS_API_KEY` | the-odds-api.com | No lines, so no priced picks |
| `CFBD_API_KEY` | collegefootballdata.com/key | SP+, FPI, SRS, CORE and opening lines read N/A. The college model still runs on play-by-play, Elo and FEI |

To check an edition on its own: `python validate_run.py`. Add `--check-url` to confirm the live page opens without a login.

## Post it

1. Put these files in a **public** GitHub repository. Pages is free only for public ones.
2. Under Settings, Pages, choose GitHub Actions as the source.
3. Set `dashboard_url` in `config/settings.json` to the Pages address.

Each change to `out/` on `main` starts `.github/workflows/saturday.yml`. It validates the edition again, deploys only a pass, and confirms the public page opens. Pull requests get the same validation without a deploy. Keep `out/weekly_snapshot.json` in the commit, because the validator reads it. The keys are not needed on GitHub, because the weekly run fetches the data before it pushes.

## Update each week

- `inputs/overrides.json`: college roster flags, confirmed quarterbacks, roofs, Ohio State's status
- `inputs/podcast_notes.json`: notes from this week's episode descriptions
- `inputs/editorial.json`: overviews, previews and alerts. Ignored unless `for_slate` matches the slate date

## Without the odds key

Claude can pull DraftKings (Ohio) lines through a connected data catalogue, save them as JSON, and load them with `python tools/import_connector_data.py data/raw export.json`, then `python run.py --no-fetch`. That gives one sportsbook, so consensus lines read N/A. A later fetch without a key deletes those lines, so load them after fetching.

## Other tools

- `python tools/make_sample.py`: rebuilds the dummy-data sample
- `python tools/backtest.py`: re-tests the model against past closing lines (also needs `pandas` and `pyarrow`)
- `python -m pytest -q`: runs the tests
