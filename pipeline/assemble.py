"""Snapshot + picks -> dashboard_data.json, the one file the page, the email and the validator all read."""
from __future__ import annotations
from .common import ET, TEAM_TABS, et_label, parse_utc, updated_label
from .picks import f, label, matchup, short

# label, metric key, kind, table column (None = detail view only), column group
CATALOG = [("Offensive EPA per play", "off_epa", "epa", "Off. EPA", "Efficiency"), ("Defensive EPA per play allowed", "def_epa", "epa", "Def. EPA", "Efficiency"), ("Opponent-adjusted EPA per play", "adj_net", "epa", "Adj. EPA", "Efficiency"),
    ("Success rate", "off_success", "pct", "Success", "Efficiency"), ("Success rate allowed", "def_success", "pct", None, "Efficiency"), ("Passing EPA", "off_pass_epa", "epa", None, "Efficiency"), ("Rushing EPA", "off_rush_epa", "epa", None, "Efficiency"),
    ("Passing success rate", "off_pass_success", "pct", None, "Efficiency"), ("Rushing success rate", "off_rush_success", "pct", None, "Efficiency"), ("Explosive play rate", "off_expl", "pct", "Explosive", "Efficiency"),
    ("Explosive pass rate", "off_expl_pass", "pct", None, "Efficiency"), ("Explosive rush rate", "off_expl_rush", "pct", None, "Efficiency"), ("Explosive plays allowed", "def_expl", "pct", None, "Efficiency"),
    ("Line yards per carry", "off_line_yards", "num", "Line yards", "Trenches"), ("Line yards allowed", "def_line_yards", "num", None, "Trenches"), ("Pressure rate generated (sacks + QB hits)", "def_pressure", "pct", "Pressure", "Trenches"),
    ("Pressure rate allowed (sacks + QB hits)", "off_pressure", "pct", None, "Trenches"), ("Sack rate allowed", "off_sack_rate", "pct", None, "Trenches"), ("Havoc rate (defense)", "def_havoc", "pct", "Havoc", "Trenches"),
    ("Red-zone TD rate", "off_rz_td", "pct", "Red zone", "Trenches"), ("Red-zone TD rate allowed", "def_rz_td", "pct", None, "Trenches"), ("Finishing drives (points per trip inside the 40)", "off_finish", "num", "Finishing", "Trenches"),
    ("Third-down conversions", "off_third", "pct", None, "Context"), ("Third-down conversions allowed", "def_third", "pct", None, "Context"), ("Interception rate", "off_int_rate", "pct", None, "Context"), ("Fumble rate", "off_fumble_rate", "pct", None, "Context"),
    ("Special teams EPA per play", "off_st_epa", "epa", None, "Context"), ("Average start (yards to goal)", "off_start_ytg", "num", None, "Context")]
RATINGS = [("SP+", "sp"), ("FEI", "fei"), ("Offensive FEI", "ofei"), ("Defensive FEI", "dfei"), ("Special teams FEI", "sfei"), ("ESPN FPI", "fpi"), ("SRS", "srs"), ("CFBD CORE", "core"), ("Elo", "elo"), ("Returning production", "returning"),
    ("ESPN Game Control rank", "game_control"), ("Strength of record rank (ESPN)", "sor_rank"), ("Schedule: expected losses, elite team (ELS)", "els"), ("Schedule: expected losses, good team (GLS)", "gls"), ("Schedule: expected losses, average team (ALS)", "als"),
    ("Record vs. elite-team expectation (EWD)", "ewd"), ("Record vs. good-team expectation (GWD)", "gwd"), ("Record vs. average-team expectation (AWD)", "awd"), ("Offensive field position (OFP)", "ofp"), ("Defensive field position (DFP)", "dfp"), ("Net field position (NFP)", "nfp")]
PAID = ["PFF grades (overall, QB, OL, pass rush, coverage, run defense)", "Turnover-worthy play rate", "FTN DVOA"]  # never scraped; N/A unless a paid feed is supplied
NOT_IN_FEED = {"nfl": PAID + ["Strength of record", "Roster continuity / returning production"], "cfb": PAID + ["Pressure rate", "Special teams EPA per play"]}
NOT_CFB = {"def_pressure", "off_pressure", "off_st_epa"}  # college play-by-play has no quarterback hits, and its kicking EPA is unreliable
NAMES = {"sp": "SP+", "fei": "FEI", "fpi": "FPI", "srs": "SRS", "core": "CORE", "returning": "Returning production", "game_control": "Game Control"}


def metrics(g):
    lg, out = g["league"], []
    A, H = g["away"], g["home"]
    diff = lambda a, h: None if a is None or h is None else round(h - a, 4)
    for lab, k, kind, col, grp in CATALOG:
        if lg == "cfb" and k in NOT_CFB:
            continue
        a, h = A["metrics"].get(k), H["metrics"].get(k)
        t = lambda x, v: f(v, kind) + (f" ({x['ranks'][k]})" if x["ranks"].get(k) else "")
        out.append({"label": lab, "col": col, "group": grp, "away": t(A, a), "home": t(H, h), "diff": diff(a, h)})
    sa, sh = A["sos"], H["sos"]
    out.append({"label": "Strength of schedule (average opponent)", "col": "Schedule", "group": "Context", "away": f"{sa['value']:+.3f} ({sa['rank']})" if sa else "N/A", "home": f"{sh['value']:+.3f} ({sh['rank']})" if sh else "N/A", "diff": diff(sa and sa["value"], sh and sh["value"])})
    if lg == "cfb":
        fm = lambda v: "N/A" if v is None else f"{v:g}"
        for lab, k in RATINGS:
            a, h = A["ratings"].get(k), H["ratings"].get(k)
            out.append({"label": lab, "col": {"sp": "SP+", "fei": "FEI"}.get(k) if a is not None or h is not None else None, "group": "Efficiency", "away": fm(a), "home": fm(h), "diff": diff(a, h)})
    return out + [{"label": n, "col": None, "group": "Context", "away": "N/A", "home": "N/A", "diff": None} for n in NOT_IN_FEED[lg]]


def context(g):
    lg = g["league"]
    if lg == "nfl":
        q = g["qb"]
        qd = lambda x: (q[x]["name"] or "TBD") + (f" ({q[x]['status']})" if q[x]["status"] else f" ({q[x]['note']})" if q[x].get("note") else "" if q[x]["is_season_starter"] else " (not the season-long starter)")
        return f"Quarterbacks: {qd('away')} and {qd('home')}. " + ("The road team crosses at least two time zones east for an early kickoff. " if g["body_clock"] else "") + " ".join(
            f"{g[x]['abbr']} key injuries: {', '.join(i['player'] + ' (' + (i['pos'] or '') + ', ' + i['status'] + ')' for i in g['injuries'][x] if i['pos'] != 'QB') or 'none listed'}." for x in ("away", "home"))
    return " ".join(f"{g[x]['name']}: {g[x]['roster']['note'].rstrip('.')}{' (' + g[x]['roster']['source'] + ')' if g[x]['roster']['source'] else ''}." for x in ("away", "home"))


def rows(s, lg, me):
    out, order = [], ["Stable", "Moderate", "Not checked", "High Risk"]
    for g in s[lg]:
        c, fr, w, rest, mv = g["consensus"], g["fair"], g["weather"], g.get("rest") or {}, g.get("movement")
        t = parse_utc(g["commence"]).astimezone(ET)
        gap = rest["home"] - rest["away"] if rest.get("home") and rest.get("away") else 0
        bet = lambda x: {"best_bet": label(g, x), "price": x["price"], "book": x["book"], "edge": x["edge"]}
        mine = {(x["market"], x["side"]): x for x in g.get("house_bets", [])}
        hs, to = mine.get(("spreads", "home")), mine.get(("totals", "over"))
        if g["roof_type"] in ("outdoor", "retractable_open"):
            wt = f"{w['wind_mph']} mph wind{', gusts ' + str(w['gust_mph']) if w.get('gust_mph') else ''}, {w['precip_pct']}% precip" if w else g["roof"] + ", forecast N/A"
        else:
            wt = g["roof"]
        mi, z = g["travel_miles"] or {}, g.get("zones_east")
        trip = mi.get("away")
        tt = "N/A" if trip is None else (f"Neutral: {trip:,} / {mi['home']:,} miles" if g["neutral"] and mi.get("home") is not None else f"{trip:,} miles") + (f", {z} time zone{'s' if z > 1 else ''} east" if z and z > 0 else "")
        r = {"id": g["id"], "game": matchup(g), "away": g["away"]["name"], "home": g["home"]["name"], "short": f"{g['away']['abbr']}–{g['home']['abbr']}", "short_long": f"{short(g['away'], lg)} – {short(g['home'], lg)}",
             "home_is_fbs": g["home_is_fbs"], "away_is_fbs": g["away_is_fbs"], "commence": g["commence"], "kick_short": f"{t:%a} {t.month}/{t.day}, {t.hour % 12 or 12}:{t:%M} {t:%p}", "broadcast": g["broadcast"], "label": g["label"] if lg == "cfb" else None,
             "books": [k for k in g["by_book"] if k != me], "by_book": {k: bet(x) for k, x in g["by_book"].items() if k != me}, "spread": hs["point"] if hs else None, "model_spread": -fr["raw_margin"] if fr.get("raw_margin") is not None else None, "total": to["point"] if to else None, "model_total": fr.get("raw_total"),
             "market_margin": fr.get("market_margin"), "model_margin": fr.get("raw_margin"), "best_bet": "N/A", "price": None, "book": None, "edge": None, "top": None, "roof_type": g["roof_type"], "weather_risk": g["weather_risk"],
             "wx_sort": {"High": 4, "Medium": 3, "Low": 2, "N/A": 1, "Roof TBD": 0, "Indoors": -1}[g["weather_risk"]], "weather_text": wt, "rest_sort": gap, "rest_text": "N/A" if not (rest.get("home") and rest.get("away")) else "Even" if not gap else f"{g['home' if gap > 0 else 'away']['abbr']} +{abs(gap)}",
             "travel_sort": trip, "travel_text": tt, "move_sort": mv["spread"] if mv else 0, "move_text": f"{mv['spread']:+g}" if mv and mv["spread"] else "None", "metrics": metrics(g), "context": context(g)}
        if g["bets"]:
            x = g["bets"][0]
            q = mine.get((x["market"], x["side"]))  # the same bet at my_book
            r |= {"top": bet(x)} | (bet(q) if q else {"best_bet": label(g, x)})
        if lg == "cfb":
            r |= {"badge": max((g[x]["roster"]["badge"] for x in ("away", "home")), key=order.index), "roster_teams": ", ".join(f"{g[x]['abbr']} {g[x]['roster']['badge']}" for x in ("away", "home"))}
        out.append(r)
    return out


def missing(s, me="FanDuel"):
    m = [f"{lg.upper()}: {n}" for lg in ("nfl", "cfb") for n in NOT_IN_FEED[lg]]
    if s["cfb"]:
        m += [f"CFB: {n}" for k, n in NAMES.items() if all(g["home"]["ratings"].get(k) is None for g in s["cfb"])]
    games = s["nfl"] + s["cfb"]
    wx = [g for g in games if g["weather_risk"] == "N/A"]
    if wx:
        m.append(f"Kickoff weather for {len(wx)} outdoor games")
    if games and all(g["consensus"]["n_books"] < 2 for g in games):
        m.append("Consensus lines (only one sportsbook in the feed)")
    if games and not any(g.get("house_bets") for g in games):
        m.append(f"{me} lines")
    if games and not any(g["sharp"] for g in games):
        m.append("Sharp lines (Pinnacle is not in the feed)")
    return m + s["unmatched"]


def meta(s, cfg, p):
    st = parse_utc(s["slate_start_utc"]).astimezone(ET)
    cap = lambda *k: min((s["freshness"][x]["fetched_at"] for x in k if x in s["freshness"]), default=None)
    odds, wx = cap("odds_nfl", "odds_cfb"), min((v["fetched_at"] for k, v in s["freshness"].items() if k.startswith("wx_")), default=None)
    now, lim, notes, miss = parse_utc(s["run_timestamp_utc"]), cfg["freshness_hours"], [], missing(s, cfg["my_book"]["name"])
    old = lambda t, h: t and (now - parse_utc(t)).total_seconds() > h * 3600
    if s["preview"]:
        notes.append(f"Preview edition for {st:%A, %B} {st.day}. Every pick will be recalculated on game day" + (f". Lines were pulled {et_label(odds)}." if odds else "."))
    elif old(odds, lim["odds"]):
        notes.append(f"Stale lines: these odds were pulled {et_label(odds)}. Check your book before relying on a price.")
    if s["game_day"]:
        notes.append(f"{' and '.join(s['game_day'])} game-day edition. The league cards are recalculated with today's lines. The season record counts the league cards of the main weekend edition, and one set of bets for each team game.")
    if old(wx, lim["weather"]):
        notes.append(f"Stale forecast: weather was pulled {et_label(wx)}.")
    if not odds:
        notes.append("No odds feed today, so there are no priced picks.")
    gaps = [x.replace("CFB: ", "") for x in miss if x.startswith(("Kickoff", "Consensus", "Sharp", cfg["my_book"]["name"])) or x in ("CFB: SP+", "CFB: FEI", "CFB: FPI")]
    if gaps:
        notes.append("Not in today's feed: " + "; ".join(gaps) + ". Those fields read N/A, and confidence is lower without them.")
    bt = s["backtest"]
    n, c = bt["nfl"]["spread"], bt["cfb"]["spread"]
    me = cfg["my_book"]["name"]
    yrs = lambda x: f"{x['seasons'][0]} to {x['seasons'][-1]}"
    lead = lambda k: p[k]["overview"]["lead"].split(". ")[0].rstrip(".") + "."
    return {"edition_date": f"{st:%Y-%m-%d}", "subtitle": f"{'Game day' if s['game_day'] else 'Week of'}{':' if s['game_day'] else ''} {st:%A, %B} {st.day}, {st.year}.", "game_day": s["game_day"], "title": "Sunday Football" if st.weekday() == 6 and not s["game_day"] else "Saturday Football",
            "email_subject": f"The Adam Bomb ({s['slate_label']} Slate)" + (f": {' and '.join(s['game_day'])} Game Day" if s["game_day"] else ""), "updated_label": updated_label(s["run_timestamp_utc"]), "run_timestamp_utc": s["run_timestamp_utc"], "slate_start_utc": s["slate_start_utc"], "slate_end_utc": s["slate_end_utc"],
            "season_year": s["season_year"], "nfl_phase": s["nfl_phase"], "cfb_phase": s["cfb_phase"], "cfb_primetime_window": s["cfb_primetime_window"], "prop_mode": s["prop_mode"], "preview": s["preview"], "my_book": me, "dashboard_url": cfg["dashboard_url"] or "#",
            "odds_captured_utc": odds, "weather_captured_utc": wx, "freshness_hours": lim, "notices": notes, "preheader": p["preheader"] or "This week's NFL and college picks, the Bengals, the Bears and Ohio State.", "email_snapshot": p["email_snapshot"] or f"{lead('nfl')} {lead('cfb')}",
            "footer": ["For entertainment purposes only.",
                f"How the model has done: when it disagreed with past closing lines by two points or more, it picked the right side {100 * n['hit_gap2']:.1f}% of the time in the NFL ({yrs(bt['nfl'])}, {n['n_gap2']} games) and {100 * c['hit_gap2']:.1f}% in college ({yrs(bt['cfb'])}, {c['n_gap2']} games). Break-even at -110 is 52.4%.",
                f"Every pick comes from comparing all the sportsbooks we track. The lines, prices and edges shown are {me}'s, unless a pick says {me} has no line. " + ("The season record uses the same numbers." if cfg["record_price"] == "my_book" else "The season record uses the best price we found at any book."),
                "Model edge is the chance the pick wins, by our blended line, minus the chance its price implies. Ranks are in brackets, and 1 is always best.",
                "Sources: " + ", ".join(sorted({v["source"] for v in s["freshness"].values()} | {"nflverse", "cfbfastR"})) + "."]}


def data(s, p, cfg, scorecard) -> dict:
    alerts = p["alerts"] or [h["text"] for lg in ("nfl", "cfb") for h in p[lg]["overview"]["highlights"][1:3]]
    log = s["fetch_log"]
    books = sorted({b for lg in ("nfl", "cfb") for g in s[lg] for b in g["books"]})
    return {"schema_version": "2.0", "sample": False, "meta": meta(s, cfg, p), "nfl": p["nfl"] | {"rows": rows(s, "nfl", cfg["my_book"]["name"])}, "cfb": p["cfb"] | {"rows": rows(s, "cfb", cfg["my_book"]["name"])}, **{k: p[k] for k, _, _ in TEAM_TABS.values()}, "alerts": alerts, "scorecard": scorecard,
            "audit": {"fallbacks": p["fallbacks"] + [f"Roof not confirmed: {matchup(g)}" for lg in ("nfl", "cfb") for g in s[lg] if g["roof_type"] == "retractable_unknown"], "missing_metrics": missing(s, cfg["my_book"]["name"]), "books_sampled": books, "odds_credits": s["odds_credits"],
                      "feeds": {k: v for k, v in s["freshness"].items() if not k.startswith(("wx_", "loc_"))}, "failed_feeds": {k: v.get("error") for k, v in log.items() if not v.get("ok")}, "data_versions": {k: v["published"] for k, v in log.items() if v.get("published")}}}
