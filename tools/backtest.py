"""Walk-forward back-test. Fits the constants in config/model.json and reports how the
model would have done against closing lines. Run once a year:
    python tools/backtest.py <nfl_dir> <cfb_dir> <nfl_games.csv>
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd, polars as pl
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import ratings as R

nfl_dir, cfb_dir, games = map(Path, sys.argv[1:4])


def rows_nfl():
    g = pd.read_csv(games)
    g = g[(g.game_type == "REG") & g.result.notna()]
    for f in sorted(nfl_dir.glob("play_by_play_*.parquet")):
        y = int(f.stem[-4:]); p = R.load_nfl(f)
        for wk in range(6, 19):
            a = R.adjusted_epa(p, "nfl", wk)
            for m in g[(g.season == y) & (g.week == wk)].itertuples():
                h, v = a[m.home_team], a[m.away_team]
                yield y, m.result, m.spread_line, m.total, m.total_line, h["net"] - v["net"], h["off"] + h["def"] + v["off"] + v["def"], 0 if m.location == "Neutral" else 1, 0.0


def rows_cfb():
    for f in sorted(cfb_dir.glob("play_by_play_*.parquet")):
        y = int(f.stem[-4:])
        if y == 2026:
            continue
        m = pl.read_parquet(f, columns=["game_id", "week", "season_type", "home_team", "away_team", "home_team_division", "away_team_division", "home_team_pregame_elo", "away_team_pregame_elo", "neutral_site", "spread", "over_under", "pos_team", "pos_team_score", "def_pos_team_score", "home", "away"])
        fbs = set(m.filter(pl.col("home_team_division") == "fbs")["home"]) | set(m.filter(pl.col("away_team_division") == "fbs")["away"])
        g = m.with_columns(hs=pl.when(pl.col("pos_team") == pl.col("home")).then("pos_team_score").otherwise("def_pos_team_score"),
                           vs=pl.when(pl.col("pos_team") == pl.col("home")).then("def_pos_team_score").otherwise("pos_team_score")).group_by("game_id").agg(
            pl.col("week").first(), pl.col("home").first(), pl.col("away").first(), pl.col("hs").max(), pl.col("vs").max(), pl.col("neutral_site").drop_nulls().first(),
            pl.col("spread").drop_nulls().first(), pl.col("over_under").drop_nulls().first(), pl.col("home_team_pregame_elo").drop_nulls().first().alias("he"), pl.col("away_team_pregame_elo").drop_nulls().first().alias("ve")).to_pandas()
        g = g[g.home.isin(fbs) & g.away.isin(fbs) & g.he.notna() & g.ve.notna() & g.spread.notna() & g.over_under.notna()]
        p = R.load_cfb(f, fbs)
        for wk in range(6, int(g.week.max()) + 1):
            a = R.adjusted_epa(p, "cfb", wk)
            for x in g[g.week == wk].itertuples():
                if x.home in a and x.away in a:
                    h, v = a[x.home], a[x.away]
                    yield y, x.hs - x.vs, -float(x.spread), x.hs + x.vs, float(x.over_under), h["net"] - v["net"], h["off"] + h["def"] + v["off"] + v["def"], 0 if x.neutral_site else 1, float(x.he - x.ve)


out = {}
for lg, it in (("nfl", rows_nfl), ("cfb", rows_cfb)):
    r = pd.DataFrame(list(it()), columns="y res mkt tot tl d s home elo".split()).astype(float)
    cols = ["d", "home"] + (["elo"] if lg == "cfb" else [])
    fit = lambda t, c, y: np.linalg.lstsq(np.c_[t[c], np.ones(len(t))] if y == "tot" else t[c].to_numpy(), t[y], rcond=None)[0]
    r["mm"] = 0.0; r["mt"] = 0.0
    for y in r.y.unique():
        t, q = r[r.y != y], r.y == y
        r.loc[q, "mm"] = r.loc[q, cols].to_numpy() @ fit(t, cols, "res")
        c = fit(t, ["s"], "tot"); r.loc[q, "mt"] = r.loc[q, "s"] * c[0] + c[1]
    cm, ct = fit(r, cols, "res"), fit(r, ["s"], "tot")
    rec = {"games": len(r), "seasons": sorted(int(y) for y in r.y.unique()), "margin_coef": dict(zip(["epa", "home", "elo"], map(float, cm))), "total_coef": [float(x) for x in ct],
           "sd_margin": float((r.res - r.mkt).std()), "sd_total": float((r.tot - r.tl).std()),
           "corr_market": float(np.corrcoef(r.res, r.mkt)[0, 1])}
    for n, m, k, a in (("spread", "mm", "mkt", "res"), ("total", "mt", "tl", "tot")):
        gap, act = r[m] - r[k], r[a] - r[k]
        q = (gap.abs() >= 2) & (act != 0)
        rec[n] = {"mae_model": float((r[m] - r[a]).abs().mean()), "mae_market": float((r[k] - r[a]).abs().mean()),
                  "n_gap2": int(q.sum()), "hit_gap2": float((np.sign(gap[q]) == np.sign(act[q])).mean()),
                  "optimal_weight": float((gap * act).sum() / (gap ** 2).sum())}
    out[lg] = rec
print(json.dumps(out, indent=1))
Path(__file__).resolve().parents[1].joinpath("config/backtest.json").write_text(json.dumps(out, indent=1))
