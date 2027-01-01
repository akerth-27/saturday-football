"""Build weekly_snapshot.json: one normalised record per upcoming game plus team metrics.
Everything the dashboard shows is read from this file."""
from __future__ import annotations
import csv, json, re, unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
import polars as pl
from . import ratings as R, sources as S, venues as V
from .common import ET, NFL_TABS, TEAM_TABS, implied, iso, parse_utc, quantile, shifted
from .config import nfl_kick, nfl_week
from .prob import cover, devig, solve_mu

OL, DL = {"OT", "G", "C", "OL", "OG", "T"}, {"DE", "DT", "NT", "DL", "EDGE"}
OUT = {"Out", "Injured Reserve", "Doubtful", "Physically Unable to Perform", "Suspension", "Non-Football Injury"}
CFB_ALIAS = {"miami fl": "miami", "usf": "south florida", "ul lafayette": "louisiana", "appalachian state": "app state", "umass": "massachusetts", "ucf knights": "ucf"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]", "", s.replace("-", " ")).strip()
    return CFB_ALIAS.get(s, s)


def same_team(odds_name: str, espn: dict, league: str) -> bool:
    a = norm(odds_name)
    if league == "nfl":
        return a.split()[-1] == norm(espn["full"]).split()[-1]
    return a in (norm(espn["full"]), norm(espn["location"] or ""))


def allowed(books: dict, cfg: dict) -> dict:
    return {n: b for n, b in books.items() if not cfg["book_allowlist"] or b.get("key") in cfg["book_allowlist"]}


def consensus(books: dict) -> dict:
    """Median points across the allowlisted books, in sportsbook sign (positive home_spread = home underdog)."""
    c = {"n_books": len(books)}
    for mk, k, out in (("spreads", "home_point", "home_spread"), ("totals", "point", "total")):
        v = [b[mk][k] for b in books.values() if mk in b]
        if v:
            c[out] = median(v)
    return c


def market(books: dict, m: dict, method: str) -> dict:
    """De-vigged baseline: what the market expects, as a margin, a total and a home win probability."""
    out, kn = {}, m["key_numbers"]
    sp = [(-b["spreads"]["home_point"] + m["sd_margin"] * quantile(q), solve_mu(b["spreads"]["home_point"], q, m["sd_margin"], kn)) for b in books.values() if "spreads" in b for q in [devig(b["spreads"]["home"], b["spreads"]["away"], method)]]
    to = [solve_mu(-b["totals"]["point"], devig(b["totals"]["over"], b["totals"]["under"], method), m["sd_total"]) for b in books.values() if "totals" in b]
    ml = [devig(b["h2h"]["home"], b["h2h"]["away"], method) for b in books.values() if "h2h" in b]
    if sp:
        out["market_margin"] = round(median(x for x, _ in sp), 3)  # expected margin
        out["center"] = round(median(x for _, x in sp), 3)  # where the key-number curve must sit to agree with the price
    if to: out["market_total"] = round(median(to), 3)
    if ml: out["p_home_ml"] = round(median(ml), 4)
    return out


def baseline(books: dict, cfg: dict, m: dict) -> dict:
    """A sharp book where one is quoted, market by market, and the allowlisted consensus for whatever it does not cover."""
    sharp = market({n: b for n, b in books.items() if b.get("key") in cfg["sharp_books"]}, m, cfg["devig_method"])
    return market(allowed(books, cfg), m, cfg["devig_method"]) | sharp | {"source": "sharp" if sharp else "consensus"}


MIN_DRIFT_GAMES = 8


def total_drift(gaps: list, saved: dict | None, now: datetime) -> dict:
    """How far the total model sits from the market across a slate. A slate too small to measure keeps the season's last measured value."""
    if len(gaps) >= MIN_DRIFT_GAMES:
        return {"value": round(median(gaps), 2), "games": len(gaps), "measured": iso(now)}
    return saved or {"value": 0.0, "games": 0, "measured": None}


def fair_lines(base: dict, raw_margin, raw_total, w: float) -> dict:
    """Move the market's margin and total a fraction w (1 - market_weight) toward the raw model."""
    out = base | {"raw_margin": raw_margin, "raw_total": raw_total, "weight": w}
    for k, raw in (("margin", raw_margin), ("total", raw_total)):
        mk = base.get(f"market_{k}")
        out[k] = mk + w * (raw - mk) if mk is not None and raw is not None else None
    if out["margin"] is not None:
        out["center"] += w * (raw_margin - base["market_margin"])
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in out.items()}


def candidates(books: dict, f: dict, m: dict) -> list[dict]:
    """Every side of every market at its best price. Without a model number, p and edge are None: they are never estimated."""
    out, kn, mu, tot = [], m["key_numbers"], f.get("center") if f.get("margin") is not None else None, f.get("total")
    for b, bk in books.items():
        if "spreads" in bk:
            s = bk["spreads"]
            for side, pt, px, sg in (("home", s["home_point"], s["home"], 1), ("away", -s["home_point"], s["away"], -1)):
                out.append(dict(market="spreads", side=side, point=pt, price=px, book=b, p=cover(sg * mu, pt, m["sd_margin"], kn) if mu is not None else None))
        if "h2h" in bk:
            ph = shifted(f["p_home_ml"], (f["margin"] - f["market_margin"]) / m["sd_margin"]) if mu is not None and "p_home_ml" in f else None
            for side in ("home", "away"):
                out.append(dict(market="h2h", side=side, point=None, price=bk["h2h"][side], book=b, p=None if ph is None else ph if side == "home" else 1 - ph))
        if "totals" in bk:
            t = bk["totals"]
            po = cover(tot, -t["point"], m["sd_total"]) if tot is not None else None
            for side in ("over", "under"):
                out.append(dict(market="totals", side=side, point=t["point"], price=t[side], book=b, p=None if po is None else po if side == "over" else 1 - po))
    best = {}
    for x in out:
        x["edge"] = None if x["p"] is None else round(100 * (x["p"] - implied(x["price"])), 2)
        x["p"] = None if x["p"] is None else round(x["p"], 4)
        k = (x["market"], x["side"])
        rank = lambda z: (z["edge"] is not None, z["edge"] or 0, z["point"] * (-1 if z["side"] == "over" else 1) if z["point"] is not None else 0, -implied(z["price"]))
        if k not in best or rank(x) > rank(best[k]):
            best[k] = x
    return sorted(best.values(), key=lambda x: (x["edge"] is None, -(x["edge"] or 0), x["market"], x["side"]))


RANK_HIGH = {**{f"off_{k}": True for k in ("epa", "pass_epa", "rush_epa", "success", "pass_success", "rush_success", "expl", "expl_pass", "expl_rush", "line_yards", "third", "rz_td", "finish", "st_epa")},
    **{f"off_{k}": False for k in ("havoc", "int_rate", "fumble_rate", "sack_rate", "pressure", "start_ytg")},
    **{f"def_{k}": False for k in ("epa", "pass_epa", "rush_epa", "success", "pass_success", "rush_success", "expl", "expl_pass", "expl_rush", "line_yards", "third", "rz_td", "finish")},
    **{f"def_{k}": True for k in ("havoc", "int_rate", "sack_rate", "pressure")}}


def nfl_injuries(raw: Path, inj: list[dict], teams: dict) -> dict:
    """Key players only: at least 50% of snaps over 4+ games, plus every quarterback."""
    snaps = defaultdict(list)
    for r in csv.DictReader((raw / "nfl_snaps.csv").open()):
        v = max(float(r["offense_pct"] or 0), float(r["defense_pct"] or 0))
        if v > 0:
            snaps[(r["team"], norm_player(r["player"]))].append(v)
    full = {t["full"]: k for k, t in teams.items()}
    out = defaultdict(list)
    for i in inj:
        t = full.get(i["team"])
        if not t or i["status"] == "Active":
            continue
        s = snaps.get((t, norm_player(i["player"])), [])
        share = sum(s) / len(s) if s else 0
        if (len(s) >= 4 and share >= 0.5) or i["pos"] == "QB":
            out[t].append({"player": i["player"], "pos": i["pos"], "status": i["status"], "out": i["status"] in OUT, "snap_share": round(share, 2), "games": len(s), "note": i["note"], "date": i["date"]})
    return {t: sorted(v, key=lambda x: (x["pos"] != "QB", not x["out"], -x["snap_share"])) for t, v in out.items()}


def norm_player(n: str) -> str:
    return re.sub(r" (jr|sr|ii|iii|iv)$", "", norm(n))


ROSTER = {"qb_out": 2, "head_coach_change": 2, "coordinator_change": 1, "multiple_opt_outs": 1, "backup_qb_out": 1}


def roster_score(o: dict | None) -> dict:
    """Weighted rubric from model_spec.md. A starting quarterback out is High Risk on its own."""
    if not o:
        return {"score": None, "badge": "Not checked", "flags": [], "note": "Nobody has checked this roster this week", "source": None, "unconfirmed": False, "checked": False, "qb_out": False}
    flags = [k for k in ROSTER if o.get(k)]
    s = sum(ROSTER[k] for k in flags) - (1 if o.get("head_coach_change") and o.get("internal_promotion") else 0)
    return {"score": s, "badge": "High Risk" if s >= 2 or o.get("qb_out") else "Moderate" if s == 1 else "Stable", "flags": flags, "note": o.get("note") or "No major departures found",
            "source": o.get("source"), "unconfirmed": bool(o.get("unconfirmed")), "checked": True, "qb_out": bool(o.get("qb_out"))}


ROOF_LABEL = {"outdoor": "Outdoor", "dome": "Indoor / Roof Closed", "retractable_closed": "Indoor / Roof Closed", "retractable_open": "Roof Open", "retractable_unknown": "Roof Status Unconfirmed"}


def roof_type(e: dict, lg: str, ov: dict) -> str:
    k = V.ESPN_TO_NFLVERSE.get(e["home"]["abbr"], e["home"]["abbr"])
    base = V.NFL[k][2] if lg == "nfl" and not e["neutral"] else "retractable" if e["venue"] in V.RETRACTABLE else "dome" if e["indoor"] else "open"
    if base == "retractable":
        return "retractable_" + ov.get("roofs", {}).get(e["id"], "unknown")
    return {"open": "outdoor"}.get(base, base)


def weather_risk(roof: str, w: dict | None) -> str:
    if roof in ("dome", "retractable_closed"):
        return "Indoors"
    if roof == "retractable_unknown":
        return "Roof TBD"
    if not w:
        return "N/A"
    if w["wind_mph"] >= 20 or (w.get("gust_mph") or 0) >= 35 or (w["precip_in"] or 0) >= 0.25:
        return "High"
    return "Medium" if w["wind_mph"] >= 14 or w["precip_pct"] >= 50 else "Low"


def box_score(p, game_id, home: str, away: str) -> str | None:
    """Yards and giveaways by team from the play-by-play."""
    if p is None:
        return None
    d = p.filter((pl.col("game_id").cast(pl.String) == str(game_id)) & pl.col("scrim"))
    r = {x["off"]: x for x in d.group_by("off").agg(pl.col("yards_gained").sum().alias("y"), pl.col("intc").sum().alias("i")).to_dicts()}
    return "Last game offense: " + "; ".join(f"{t} {r[t]['y']:.0f} yards, {r[t]['i']} interception{'' if r[t]['i'] == 1 else 's'} thrown" for t in (away, home)) + "." if {home, away} <= r.keys() else None


def _load(fn, *a):
    """Play-by-play, or None when the file never arrived. The game rows then read N/A."""
    return fn(*a) if Path(a[0]).exists() else None


def build(root: Path, cfg: dict, now: datetime) -> dict:
    raw, season = root / "data/raw", cfg["season_year"]
    model = json.loads((root / "config/model.json").read_text())
    ov = json.loads((root / "inputs/overrides.json").read_text())
    cache = S.Cache(raw)
    val = lambda n: (cache.read(n) or {}).get("data")
    start = parse_utc(cfg["slate_start_utc"])
    fresh = {n.stem: {"source": d["data"]["source"] if n.stem.startswith("wx_") else d["source"], "fetched_at": d["fetched_at"]} for n in sorted(raw.glob("*.json")) if n.stem != "fetch_log" for d in [json.loads(n.read_text())]}
    history_f = root / "data/line_history.json"
    history = json.loads(history_f.read_text()) if history_f.exists() else {}
    drift_f = root / "data/total_drift.json"
    drifts = json.loads(drift_f.read_text()) if drift_f.exists() else {}
    opened = val("cfbd_lines") or {}
    snap = {k: cfg[k] for k in ("run_timestamp_utc", "slate_start_utc", "slate_end_utc", "season_year", "nfl_phase", "cfb_phase", "cfb_primetime_window", "prop_mode", "preview", "game_day", "slate_label")} | {
        "freshness": fresh, "odds_credits": val("odds_credits"), "backtest": json.loads((root / "config/backtest.json").read_text()), "unmatched": [], "team_games": {}}

    for lg in ("nfl", "cfb"):
        espn, odds, m = val(f"espn_{lg}") or [], val(f"odds_{lg}") or [], model[lg]
        if lg == "nfl":
            p, prev = _load(R.load_nfl, raw / f"nfl_pbp_{season}.parquet"), _load(R.load_nfl, raw / f"nfl_pbp_{season-1}.parquet")
            qbv, qbu = R.qb_values([x for x in (prev, p) if x is not None]) if p is not None or prev is not None else {}, R.qb_usage(p) if p is not None else {}
            sched = {r["espn"]: r for r in csv.DictReader((raw / "nfl_games.csv").open()) if r["season"] == str(season)}
            fbs = None
        else:
            sch = pl.read_csv(raw / "cfb_schedule.csv", infer_schema_length=5000)
            fbs = set(sch.filter(pl.col("home_division") == "fbs")["home_team"]) | set(sch.filter(pl.col("away_division") == "fbs")["away_team"])
            p = _load(R.load_cfb, raw / f"cfb_pbp_{season}.parquet", fbs)
            sched = {str(r["game_id"]): r for r in sch.to_dicts()}
            last = defaultdict(list)
            for r in sch.to_dicts():
                for s in ("home", "away"):
                    last[r[f"{s}_team"]].append(parse_utc(r["start_date"]))
        adj, met, sos, wk = {}, {}, {}, 1
        if p is not None and len(p):
            wk = int(p["week"].max()) + 1
            adj, met = R.adjusted_epa(p, lg, wk), R.team_metrics(p, lg)
            sos = R.sos(p, adj)
            for t in met:
                met[t]["adj_net"] = adj[t]["net"]
        if lg == "cfb":  # fill holes in the play-by-play from CFBD's own season table
            for t, x in (val("cfbd_advanced") or {}).items():
                for k, v in x.items():
                    if t in met and met[t].get(k) is None:
                        met[t][k] = v
        rk = R.ranks(met, RANK_HIGH | {"adj_net": True})
        ext = {k: val(f"cfbd_{k}") or {} for k in ("sp", "fpi", "srs", "elo", "core", "resume", "teams", "cfp", "returning")} | {"fei": val("fei") or {}} if lg == "cfb" else {}
        for k in ("sp", "fpi") if lg == "cfb" else ():
            ext[k] = ext[k] or val(f"espn_{k}") or {}  # one source for the whole table, never a mix
        w = 1 - m["market_weight_postseason" if lg == "cfb" and cfg["cfb_phase"] == "postseason_bowl_cfp" else "market_weight"]
        end, us = parse_utc(cfg["slate_end_utc"][lg]), {k for k, v in TEAM_TABS.items() if v[2] == lg}
        snap[f"{lg}_through_week"] = wk - 1

        def key(e):
            return V.ESPN_TO_NFLVERSE.get(e["abbr"], e["abbr"]) if lg == "nfl" else e["location"]

        inj = nfl_injuries(raw, val("injuries_nfl") or [], {key(e[s]): e[s] for e in espn for s in ("home", "away") if s in e}) if lg == "nfl" else {}
        games = []
        for e in espn:
            t = parse_utc(e["commence"])
            if e["status"] != "pre" or t <= now or e["home"]["location"] in (None, "TBD") or cfg[f"{lg}_phase"] == "offseason":
                continue
            hk, ak = key(e["home"]), key(e["away"])
            in_slate = start <= t <= end if cfg["preview"] else now < t <= end
            is_fbs = {"home": fbs is None or hk in fbs, "away": fbs is None or ak in fbs}
            ours = bool(us & {hk, ak}) and t <= now + timedelta(hours=168)
            if not ours and not (in_slate and all(is_fbs.values())):
                continue
            near = [o for o in odds if abs(parse_utc(o["commence"]) - t) < timedelta(hours=36)]
            od = next((o for o in near if same_team(o["home"], e["home"], lg) and same_team(o["away"], e["away"], lg)), None)
            flip = False
            if not od and e["neutral"]:  # books sometimes swap the nominal home team at neutral sites
                od = next((o for o in near if same_team(o["home"], e["away"], lg) and same_team(o["away"], e["home"], lg)), None)
                flip = bool(od)
            books = {b: _flip(x) if flip else x for b, x in (od or {}).get("books", {}).items()}
            if not od:
                snap["unmatched"].append(f"{lg.upper()}: no odds for {e['away']['location']} at {e['home']['location']}")
            s = sched.get(e["id"], {})
            roof, wx = roof_type(e, lg, ov), None
            if roof in ("outdoor", "retractable_open"):
                wx = val(f"wx_{e['id']}")
            g = {"id": e["id"], "league": lg, "commence": e["commence"], "tbd": bool(e.get("tbd")), "in_slate": in_slate, "broadcast": e["broadcast"], "venue": e["venue"], "city": ", ".join(x for x in (e["city"], e["state"]) if x),
                 "neutral": e["neutral"], "home_is_fbs": is_fbs["home"], "away_is_fbs": is_fbs["away"], "books": books, "roof_type": roof, "roof": ROOF_LABEL[roof], "weather": wx, "weather_risk": weather_risk(roof, wx)}
            for sd, k in (("home", hk), ("away", ak)):
                g[sd] = {"key": k, "name": e[sd]["location"] if lg == "cfb" else e[sd]["full"], "abbr": e[sd]["abbr"], "rank": (ext.get("cfp") or {}).get(k) or e[sd]["rank"], "record": e[sd]["record"],
                         "metrics": met.get(k, {}), "ranks": rk.get(k, {}), "sos": sos.get(k)}
            home_adv, H, A = 0 if e["neutral"] else m["home"], adj.get(hk), adj.get(ak)
            margin = total = None
            if H and A:
                margin = m["epa"] * (H["net"] - A["net"]) + home_adv
                total = m["total"][0] * (H["off"] + H["def"] + A["off"] + A["def"]) + m["total"][1]
            loc = val(f"loc_{e['id']}")
            if lg == "nfl":
                g["label"], g["divisional"] = nfl_week(s), s.get("div_game") == "1"
                g["rest"] = {"home": int(s["home_rest"]), "away": int(s["away_rest"])} if s else None
                g["travel_miles"] = {"home": 0, "away": V.miles(ak, hk)} if not e["neutral"] else {sd: V.haversine(*V.NFL[k][:2], *loc) if loc else None for sd, k in (("home", hk), ("away", ak))}
                g["zones_east"] = V.zones_east(ak, hk) if not e["neutral"] else None
                g["body_clock"] = bool(g["zones_east"] and g["zones_east"] >= 2 and t.astimezone(ET).hour <= 13)
                g["injuries"], g["qb"] = {"home": inj.get(hk, []), "away": inj.get(ak, [])}, {}
                for sd, k, sign in (("home", hk, 1), ("away", ak, -1)):
                    use, forced = qbu.get(k, []), ov.get("qb", {}).get(k)
                    qid, qname = (forced["id"], forced["name"]) if forced else (s.get(f"{sd}_qb_id"), s.get(f"{sd}_qb_name"))
                    n = sum(u["n"] for u in use)
                    base = sum(qbv.get(u["id"], -0.05) * u["n"] for u in use) / n if n else 0
                    d = (qbv.get(qid, -0.05) - base) * model["qb_dropbacks"] if qid and n else 0
                    d = max(-model["max_qb_adjustment"], min(model["max_qb_adjustment"], d))
                    if margin is not None:
                        margin += sign * d; total += d
                    st = next((i for i in inj.get(k, []) if i["pos"] == "QB" and qname and norm_player(i["player"]) == norm_player(qname)), None)
                    g["qb"][sd] = {"name": qname, "season_starter": use[0]["name"] if use else None, "is_season_starter": bool(use and use[0]["id"] == qid),
                                   "dropback_share": round(next((u["n"] for u in use if u["id"] == qid), 0) / n, 2) if n else None, "adjustment_pts": round(d, 1), "status": None if forced else st["status"] if st else None, "confirmed": bool(forced), "note": (forced or {}).get("note")}
                    o = [i for i in g["injuries"][sd] if i["out"]]
                    g[sd]["ol_out"], g[sd]["dl_out"] = [i["player"] for i in o if i["pos"] in OL], [i["player"] for i in o if i["pos"] in DL]
            else:
                g["label"] = s.get("notes") or e.get("note") or f"Week {s.get('week', '?')}"
                g["playoff"], g["divisional"], g["rest"], g["travel_miles"], g["zones_east"], g["body_clock"] = "Playoff" in g["label"], False, {}, {}, None, False
                spot = loc or (None if e["neutral"] else [(ext["teams"].get(hk) or {}).get(x) for x in ("lat", "lon")])
                for sd, k in (("home", hk), ("away", ak)):
                    pr = [x for x in last[k] if x < t - timedelta(hours=12)]
                    g["rest"][sd] = (t.astimezone(ET).date() - max(pr).astimezone(ET).date()).days if pr else None
                    me = ext["teams"].get(k) or {}
                    g["travel_miles"][sd] = V.haversine(me["lat"], me["lon"], *spot) if spot and None not in spot and me.get("lat") is not None else None
                    fe, rs = ext["fei"].get(k) or {}, ext["resume"].get(k) or {}
                    g[sd]["ratings"] = {"sp": ext["sp"].get(k), "fpi": ext["fpi"].get(k), "srs": ext["srs"].get(k), "core": ext["core"].get(k), "elo": _num(ext["elo"].get(k)) or _num(s.get(f"{sd}_pregame_elo")), "returning": ext["returning"].get(k),
                                        "game_control": rs.get("game_control"), "sor_rank": rs.get("sor_rank")} | {c.lower(): fe.get(c) for c in ("FEI", "OFEI", "DFEI", "SFEI", "ELS", "GLS", "ALS", "EWD", "GWD", "AWD", "OFP", "DFP", "NFP")}
                    g[sd]["roster"] = roster_score(ov.get("roster", {}).get(k))
                a, b, parts = g["home"]["ratings"], g["away"]["ratings"], {}
                if margin is not None and a["elo"] and b["elo"]:
                    parts["epa_elo"] = margin + m["elo"] * (a["elo"] - b["elo"])
                elif margin is not None:
                    parts["epa_elo"] = (m["epa"] + 30) * (H["net"] - A["net"]) + home_adv
                for k in ("sp", "fpi", "fei", "core", "srs"):
                    if a[k] is not None and b[k] is not None:
                        parts[k] = m["bridge"][k]["points"] * (a[k] - b[k]) + home_adv
                ws = {k: m["bridge"][k]["weight"] for k in parts}
                margin = sum(parts[k] * ws[k] for k in parts) / sum(ws.values()) if parts else None
                g["model_inputs"] = {k: round(v, 1) for k, v in parts.items()}
            g["consensus"], g["_raw"] = consensus(allowed(books, cfg)), (margin, total)
            g["sharp"] = next(({"book": n} | {k: v for k, v in b.items() if k != "key"} for n, b in books.items() if b.get("key") in cfg["sharp_books"]), None)
            c, op = g["consensus"], opened.get(e["id"]) or {}
            if "home_spread" in c:
                h = history.setdefault(e["id"], {"first_seen": iso(now), "spread": c["home_spread"], "total": c.get("total")})
                o_sp, o_to, since = (op["spreadOpen"], op.get("overUnderOpen"), "open") if op.get("spreadOpen") is not None else (h["spread"], h["total"], h["first_seen"])
                g["movement"] = {"since": since, "spread": round(c["home_spread"] - o_sp, 1), "total": round(c["total"] - o_to, 1) if c.get("total") and o_to else None, "open_spread": o_sp, "open_total": o_to}
            games.append(g)
        # Scoring drifts year to year, so centre the total model on this slate: it ranks games, it does not call the whole board over or under.
        gaps = [g["_raw"][1] - g["consensus"]["total"] for g in games if g["in_slate"] and "total" in g["consensus"] and g["_raw"][1] is not None]
        drifts[f"{lg}_{season}"] = d = total_drift(gaps, drifts.get(f"{lg}_{season}"), now)
        drift = snap[f"{lg}_total_drift"] = d["value"]
        for g in games:
            rm, rt = g.pop("_raw")
            g["fair"] = fair_lines(baseline(g["books"], cfg, m), rm, rt - drift if rt is not None else None, w)
            g["bets"] = candidates(allowed(g["books"], cfg), g["fair"], m)
            g["house_bets"] = candidates({n: b for n, b in g["books"].items() if b.get("key") == cfg["my_book"]["key"]}, g["fair"], m)  # display and grading only
            g["by_book"] = {n: c[0] for n, b in allowed(g["books"], cfg).items() if (c := candidates({n: b}, g["fair"], m))}
        games.sort(key=lambda g: (g["commence"], g["id"]))
        snap[lg] = [g for g in games if g["in_slate"] and g["home_is_fbs"] and g["away_is_fbs"]]
        for u in us:
            snap["team_games"][u] = next((g for g in games if u in (g["home"]["key"], g["away"]["key"]) and parse_utc(g["commence"]) <= now + timedelta(hours=168)), None)
        if lg == "nfl":
            tv = {e["id"]: e["broadcast"] for e in espn}
            snap["nfl_schedules"] = {k: sorted(({"commence": iso(nfl_kick(r)), "week": r["week"], "home": r["home_team"], "away": r["away_team"], "home_score": r["home_score"], "away_score": r["away_score"], "broadcast": tv.get(r["espn"]),
                                        "box": box_score(p, r["game_id"], r["home_team"], r["away_team"]) if r["home_score"] else None} for r in sched.values() if k in (r["home_team"], r["away_team"])), key=lambda r: r["commence"]) for k in NFL_TABS}
            snap["nfl_props"], snap["players"] = {k: val(f"props_{k.lower()}") for k in NFL_TABS}, _players(raw, p)
        else:
            snap["osu_games"], snap["osu_props"] = val("espn_osu") or [], val("props_osu")
            done = [x for x in snap["osu_games"] if x["status"] == "post"]
            if done:
                x = max(done, key=lambda x: x["commence"])
                snap["osu_box"] = box_score(p, x["id"], x["home"]["location"], x["away"]["location"])
            O = "Ohio State"
            snap["osu_metrics"] = {"metrics": met.get(O), "ranks": rk.get(O), "sos": sos.get(O), "teams": len(adj), "ratings": {k: (ext[k].get(O) if k != "fei" else (ext[k].get(O) or {}).get("FEI")) for k in ("sp", "fei", "fpi")}}
    snap["osu_status"] = ov.get("ohio_state") or {}
    pub = raw / "fetch_log.json"
    snap["fetch_log"] = json.loads(pub.read_text()) if pub.exists() else {}
    history_f.write_text(json.dumps(history, indent=1))
    drift_f.write_text(json.dumps({k: v for k, v in drifts.items() if v["measured"]}, indent=1) + "\n")
    return snap


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _flip(b: dict) -> dict:
    o = dict(b)  # keeps the book key
    if "h2h" in b:
        o["h2h"] = {"home": b["h2h"]["away"], "away": b["h2h"]["home"]}
    if "spreads" in b:
        o["spreads"] = {"home_point": -b["spreads"]["home_point"], "home": b["spreads"]["away"], "away": b["spreads"]["home"]}
    return o


def _players(raw: Path, p) -> dict:
    """Per-game yardage for every player, plus how each defense does by yardage type."""
    if p is None or not (raw / "nfl_players.csv").exists():
        return {"players": {}, "def_factor": {}}
    d = pl.read_csv(raw / "nfl_players.csv", infer_schema_length=20000).filter(pl.col("season_type") == "REG")
    c = {"pass": "passing_yards", "rush": "rushing_yards", "rec": "receiving_yards"}
    allowed = d.group_by("opponent_team", "week").agg(*[pl.col(v).sum().alias(k) for k, v in c.items()]).group_by("opponent_team").agg(*[pl.col(k).mean() for k in c])
    lg = {k: allowed[k].mean() for k in c}
    pl_ = {}
    for r in d.filter((pl.col("attempts") > 0) | (pl.col("carries") > 0) | (pl.col("targets") > 0)).sort("week").to_dicts():
        x = pl_.setdefault(norm_player(r["player_display_name"]), {"name": r["player_display_name"], "team": r["team"], "pos": r["position"], "games": []})
        x["team"] = r["team"]
        x["games"].append({"week": r["week"], "pass": r["passing_yards"], "rush": r["rushing_yards"], "rec": r["receiving_yards"], "att": r["attempts"], "tgt_share": r["target_share"], "td": (r["rushing_tds"] or 0) + (r["receiving_tds"] or 0)})
    return {"players": pl_, "def_factor": {r["opponent_team"]: {k: round(r[k] / lg[k], 3) for k in c} for r in allowed.to_dicts()}}


def fetch_weather(root: Path, cfg: dict, now: datetime, log: dict):
    """Kickoff forecasts at the game's own venue, outdoor games only. Runs after the schedule is cached."""
    cache = S.Cache(root / "data/raw")
    ov = json.loads((root / "inputs/overrides.json").read_text())
    for lg in ("nfl", "cfb"):
        last = max(parse_utc(cfg["slate_end_utc"][lg]), now + timedelta(hours=168))
        for e in (cache.read(f"espn_{lg}") or {}).get("data", []):
            if e["status"] != "pre" or not now < parse_utc(e["commence"]) <= last:
                continue
            k = V.ESPN_TO_NFLVERSE.get(e["home"]["abbr"], e["home"]["abbr"])
            if lg == "nfl" and not e["neutral"]:
                loc = V.NFL[k][:2]
            else:
                f = cache.read(f"loc_{e['id']}")  # a stadium does not move, so one lookup is enough
                if not f and e["city"]:
                    cache.fetch(f"loc_{e['id']}", "Open-Meteo geocoding", lambda e=e: S.geocode(e["city"], e["state"], e.get("country")))
                    f = cache.read(f"loc_{e['id']}")
                loc = f and f["data"]
            if roof_type(e, lg, ov) in ("outdoor", "retractable_open") and loc:
                cache.fetch(f"wx_{e['id']}", "Kickoff forecast", lambda loc=loc, e=e: S.forecast(*loc, e["commence"]))
    log |= cache.log
