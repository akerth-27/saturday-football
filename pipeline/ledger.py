"""history_ledger.json: every published pick, its result, its units and its closing line value."""
from __future__ import annotations
import csv, json, math
from pathlib import Path
from .common import TEAM_TABS, decimal, parse_utc
from .config import TEAMS
from .prob import cover, devig, solve_mu


def load(f: Path) -> dict:
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"schema_version": "2.0", "picks": []}


def _leg(x: dict) -> dict:
    return {k: x.get(k) for k in ("game_id", "commence", "matchup", "pick", "market", "side", "point", "price", "book")} | {"result": None, "closing_point": None, "closing_price": None, "clv_pct": None}


def graded(c: dict, record: str) -> dict:
    """The numbers a pick is graded at: my_book's, as shown on the page. When it had no line, or with record "best", the best price that the pick was chosen at."""
    old = lambda x: x | x["basis"] if "basis" in x else x
    missing = any(x["price"] is None for x in c["legs"]) if "legs" in c else c["price"] is None
    if record == "best" or missing and "sgp_label" not in c:
        return old(c) | ({"legs": [old(x) for x in c["legs"]]} if "legs" in c else {})
    return c


def entries(d: dict, record: str = "my_book") -> list[dict]:
    """One entry per published card. Same-game parlays are kept for the record but carry no price, so they never count in units."""
    out, m = [], d["meta"]
    for tab, lg, cards in [("nfl", "nfl", d["nfl"]["cards"]), ("cfb", "cfb", d["cfb"]["cards"])] + [(k, lg, d[k].get("bets") or []) for k, _, lg in TEAM_TABS.values()]:
        for i, c in enumerate(cards):
            if c.get("empty"):
                continue
            c = graded(c, record)
            sgp, legs = "sgp_label" in c, c.get("legs")
            e = {"id": f"{m['edition_date']}:{tab}:{i + 1}", "edition_date": m["edition_date"], "season_year": m["season_year"], "league": lg, "tab": tab, "card": c["kind"], "pick": c["pick_label"], "published_at_utc": m["run_timestamp_utc"],
                 "matchup": c.get("matchup") or d[tab]["header"]["matchup"], "price": None if sgp else c["combined"]["american"] if legs else c["price"], "model_edge_pct": None if sgp or isinstance(c["model_edge_pct"], str) else c["model_edge_pct"],
                 "legs": [_leg(x | ({"game_id": d[tab]["game_id"], "commence": d[tab]["commence"], "matchup": d[tab]["header"]["matchup"]} if sgp else {})) for x in legs] if legs else [_leg(c | {"pick": c["pick_label"]})],
                 "stake_units": 0 if sgp else 1, "status": "unpriced" if sgp else "open", "result": None, "units": None, "clv_pct": None, "settled_at_utc": None}
            out.append(e)
    return out


def publish(led: dict, d: dict, record: str = "my_book"):
    """A rerun of the same edition replaces its unsettled picks and leaves settled ones alone.
    Each game counts once: a game-day edition adds only the bets of the teams that play that day, and any edition skips a team game that an earlier edition recorded."""
    date, tabs = d["meta"]["edition_date"], {v[0] for v in TEAM_TABS.values()}
    today = d["meta"].get("game_day")
    counts = {t["tab"] for t in TEAMS if t["short"] in today} if today else tabs | {"nfl", "cfb"}
    done = {(e["tab"], x["game_id"]) for e in led["picks"] if e["edition_date"] != date and e["tab"] in tabs for x in e["legs"]}
    settled = {e["id"] for e in led["picks"] if e["status"] == "settled"}
    new = [e for e in entries(d, record) if e["id"] not in settled and e["tab"] in counts and not any((e["tab"], x["game_id"]) in done for x in e["legs"])]
    led["picks"] = [e for e in led["picks"] if e["edition_date"] != date or e["id"] in settled] + new


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def finals(root: Path, season: int, model: dict) -> dict:
    """{ESPN game id: score and closing line}. nflverse spread_line is positive for a home favourite, so its sign is flipped here."""
    raw, out = root / "data/raw", {}
    if (raw / "nfl_games.csv").exists():
        for r in csv.DictReader((raw / "nfl_games.csv").open(encoding="utf-8")):
            if r["season"] == str(season) and r["home_score"] not in ("", None):
                sp, i = _num(r["spread_line"]), lambda k: int(_num(r[k])) if _num(r[k]) else None
                out[r["espn"]] = {"lg": "nfl", "home": int(r["home_score"]), "away": int(r["away_score"]), "spread": None if sp is None else -sp, "total": _num(r["total_line"]), "sp": (i("home_spread_odds"), i("away_spread_odds")), "to": (i("over_odds"), i("under_odds")), "ml": (i("home_moneyline"), i("away_moneyline"))}
    f = raw / "cfbd_lines.json"
    lines = json.loads(f.read_text())["data"] if f.exists() else {}
    if (raw / "cfb_schedule.csv").exists():
        for r in csv.DictReader((raw / "cfb_schedule.csv").open(encoding="utf-8")):
            if _num(r["home_points"]) is not None and r["completed"].upper() == "TRUE":
                x = lines.get(r["game_id"].strip(), {})
                out[r["game_id"].strip()] = {"lg": "cfb", "home": int(float(r["home_points"])), "away": int(float(r["away_points"])), "spread": x.get("spread"), "total": x.get("overUnder"), "sp": (None, None), "to": (None, None), "ml": (x.get("homeMoneyline"), x.get("awayMoneyline"))}
    return out


def grade(leg: dict, g: dict) -> str:
    if leg["market"] == "totals":
        d = (g["home"] + g["away"] - leg["point"]) * (1 if leg["side"] == "over" else -1)
    else:
        d = (g["home"] - g["away"]) * (1 if leg["side"] == "home" else -1) + (leg["point"] or 0)
    return "W" if d > 0 else "L" if d < 0 else "P"


def close(leg: dict, g: dict, m: dict) -> dict:
    """Closing line value: the expected return of our price if the closing no-vig line is the truth."""
    fair = lambda pr: devig(*pr) if None not in pr else 0.5  # a line with no posted price is taken as even
    p = pt = px = None
    if leg["market"] == "h2h" and None not in g["ml"]:
        q = devig(*g["ml"]); p, px = (q, g["ml"][0]) if leg["side"] == "home" else (1 - q, g["ml"][1])
    elif leg["market"] == "spreads" and g["spread"] is not None:
        mu, sg = solve_mu(g["spread"], fair(g["sp"]), m["sd_margin"], m["key_numbers"]), 1 if leg["side"] == "home" else -1
        p, pt, px = cover(sg * mu, leg["point"], m["sd_margin"], m["key_numbers"]), sg * g["spread"], g["sp"][0 if sg == 1 else 1]
    elif leg["market"] == "totals" and g["total"] is not None:
        po = cover(solve_mu(-g["total"], fair(g["to"]), m["sd_total"]), -leg["point"], m["sd_total"])
        p, pt, px = po if leg["side"] == "over" else 1 - po, g["total"], g["to"][0 if leg["side"] == "over" else 1]
    return {"closing_point": pt, "closing_price": px, "clv_pct": None if p is None else round(100 * (p * decimal(leg["price"]) - 1), 2)}


def settle(led: dict, root: Path, season: int, now: str):
    model = json.loads((root / "config/model.json").read_text())
    fin = finals(root, season, model)
    for e in led["picks"]:
        if e["status"] != "open":
            continue
        for x in e["legs"]:
            g = fin.get(str(x["game_id"]))
            if g and x["result"] is None:
                x |= {"result": grade(x, g)} | close(x, g, model[g["lg"]])
        rs = [x["result"] for x in e["legs"]]
        if None in rs:
            if all((parse_utc(now) - parse_utc(x["commence"])).days >= 10 for x in e["legs"] if x["result"] is None):
                e |= {"status": "void", "settled_at_utc": now}  # never played or never reported
            continue
        won = math.prod(decimal(x["price"]) for x in e["legs"] if x["result"] == "W")  # a pushed leg drops out of a parlay
        r = "L" if "L" in rs else "W" if "W" in rs else "P"
        cl = [x["clv_pct"] for x in e["legs"] if x["clv_pct"] is not None]
        e |= {"status": "settled", "result": r, "units": -1.0 if r == "L" else 0.0 if r == "P" else round(won - 1, 2), "clv_pct": round(sum(cl) / len(cl), 2) if cl else None, "settled_at_utc": now}


def _sum(v: list[dict]) -> dict:
    cl, n = [e["clv_pct"] for e in v if e["clv_pct"] is not None], lambda r: sum(e["result"] == r for e in v)
    return {"w": n("W"), "l": n("L"), "p": n("P"), "units": round(sum(e["units"] for e in v), 2), "clv": round(sum(cl) / len(cl), 2) if cl else None}


def scorecard(led: dict, season: int) -> dict:
    done = [e for e in led["picks"] if e["season_year"] == season and e["status"] == "settled"]
    waiting = sum(e["season_year"] == season and e["status"] == "open" for e in led["picks"])
    out = {}
    for k in ("nfl", "cfb", "total"):
        v = [e for e in done if k in ("total", e["league"])]
        note = "" if v else f"{waiting} picks are waiting on results." if waiting else "Season tracking starts with the first published edition."
        out[k] = {"graded": len(v), "note": note} | _sum(v)
        if k != "total":
            out[k] |= {"by_card": [{"card": c} | _sum([e for e in v if e["card"] == c]) for c in dict.fromkeys(e["card"] for e in v)],
                       "recent": [{"date": e["edition_date"], "card": e["card"], "pick": e["pick"], "result": e["result"], "units": e["units"]} for e in sorted(v, key=lambda e: e["edition_date"], reverse=True)[:8]]}
    return out


def save(led: dict, f: Path):
    f.write_text(json.dumps(led, indent=1, ensure_ascii=False), encoding="utf-8")
