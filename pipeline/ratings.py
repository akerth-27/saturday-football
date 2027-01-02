"""Team metrics and opponent-adjusted efficiency from play-by-play.

NFL: nflverse play-by-play.  CFB: cfbfastR play-by-play (CollegeFootballData).
Both frames are normalised to one schema first, so every metric below has the
same definition in both sports.
"""
from __future__ import annotations
import numpy as np
import polars as pl

LEAGUES = {
    # half_life: weeks for a game's weight to halve. ridge: shrinkage in plays.
    "nfl": {"half_life": 10.0, "ridge": 250.0, "expl_rush": 10},
    "cfb": {"half_life": 12.0, "ridge": 120.0, "expl_rush": 12},
}


def load_nfl(path) -> pl.DataFrame:
    p = pl.read_parquet(path, columns=[
        "game_id", "week", "posteam", "defteam", "home_team", "epa", "pass", "rush", "success",
        "yards_gained", "down", "first_down", "touchdown", "sack", "qb_hit", "interception", "fumble", "tackled_for_loss",
        "fumble_forced", "pass_defense_1_player_id", "special_teams_play", "fixed_drive",
        "drive_inside20", "fixed_drive_result", "yardline_100", "drive_start_yard_line",
        "passer_player_id", "passer_player_name", "qb_dropback"])
    return p.filter(pl.col("posteam").is_not_null() & (pl.col("posteam") != "")).with_columns(
        off=pl.col("posteam"), dfn=pl.col("defteam"), is_home=pl.col("posteam") == pl.col("home_team"),
        scrim=((pl.col("pass") == 1) | (pl.col("rush") == 1)) & pl.col("epa").is_not_null(),
        havoc=((pl.col("tackled_for_loss") == 1) | (pl.col("sack") == 1) | (pl.col("interception") == 1)
               | (pl.col("fumble_forced") == 1) | pl.col("pass_defense_1_player_id").is_not_null()),
        hit=(pl.col("sack") == 1) | (pl.col("qb_hit") == 1),
        st=pl.col("special_teams_play") == 1,
        drive=pl.concat_str(["game_id", "fixed_drive"], separator="_"),
        ytg=pl.col("yardline_100"), firstd=pl.col("first_down") == 1,
        drive_td=pl.col("fixed_drive_result") == "Touchdown",
        drive_fg=pl.col("fixed_drive_result") == "Field goal",
        intc=pl.col("interception") == 1, fum=pl.col("fumble") == 1, sk=pl.col("sack") == 1,
    )


def load_cfb(path, fbs: set[str]) -> pl.DataFrame:
    """Rows where both teams are FBS."""
    p = pl.read_parquet(path, columns=[
        "game_id", "week", "pos_team", "def_pos_team", "home", "EPA", "pass", "rush", "epa_success",
        "yards_gained", "down", "distance", "sack", "int", "fumble_vec", "pass_breakup_player_name", "td_play",
        "fumble_forced_player_name", "kick_play", "punt", "id_drive", "drive_result_detailed",
        "yards_to_goal", "season_type"])
    p = p.filter(pl.col("pos_team").is_in(list(fbs)) & pl.col("def_pos_team").is_in(list(fbs)))
    return p.with_columns(
        off=pl.col("pos_team"), dfn=pl.col("def_pos_team"), is_home=pl.col("pos_team") == pl.col("home"),
        epa=pl.col("EPA"), success=pl.col("epa_success"),
        scrim=((pl.col("pass") == 1) | (pl.col("rush") == 1)) & pl.col("EPA").is_not_null(),
        havoc=((pl.col("sack") == 1) | (pl.col("int") == 1) | pl.col("pass_breakup_player_name").is_not_null()
               | pl.col("fumble_forced_player_name").is_not_null()
               | ((pl.col("rush") == 1) & (pl.col("yards_gained") < 0))),
        hit=pl.col("sack") == 1, st=(pl.col("kick_play") == 1) | (pl.col("punt") == 1),
        drive=pl.col("id_drive").cast(pl.String), ytg=pl.col("yards_to_goal"),
        firstd=((pl.col("yards_gained") >= pl.col("distance")) & (pl.col("int") != 1)) | ((pl.col("td_play") == 1) & (pl.col("int") != 1)),
        drive_td=pl.col("drive_result_detailed").str.contains("Touchdown") & ~pl.col("drive_result_detailed").str.contains("Return|Opponent"),
        drive_fg=pl.col("drive_result_detailed").str.contains("Field Goal Good"),
        intc=pl.col("int") == 1, fum=pl.col("fumble_vec") == 1, sk=pl.col("sack") == 1,
        touchdown=pl.col("td_play"),
    )


def adjusted_epa(p: pl.DataFrame, league: str, before_week: int) -> dict:
    """Ridge regression of game-level EPA/play on offense + defense + home field."""
    cfg = LEAGUES[league]
    g = (p.filter(pl.col("scrim") & (pl.col("week") < before_week))
          .group_by("game_id", "week", "off", "dfn", "is_home")
          .agg(pl.col("epa").clip(-4.5, 4.5).mean().alias("y"), pl.len().alias("n")).sort("game_id", "off"))
    teams = sorted(set(g["off"]) | set(g["dfn"]))
    ix, n, m = {t: i for i, t in enumerate(teams)}, len(teams), len(g)
    r = np.arange(m)
    X = np.zeros((m, 2 * n + 2))
    X[r, [ix[t] for t in g["off"]]] = 1
    X[r, [n + ix[t] for t in g["dfn"]]] = 1
    X[:, 2 * n] = np.where(g["is_home"].to_numpy(), 0.5, -0.5)
    X[:, 2 * n + 1] = 1
    w = g["n"].to_numpy() * 0.5 ** ((before_week - 1 - g["week"].to_numpy()) / cfg["half_life"])
    L = np.eye(2 * n + 2) * cfg["ridge"]
    L[-1, -1] = L[-2, -2] = 1e-3
    b = np.linalg.solve(X.T @ (X * w[:, None]) + L, X.T @ (w * g["y"].to_numpy()))
    return {t: {"off": float(b[i]), "def": float(b[n + i]), "net": float(b[i] - b[n + i]), "base": float(b[-1])}
            for t, i in ix.items()}


def _side(p: pl.DataFrame, key: str, league: str) -> pl.DataFrame:
    er = LEAGUES[league]["expl_rush"]
    s, ps, ru = pl.col("scrim"), pl.col("pass") == 1, pl.col("rush") == 1
    third = s & (pl.col("down") == 3)
    y = pl.col("yards_gained").cast(pl.Float64)
    ly = pl.when(y < 0).then(1.2 * y).when(y <= 4).then(y).when(y <= 10).then(4 + (y - 4) * 0.5).otherwise(7.0)
    plays = p.group_by(key).agg(
        epa=pl.col("epa").filter(s).mean(), pass_epa=pl.col("epa").filter(s & ps).mean(), rush_epa=pl.col("epa").filter(s & ru).mean(),
        success=pl.col("success").filter(s).mean(), pass_success=pl.col("success").filter(s & ps).mean(), rush_success=pl.col("success").filter(s & ru).mean(),
        expl_pass=(y >= 20).filter(s & ps).mean(), expl_rush=(y >= er).filter(s & ru).mean(),
        expl=((ps & (y >= 20)) | (ru & (y >= er))).filter(s).mean(),
        line_yards=ly.filter(s & ru).mean(), third=pl.col("firstd").filter(third).mean(),
        havoc=pl.col("havoc").filter(s).mean(), int_rate=pl.col("intc").filter(s & ps).mean(),
        fumble_rate=pl.col("fum").filter(s).mean(), sack_rate=pl.col("sk").filter(s & ps).mean(), pressure=pl.col("hit").filter(s & ps).mean(),
        st_epa=pl.col("epa").filter(pl.col("st")).mean())
    d = p.filter(pl.col("scrim")).group_by("drive", key).agg(
        start=pl.col("ytg").first(), best=pl.col("ytg").min(), td=pl.col("drive_td").any(), fg=pl.col("drive_fg").any())
    drives = d.group_by(key).agg(
        rz_td=pl.col("td").filter(pl.col("best") <= 20).mean(),
        finish=(pl.col("td") * 7 + (pl.col("fg") & ~pl.col("td")) * 3).filter(pl.col("best") <= 40).mean(),
        start_ytg=pl.col("start").mean())
    return plays.join(drives, on=key)


def team_metrics(p: pl.DataFrame, league: str) -> dict:
    off = {r["off"]: r for r in _side(p, "off", league).to_dicts()}
    dfn = {r["dfn"]: r for r in _side(p, "dfn", league).to_dicts()}
    out = {}
    for t in off:
        o, d = off[t], dfn.get(t, {})
        m = {f"off_{k}": v for k, v in o.items() if k != "off"} | {f"def_{k}": v for k, v in d.items() if k != "dfn"}
        out[t] = {k: (round(v, 4) if v is not None else None) for k, v in m.items()}
    return out


def shared_ranks(values: dict, higher_is_better: bool = True) -> dict:
    """1 is best. Equal values share the better rank (1, 2, 2, 4), so the order teams arrive in never matters."""
    first = {}
    for i, v in enumerate(sorted(values.values(), reverse=higher_is_better)):
        first.setdefault(v, i + 1)
    return {t: first[v] for t, v in values.items()}


def ranks(metrics: dict, higher_is_better: dict) -> dict:
    out = {t: {} for t in metrics}
    for k, hi in higher_is_better.items():
        for t, r in shared_ranks({t: m[k] for t, m in metrics.items() if m.get(k) is not None}, hi).items():
            out[t][k] = r
    return out


def sos(p: pl.DataFrame, adj: dict) -> dict:
    g = p.select("game_id", "off", "dfn").unique()
    acc: dict[str, list] = {}
    for r in g.to_dicts():
        if r["dfn"] in adj:
            acc.setdefault(r["off"], []).append(adj[r["dfn"]]["net"])
    s = {t: round(sum(v) / len(v), 4) for t, v in acc.items()}
    rk = shared_ranks(s)
    return {t: {"value": s[t], "rank": rk[t]} for t in s}


def qb_values(frames: list[pl.DataFrame], prior_n: float = 200, prior: float = -0.05) -> dict:
    """Shrunk EPA/dropback by passer id over the supplied seasons."""
    q = (pl.concat([f.filter(pl.col("scrim") & (pl.col("qb_dropback") == 1) & pl.col("passer_player_id").is_not_null())
                    .select("passer_player_id", "epa") for f in frames])
         .group_by("passer_player_id").agg(pl.col("epa").sum().alias("s"), pl.len().alias("n")))
    return {r["passer_player_id"]: (r["s"] + prior * prior_n) / (r["n"] + prior_n) for r in q.to_dicts()}


def qb_usage(p: pl.DataFrame) -> dict:
    q = (p.filter(pl.col("scrim") & pl.col("passer_player_id").is_not_null())
          .group_by("off", "passer_player_id", "passer_player_name").len().sort(["len", "passer_player_id"], descending=[True, False]))
    out: dict[str, list] = {}
    for r in q.to_dicts():
        out.setdefault(r["off"], []).append({"id": r["passer_player_id"], "name": r["passer_player_name"], "n": r["len"]})
    return out
