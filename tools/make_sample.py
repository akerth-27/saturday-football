"""A made-up edition that shows every part of the page, including Ohio State in a game week.
    python tools/make_sample.py [out_dir] [dashboard_url]
Nothing here is real. The page and email carry a SAMPLE DATA banner."""
import json, math, random, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_dashboard import build
from pipeline.common import ET, et_label, fmt_odds, fmt_pt, implied, iso, parlay, updated_label

R = random.Random(7)
SAT = datetime(2027, 10, 9, 0, 0, tzinfo=ET)
at = lambda d, h, m=0: iso((SAT + timedelta(days=d)).replace(hour=h, minute=m))
BOOKS = ["DraftKings", "FanDuel", "BetMGM", "BetRivers"]
GROUPS = [("Offensive EPA per play", "Off. EPA", "Efficiency", "epa"), ("Defensive EPA per play allowed", "Def. EPA", "Efficiency", "epa"), ("Success rate", "Success", "Efficiency", "pct"), ("Explosive play rate", "Explosive", "Efficiency", "exp"),
          ("Line yards per carry", "Line yards", "Trenches", "ly"), ("Pressure rate generated", "Pressure", "Trenches", "prs"), ("Havoc rate", "Havoc", "Trenches", "hav"), ("Red-zone TD rate", "Red zone", "Trenches", "rz"),
          ("Strength of schedule", "Schedule", "Context", "epa"), ("PFF overall grade", None, "Context", "na")]


def metrics(n):
    def one(k):
        v = {"epa": R.uniform(-.15, .2), "pct": R.uniform(38, 50), "exp": R.uniform(7, 14), "ly": R.uniform(2.3, 3.2), "prs": R.uniform(18, 34), "hav": R.uniform(9, 18), "rz": R.uniform(45, 70), "na": 0}[k]
        return v, "N/A" if k == "na" else (f"{v:+.3f}" if k == "epa" else f"{v:.2f}" if k == "ly" else f"{v:.1f}%") + f" ({R.randint(1, n)})"
    out = []
    for lab, col, g, k in GROUPS:
        a, h = one(k), one(k)
        out.append({"label": lab, "col": col, "group": g, "away": a[1], "home": h[1], "diff": round(h[0] - a[0], 3)})
    return out


def row(i, lg, away, home, t, tv, spread, total, label=None, badge=None):
    edge, dt = round(R.uniform(-1.5, 3.5), 1), datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(ET)
    side = R.choice([f"{home} {fmt_pt(spread)}", f"{away} {fmt_pt(-spread)}", f"Under {total:g}", f"Over {total:g}"])
    wx = R.choice([("Low", 2, "6 mph wind, 10% precip"), ("Medium", 3, "16 mph wind, 40% precip"), ("Indoors", -1, "Indoor / Roof Closed"), ("Low", 2, "8 mph wind, 0% precip")])
    rest, mv, trip = R.choice([0, 0, 0, 3, -4]), R.choice([0, 0, .5, -1, 1.5]), R.randint(150, 2300)
    ab = lambda s: s[:3].upper()
    by = {b: {"best_bet": side, "best_price": R.choice([-105, -110, -112]), "best_book": b, "edge": round(edge - .2 * j, 1)} for j, b in enumerate(BOOKS)}
    r = {"id": f"sample-{lg}-{i}", "game": f"{away} at {home}", "away": away, "home": home, "short": f"{ab(away)}–{ab(home)}", "short_long": f"{away} – {home}", "commence": t, "kick_short": f"{dt:%a} {dt.month}/{dt.day}, {dt.hour % 12 or 12}:{dt:%M} {dt:%p}",
         "broadcast": tv, "label": label, "books": BOOKS, "by_book": by, "spread": spread, "model_spread": round(spread + R.uniform(-4, 4), 1), "total": total, "model_total": round(total + R.uniform(-5, 4), 1), "market_margin": -spread,
         **by["DraftKings"], "weather_risk": wx[0], "wx_sort": wx[1], "weather_text": wx[2], "rest_sort": rest, "rest_text": "Even" if not rest else f"{ab(home if rest > 0 else away)} +{abs(rest)}", "travel_sort": trip, "travel_text": f"{trip:,} miles",
         "move_sort": mv, "move_text": f"{mv:+g}" if mv else "None", "metrics": metrics(32 if lg == "nfl" else 134), "context": "Sample context: quarterback and injury notes for both teams would appear here."}
    r["model_margin"] = -r["model_spread"]
    return r | ({"badge": badge, "roster_teams": f"{ab(away)} Stable, {ab(home)} {badge}"} if badge else {})


def card(kind, pick, match, t, tv, line, book, sharp, edge, sup, risk, **kw):
    return {"kind": kind, "pick_label": pick, "matchup": match, "kickoff_et": et_label(t), "commence": t, "broadcast": tv, "best_line": line, "best_book": book, "sharp_line": sharp, "consensus_line": sharp, "sharp_or_consensus_line": sharp, "model_edge_pct": edge,
            "supporting_metrics": sup, "analyst_pulse": kw.pop("pulse", "None noted (no mention in past 6d)"), "biggest_risk": risk, "confidence": kw.pop("confidence", "Med"), "tags": kw.pop("tags", [])} | kw


def parlay_card(kind, legs, **kw):
    legs = sorted(legs, key=lambda x: x["commence"])
    px, joint = parlay([x["price"] for x in legs]), math.prod(x["p"] for x in legs)
    c = card(kind, f"{len(legs)}-leg parlay, {fmt_odds(px['american'])}", ", ".join(x["pick"] for x in legs), legs[0]["commence"], ", ".join(dict.fromkeys(x["broadcast"] for x in legs)), f"{px['decimal']:.2f} decimal / {fmt_odds(px['american'])}", "DraftKings", "See legs",
             round(100 * (joint - px["implied"]), 1), [f"{x['pick']}: sample reason" for x in legs[:3]], "Every leg has to hit.", confidence="Low", **kw)
    return c | {"legs": legs, "combined": {"decimal": px["decimal"], "american": px["american"], "book_implied_prob": px["implied"], "model_joint_prob": round(joint, 4)}}


def leg(pick, price, match, t, tv, edge, badge=None):
    return {"pick": pick, "price": price, "book": "DraftKings", "matchup": match, "kickoff_et": et_label(t), "commence": t, "broadcast": tv, "edge": edge, "p": round(implied(price) + edge / 100, 4), "badge": badge, "why": "Sample reason for this leg."}


NFL = [("Browns", "Steelers", at(1, 13), "CBS", -3.5, 38.5), ("Titans", "Colts", at(1, 13), "FOX", -4.5, 44.5), ("Vikings", "Bears", at(1, 13), "FOX", 2.5, 45.5), ("Jets", "Dolphins", at(1, 13), "CBS", -1.5, 42.5), ("Seahawks", "Cardinals", at(1, 16, 5), "FOX", 3, 47.5),
       ("Broncos", "Raiders", at(1, 16, 25), "CBS", 1.5, 41.5), ("Ravens", "Bengals", at(1, 13), "CBS", 1.5, 50.5), ("Cowboys", "Eagles", at(1, 20, 20), "NBC", -4.5, 48.5), ("Lions", "Packers", at(2, 20, 15), "ESPN", -1, 49.5)]
CFB = [("Purdue", "Iowa", at(0, 12), "FS1", -13.5, 39.5, "Stable"), ("Indiana", "Illinois", at(0, 12), "FOX", 3.5, 51.5, "Moderate"), ("Texas", "Oklahoma", at(0, 15, 30), "ABC", 6.5, 48.5, "Stable"), ("Michigan State", "Ohio State", at(0, 12), "FOX", -20.5, 52.5, "Stable"),
       ("Clemson", "Florida State", at(0, 15, 30), "ACC Network", 2.5, 50.5, "High Risk"), ("Kentucky", "Tennessee", at(0, 16, 15), "SEC Network", -10.5, 54.5, "Stable"), ("Utah", "Arizona State", at(0, 22, 15), "ESPN", 1.5, 47.5, "Moderate"), ("LSU", "Alabama", at(0, 19, 30), "ABC", -5.5, 49.5, "Stable")]


def scorecard(cards, w, l, p, units, clv):
    by, left = [], [w, l, p]
    for i, c in enumerate(cards):
        n = [x // (len(cards) - i) for x in left]; left = [a - b for a, b in zip(left, n)]
        by.append({"card": c, "w": n[0], "l": n[1], "p": n[2], "units": round(units / len(cards) + (i - 1.5) * .8, 2), "clv": round(clv + (i - 1.5) * .3, 1)})
    rec = [{"date": "Oct 3", "card": cards[i], "pick": f"Sample pick {i + 1}", "result": "WLWL"[i], "units": [.91, -1, 1.55, -1][i]} for i in range(4)]
    return {"graded": w + l + p, "w": w, "l": l, "p": p, "units": units, "clv": clv, "by_card": by, "recent": rec, "note": ""}


def sample() -> dict:
    n, c = "nfl", "cfb"
    nk, ck = ["Lock of the Week", "Home Dog of the Week", "+500 Parlay of the Week", "Sunday Night Football"], ["Lock of the Week", "Underdog / Cover of the Week", "4-Leg Parlay of the Week", "Prime Time Special"]
    sup = ["Success rate: sample offense 48.0% (5th) vs. sample defense 46.0% (27th)", "Line yards per carry: sample offense 3.02 (4th) vs. sample defense 3.05 (29th)", "Third-down conversions: sample offense 44.0% (6th) vs. sample defense 43.0% (25th)"]
    run = at(0, 6, 41)
    nfl_cards = [card(nk[0], "Colts -4.5", "Titans at Colts", at(1, 13), "FOX", "-4.5 (-108)", "FanDuel", "-5 (Pinnacle)", 2.6, sup, "Division games run closer than the numbers.", confidence="High", pulse="Sample analyst note would appear here."),
                 card(nk[1], "Cardinals +3 / +140 ML", "Seahawks at Cardinals", at(1, 16, 5), "FOX", "+3 (-105) | ML +140", "DraftKings", "+2 (Pinnacle)", 1.4, sup, "The sample visiting quarterback has been better against the blitz."),
                 parlay_card(nk[2], [leg("Dolphins ML", -125, "Jets at Dolphins", at(1, 13), "CBS", 1.1), leg("Raiders +1.5", -108, "Broncos at Raiders", at(1, 16, 25), "CBS", .8), leg("Under 47.5", -110, "Seahawks at Cardinals", at(1, 16, 5), "FOX", .9)]),
                 card(nk[3], "Under 48.5", "Cowboys at Eagles", at(1, 20, 20), "NBC", "U 48.5 (-110)", "BetMGM", "48 (Pinnacle)", 1.9, sup, "One defensive score can sink an under.", secondary="Eagles -4.5 (-110, edge +0.3%)", environment="58°F, wind 7 mph, 5% precip", injury_snapshot="Player A (LT, Questionable), Player B (CB, Out)")]
    rs = lambda b="Stable", o="Stable", note="Sample note: no major departures.": {"roster_stability_badge": b, "opp_stability": o, "roster_note": note, "bowl_or_week_label": "Week 6"}
    cfb_cards = [card(ck[0], "Iowa -13.5", "Purdue at Iowa", at(0, 12), "FS1", "-13.5 (-110)", "BetRivers", "-14 (Pinnacle)", 2.2, sup, "Low totals make big spreads harder to cover.", confidence="High", venue_type="Home", **rs()),
                 card(ck[1], "Oklahoma +6.5 / +205 ML", "Texas at Oklahoma", at(0, 15, 30), "ABC", "+6.5 (-110) | ML +205", "FanDuel", "+6 (Pinnacle)", 1.7, sup, "Sample opponent has the better red-zone defense.", venue_type="Neutral", **rs()),
                 parlay_card(ck[2], [leg("Tennessee ML", -280, "Kentucky at Tennessee", at(0, 16, 15), "SEC Network", .9, "Stable"), leg("Indiana -3.5", -110, "Indiana at Illinois", at(0, 12), "FOX", 1.2, "Stable"), leg("Utah ML", -118, "Utah at Arizona State", at(0, 22, 15), "ESPN", .6, "Stable"), leg("Oklahoma +6.5", -110, "Texas at Oklahoma", at(0, 15, 30), "ABC", 1.7, "Stable") | {"also_featured": True}], venue_type="Mixed", **(rs() | {"opp_stability": None, "bowl_or_week_label": "4 games"})),
                 card(ck[3], "LSU +5.5", "LSU at Alabama", at(0, 19, 30), "ABC", "+5.5 (-108)", "DraftKings", "+5 (Pinnacle)", .8, sup, "Night road games are hard on young quarterbacks.", secondary="Under 49.5 (-110, edge +0.2%)", confidence="Low", venue_type="Road", **rs(o="Moderate", note="Sample note: opponent changed coordinators in September."))]
    sg = "SGP — Verify live book quote & eligibility"
    L = lambda pick, price, why: {"pick": pick, "price": price, "book": "DraftKings" if price else "Pending Book Release", "why": why}

    def team(opp, match, t, tv, venue, spread, ml, total, pick, bet3, preview, cfbx):
        return {"playing": True, "game_id": "sample", "commence": t, "preview": preview, "correlation_note": "Bets 1, 2 and 3 all need the same team to play well, so they will tend to win or lose together.",
                "header": {"opponent": opp, "matchup": match, "kickoff_et": et_label(t), "broadcast": tv, "venue": venue, "roof": "Outdoor", "weather": {"temp_f": 61, "wind_mph": 8, "precip_pct": 10}, "records": "Sample 3-1, Sample 4-0", "spread": spread, "ml": ml, "total": total, "movement": "Spread -0.5, total +1 since Mon", "injuries": {"Home": ["Player C (QB) Healthy", "Player D (LT) Questionable"], "Away": ["Player E (WR) Out"]}},
                "bets": [card("Bet 1: Game Pick", pick, match, t, tv, spread.split(" at ")[0].removeprefix("Ohio State ").removeprefix("Bengals ").removeprefix("Bears "), "DraftKings", "Sample sharp line", 1.3, sup, "The opponent's pass rush is the sample risk.", confidence="Med", **cfbx),
                         {"kind": "Bet 2: Pick + O/U", "pick_label": f"{pick} + Over {total}", "legs": [L(pick, -110, "Sample side reason."), L(f"Over {total}", -108, "Sample total reason.")], "sgp_label": sg, "logic": "A favorite covering usually means its offense scored freely."},
                         {"kind": "Bet 3: 3-Leg Plus-Money SGP", "pick_label": " + ".join(x["pick"] for x in bet3), "legs": bet3, "sgp_label": sg, "target_note": "Targets better than +100. The final quote will be shorter than the separate prices suggest, because the legs move together."}], "off": None}

    ben = team("Ravens", "Ravens at Bengals", at(1, 13), "CBS", "Paycor Stadium, Cincinnati, OH", "Bengals +1.5 (-108) at DraftKings", "+102 at FanDuel", "50.5", "Bengals +1.5",
               [L("Bengals ML", 102, "Sample game-script reason."), L("Player F over 71.5 receiving yards", -112, "Sample usage reason."), L("Player G anytime TD", 135, "Sample red-zone reason.")], "The sharpest sample edge is Cincinnati's third-down offense (sample rank 3rd) against Baltimore's third-down defense (sample rank 26th). Player C practiced in full on Friday and will start.", {})
    chi = team("Vikings", "Vikings at Bears", at(1, 13), "FOX", "Soldier Field, Chicago, IL", "Bears +2.5 (-105) at DraftKings", "+120 at DraftKings", "45.5", "Bears +2.5",
               [L("Bears ML", 120, "Sample game-script reason."), L("Player J over 58.5 rushing yards", -110, "Sample usage reason."), L("Player K anytime TD", 150, "Sample red-zone reason.")], "The sharpest sample edge is Chicago's run blocking (sample rank 4th) against Minnesota's run defense (sample rank 24th). Player I took every first-team snap this week and will start.", {})
    osu = team("Michigan State", "Michigan State at Ohio State", at(0, 12), "FOX", "Ohio Stadium, Columbus, OH", "Ohio State -20.5 (-110) at DraftKings", "-1800 at FanDuel", "52.5", "Ohio State -20.5",
               [L("Ohio State -17.5 (alt)", -165, "Sample side reason."), L("Ohio State team total over 35.5 points", -115, "Team points are allowed in Ohio."), L("First-half total over 27.5", 105, "Sample pace reason.")], "The sharpest sample edge is Ohio State's line yards (sample rank 2nd) against a Michigan State front ranked 98th in the sample. Player H is available at quarterback, and the forecast is calm.", {"venue_type": "Home"} | rs())
    ov = lambda lead, a, b, x: {"lead": lead, "highlights": [{"title": "Marquee games to watch", "text": a}, {"title": "Injuries and QB watch" if x == "Bengals" else "Roster, portal and opt-out watch", "text": b}, {"title": "Weather and market moves", "text": "Sample text: which games have wind or rain, and which lines moved."}, {"title": x, "text": f"See the {x} tab for their game."}]}
    return {"schema_version": "2.0", "sample": True,
            "meta": {"edition_date": "2027-10-09", "subtitle": "Week of Saturday, October 9, 2027.", "updated_label": updated_label(run), "run_timestamp_utc": run, "season_year": 2027, "nfl_phase": "regular_season", "cfb_phase": "regular_season", "prop_mode": "ohio_legal", "dashboard_url": sys.argv[2] if len(sys.argv) > 2 else "#", "odds_captured_utc": run, "weather_captured_utc": run,
                     "slate_end_utc": {"nfl": at(3, 1), "cfb": at(1, 6)}, "freshness_hours": {"odds": 3, "weather": 12}, "notices": [], "game_day": [], "email_subject": "Sample: Saturday Football", "preheader": "Sample edition: made-up picks to show the layout.", "email_snapshot": "This sample NFL weekend has nine games, with Cowboys at Eagles on Sunday night. The sample college slate has LSU at Alabama in prime time and Ohio State at noon.",
                     "footer": ["For entertainment with friends.", "Sample edition. In a real edition this area shows how the model has done and where the data came from."]},
            "nfl": {"overview": ov("Nine sample games fill the weekend, and three of them are division matchups. Cowboys at Eagles closes Sunday night.", "Sample: Cowboys at Eagles, Lions at Packers, Ravens at Bengals.", "Sample: Player A is questionable and Player B is out.", "Bengals"), "cards": nfl_cards, "rows": [row(i, n, *g) for i, g in enumerate(NFL)]},
            "cfb": {"overview": ov("Eight sample games lead the college slate. LSU at Alabama is the prime-time pick.", "Sample: Texas at Oklahoma, LSU at Alabama, Utah at Arizona State.", "Sample: one team lost its starting quarterback, so it carries a High Risk badge.", "Ohio State"), "cards": cfb_cards, "rows": [row(i, c, *g[:6], "Week 6", g[6]) for i, g in enumerate(CFB)]},
            "bengals": ben, "bears": chi, "ohio_state": osu, "alerts": ["Sample alert: Player A (LT) is questionable.", "Sample alert: 16 mph wind is forecast for one afternoon game."],
            "scorecard": {"nfl": scorecard(nk, 9, 7, 1, 2.35, .6), "cfb": scorecard(ck, 8, 9, 0, -1.10, .2), "total": {"graded": 34, "w": 17, "l": 16, "p": 1, "units": 1.25, "clv": .4, "note": ""}}}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "out_sample")
    d = sample(); build(d, out); (out / "dashboard_data.json").write_text(json.dumps(d, indent=1, ensure_ascii=False))
