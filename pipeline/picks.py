"""Turn the snapshot into the required cards. Every number comes from the snapshot."""
from __future__ import annotations
import math
from datetime import timedelta
from itertools import combinations, product
from .common import ET, NFL_TABS, TEAM_TABS, cdf, decimal, et_label, fmt_odds, fmt_pt, implied, parlay, parse_utc
from .snapshot import norm_player, same_team

SGP = "SGP — Verify live book quote & eligibility"
THIN = "Caution — Thin Slate Fallback"
PAIRS = [  # offense key, defense key, label, kind
    ("off_success", "def_success", "success rate", "pct"), ("off_pass_epa", "def_pass_epa", "EPA per pass", "epa"), ("off_rush_epa", "def_rush_epa", "EPA per rush", "epa"),
    ("off_third", "def_third", "third-down conversion rate", "pct"), ("off_rz_td", "def_rz_td", "red-zone TD rate", "pct"), ("off_line_yards", "def_line_yards", "line yards per carry", "num"),
    ("off_finish", "def_finish", "points per trip inside the 40", "num"), ("off_expl", "def_expl", "explosive-play rate", "pct"), ("off_pressure", "def_pressure", "pressure (sack + QB hit) rate", "pct"),
    ("off_havoc", "def_havoc", "havoc rate", "pct")]
CFB_FIRST = {"line yards per carry": 12, "havoc rate": 12, "points per trip inside the 40": 12, "success rate": 6}
SKIP_CFB = {"pressure (sack + QB hit) rate"}  # CFB play-by-play has sacks but no QB hits


def f(v, kind):
    return "N/A" if v is None else f"{100 * v:.1f}%" if kind == "pct" else f"{v:+.3f}" if kind == "epa" else f"{v:.2f}"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def short(t, lg):
    return t["name"].split()[-1] if lg == "nfl" else t["name"]


def matchup(g):
    n = lambda t: (f"#{t['rank']} " if t.get("rank") else "") + t["name"]
    return f"{n(g['away'])} {'vs.' if g['neutral'] else 'at'} {n(g['home'])}"


def label(g, b):
    if b["market"] == "totals":
        return f"{b['side'].title()} {b['point']:g}"
    t = short(g[b["side"]], g["league"])
    return f"{t} {fmt_pt(b['point'])}" if b["market"] == "spreads" else f"{t} ML"


def line(b):
    return f"{fmt_pt(b['point']) if b['market'] == 'spreads' else (b['side'][0].upper() + ' ' + format(b['point'], 'g')) if b['market'] == 'totals' else 'ML'} ({fmt_odds(b['price'])})"


def book_line(b, x, g):
    """One book's (or the consensus') number for the same side as pick x."""
    if x["market"] == "spreads":
        return fmt_pt(b["home_point"] * (1 if x["side"] == "home" else -1) + 0)
    return f"{b['point']:g}" if x["market"] == "totals" else fmt_odds(b[x["side"]])


def quote(g, b, cfg, rows=()):
    """The same pick at Adam's sportsbook, or None when that book has no line for it. Used only for display and grading: no pick is chosen, ranked or left out because of it."""
    if b["market"] in ("spreads", "h2h", "totals"):
        x = next((x for x in g.get("house_bets", []) if (x["market"], x["side"]) == (b["market"], b["side"])), None)
        return x and {k: x[k] for k in ("point", "price", "p", "edge")} | {"pick": label(g, x), "line": line(x), "confidence": confidence(g, x)}
    ours = [x for x in rows if x["book"] == cfg["my_book"]["name"] and (x["market"], x["side"], x["who"]) == (b["market"], b["side"], b["who"])]
    x = min(ours, key=lambda x: abs((x["point"] or 0) - (b["point"] or 0)), default=None)
    if not x or (b["market"].startswith("alternate_") and x["point"] != b["point"]):
        return None
    return {"point": x["point"], "price": x["price"], "p": None, "edge": None, "was": b["point"]}


def sharp_line(g, x):
    s = g.get("sharp")
    return f"{book_line(s[x['market']], x, g)} ({s['book']})" if s and x["market"] in s else None


def consensus_line(g, x):
    c = g["consensus"]
    if c["n_books"] < 2:
        return "N/A (one book in feed)"
    n = f" (median of {c['n_books']} books)"
    if x["market"] == "spreads":
        return fmt_pt(c["home_spread"] * (1 if x["side"] == "home" else -1) + 0) + n
    if x["market"] == "totals":
        return f"{c['total']:g}{n}"
    p = g["fair"].get("p_home_ml")
    return "N/A" if p is None else f"{100 * (p if x['side'] == 'home' else 1 - p):.1f}% no-vig"


def advantages(g, side):
    """Unit-v-unit comparisons from `side`'s point of view, best first. Ranks: 1st is always the best unit."""
    lg, o = g["league"], "away" if side == "home" else "home"
    S, O, out = g[side], g[o], []
    ns, no = short(S, lg), short(O, lg)
    for ok, dk, lab, kind in PAIRS:
        if lg == "cfb" and lab in SKIP_CFB:
            continue
        rs, ro, rds, rdo = S["ranks"].get(ok), O["ranks"].get(ok), S["ranks"].get(dk), O["ranks"].get(dk)
        bonus = CFB_FIRST.get(lab, 0) if lg == "cfb" else 0
        lab2 = lab[0].upper() + lab[1:] if not lab.startswith("EPA") else lab
        for gap, unit, me, them in ((rdo - rs if rs and rdo else None, "offense", (S, ok, rs), (O, dk, rdo)), (ro - rds if ro and rds else None, "defense", (S, dk, rds), (O, ok, ro))):
            if gap is None:
                continue
            other = "defense" if unit == "offense" else "offense"
            out.append({"gap": gap + bonus, "lab": lab, "text": f"{lab2}: {ns} {unit} {f(me[0]['metrics'][me[1]], kind)} ({ordinal(me[2])}) vs. {no} {other} {f(them[0]['metrics'][them[1]], kind)} ({ordinal(them[2])})",
                        "us": ns, "them": no, "unit": unit, "other": other, "ours": f"{f(me[0]['metrics'][me[1]], kind)}, {ordinal(me[2])}", "theirs": f"{f(them[0]['metrics'][them[1]], kind)}, {ordinal(them[2])}"})
    return sorted(out, key=lambda x: (-x["gap"], x["text"]))


def supporting(g, b):
    lg = g["league"]
    if b["market"] == "totals":
        lo = b["side"] == "under"
        out = [f"Model total {g['fair']['raw_total']:.1f} against a market total of {g['consensus']['total']:g}"] if g["fair"].get("raw_total") is not None else []
        rows = []
        for s, o in (("home", "away"), ("away", "home")):
            for ok, dk, lab, kind in PAIRS[:7]:
                a, d = g[s]["ranks"].get(ok), g[o]["ranks"].get(dk)
                if a and d:
                    rows.append(((a - d) if lo else (d - a), s, f"{lab[0].upper() + lab[1:]}: {short(g[s], lg)} offense {f(g[s]['metrics'][ok], kind)} ({ordinal(a)}) vs. {short(g[o], lg)} defense {f(g[o]['metrics'][dk], kind)} ({ordinal(d)})"))
        for s in ("home", "away"):
            r = max((x for x in rows if x[1] == s), default=None)
            if r:
                out.append(r[2])
        return (out + ["N/A"] * 3)[:3]
    out, seen = [], set()
    if lg == "cfb":
        r1, r2 = g[b["side"]].get("ratings", {}), g["away" if b["side"] == "home" else "home"].get("ratings", {})
        for k, n in (("sp", "SP+"), ("fei", "FEI"), ("fpi", "FPI"), ("elo", "Elo")):
            if r1.get(k) is not None and r2.get(k) is not None and r1[k] > r2[k]:
                out.append(f"{n}: {short(g[b['side']], lg)} {r1[k]:g}, opponent {r2[k]:g}")
                break
    for a in advantages(g, b["side"]):
        if a["lab"] not in seen and len(out) < 3:
            seen.add(a["lab"]); out.append(a["text"])
    return (out + ["N/A"] * 3)[:3]


def risk(g, b):
    lg = g["league"]
    if b["market"] == "totals":
        w = g.get("weather")
        r = f"One short field or defensive score can break a total this {'high' if b['side'] == 'under' else 'low'}, and the model's totals have no proven record against the closing line."
        return f"Wind near {w['wind_mph']} mph could cap scoring." if b["side"] == "over" and w and w["wind_mph"] >= 14 else r
    s, o = b["side"], "away" if b["side"] == "home" else "home"
    q = g.get("qb", {}).get(s)
    if q and q.get("status"):
        return f"{q['name']} is listed as {q['status'].lower()}, and this side is hard to back without {q['name'].split()[-1]}."
    if q and not q["is_season_starter"]:
        return f"{q['name']} has not been the main quarterback this season, so the team's season numbers may flatter this offense."
    if lg == "cfb" and not g[s]["roster"]["checked"]:
        return f"Nobody has checked the {g[s]['name']} roster this week."
    if lg == "cfb" and g[s]["roster"]["score"]:
        return f"{g[s]['name']} roster: {g[s]['roster']['note'].rstrip('.')}."
    adv = advantages(g, o)
    if not adv:
        return "There are no efficiency numbers for this opponent, so this pick leans on the market price alone."
    a = adv[0]
    return f"{a['us']} {a['unit']} has the edge in {a['lab']} ({a['ours']}, against {a['theirs']})" + (", and division games run closer than the numbers." if g.get("divisional") else ".")


def pulse(notes, g, cfg):
    """One allowlisted reasoning note. The show's own pick is never repeated."""
    shows, lg = cfg["podcasts"][g["league"]], g["league"]
    allow = set(shows) | set(cfg["reporters"][lg])
    names = {x.lower() for t in ("home", "away") for x in (g[t]["name"], g[t]["name"].split()[-1] if lg == "nfl" else g[t]["name"])}
    now = parse_utc(cfg["run_timestamp_utc"])
    for n in notes.get("notes", []):
        if n["show"] in allow and any(x in n["game"].lower() for x in names) and timedelta(0) <= now - parse_utc(n["published_at_utc"]) <= timedelta(days=cfg["podcast_max_age_days"]):
            return f"{n['show']}: {n['key_stat_or_injury']}"
    ok = any(str(notes.get("feeds", {}).get(x, "")).startswith("ok") for x in shows)
    return "None noted (no mention in past 6d)" if ok else "None noted (feed unavailable)"


def stability(g):
    """1.0 = steady spot. Lower for divisional games, line-injury clusters, weather and unsettled quarterbacks."""
    s = 1.0
    if g.get("divisional"): s *= 0.85
    if g["weather_risk"] == "High": s *= 0.7
    if g["league"] == "nfl":
        for sd in ("home", "away"):
            if len(g[sd]["ol_out"]) + len(g[sd]["dl_out"]) >= 3: s *= 0.85
            q = g["qb"][sd]
            if q["status"]: s *= 0.7
            elif not q["is_season_starter"]: s *= 0.85
    return s


def backed_stability(g, b):
    s = stability(g)
    if g["league"] == "cfb":
        t = [g[b["side"]]] if b["side"] in ("home", "away") else [g["home"], g["away"]]
        s *= min({0: 1.0, 1: 0.85, None: 0.85}.get(x["roster"]["score"], 0.5) for x in t)
    return s


def heuristic(g, b):
    """Fallback order when there is no model probability: average rank gap for the side, zero for totals."""
    if b["side"] not in ("home", "away"):
        return 0.0
    v = [x["gap"] for x in advantages(g, b["side"])][:4]
    return sum(v) / len(v) if v else 0.0


def value(g, b):
    """Ranking score. Any modelled bet outranks every unmodelled one."""
    if b["edge"] is None:
        return -1000 + heuristic(g, b)
    return b["edge"] * backed_stability(g, b) if b["edge"] > 0 else b["edge"]


def confidence(g, b):
    v = value(g, b)
    return "High" if v >= 4 else "Med" if v >= 1.5 else "Low"


def rosters(g, b):
    """(backed team, opponent). A total backs both teams, so the shakier roster counts as backed."""
    if b["side"] in ("home", "away"):
        return g[b["side"]]["roster"], g["away" if b["side"] == "home" else "home"]["roster"]
    r = sorted((g["home"]["roster"], g["away"]["roster"]), key=lambda r: -(1 if r["score"] is None else r["score"]))
    return r[0], r[1]


def roster_note(g, b):
    t = " ".join(f"{g[s]['name']}: {g[s]['roster']['note'].rstrip('.')}{' (Unconfirmed)' if g[s]['roster']['unconfirmed'] and 'nconfirmed' not in g[s]['roster']['note'] else ''}." for s in ("away", "home"))
    if b["side"] in ("home", "away") and rosters(g, b)[1]["badge"] == "High Risk":
        mv = g.get("movement")
        if mv and mv["spread"]:
            toward = (mv["spread"] < 0) == (b["side"] == "home")
            t += f" The spread has already moved {abs(mv['spread']):g} points {'toward' if toward else 'away from'} this pick."
        else:
            t += " The spread has not moved since we began tracking it, so the absences may have been priced in earlier."
    return t


def tag_edge(e):
    return ["Qualitative Lean"] if e is None else ["Low-Edge Lean"] if round(e, 1) <= 0 else []


def venue_type(g, b):
    return "Neutral" if g["neutral"] else "Road" if b["side"] == "away" else "Home"


def card(kind, g, b, notes, cfg, extra=None):
    lg, sh, co = g["league"], sharp_line(g, b), consensus_line(g, b)
    c = {"kind": kind, "game_id": g["id"], "commence": g["commence"], "pick_label": label(g, b), "matchup": matchup(g), "kickoff_et": et_label(g["commence"]), "broadcast": g["broadcast"] or "N/A",
         "line": line(b), "book": b["book"], "mine": quote(g, b, cfg), "sharp_line": sh, "consensus_line": co, "model_edge_pct": "N/A" if b["edge"] is None else b["edge"], "win_prob": b["p"], "supporting_metrics": supporting(g, b),
         "analyst_pulse": pulse(notes, g, cfg), "biggest_risk": risk(g, b), "market": b["market"], "side": b["side"], "point": b["point"], "price": b["price"], "confidence": confidence(g, b), "tags": tag_edge(b["edge"])}
    if lg == "nfl":
        c["sharp_or_consensus_line"] = sh or co
    else:
        me, opp = rosters(g, b)
        c |= {"bowl_or_week_label": g["label"], "venue_type": venue_type(g, b), "roster_stability_badge": me["badge"], "backed_stability": me["badge"], "opp_stability": opp["badge"], "roster_note": roster_note(g, b)}
    return c | (extra or {})


def na_card(kind, why, lg, pick="No qualifying play"):
    c = {k: "N/A" for k in ("matchup", "kickoff_et", "broadcast", "line", "book", "consensus_line", "model_edge_pct")}
    c |= {"kind": kind, "pick_label": pick, "sharp_line": None, "supporting_metrics": ["N/A"] * 3, "analyst_pulse": "N/A", "biggest_risk": why, "tags": [], "confidence": "Low", "empty": True}
    return c | ({"bowl_or_week_label": "N/A", "venue_type": "N/A", "roster_stability_badge": "N/A", "backed_stability": "N/A", "opp_stability": None, "roster_note": "N/A"} if lg == "cfb" else {"sharp_or_consensus_line": "N/A"})


def is_team(g, k):
    return k in (g["home"]["key"], g["away"]["key"])


def straight(b):
    return b["price"] >= -200


def lock_plays(games, ok=lambda g, b: True):
    """Straight bets that should at least be likelier than not (when there is a probability), best first."""
    v = [(value(g, b), g, b) for g in games for b in g["bets"] if straight(b) and (b["p"] is None or b["p"] >= 0.5) and ok(g, b)]
    return sorted(v, key=lambda x: (-x[0], x[1]["id"]))


def dog_options(pool):
    out = []
    for g, side in pool:
        bs = {b["market"]: b for b in g["bets"] if b["side"] == side}
        if "spreads" in bs and bs["spreads"]["point"] >= 0.5:
            r = g.get("rest") or {}
            bump = 0.2 * max(-3, min(3, (r.get(side) or 0) - (r.get("away" if side == "home" else "home") or 0))) if g["league"] == "nfl" else 0
            out.append((value(g, bs["spreads"]) + bump, g, bs))
    return sorted(out, key=lambda x: (-x[0], x[1]["id"]))


def outright_options(pool):
    """Betting underdogs to win outright, ranked on the moneyline: at least half a point in the market's median spread, at a plus price."""
    out = []
    for g, side in pool:
        ml = next((b for b in g["bets"] if (b["market"], b["side"]) == ("h2h", side)), None)
        if ml and ml["price"] >= 100 and (g["consensus"].get("home_spread") or 0) * (1 if side == "home" else -1) >= 0.5:
            out.append((value(g, ml), g, ml))
    return sorted(out, key=lambda x: (-x[0], x[1]["id"]))


def lock_and_dog(plays, dogs):
    """Two different games. If the lock would take the only underdog, the lock moves to its next choice."""
    lock = plays[0] if plays else None
    if lock and dogs and all(d[1]["id"] == lock[1]["id"] for d in dogs):
        lock = next((x for x in plays if x[1]["id"] != dogs[0][1]["id"]), lock)
    dog = next((d for d in dogs if not lock or d[1]["id"] != lock[1]["id"]), None)
    return lock, dog


def dog_card(kind, dog, notes, cfg, lg, why):
    if not dog:
        return na_card(kind, why, lg)
    _, g, bs = dog
    ml = bs.get("h2h")
    return card(kind, g, bs["spreads"], notes, cfg, {"pick_label": f"{label(g, bs['spreads'])} / {fmt_odds(ml and ml['price'])} ML", "ml_price": ml and ml["price"], "ml_book": ml and ml["book"], "mine_ml": quote(g, ml, cfg) if ml else None})


def outright_card(kind, dog, notes, cfg, why):
    """An underdog to win outright. The spread at our sportsbook is shown beside it, for context only."""
    if not dog:
        return na_card(kind, why, "cfb")
    _, g, ml = dog
    q = quote(g, {"market": "spreads", "side": ml["side"]}, cfg)
    return card(kind, g, ml, notes, cfg, {"spread_line": q["line"] if q else "N/A"})


def best_parlay(pool, sizes, lo, hi, used):
    """Highest expected return per unit from independent games, using the fewest games already on other cards."""
    pool, best = sorted(pool, key=lambda x: (x[0]["id"] in used, -value(*x)))[:18], None
    for n in sizes:
        for cb in combinations(pool, n):
            if len({g["id"] for g, _ in cb}) != n:
                continue
            d = math.prod(decimal(b["price"]) for _, b in cb)
            if not lo < d <= hi or sum(b["side"] == "under" and g["weather_risk"] in ("Medium", "High") for g, b in cb) > 1:
                continue
            ps = [b["p"] for _, b in cb]
            k = (-sum(g["id"] in used for g, _ in cb), math.prod(ps) * d if None not in ps else 0, sum(value(*x) for x in cb), -d)
            if best is None or k > best[0]:
                best = (k, cb)
    return best and sorted(best[1], key=lambda x: (x[0]["commence"], x[0]["id"]))


def parlay_card(kind, cb, used, cfg, lg, tags=()):
    px, ps = parlay([b["price"] for _, b in cb]), [b["p"] for _, b in cb]
    joint = math.prod(ps) if None not in ps else None
    edge = None if joint is None else round(100 * (joint - px["implied"]), 2)
    legs = [{"game_id": g["id"], "commence": g["commence"], "matchup": matchup(g), "kickoff_et": et_label(g["commence"]), "broadcast": g["broadcast"] or "N/A", "pick": label(g, b), "market": b["market"], "side": b["side"], "point": b["point"], "price": b["price"], "book": b["book"], "mine": quote(g, b, cfg),
             "edge": "N/A" if b["edge"] is None else b["edge"], "p": b["p"], "why": supporting(g, b)[0], "badge": rosters(g, b)[0]["badge"] if lg == "cfb" else None, "also_featured": g["id"] in used} for g, b in cb]
    weak = min(cb, key=lambda x: x[1]["p"] or 0)
    c = {"kind": kind, "pick_label": f"{len(cb)}-leg parlay, {fmt_odds(px['american'])}", "matchup": ", ".join(x["pick"] for x in legs), "kickoff_et": f"{legs[0]['kickoff_et']} to {legs[-1]['kickoff_et']}", "commence": legs[0]["commence"],
         "broadcast": ", ".join(dict.fromkeys(x["broadcast"] for x in legs)), "line": f"{px['decimal']:.2f} decimal / {fmt_odds(px['american'])}", "book": ", ".join(dict.fromkeys(x["book"] for x in legs)), "sharp_line": None, "consensus_line": "See legs",
         "model_edge_pct": "N/A" if edge is None else edge, "win_prob": None if joint is None else round(joint, 4), "legs": legs, "supporting_metrics": ([f"{x['pick']}: {x['why']}" for x in legs] + [f"{label(g, b)}: {t}" for g, b in cb for t in supporting(g, b)[1:]])[:3], "analyst_pulse": "See single-game cards", "confidence": "Low", "tags": list(tags) + tag_edge(edge),
         "combined": {"decimal": px["decimal"], "american": px["american"], "book_implied_prob": px["implied"], "model_joint_prob": None if joint is None else round(joint, 4)},
         "biggest_risk": f"All {len(legs)} legs must hit" + (f"; {label(*weak)} is the least likely at {100 * weak[1]['p']:.0f}% in the model." if weak[1]["p"] else ".")}
    if lg == "nfl":
        return c | {"sharp_or_consensus_line": "See legs"}
    order = ["Stable", "Moderate", "Not checked", "High Risk"]
    worst = max((x["badge"] for x in legs), key=order.index)
    notes_ = " ".join(dict.fromkeys(f"{g[b['side']]['name']}: {g[b['side']]['roster']['note'].rstrip('.')}." for g, b in cb if g[b["side"]]["roster"]["score"]))
    vt = {venue_type(g, b) for g, b in cb}
    return c | {"bowl_or_week_label": f"{len(legs)} games", "venue_type": vt.pop() if len(vt) == 1 else "Mixed", "roster_stability_badge": worst, "backed_stability": worst, "opp_stability": None, "roster_note": notes_ or "No major departures found on any backed team."}


def primetime_card(kind, g, notes, cfg, note=None):
    plays = sorted((b for b in g["bets"] if straight(b)), key=lambda b: -value(g, b))
    if not plays:
        return na_card(kind, "No price is posted for this game yet.", g["league"])
    main = plays[0]
    sec = next((b for b in plays if (b["market"] == "totals") != (main["market"] == "totals")), None)
    w = g.get("weather")
    env = f"{w['temp_f']}°F, wind {w['wind_mph']} mph, {w['precip_pct']}% precip" if w else g["roof"] + (", forecast N/A" if g["roof_type"] in ("outdoor", "retractable_open") else "")
    extra = {"secondary": "N/A", "second": {"pick": label(g, sec), "price": sec["price"], "book": sec["book"], "edge": sec["edge"]} if sec else None, "mine_second": quote(g, sec, cfg) if sec else None, "environment": env}
    if g["league"] == "nfl":
        extra["injury_snapshot"] = ", ".join(f"{i['player']} ({i['pos']}, {i['status']})" for s in ("away", "home") for i in g["injuries"][s][:3]) or "No key players listed"
    if note:
        extra["window_note"] = note
    return card(kind, g, main, notes, cfg, extra)


def nfl_cards(s, notes, cfg, log):
    K = ("Lock of the Week", "Home Dog of the Week", "Parlay of the Week")
    games = [g for g in s["nfl"] if g["bets"]]
    if not s["nfl"]:
        return [na_card(k, "No NFL games are in this window.", "nfl") for k in K + ("Sunday Night Football",)]
    et = lambda g: parse_utc(g["commence"]).astimezone(ET)
    night = [g for g in games if et(g).hour >= 19 and not g["tbd"]]
    sun = [g for g in night if et(g).weekday() == 6]
    snf, kind, note = max(sun, key=lambda g: g["commence"], default=None), "Sunday Night Football", None
    if not snf and any(g["tbd"] for g in s["nfl"]):
        c4 = na_card(kind, "The NFL has not set the prime-time kickoff yet.", "nfl", "TBD — Flex Pending"); log.append("Sunday night game not set: TBD — Flex Pending")
    elif not snf and games:
        snf, kind, note = max(night or games, key=lambda g: g["commence"]), "Final Prime-Time Window", "There is no Sunday night game, so this is the last prime-time kickoff of the weekend."; log.append("No Sunday night game: used the final prime-time window")
    if snf:
        c4 = primetime_card(kind, snf, notes, cfg, note)
    elif games == []:
        c4 = na_card(kind, "No NFL game has a posted price yet.", "nfl")
    rest = [g for g in games if not any(is_team(g, k) for k in NFL_TABS)]  # teams with their own tab never appear on Cards 1 to 3
    side = [g for g in rest if g is not snf]
    healthy = lambda q: q["is_season_starter"] and q["status"] in (None, "Questionable")
    pool = [(g, "home") for g in side if not g["neutral"] and g["consensus"].get("home_spread", 0) >= 0.5 and healthy(g["qb"]["home"]) and len(g["home"]["ol_out"]) + len(g["home"]["dl_out"]) < 4]
    lock, dog = lock_and_dog(lock_plays(side), dog_options(pool))
    used = {x["id"] for x in (snf, lock and lock[1], dog and dog[1]) if x}
    r, thin = cfg["parlay_nfl"], len({g["id"] for g in rest}) < 3
    legs = [(g, b) for g in rest for b in g["bets"] if -200 <= b["price"] <= 200 and (b["edge"] is None or b["edge"] >= r["leg_edge_floor_pct"])]
    cb = None if thin else best_parlay(legs, (3, 4), r["min_decimal"], r["max_decimal"], used)
    if thin:
        log.append("NFL parlay: thin slate")
    c3 = parlay_card(K[2], cb, used, cfg, "nfl") if cb else na_card(K[2], "Fewer than three unique games remain." if thin else "No three or four legs clear both the price range and the minimum value.", "nfl", "Thin Slate — Insufficient Independent Games" if thin else "No qualifying play")
    return [card(K[0], lock[1], lock[2], notes, cfg) if lock else na_card(K[0], "No other priced game is left.", "nfl"), dog_card(K[1], dog, notes, cfg, "nfl", "No home underdog has its regular quarterback and a healthy enough line."), c3, c4]


def cfb_cards(s, notes, cfg, log):
    K = ("Lock of the Week", "Underdog of the Week", "Parlay of the Week", "Prime Time Special")
    games, post = [g for g in s["cfb"] if g["bets"]], cfg["cfb_phase"] == "postseason_bowl_cfp"
    if not games:
        return [na_card(k, "No priced FBS games are in this window.", "cfb") for k in K]
    et, sat = (lambda g: parse_utc(g["commence"]).astimezone(ET)), parse_utc(s["slate_start_utc"]).astimezone(ET).date()
    inside = [g for g in games if cfg["cfb_primetime_window"] == "sat_to_fri" or et(g).date() == sat] or games
    big = lambda g: (not g["playoff"], (g["home"]["rank"] or 40) + (g["away"]["rank"] or 40), g["commence"])
    night, note = [g for g in inside if et(g).hour >= 19 and not g["tbd"]], None
    if night:
        flag = min(night, key=big)
    else:
        flag, note = max(inside, key=lambda g: g["commence"]), "No game kicks off at 7:00 PM ET or later, so this is the latest kickoff in the window."; log.append("No 7 PM ET college kickoff: used the latest game")
    safe = lambda g, b: rosters(g, b)[0]["checked"] and rosters(g, b)[0]["badge"] != "High Risk"
    known = lambda g, b: rosters(g, b)[0]["checked"]
    side = [g for g in games if not is_team(g, "Ohio State") and g is not flag]  # Ohio State never appears on Cards 1 or 2
    plays, t1 = lock_plays(side, safe), []
    if not plays and post and lock_plays(side, known):
        plays, t1 = lock_plays(side, known), [THIN]; log.append("College lock: High Risk rule relaxed on a thin slate")
    dogs = outright_options([(g, sd) for g in side for sd in ("home", "away") if g[sd]["roster"]["checked"] and not g[sd]["roster"]["qb_out"]])
    lock, dog = lock_and_dog(plays, dogs)
    used = {x["id"] for x in (flag, lock and lock[1], dog and dog[1]) if x}
    r = cfg["parlay_cfb"]
    pool = lambda ok: [(g, b) for g in games for b in g["bets"] if b["market"] in ("spreads", "h2h") and r["worst_price"] <= b["price"] <= 250 and (b["edge"] is None or b["edge"] >= r["leg_edge_floor_pct"]) and ok(g, b)]
    legs, t3 = pool(safe), []
    n = len({g["id"] for g, _ in legs})
    if n < 4 and post and len({g["id"] for g, _ in pool(known)}) >= 4:
        legs, n, t3 = pool(known), 4, [THIN]; log.append("College parlay: High Risk rule relaxed on a thin slate")
    n = min(n, 4)
    kind = K[2] if n == 4 else f"Thin Slate — {n}-Leg Parlay"
    if n < 4:
        log.append(f"College parlay: thin slate, {n} legs available")
    cb = best_parlay(legs, (n,), 1.0, r["max_decimal"], used) if n >= 2 else None
    c3 = parlay_card(kind, cb, used, cfg, "cfb", t3) if cb else na_card(K[2], "Fewer than two games have a checked, steady roster and a fair price.", "cfb", "Thin Slate — Insufficient Independent Games")
    c1 = card(K[0], lock[1], lock[2], notes, cfg) if lock else na_card(K[0], "No other game has a checked, steady roster on the side we would back.", "cfb")
    c1["tags"] = t1 + c1["tags"] if lock else c1["tags"]
    return [c1, outright_card(K[1], dog, notes, cfg, "No betting underdog at a plus price has a confirmed starting quarterback."), c3, primetime_card(K[3], flag, notes, cfg, note)]


# ---------- team tabs ----------
MIN_PROP_YARDS = 10  # below this recent average most games end near zero, so the bell curve in prop_edges badly overrates the over


def prop_edges(s, g, total_side, book_props):
    P, opp = s["players"], {g["home"]["key"]: g["away"]["key"], g["away"]["key"]: g["home"]["key"]}
    kinds = {"player_pass_yds": ("pass", "passing yards", 0.24, 25), "player_rush_yds": ("rush", "rushing yards", 0.45, 12), "player_reception_yds": ("rec", "receiving yards", 0.5, 14)}
    out, hurt = [], {norm_player(i["player"]): i["status"] for sd in ("home", "away") for i in g["injuries"][sd]}
    for x in book_props:
        pl = P["players"].get(norm_player(x["who"])) or next((v for k, v in P["players"].items() if k.split()[-1] == norm_player(x["who"]).split()[-1] and k.split()[0] == norm_player(x["who"]).split()[0]), None)
        if not pl or pl["team"] not in opp or hurt.get(norm_player(pl["name"])) in ("Out", "Doubtful", "Injured Reserve"):
            continue
        gs = [v for v in pl["games"] if x["market"] != "player_pass_yds" or (v["att"] or 0) >= 15][-8:]  # skip relief appearances
        if len(gs) < 5:
            continue
        if x["market"] in kinds:
            k, lab, a, b = kinds[x["market"]]
            if (total_side == "under" and x["side"] == "Over" and k != "rush") or (total_side == "over" and x["side"] == "Under" and k != "rush"):
                continue
            mean = sum(v[k] or 0 for v in gs) / len(gs)
            if mean < MIN_PROP_YARDS:
                continue
            proj = mean * P["def_factor"][opp[pl["team"]]][k] ** 0.5
            p = cdf((proj - x["point"]) / (a * mean + b))
            p = 0.5 + 0.5 * ((p if x["side"] == "Over" else 1 - p) - 0.5)  # shrink halfway to a coin flip
            share = [v["tgt_share"] for v in gs if v["tgt_share"] is not None]
            why = f"{mean:.0f} {lab} a game over the last {len(gs)}" + (f", {100 * sum(share) / len(share):.0f}% target share" if k == "rec" and share else "") + f"; opponent allows {P['def_factor'][opp[pl['team']]][k]:.2f}x the league average"
            out.append(dict(x, name=pl["name"], team=pl["team"], label=f"{pl['name']} {x['side'].lower()} {x['point']:g} {lab}", p=p, edge=round(100 * (p - implied(x["price"])), 1), why=why))
        elif x["market"] == "player_anytime_td" and x["price"] <= 400:
            r = (sum(v["td"] for v in gs) + 0.6) / (len(gs) + 2)
            p = (1 - math.exp(-r) + 0.93 * implied(x["price"])) / 2  # halfway to the vig-free price
            out.append(dict(x, name=pl["name"], team=pl["team"], label=f"{pl['name']} anytime TD", p=p, edge=round(100 * (p - implied(x["price"])), 1), why=f"{sum(v['td'] for v in gs)} TDs over the last {len(gs)} games"))
    best = {}
    for x in out:
        k = (x["market"], x["name"], x["side"])
        if k not in best or x["edge"] > best[k]["edge"]:
            best[k] = x
    return sorted(best.values(), key=lambda x: -x["edge"])


def target_players(s, g, key):
    rows = [p for p in s["players"]["players"].values() if p["team"] == key]
    avg = lambda p, k: sum(x[k] or 0 for x in p["games"][-6:]) / max(1, len(p["games"][-6:]))
    r, w = max(rows, key=lambda p: avg(p, "rush")), max(rows, key=lambda p: avg(p, "rec"))
    return [{"name": w["name"], "stat": "receiving yards", "market": "player_reception_yds", "why": f"{avg(w, 'rec'):.0f} receiving yards a game over the last six"}, {"name": r["name"], "stat": "rushing yards", "market": "player_rush_yds", "why": f"{avg(r, 'rush'):.0f} rushing yards a game over the last six"}]


CATEGORY = {"h2h": "side", "spreads": "side", "alternate_spreads": "side", "totals": "game total", "alternate_totals": "game total", "team_totals": "team total", "totals_h1": "first-half total", "spreads_h1": "first-half side", "totals_q1": "first-quarter total", "spreads_q1": "first-quarter side"}
POINT_NAMES = {"team_totals": "team total", "spreads_h1": "first-half spread", "totals_h1": "first-half total", "spreads_q1": "first-quarter spread", "totals_q1": "first-quarter total", "alternate_totals": "alternate total"}


def correlation(legs) -> str:
    """Strong when a quarterback and his receiver are stacked, or one team's side sits with its own scoring. Mild for any other same-direction legs."""
    m = {x["market"] for x in legs}
    return "strong" if {"player_pass_yds", "player_reception_yds"} <= m or {"team_totals"} & m and m & {"h2h", "spreads", "alternate_spreads"} else "mild"


def sgp_note(c, met):
    """What to expect from the book's quote. met: whether the separate prices clear the screen, or None when a price is missing."""
    return ("These legs tend to hit together, so the book will shorten the price." if c == "mild" else "These legs are closely tied, so expect the book to shorten the price a lot.") + (
        " The separate prices leave room for that and still target better than +100." if met else " The separate prices leave little room, so skip it if the quote is +100 or worse." if met is False else " It targets better than +100, so check the quote once every leg is posted.")


def bet3(s, g, us, b1, tot, cfg, key):
    """Three legs from three market categories. The separate prices are multiplied only to screen for value and that product is never shown."""
    lg, rows, me = g["league"], (s["nfl_props"][key] if key in NFL_TABS else s["osu_props"]) or [], g[us]
    espn = {"full": me["name"], "location": me["name"]}
    ours = [b for b in g["bets"] if b["side"] == us and b["market"] in ("spreads", "h2h")]
    first = [{"pick": label(g, b), "price": b["price"], "book": b["book"], "mine": quote(g, b, cfg), "market": b["market"], "edge": b["edge"], "why": supporting(g, b)[0]} for b in ours if b1["side"] == us or b["market"] == "h2h"]
    first, steep = [x for x in first if x["price"] >= -400], [x for x in first if x["price"] < -400]
    if b1["side"] == us:
        first += [{"pick": f"{short(me, lg)} {fmt_pt(x['point'])} (alt)", "price": x["price"], "book": x["book"], "mine": quote(g, x, cfg, rows), "market": "alternate_spreads", "edge": None, "why": "An alternate spread, chosen for its price."} for x in rows if x["market"] == "alternate_spreads" and same_team(x["who"] or x["side"], espn, lg) and -200 <= x["price"] <= 160]
    first = first or steep or [{"pick": f"{short(me, lg)} ML", "price": None, "book": "Pending Book Release", "market": "h2h", "edge": None, "why": "No moneyline is posted yet."}]  # a price worse than -400 adds little, so it is only used when nothing else fits
    lean = tot["side"] if tot else "over"
    if key in NFL_TABS:
        more = [{"pick": x["label"], "price": x["price"], "book": x["book"], "mine": quote(g, x, cfg, rows), "market": x["market"], "edge": x["edge"], "why": x["why"], "name": x["name"]} for x in prop_edges(s, g, lean, [x for x in rows if x["market"].startswith("player_")])][:10]
        spare = [{"pick": f"{t['name']} {t['stat']}", "market": t["market"], "why": t["why"], "name": t["name"]} for t in target_players(s, g, key)]
    elif cfg["prop_mode"] == "national_fun":
        more = [{"pick": f"{x['who']} {x['side'].lower()}{'' if x['point'] is None else format(x['point'], ' g')} {x['market'].removeprefix('player_').replace('_', ' ')}", "price": x["price"], "book": x["book"], "mine": quote(g, x, cfg, rows), "market": x["market"], "edge": None, "why": "Listed as a player to watch this week.", "name": x["who"]}
                for x in rows if x["market"].startswith("player_") and x["who"] in s["osu_status"].get("prop_targets", []) and x["side"] in ("Over", "Yes")][:10]
        spare = [{"pick": "Ohio State quarterback passing yards", "market": "player_pass_yds", "why": "No line is posted yet.", "name": "qb"}, {"pick": "Ohio State lead receiver receiving yards", "market": "player_reception_yds", "why": "No line is posted yet.", "name": "wr"}]
    else:  # ohio_legal: points only, for full game, halves and quarters
        def fits(x):
            if x["market"] in ("spreads_h1", "spreads_q1"):
                return same_team(x["side"], espn, lg)
            return x["market"] in POINT_NAMES and x["side"].lower() == lean and (x["market"] != "team_totals" or same_team(x["who"] or "", espn, lg))
        more = [{"pick": f"{short(me, lg) + ' ' if x['market'] in ('team_totals', 'spreads_h1', 'spreads_q1') else ''}{POINT_NAMES[x['market']]} {fmt_pt(x['point']) if 'spreads' in x['market'] else lean + ' ' + format(x['point'], 'g') + ' points'}", "price": x["price"], "book": x["book"], "mine": quote(g, x, cfg, rows), "market": x["market"], "edge": None, "why": "A points market that fits the expected game script."}
                for x in sorted((x for x in rows if fits(x) and -200 <= x["price"] <= 160), key=lambda x: abs(implied(x["price"]) - 0.5))][:14]
        spare = [{"pick": f"First-half total {lean}", "market": "totals_h1", "why": "A points market that fits the expected game script."}, {"pick": f"{short(me, lg)} team total points {lean}", "market": "team_totals", "why": "A points market that fits the expected game script."}]
    need, best = cfg["sgp_min_independent_decimal"], None
    cat = lambda x: CATEGORY.get(x["market"], x["market"])
    for a, (x, y) in product(first, combinations(more, 2)):
        L = [a, x, y]
        if len({cat(z) for z in L}) < 3 or a["price"] is None or (x.get("name") and x.get("name") == y.get("name")):
            continue
        d, c = math.prod(decimal(z["price"]) for z in L), correlation(L)
        k = (d >= need[c], sum(z["edge"] or 0 for z in L), -d)
        if best is None or k > best[0]:
            best = (k, L, c)
    if best:
        (met, _, _), L, c = best
    else:
        L, met = [first[0]], None
        for z in more + [q | {"price": None, "book": "Pending Book Release", "edge": None} for q in spare]:
            if len(L) < 3 and cat(z) not in {cat(q) for q in L} and (not z.get("name") or z["name"] not in {q.get("name") for q in L}):
                L.append(z)
        c = correlation(L)
    return {"kind": "Bet 3: 3-Leg Plus-Money SGP", "pick_label": " + ".join(z["pick"] for z in L), "legs": [{k: v for k, v in z.items() if k != "name"} | {"category": cat(z)} for z in L], "sgp_label": SGP, "correlation": c, "clears_haircut": met, "target_note": sgp_note(c, met)}


def team_bets(s, g, key, notes, cfg):
    """Bets 1 to 3 for one featured game, plus the note about how they move together."""
    lg, us = g["league"], "home" if g["home"]["key"] == key else "away"
    sides = [b for b in g["bets"] if b["market"] in ("spreads", "h2h") and straight(b)]
    # If the value is against the featured team, take the points: Bet 3 needs that team on a leg that can still win alongside this one.
    b1 = max((b for b in sides if b["side"] == us or b["market"] == "spreads"), key=lambda b: value(g, b), default=None)
    if not b1:
        return None
    tot = max((b for b in g["bets"] if b["market"] == "totals"), key=lambda b: value(g, b), default=None)
    hs = g["consensus"].get("home_spread", 0)
    fav, team = (hs < 0) == (b1["side"] == "home"), ("the " if lg == "nfl" else "") + short(g[b1["side"]], lg)
    lean = tot["side"] if tot else "over"
    script = {(True, "under"): "A favorite that leads can run clock, which helps the under.", (True, "over"): "A favorite covering usually means its offense scored freely.",
              (False, "under"): "Fewer points make it easier for an underdog to stay inside the number.", (False, "over"): "The underdog needs its offense to keep pace, which lifts the total."}[(fav, lean)]
    mk = lambda b: {"pick": label(g, b), "price": b["price"], "book": b["book"], "mine": quote(g, b, cfg), "market": b["market"], "side": b["side"], "point": b["point"], "why": supporting(g, b)[0]}
    second = mk(tot) if tot else {"pick": f"Total {lean}", "price": None, "book": "Pending Book Release", "market": "totals", "side": lean, "point": None, "why": "No total is posted yet."}
    c2 = {"kind": "Bet 2: Pick + O/U", "pick_label": f"{label(g, b1)} + {second['pick']}", "legs": [mk(b1), second], "sgp_label": SGP, "logic": script}
    note = (f"Bets 1, 2 and 3 all lean on {team}, so they will tend to win or lose together. Treat them as one opinion, not three." if b1["side"] == us
            else f"Bets 1 and 2 both lean on {team}, and Bet 3 needs {'the ' if lg == 'nfl' else ''}{short(g[us], lg)}. All three ride on one game, so do not count them as separate opinions.")
    return [card("Bet 1: Game Pick", g, b1, notes, cfg), c2, bet3(s, g, us, b1, tot, cfg, key)], note


def preview(g, key):
    """Exactly two sentences: sharpest edge, then the quarterback or injury story."""
    lg, us = g["league"], "home" if g["home"]["key"] == key else "away"
    if not advantages(g, us):
        return f"{g['away' if us == 'home' else 'home']['name']} has no efficiency numbers in the feed, so there is no unit-by-unit edge to show."
    a, b = advantages(g, us)[0], advantages(g, "away" if us == "home" else "home")[0]
    best = a if a["gap"] >= b["gap"] else b
    one = f"The sharpest edge is {best['lab']}, where the {best['us']} {best['unit']} ({best['ours']}) meets the {best['them']} {best['other']} ({best['theirs']})."
    if lg == "nfl":
        bits = [f"{q['name']} ({q['status'].lower()})" for q in g["qb"].values() if q["status"]]
        ol = [i for sd in (us, "away" if us == "home" else "home") for i in g["injuries"][sd] if i["pos"] != "QB"][:2]
        bits += [f"{i['player']} ({i['pos']}, {i['status'].lower()})" for i in ol]
        q = g["qb"]
        two = f"{q[us]['name'] or 'The starter'} and {q['away' if us == 'home' else 'home']['name'] or 'the opposing starter'} are the projected quarterbacks" + (f", with {' and '.join(bits)} on the injury watch list." if bits else ", and no key player carries an injury designation.")
    else:
        r = g[us]["roster"]
        two = f"On availability, {r['note'][0].lower() + r['note'][1:].rstrip('.')}."
    return one + " " + two


def team_tab(s, key, notes, cfg):
    now = parse_utc(s["run_timestamp_utc"])
    if key in NFL_TABS:
        g = s["team_games"].get(key)
        gs = s["nfl_schedules"][key]
        done = [x for x in gs if x["home_score"]]
        up = [x for x in gs if not x["home_score"] and parse_utc(x["commence"]) > now]
        reason = "Season Complete" if not up else "Played Earlier This Week" if done and now - parse_utc(done[-1]["commence"]) < timedelta(days=3) else "Bye Week"
        rec = [(int(x["home_score"]) - int(x["away_score"])) * (1 if x["home"] == key else -1) for x in done]
        fm = lambda x: f"{x['away']} {x['away_score']}, {x['home']} {x['home_score']}"
        off = {"reason": reason, "last": f"Final: {fm(done[-1])} ({et_label(done[-1]['commence'])})" if done else "N/A", "record": f"{sum(r > 0 for r in rec)}-{sum(r < 0 for r in rec)}" + (f"-{sum(r == 0 for r in rec)}" if any(r == 0 for r in rec) else ""),
               "box": done[-1].get("box") if done else None, "next": f"{up[0]['away']} at {up[0]['home']}, {et_label(up[0]['commence'])}, {up[0]['broadcast'] or 'TV to be announced'}" if up else "Next season's schedule is not out", "next_commence": up[0]["commence"] if up else None}
    else:
        st = s["osu_status"]
        g = None if st.get("status") == "opted_out" else s["team_games"].get(key)
        gs = s["osu_games"]
        done = [x for x in gs if x["status"] == "post"]
        up = [x for x in gs if x["status"] == "pre" and parse_utc(x["commence"]) > now]
        reason = "Opted Out — No Bowl" if st.get("status") == "opted_out" else "Season Complete / Offseason" if not up else "Played Earlier This Week" if done and now - parse_utc(done[-1]["commence"]) < timedelta(days=3) else "Bye Week"
        w = sum((x["home"]["score"] > x["away"]["score"]) == (x["home"]["location"] == key) for x in done)
        fm = lambda x: f"{x['away']['location']} {x['away']['score']}, {x['home']['location']} {x['home']['score']}"
        m = s["osu_metrics"]
        rk, met = m["ranks"] or {}, m["metrics"] or {}
        off = {"reason": reason, "last": f"Final: {fm(done[-1])} ({et_label(done[-1]['commence'])})" if done else "N/A", "record": f"{w}-{len(done) - w}" if done else "N/A",
               "next": st.get("next_game") or (f"{up[0]['away']['location']} at {up[0]['home']['location']}, {et_label(up[0]['commence'])}" if up else "N/A"), "next_commence": st.get("next_commence") or (up[0]["commence"] if up else None),
               "results": [{"text": fm(x), "won": (x["home"]["score"] > x["away"]["score"]) == (x["home"]["location"] == key)} for x in done],
               "stat_ranks": [{"label": l, "value": f(met.get(k), kd), "rank": rk.get(k), "of": m["teams"]} for k, l, kd in (("adj_net", "Opponent-adjusted EPA per play", "epa"), ("off_success", "Offensive success rate", "pct"), ("def_success", "Success rate allowed", "pct"), ("off_line_yards", "Line yards per carry", "num"), ("def_havoc", "Havoc rate", "pct"), ("off_finish", "Points per trip inside the 40", "num"))]
               + [{"label": n, "value": "N/A" if m["ratings"].get(k) is None else f"{m['ratings'][k]:g}", "rank": None, "of": None} for k, n in (("sp", "SP+"), ("fei", "FEI"), ("fpi", "FPI"))],
               "box": s.get("osu_box"), "reason_note": st.get("note"), "portal": st.get("portal", []), "draft": st.get("draft", []), "sources": st.get("sources", [])}
    tb = team_bets(s, g, key, notes, cfg) if g and g["bets"] else None
    if not tb:
        if g:
            off |= {"reason": "Lines Not Posted", "next": f"{matchup(g)}, {et_label(g['commence'])}, {g['broadcast'] or 'TV to be announced'}", "next_commence": g["commence"]}
        return {"playing": False, "off": off}
    bets, note = tb
    c, mv = g["consensus"], g.get("movement") or {}
    b, none = {(x["market"], x["side"]): x for x in g.get("house_bets", [])}, f"No {cfg['my_book']['name']} line"
    us = "home" if g["home"]["key"] == key else "away"
    sp, ml, to = b.get(("spreads", us)), b.get(("h2h", us)), b.get(("totals", "over"))
    since = "the open" if mv.get("since") == "open" else et_label(mv["since"]) if mv else ""
    hdr = {"opponent": g["away" if us == "home" else "home"]["name"], "matchup": matchup(g), "kickoff_et": et_label(g["commence"]), "broadcast": g["broadcast"] or "N/A", "venue": f"{g['venue']}, {g['city']}", "roof": g["roof"], "weather": g.get("weather"),
           "records": f"{g['away']['abbr']} {g['away']['record'] or 'N/A'}, {g['home']['abbr']} {g['home']['record'] or 'N/A'}", "spread": f"{short(g[us], g['league'])} {line(sp)}" if sp else none, "ml": fmt_odds(ml["price"]) if ml else none,
           "total": f"{to['point']:g}" if to else none, "movement": f"Market average: no change since {since}" if mv and not mv["spread"] and not mv["total"] else f"Market average: spread {mv['open_spread']:+g} to {c['home_spread']:+g} (home side), total {mv['open_total']:g} to {c['total']:g}, since {since}" if mv and mv.get("open_total") and "total" in c else "N/A",
           "injuries": {g[sd]["abbr"]: [f"{i['player']} ({i['pos']}) {i['status']}" + (f". {g['qb'][sd]['note']}" if i["player"] == g["qb"][sd]["name"] and g["qb"][sd].get("note") else "") for i in g["injuries"][sd]] for sd in ("away", "home")} if g["league"] == "nfl" else {g[sd]["abbr"]: [g[sd]["roster"]["note"]] for sd in ("away", "home")},
           "home_spread": c.get("home_spread"), "opponent_is_fbs": g["away_is_fbs" if us == "home" else "home_is_fbs"]}
    if g["league"] == "cfb" and (not hdr["opponent_is_fbs"] or abs(c.get("home_spread") or 0) >= 21):
        hdr["flag"] = "FCS / Garbage-Time Starter-Pull Risk"
    return {"playing": True, "game_id": g["id"], "commence": g["commence"], "header": hdr, "preview": preview(g, key), "correlation_note": note, "bets": bets, "off": None}


# ---------- overviews ----------
def overview(s, lg, ed, cfg):
    gs = s[lg]
    if ed.get("lead") and ed.get("highlights"):
        return {"lead": ed["lead"], "highlights": ed["highlights"]}
    if not gs:
        return {"lead": f"No {lg.upper()} games remain in this window. The next slate will appear here once it is scheduled.", "highlights": [{"title": "Marquee games", "text": "None scheduled."}, {"title": "Injuries", "text": "None to track."}, {"title": "Weather", "text": "None to track."}]}
    def wins(t):
        a = [int(x) for x in (t["record"] or "0-0").split("-")]
        return a[0] / max(1, sum(a))
    top = sorted(gs, key=(lambda g: -(wins(g["home"]) + wins(g["away"]))) if lg == "nfl" else (lambda g: (not g["playoff"], (g["home"]["rank"] or 40) + (g["away"]["rank"] or 40))))[:3]
    brief = lambda g: f"{matchup(g)}, {et_label(g['commence'])}, {g['broadcast'] or 'TV N/A'}"
    wx = [g for g in gs if g["weather_risk"] in ("Medium", "High")]
    na = [g for g in gs if g["weather_risk"] == "N/A"]
    mv = [g for g in gs if g.get("movement") and abs(g["movement"]["spread"]) >= 1]
    weather = "; ".join(f"{matchup(g)}: wind {g['weather']['wind_mph']} mph, {g['weather']['precip_pct']}% precip" for g in wx) + "." if wx else f"Forecasts are not loaded for {len(na)} outdoor games." if na else "No outdoor game has a wind or rain flag."
    moves = "; ".join(f"{matchup(g)} moved {(n := abs(g['movement']['spread'])):g} point{'' if n == 1 else 's'} toward {g['home' if g['movement']['spread'] < 0 else 'away']['name']}" for g in mv) or "No spread has moved a point or more since tracking began."
    if lg == "nfl":
        lead = f"{len(gs)} NFL games remain this weekend, starting with {brief(gs[0])}. The best combined records belong to {matchup(top[0])}."
        q = [f"{g['qb'][sd]['name']} ({g[sd]['abbr']}, {g['qb'][sd]['status'].lower()})" for g in gs for sd in ("away", "home") if g["qb"][sd]["status"]]
        cl = [f"{g[sd]['name']} ({len(g[sd]['ol_out'])} OL, {len(g[sd]['dl_out'])} DL out)" for g in gs for sd in ("away", "home") if len(g[sd]["ol_out"]) + len(g[sd]["dl_out"]) >= 3]
        rest = [f"the {short(g[sd], lg)} have {g['rest'][sd] - g['rest'][o]} extra days of rest" for g in gs if g["rest"] for sd, o in (("home", "away"), ("away", "home")) if g["rest"][sd] - g["rest"][o] >= 3]
        hl = [{"title": "Marquee games to watch", "text": "; ".join(map(brief, top)) + "."}, {"title": "Injuries and QB watch", "text": ("Quarterbacks listed: " + ", ".join(q) + ". " if q else "No projected starter is listed. ") + ("Line clusters: " + ", ".join(cl) + "." if cl else "")},
              {"title": "Weather, rest and sharp spots", "text": f"{weather} {('On rest, ' + '; '.join(rest) + '.') if rest else ''} {moves}"}]
    else:
        start, end = (parse_utc(x).astimezone(ET) for x in (s["slate_start_utc"], s["slate_end_utc"]["cfb"]))
        lead = f"{len(gs)} FBS games are in the window" + (f" {'from Saturday through Friday' if start.weekday() == 5 else f'through {end:%A, %B} {end.day}'}, {sum(g['playoff'] for g in gs)} of them College Football Playoff games. " if cfg["cfb_phase"] == "postseason_bowl_cfp" else ". ") + ("Opt-outs, portal moves and staff changes count for more than season-long ratings this week." if cfg["cfb_phase"] == "postseason_bowl_cfp" else f"The top-ranked matchup is {matchup(top[0])}.")
        r = sorted((g[sd] for g in gs for sd in ("home", "away") if g[sd]["roster"]["badge"] == "High Risk"), key=lambda t: -t["roster"]["score"])[:4]
        hl = [{"title": "Marquee games to watch", "text": "; ".join(f"{g['label']}: {brief(g)}" for g in top) + "."}, {"title": "Roster, portal and opt-out watch", "text": ("High Risk rosters: " + ", ".join(t["name"] for t in r) + ". The table lists who is out.") if r else "No team is flagged High Risk."},
              {"title": "Weather, motivation and market moves", "text": f"{weather} {moves}"}]
    mine = [(k, full.split()[-1]) for k, (_, full, _) in NFL_TABS.items()] if lg == "nfl" else [("Ohio State", "Ohio State")]
    line_ = lambda g, name: f"{matchup(g)}, {et_label(g['commence'])}. See the {name} tab." if g else f"No {name} game this week. See the {name} tab."
    hl.append({"title": " and ".join(n for _, n in mine), "text": " ".join(line_(s["team_games"].get(k), n) for k, n in mine)})
    return {"lead": lead, "highlights": hl}


def make(s, notes, ed, cfg):
    ed, log = ed if ed.get("for_slate") == s["slate_start_utc"][:10] else {}, []
    nc, cc = nfl_cards(s, notes, cfg, log), cfb_cards(s, notes, cfg, log)
    tabs = {k: team_tab(s, key, notes, cfg) for key, (k, _, _) in TEAM_TABS.items()}
    for k, t in tabs.items():
        if t["playing"] and ed.get(f"{k}_preview"):
            t["preview"] = ed[f"{k}_preview"]
    return {"nfl": {"overview": overview(s, "nfl", ed.get("nfl", {}), cfg), "cards": nc}, "cfb": {"overview": overview(s, "cfb", ed.get("cfb", {}), cfg), "cards": cc}, **tabs, "alerts": ed.get("alerts", []), "email_snapshot": ed.get("email_snapshot"), "preheader": ed.get("preheader"), "fallbacks": log}
