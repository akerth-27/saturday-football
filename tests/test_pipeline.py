import copy, json, shutil, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_dashboard, validate_run as V
from tools import post_edition as E
from pipeline import common as C, config as G, house as H, ledger as L, picks as P, prob as Q, ratings as R, sources as S, snapshot as N

MODEL = json.loads((ROOT / "config/model.json").read_text())
CFG = json.loads((ROOT / "config/settings.json").read_text())
KEYS = MODEL["nfl"]["key_numbers"]
OUT = ROOT / "out"
built = pytest.mark.skipif(not (OUT / "dashboard_data.json").exists(), reason="needs a built edition")
SCHEDULES = ROOT / "tests/schedules"  # saved 2026 schedule rows, so the window tests run without a fetch
at = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


# ---------- maths ----------
def test_small_slates_keep_the_last_total_offset():
    now, saved = at("2027-01-01T13:00:00"), {"value": 2.57, "games": 15, "measured": "2026-12-27T13:31:19Z"}
    d = N.total_drift([4.0] * 5 + [6.0] * 4, saved, now)
    assert (d["value"], d["games"], d["measured"]) == (4.0, 9, "2027-01-01T13:00:00Z")
    assert N.total_drift([4.0, 6.7, 7.1], saved, now) == saved  # three playoff games cannot be centred on themselves
    assert N.total_drift([5.0] * 7, None, now)["value"] == 0.0


def test_parlay_math():
    assert C.decimal(150) == 2.5 and C.decimal(-200) == 1.5
    assert C.parlay([150, -200, -110])["decimal"] == pytest.approx(2.5 * 1.5 * (1 + 100 / 110), abs=1e-4)
    assert C.american(1.5) == -200 and C.american(2.0) == 100 and C.american(7.0) == 600


def test_devig():
    assert Q.devig(-110, -110) == pytest.approx(0.5) and Q.devig(-110, -110, "shin") == pytest.approx(0.5)
    for a, b in ((-329, 266), (150, -170)):
        assert sum((Q.devig(a, b), Q.devig(b, a))) == pytest.approx(1) and Q.devig(a, b, "shin") + Q.devig(b, a, "shin") == pytest.approx(1)
    assert Q.devig(-329, 266, "shin") > Q.devig(-329, 266)  # Shin takes more of the margin out of the longshot


def test_key_numbers_and_round_trip():
    gain = lambda a, b, k: Q.cover(-a, b, 13.45, k) - Q.cover(-a, a, 13.45, k)
    assert gain(2.5, 3.5, KEYS) > gain(4.5, 5.5, KEYS)  # a point across 3 is worth more than a point across 5
    mu = Q.solve_mu(3, 0.53, 13.45, KEYS)
    assert Q.cover(mu, 3, 13.45, KEYS) == pytest.approx(0.53, abs=1e-3)


def test_edges_follow_the_model_and_are_never_invented():
    m, bk = MODEL["nfl"], {"A": {"key": "draftkings", "h2h": {"home": 150, "away": -170}, "spreads": {"home_point": 3.5, "home": -110, "away": -110}, "totals": {"point": 44.5, "over": -110, "under": -110}}}
    base = N.baseline(bk, CFG, m)
    same = N.fair_lines(base, base["market_margin"], base["market_total"], 0.25)
    assert all(b["edge"] < 0 for b in N.candidates(bk, same, m))  # agreeing with the market can only lose the vig
    up = {(b["market"], b["side"]): b for b in N.candidates(bk, N.fair_lines(base, 5.0, 40.0, 0.25), m)}
    assert up[("spreads", "home")]["edge"] > up[("spreads", "away")]["edge"] and up[("totals", "under")]["edge"] > up[("totals", "over")]["edge"]
    assert all(b["edge"] is None and b["p"] is None for b in N.candidates(bk, N.fair_lines(base, None, None, 0.25), m))


def test_sharp_book_sets_the_baseline_but_is_never_offered():
    b = lambda k, pt: {"key": k, "spreads": {"home_point": pt, "home": -110, "away": -110}}
    books = {"DK": b("draftkings", 3.5), "Pinnacle": b("pinnacle", 2.5)}
    base = N.baseline(books, CFG, MODEL["nfl"])
    assert base["source"] == "sharp" and base["market_margin"] == pytest.approx(-2.5)
    assert list(N.allowed(books, CFG)) == ["DK"]


# ---------- ranks ----------
def test_tied_teams_share_a_rank_whatever_order_they_arrive_in():
    m = {"A": {"x": 0.5}, "B": {"x": 0.4}, "C": {"x": 0.4}, "D": {"x": 0.1}, "E": {"x": None}}
    want = {"A": {"x": 1}, "B": {"x": 2}, "C": {"x": 2}, "D": {"x": 4}, "E": {}}
    assert R.ranks(m, {"x": True}) == want == R.ranks(dict(reversed(m.items())), {"x": True})
    assert R.ranks(m, {"x": False}) == {"A": {"x": 4}, "B": {"x": 2}, "C": {"x": 2}, "D": {"x": 1}, "E": {}}


def test_sentences_are_not_split_at_abbreviations():
    assert V.sentences("OC Dana Holgorsen was fired Nov. 7. C.J. Stroud and Amon-Ra St. Brown start for the No. 1 seed.") == 2
    assert V.sentences("One ends here. Two ends here! Is this three?") == 3


# ---------- windows ----------
@pytest.fixture
def season(tmp_path):
    shutil.copytree(SCHEDULES, tmp_path, dirs_exist_ok=True)
    shutil.copytree(ROOT / "config", tmp_path / "config")
    return tmp_path


def test_slate_window(season):
    sun = G.resolve(season, at("2026-12-27T12:27:00"))  # only ordinary bowls on Saturday, December 26
    assert sun["slate_end_utc"] == {"nfl": "2026-12-29T05:00:00Z", "cfb": "2027-01-02T04:59:00Z"} and not sun["preview"] and sun["season_year"] == 2026
    tue = G.resolve(season, at("2026-12-23T01:00:00"))
    assert tue["slate_start_utc"] == "2026-12-27T05:00:00Z" and tue["preview"]
    fall = G.resolve(season, at("2026-10-10T10:40:00"))
    assert fall["slate_end_utc"]["cfb"] == "2026-10-11T10:00:00Z" and fall["cfb_phase"] == "regular_season" and fall["cfb_primetime_window"] == "saturday_only"
    assert G.resolve(season, at("2026-12-05T11:45:00"))["cfb_phase"] == "conf_championships"


def test_the_main_edition_moves_to_sunday_without_saturday_college_games():
    game = lambda d, kind, notes="": {"season_type": kind, "notes": notes, "start_date": d}
    cfb = [game("2026-12-13T01:00:00Z", "regular"), game("2026-12-20T00:30:00Z", "postseason", "College Football Playoff First Round Game"), game("2026-12-26T17:00:00Z", "postseason", "Fenway Bowl"),
           game("2026-12-27T00:30:00Z", "postseason", "Cactus Bowl"), game("2027-01-02T01:00:00Z", "postseason", "College Football Playoff Quarterfinal at the Rose Bowl")]  # the last is Friday night, Eastern Time
    day = lambda t: f"{G.main_day(cfb, at(t)):%Y-%m-%d}"
    assert day("2026-12-12T12:27:00") == day("2026-12-09T12:00:00") == "2026-12-12"
    assert day("2026-12-13T12:27:00") == day("2026-12-19T12:27:00") == "2026-12-19"
    assert day("2026-12-20T12:27:00") == day("2026-12-26T12:27:00") == day("2026-12-27T12:27:00") == "2026-12-27"
    assert day("2026-12-28T12:27:00") == day("2027-01-02T12:27:00") == "2027-01-03"  # only bowls on January 2
    assert f"{G.main_day([], at('2026-12-26T12:27:00')):%Y-%m-%d}" == "2026-12-26"  # no schedule: stay on Saturday
    assert G.slate_start(cfb, at("2026-12-27T12:27:00")) == at("2026-12-27T12:27:00") and G.slate_start(cfb, at("2026-12-23T12:27:00")) == at("2026-12-27T05:00:00")


def test_game_day_window(season):
    day = lambda t: G.resolve(season, at(t), True)
    thu = day("2026-12-31T11:08:00")  # Ravens at Bengals, Thursday night
    assert thu["game_day"] == ["Bengals"] and not thu["preview"] and thu["slate_start_utc"] == "2026-12-31T11:08:00Z"
    assert thu["slate_end_utc"] == {"nfl": "2027-01-05T05:00:00Z", "cfb": "2027-01-02T04:59:00Z"}
    assert day("2027-01-01T03:00:00")["game_day"] == []  # already kicked off
    assert day("2026-12-05T11:08:00")["game_day"] == [] and not day("2026-12-05T11:08:00")["preview"]  # Saturday is the normal edition
    assert day("2026-12-26T12:27:00")["game_day"] == ["Bengals"]  # the main edition moved to Sunday, so this is an extra one
    assert day("2026-12-27T12:27:00")["game_day"] == [] and not day("2026-12-27T12:27:00")["preview"]
    assert day("2026-12-29T11:08:00")["game_day"] == [] and day("2026-12-29T11:08:00")["preview"]
    assert G.resolve(season, at("2026-12-31T11:08:00"))["preview"]  # only on request
    assert ("2026-12-31", ["Bengals"]) in G.game_days(season, at("2026-12-26T11:08:00"))


def test_the_email_subject_names_the_nfl_week_or_round():
    rows = [{"game_type": t, "week": w, "gameday": d, "gametime": "13:00"} for t, w, d in (("REG", "1", "2026-09-10"), ("REG", "16", "2026-12-25"), ("REG", "16", "2026-12-28"), ("REG", "17", "2026-12-31"), ("WC", "19", "2027-01-16"), ("DIV", "20", "2027-01-23"), ("CON", "21", "2027-01-31"), ("SB", "22", "2027-02-14"))]
    lab = lambda a, b: G.slate_label(rows, at(a), at(b))
    assert lab("2026-12-25T11:08:00", "2026-12-29T05:00:00") == lab("2026-12-26T11:08:00", "2026-12-29T05:00:00") == "Week 16"
    assert lab("2026-12-31T11:08:00", "2027-01-05T05:00:00") == "Week 17"
    assert [lab(f"{d}T11:08:00", f"{e}T05:00:00") for d, e in (("2027-01-16", "2027-01-19"), ("2027-01-23", "2027-01-26"), ("2027-01-30", "2027-02-02"), ("2027-02-06", "2027-02-09"))] == ["Wild Card", "Divisional", "Conference Championship", "Super Bowl"]
    assert lab("2026-09-05T10:08:00", "2026-09-08T05:00:00") == "September 5"  # college starts a week before the NFL


@built
def test_a_wrong_email_subject_stops_the_send(tmp_path):
    assert "game_window" in run_validator(tmp_path, _set(["meta", "email_subject"], "The Adam Bomb (Week 15 Slate)"))[1]


def test_a_game_counts_once_in_the_ledger():
    leg = {"pick_label": "Bengals -3", "kind": "Bet 1", "price": -110, "model_edge_pct": 1.0, "best_book": "FanDuel", "market": "spreads", "side": "home", "point": -3.0, "commence": "2027-01-01T01:15:00Z", "matchup": "Ravens at Bengals"}
    def ed(date, game_day, game, main):
        off = {"bets": None}
        return {t["tab"]: off for t in G.TEAMS} | {"meta": {"edition_date": date, "season_year": 2026, "run_timestamp_utc": date + "T11:08:00Z", "game_day": game_day}, "nfl": {"cards": [leg | {"game_id": main}]}, "cfb": {"cards": []},
                "bengals": {"bets": [leg | {"game_id": game}], "game_id": game, "commence": leg["commence"], "header": {"matchup": leg["matchup"]}}}
    led = {"schema_version": "2.0", "picks": []}
    L.publish(led, ed("2026-12-26", [], "g1", "m1"))
    L.publish(led, ed("2026-12-27", ["Bengals"], "g1", "m2"))  # same team game again, plus a league card
    assert [e["id"] for e in led["picks"]] == ["2026-12-26:nfl:1", "2026-12-26:bengals:1"]
    for _ in range(2):
        L.publish(led, ed("2026-12-31", ["Bengals"], "g2", "m3"))  # a rerun replaces itself
    assert [e["id"] for e in led["picks"]][2:] == ["2026-12-31:bengals:1"]
    before = len(led["picks"])
    L.publish(led, ed("2026-12-25", ["Bears"], "g3", "m4"))  # the Bengals play another day, so their bets wait for that edition
    assert len(led["picks"]) == before


def test_eastern_time_changes_with_daylight_saving():
    assert C.et_label("2026-10-31T17:00:00Z").endswith("1:00 PM EDT") and C.et_label("2026-11-01T18:00:00Z").endswith("1:00 PM EST")


# ---------- rosters ----------
def test_roster_rubric():
    r = N.roster_score
    assert r({"qb_out": True})["badge"] == "High Risk" and r({"coordinator_change": True, "multiple_opt_outs": True})["badge"] == "High Risk"
    assert r({"head_coach_change": True})["badge"] == "High Risk" and r({"head_coach_change": True, "internal_promotion": True})["badge"] == "Moderate"
    assert r({"note": "x"})["badge"] == "Stable" and r(None)["badge"] == "Not checked"


# ---------- feeds ----------
def test_odds_shape_and_credit_guard():
    ev = {"home_team": "Indianapolis Colts", "away_team": "Cincinnati Bengals", "bookmakers": [{"key": "fanduel", "title": "FanDuel", "markets": [{"key": "spreads", "outcomes": [{"name": "Cincinnati Bengals", "price": -110, "point": -7}, {"name": "Indianapolis Colts", "price": -112, "point": 7}]}]}]}
    assert S._books(ev)["FanDuel"] == {"key": "fanduel", "spreads": {"home_point": 7, "home": -112, "away": -110}}
    assert len(S._book_param(CFG).split(",")) <= 10
    with pytest.raises(RuntimeError):
        S._book_param({"book_allowlist": [str(i) for i in range(10)], "sharp_books": ["pinnacle"]})


def test_team_names_match_across_books():
    miami = {"full": "Miami Hurricanes", "location": "Miami"}
    assert N.same_team("Miami FL", miami, "cfb") and not N.same_team("Miami (OH) RedHawks", miami, "cfb")


def test_missing_source_is_logged_and_never_reuses_old_data(tmp_path, monkeypatch):
    monkeypatch.delenv("ODDS_API_KEY", raising=False)
    c = S.Cache(tmp_path); c.put("odds_nfl", "old", [1])
    c.fetch("odds_nfl", "The Odds API", lambda: S.odds_api("americanfootball_nfl", CFG, at("2026-12-26T12:00:00"), at("2026-12-29T05:00:00")))
    assert c.read("odds_nfl") is None and c.log["odds_nfl"]["ok"] is False


# ---------- ledger ----------
def test_grading_units_and_clv():
    g = {"home": 24, "away": 21, "spread": -3.0, "total": 44.0, "sp": (-110, -110), "to": (-110, -110), "ml": (-160, 140)}
    leg = lambda **k: {"market": "spreads", "side": "home", "point": -3.0, "price": -110} | k
    assert L.grade(leg(), g) == "P" and L.grade(leg(point=-2.5), g) == "W" and L.grade(leg(side="away", point=2.5), g) == "L"
    assert L.grade(leg(market="totals", side="over", point=44.5), g) == "W" and L.grade(leg(market="h2h", side="away", point=None), g) == "L"
    assert L.close(leg(point=-2.5), g, MODEL["nfl"])["clv_pct"] > 0 > L.close(leg(point=-3.5), g, MODEL["nfl"])["clv_pct"]


@built
def test_ledger_round_trip(monkeypatch):
    d = json.loads((OUT / "dashboard_data.json").read_text())
    led = {"schema_version": "2.0", "picks": []}
    L.publish(led, d); n = len(led["picks"]); L.publish(led, d)
    assert len(led["picks"]) == n >= (1 if d["meta"]["game_day"] else 8)  # a rerun does not add duplicates
    fake = {x["game_id"]: {"lg": e["league"], "home": 30, "away": 10, "spread": -3.0, "total": 45.0, "sp": (-110, -110), "to": (-110, -110), "ml": (-150, 130)} for e in led["picks"] for x in e["legs"]}
    monkeypatch.setattr(L, "finals", lambda *a: fake)
    L.settle(led, ROOT, 2026, "2026-12-29T12:00:00Z")
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(led, json.loads((ROOT / "schemas/history_ledger.schema.json").read_text()))
    s = L.scorecard(led, 2026)
    assert s["total"]["graded"] == s["nfl"]["graded"] + s["cfb"]["graded"] == sum(e["status"] == "settled" for e in led["picks"])
    assert all(e["units"] is None for e in led["picks"] if e["status"] == "unpriced")
    d["scorecard"] = s
    jsonschema.validate(d, json.loads((ROOT / "schemas/dashboard_data.schema.json").read_text()))


# ---------- team tabs ----------
def osu_week(mode="ohio_legal", rows=()):
    s = json.loads((OUT / "weekly_snapshot.json").read_text())
    g = copy.deepcopy(next(g for g in s["cfb"] if g["bets"]))
    g["home"]["key"] = g["home"]["name"] = "Ohio State"
    s["team_games"]["Ohio State"], s["osu_status"], s["osu_props"] = g, {}, list(rows)
    s["run_timestamp_utc"] = C.iso(datetime.fromtimestamp(C.parse_utc(g["commence"]).timestamp() - 86400, timezone.utc))
    return P.team_tab(s, "Ohio State", {}, CFG | {"prop_mode": mode, "run_timestamp_utc": s["run_timestamp_utc"]}), g


@built
def test_ohio_state_week_has_points_markets_only():
    r = lambda m, side, pt, px, who=None: {"market": m, "side": side, "point": pt, "price": px, "book": "FanDuel", "who": who}
    rows = [r("team_totals", x, 27.5, -112, "Ohio State Buckeyes") for x in ("Over", "Under")] + [r("totals_h1", x, 24.5, -108) for x in ("Over", "Under")] + [r("spreads_h1", "Ohio State Buckeyes", -3.5, -110), r("player_pass_yds", "Over", 249.5, -110, "A Quarterback")]
    for feed in (rows, []):
        t, g = osu_week(rows=[x | {"side": "Ohio State"} if x["market"] == "spreads_h1" else x | {"who": "Ohio State"} if x["market"] == "team_totals" else x for x in feed])
        legs = t["bets"][2]["legs"]
        assert t["playing"] and len(legs) == 3 and len({x["category"] for x in legs}) == 3
        text = json.dumps(t["bets"])
        assert "player_" not in text and "A Quarterback" not in text and not any(p.search(x["pick"]) for x in legs for p in V.COLLEGE_PROPS)
        assert 1 <= V.sentences(t["preview"]) <= 2


@built
def test_bears_tab_mirrors_the_bengals_tab():
    s = json.loads((OUT / "weekly_snapshot.json").read_text())
    for key, (tab, name, _) in C.NFL_TABS.items():
        g = copy.deepcopy(next(g for g in s["nfl"] if g["bets"]))
        g["home"] |= {"key": key, "name": name}
        s["team_games"][key] = g
        t = P.team_tab(s, key, {}, CFG | {"run_timestamp_utc": s["run_timestamp_utc"]})
        assert t["playing"] and len(t["bets"]) == 3 and len({x["category"] for x in t["bets"][2]["legs"]}) == 3
        assert name.split()[-1] in t["bets"][2]["legs"][0]["pick"]
        s["team_games"][key] = None
        off = P.team_tab(s, key, {}, CFG)
        assert not off["playing"] and off["off"]["record"] != "0-0" and key in off["off"]["last"]


@built
@pytest.mark.parametrize("price", (-390, -750, None))
def test_bet_3_shows_a_steep_moneyline_when_the_points_go_to_the_opponent(price):
    s = json.loads((OUT / "weekly_snapshot.json").read_text())
    g = copy.deepcopy(next(g for g in s["nfl"] if g["bets"]))
    s["team_games"]["CIN"], g["home"]["key"], g["home"]["name"] = g, "CIN", "Cincinnati Bengals"
    bet = lambda m, side, pt, px, edge: {"market": m, "side": side, "point": pt, "price": px, "book": "FanDuel", "p": 0.5, "edge": edge}
    g["bets"] = [bet("spreads", "away", 11.5, -110, 2.0), bet("spreads", "home", -11.5, -110, -6.0)] + ([bet("h2h", "home", None, price, -3.0)] if price else [])
    leg = P.team_tab(s, "CIN", {}, CFG | {"run_timestamp_utc": s["run_timestamp_utc"]})["bets"][2]["legs"][0]
    assert leg["pick"] == "Bengals ML" and leg["price"] == price and (leg["why"] == "No moneyline is posted yet.") == (price is None)


@built
def test_teams_with_their_own_tab_stay_off_cards_one_to_three():
    s = json.loads((OUT / "weekly_snapshot.json").read_text())
    base = P.nfl_cards(s, {}, G.resolve(ROOT, C.parse_utc(s["run_timestamp_utc"])), [])
    gid = base[0]["game_id"]
    next(g for g in s["nfl"] if g["id"] == gid)["home"]["key"] = "CHI"
    cards = P.nfl_cards(s, {}, G.resolve(ROOT, C.parse_utc(s["run_timestamp_utc"])), [])
    assert all(x.get("game_id") != gid for c in cards[:3] for x in c.get("legs") or [c])


# ---------- validator: break a good edition one way at a time ----------
def run_validator(tmp_path, change=None, page=None, mail=None, over=None):
    root = tmp_path / "root"
    shutil.rmtree(root, ignore_errors=True)
    for n in ("config", "inputs", "schemas"):
        shutil.copytree(ROOT / n, root / n)
    if over:
        o = json.loads((root / "inputs/overrides.json").read_text()); over(o); (root / "inputs/overrides.json").write_text(json.dumps(o))
    d = json.loads((OUT / "dashboard_data.json").read_text())
    d["meta"]["dashboard_url"] = "https://example.com/football/"
    if change:
        change(d)
    out = tmp_path / "root/out"
    build_dashboard.build(d, out)
    (out / "dashboard_data.json").write_text(json.dumps(d)); shutil.copy(OUT / "weekly_snapshot.json", out)
    if page: (out / "dashboard.html").write_text(page((out / "dashboard.html").read_text()))
    if mail: (out / "email_body.html").write_text(mail((out / "email_body.html").read_text()))
    p = subprocess.run([sys.executable, str(ROOT / "validate_run.py"), "--dir", str(out), "--root", str(root)], capture_output=True, text=True)
    rep = json.loads((out / "run_report.json").read_text())
    return p.returncode, {k[3:] for k, c in rep.get("checks", {}).items() if not c["pass"]}, rep


@built
def test_validator_passes_a_good_edition(tmp_path):
    code, bad, rep = run_validator(tmp_path)
    assert code == 0 and not bad and rep["gmail_draft_status"] == ("skipped_preview" if rep["preview"] else "ready_to_send")


def _set(path, v):
    def f(d):
        for k in path[:-1]: d = d[k]
        d[path[-1]] = v
    return f


BREAKS = {
    "game_window": _set(["nfl", "rows", 0, "commence"], "2027-01-03T18:00:00Z"),
    "eastern_time": _set(["nfl", "cards", 0, "kickoff_et"], "Sun, Dec 27, 9:05 PM EST"),
    "fbs_only_and_garbage_flag": _set(["cfb", "rows", 0, "away_is_fbs"], False),
    "prices_and_edges": _set(["nfl", "cards", 0, "model_edge_pct"], 9.9),
    "card_fields": _set(["nfl", "cards", 0, "biggest_risk"], ""),
    "game_uniqueness": lambda d: d["nfl"]["cards"][0].update({k: d["nfl"]["cards"][3][k] for k in ("game_id", "commence")}),
    "parlay_math": _set(["nfl", "cards", 2, "combined", "decimal"], 13.0),
    "team_tabs": lambda d: d["bengals"].update(preview="One. Two is here. Three is here."),
    "ohio_legal": lambda d: d["alerts"].append("Buckeyes QB over 249.5 passing yards"),
    "analyst_allowlist": _set(["nfl", "cards", 0, "analyst_pulse"], "Some Show: love this one"),
    "roof_and_weather": lambda d: next(r for r in d["nfl"]["rows"] if r["roof_type"] == "dome").update(weather_text="20 mph wind"),
    "overview_not_copied": lambda d: d["nfl"]["overview"]["highlights"][0].update(text=d["nfl"]["cards"][0]["biggest_risk"]),
    "schema": lambda d: d.update(extra=1),
    "dashboard_url": _set(["meta", "dashboard_url"], "#"),
}


@built
@pytest.mark.parametrize("name", BREAKS)
def test_validator_catches(tmp_path, name):
    code, bad, rep = run_validator(tmp_path, BREAKS[name])
    assert code == 1 and name in bad and rep["gmail_draft_status"] == "skipped_validation_failed"


@built
def test_validator_catches_another_books_number(tmp_path):
    """The best price at another book may never stand in for FanDuel's, and an edge must be the one at the number shown."""
    def swap(d):
        c = next(c for t in ("nfl", "cfb") for c in d[t]["cards"] if "legs" not in c and not c.get("empty") and (c["price"], c["point"]) != (c["basis"]["price"], c["basis"]["point"]))
        c.update({k: c["basis"][k] for k in ("pick_label", "line", "point", "price", "model_edge_pct", "win_prob", "tags")})
    assert "prices_and_edges" in run_validator(tmp_path, swap)[1]
    assert "prices_and_edges" in run_validator(tmp_path, _set(["nfl", "rows", 0, "spread"], 1.5))[1]


@built
def test_validator_catches_html_and_roster_breaks(tmp_path):
    assert "email_safe" in run_validator(tmp_path, mail=lambda t: t.replace("</body>", "<script>1</script></body>"))[1]
    assert "ohio_legal" in run_validator(tmp_path, mail=lambda t: t.replace("</body>", "Buckeyes QB over 249.5 passing yards</body>"))[1]
    assert "email_safe" in run_validator(tmp_path, mail=lambda t: t.replace("</body>", "<!--" + "x" * 93000 + "--></body>"))[1]
    assert "dashboard_safe" in run_validator(tmp_path, page=lambda t: t.replace("</body>", '<img src="https://x.test/a.png"></body>'))[1]
    d = json.loads((OUT / "dashboard_data.json").read_text())
    c = d["cfb"]["cards"][0]
    team = next(g for g in json.loads((OUT / "weekly_snapshot.json").read_text())["cfb"] if g["id"] == c["game_id"])[c["side"] if c["side"] in ("home", "away") else "home"]["key"]
    assert "roster_stability" in run_validator(tmp_path, over=lambda o: o["roster"].update({team: {"qb_out": True}}))[1]


@built
def test_validator_checks_the_bears_tab(tmp_path):
    assert "dashboard_safe" in run_validator(tmp_path, page=lambda t: t.replace('"Chicago Bears",()=>', '"Bears",()=>'))[1]
    assert "team_tabs" in run_validator(tmp_path, lambda d: d["bears"].update(preview="One. Two is here. Three is here."))[1]


def test_page_data_cannot_close_its_own_script():
    assert "<" not in build_dashboard.embed({"x": "</script><img onerror=1>"})


def test_keys_are_trimmed_and_blank_counts_as_missing(monkeypatch):
    monkeypatch.setenv("ODDS_API_KEY", " abc123\n")
    assert S.need_key("ODDS_API_KEY") == "abc123"
    for blank in ("", "  "):
        monkeypatch.setenv("CFBD_API_KEY", blank)
        with pytest.raises(RuntimeError, match="CFBD_API_KEY is not set"):
            S.need_key("CFBD_API_KEY")


# ---------- SP+ and FPI from ESPN ----------
SCHOOLS = [f"School {i}" for i in range(118)] + ["Ohio State", "Miami", "Miami (OH)", "San José State"]


def sp_page(rows, stamp="2026-12-20T17:25:00Z", head="Rating"):
    body = "".join(f"<tr><td>{i}. {n} (8-4)</td><td>{r}</td></tr>" for i, (n, r) in enumerate(rows, 1))
    return f'<title>2026 college football SP+ rankings</title><script>"dateModified":"{stamp}"</script><table><tr><th>Team</th><th>{head}</th></tr>{body}</table>'


def test_sp_plus_page_is_matched_by_name():
    rows = [(f"School {i}", i / 10) for i in range(118)] + [("Ohio St.", 25.1), ("Miami", 23.6), ("Miami-OH", -3.2), ("San Jose St.", -9.0), ("Nowhere Tech", 1.0)]
    now = at("2026-12-26T11:00:00")
    out, _, lost = S.parse_sp_plus(sp_page(rows), 2026, set(SCHOOLS), now, 10)
    assert (out["Ohio State"], out["Miami"], out["Miami (OH)"], out["San José State"]) == (25.1, 23.6, -3.2, -9.0) and lost == ["Nowhere Tech"]
    for bad in (sp_page(rows, stamp="2026-12-10T17:25:00Z"), sp_page(rows, head="Points"), sp_page(rows[:50]), sp_page(rows + [("Ohio St.", 1)]), "<title>Not found</title>"):
        with pytest.raises(RuntimeError):
            S.parse_sp_plus(bad, 2026, set(SCHOOLS), now, 10)


def test_fpi_is_read_by_name_and_refused_when_old(monkeypatch):
    team = lambda n, v: {"team": {"displayName": f"{n} Mascots", "name": "Mascots"}, "categories": [{"name": "resume", "values": [9]}, {"name": "fpi", "values": [1, v]}]}
    feed = {"requestedSeason": {"year": 2026}, "lastUpdated": "2026-12-23T09:00Z", "categories": [{"name": "fpi", "names": ["fpirank", "fpi"]}], "teams": [team(n, 24.549) for n in SCHOOLS]}
    monkeypatch.setattr(S, "get_json", lambda *a: feed)
    assert S.espn_fpi(2026, at("2026-12-26T11:00:00"), 10)["Ohio State"] == 24.5
    for season, day in ((2026, "2027-01-20T11:00:00"), (2025, "2026-12-26T11:00:00")):
        with pytest.raises(RuntimeError):
            S.espn_fpi(season, at(day), 10)


# ---------- look (DESIGN_SPEC.md) ----------
@built
def test_the_email_is_a_snapshot_and_one_button():
    d = json.loads((OUT / "dashboard_data.json").read_text(encoding="utf-8"))
    d["meta"]["game_day"] = []
    sat = V.Page(build_dashboard.email(d))
    text = " ".join(sat.text)
    assert sat.links == [d["meta"]["dashboard_url"]] and d["meta"]["email_snapshot"] in text and "Open the dashboard" in text
    picks = [c["pick_label"] for lg in ("nfl", "cfb") for c in d[lg]["cards"] if not c.get("empty")]
    assert picks and not any(p in text for p in picks)
    for us in (t for t in G.TEAMS if d[t["tab"]]["playing"]):
        d["meta"]["game_day"] = [us["short"]]
        assert d[us["tab"]]["header"]["matchup"] in " ".join(V.Page(build_dashboard.email(d)).text)


@built
def test_validator_catches_a_wrong_email(tmp_path):
    d = json.loads((OUT / "dashboard_data.json").read_text(encoding="utf-8"))
    pick = next(c["pick_label"] for c in d["nfl"]["cards"] if not c.get("empty"))
    for change in (lambda t: t.replace("</body>", f"{pick}</body>"), lambda t: t.replace("</body>", '<a href="https://x.test/">x</a></body>'), lambda t: t.replace("https://example.com/football/", "https://x.test/")):
        assert "email_safe" in run_validator(tmp_path, mail=change)[1]


def test_only_edition_files_post_by_themselves(monkeypatch):
    f = lambda *n: [{"filename": x} for x in n]
    assert E.outside(f("out/index.html", "inputs/editorial.json", "data/odds_history.json", "history_ledger.json")) == []
    assert E.outside(f("out/index.html", "pipeline/picks.py", "config/settings.json", "history_ledger.json.py")) == ["config/settings.json", "history_ledger.json.py", "pipeline/picks.py"]
    assert E.outside([{"filename": "out/a.py", "previous_filename": "validate_run.py"}]) == ["validate_run.py"]


def post_run(monkeypatch, files=("out/index.html",), check="success", post="success", merged=False):
    """Run post_edition against a fake GitHub. Returns what stopped it, and whether it merged."""
    calls, same = [], {"full_name": "a/b"}
    def gh(path, *args):
        if path.endswith("/merge"):
            calls.append(args); return {"sha": "M"}
        if "/files" in path: return [{"filename": n} for n in files]
        if path.startswith("commits/"):
            job, end = ("post", post) if "/M/" in path else ("check", check)
            return {"check_runs": [{"id": 1, "name": job, "status": "completed", "conclusion": end, "html_url": "u"}]}
        return {"base": {"ref": "main", "repo": same}, "head": {"sha": "H", "repo": same}, "changed_files": len(files), "merged": merged, "merge_commit_sha": "M", "state": "closed" if merged else "open"}
    monkeypatch.setattr(E, "gh", gh)
    try:
        E.post(1)
    except RuntimeError as x:
        return str(x), calls
    return None, calls


def test_an_edition_is_posted_only_after_its_check_and_counts_only_when_live(monkeypatch):
    why, calls = post_run(monkeypatch)
    assert why is None and "sha=H" in calls[0]
    assert post_run(monkeypatch, merged=True) == (None, [])
    for bad in ({"check": "failure"}, {"files": ("out/index.html", "run.py")}, {"files": ("inputs/editorial.json",)}):
        why, calls = post_run(monkeypatch, **bad)
        assert why and not calls
    why, calls = post_run(monkeypatch, post="failure")
    assert why and calls  # merged but not live: the email must wait


def test_missing_emblem_does_not_stop_the_page(tmp_path, monkeypatch):
    assert build_dashboard.emblems().count("<template") == 5
    monkeypatch.setitem(build_dashboard.EMBLEMS, "nfl", "not_there")
    assert build_dashboard.emblems().count("<template") == 4 and "emblem-nfl" not in build_dashboard.emblems()


def edition(drop=(), book=None):
    """Rebuild the saved edition from its snapshot. drop: (game id, market) pairs that FanDuel does not offer. book: another sportsbook to show."""
    s = json.loads((OUT / "weekly_snapshot.json").read_text())
    cfg = CFG | {k: s[k] for k in ("season_year", "nfl_phase", "cfb_phase", "cfb_primetime_window", "run_timestamp_utc", "slate_start_utc", "slate_end_utc", "preview", "game_day")}
    cfg |= {"my_book": book or CFG["my_book"]}
    for g in {g["id"]: g for g in s["nfl"] + s["cfb"] + [x for x in s["team_games"].values() if x]}.values():
        mine = {n: {k: v for k, v in b.items() if (g["id"], k) not in drop} for n, b in g["books"].items() if b.get("key") == cfg["my_book"]["key"]}
        g["house_bets"] = N.candidates(mine, g["fair"], MODEL[g["league"]])
    for u, g in s["team_games"].items():
        if g:
            g["house_bets"] = next((x["house_bets"] for x in s["nfl"] + s["cfb"] if x["id"] == g["id"]), g.get("house_bets"))
    return P.make(s, {}, {}, cfg), cfg


def chosen(p):
    """The choice behind every pick: what it was, where it was priced and how it ranked."""
    cards = p["nfl"]["cards"] + p["cfb"]["cards"] + [b for k in ("bengals", "bears", "ohio_state") for b in p[k].get("bets") or []]
    old = lambda x: x.get("basis", x)
    return [([{k: old(x).get(k) for k in ("pick", "point", "price", "book", "edge")} for x in c["legs"]] if "legs" in c else [old(c)[k] for k in ("pick_label", "point", "price", "book", "model_edge_pct", "tags")]) for c in cards if not c.get("empty")]


@built
def test_the_display_book_never_changes_a_pick():
    plain, cfg = edition()
    want = json.dumps(chosen(plain))
    assert json.dumps(chosen(H.apply(plain, cfg))) == want
    for book in ({"key": "draftkings", "name": "DraftKings"}, {"key": "nobody", "name": "Nobody"}):
        other, c2 = edition(book=book)
        assert json.dumps(chosen(H.apply(other, c2))) == want


@built
def test_picks_show_fanduel_or_say_it_has_no_line():
    p, cfg = edition()
    p = H.apply(p, cfg)
    lock = p["nfl"]["cards"][0]
    assert lock["book"] == "FanDuel" and abs(lock["model_edge_pct"] - 100 * (lock["win_prob"] - C.implied(lock["price"]))) < 0.03
    leg = p["nfl"]["cards"][2]["legs"][0]
    q, cfg = edition(drop={(lock["game_id"], lock["market"]), (leg["game_id"], leg["market"])})
    q = H.apply(q, cfg)
    lock2, par = q["nfl"]["cards"][0], q["nfl"]["cards"][2]
    assert lock2["price"] is None and lock2["book"] == "N/A" and lock2["model_edge_pct"] == "N/A" and lock2["basis"]["book"] in lock2["elsewhere"]
    assert par["combined"] is None and par["legs"][0]["price"] is None and par["legs"][0]["basis"]["book"] in par["legs"][0]["elsewhere"]
    d = json.loads((OUT / "dashboard_data.json").read_text())
    d["nfl"]["cards"] = q["nfl"]["cards"]
    pytest.importorskip("jsonschema").validate(d, json.loads((ROOT / "schemas/dashboard_data.schema.json").read_text()))
    # The record uses the shown number, and falls back to the chosen one only when FanDuel has none.
    assert L.graded(lock, "my_book")["price"] == lock["price"] and L.graded(lock, "best")["price"] == lock["basis"]["price"] == L.graded(lock2, "my_book")["price"]
    assert L.graded(par, "my_book")["combined"]["decimal"] == par["basis"]["combined"]["decimal"]


@built
def test_the_college_underdog_is_picked_to_win_outright(tmp_path):
    s = json.loads((OUT / "weekly_snapshot.json").read_text())
    p, cfg = edition()
    dog = H.apply(p, cfg)["cfb"]["cards"][1]
    assert dog["kind"] == "Underdog of the Week" and dog["market"] == "h2h" and dog["basis"]["price"] >= 100 and dog["pick_label"].endswith(" ML")
    e = L.graded(dog, "my_book")
    assert (e["market"], e["price"]) == ("h2h", dog["price"])  # graded as a bet to win, at FanDuel's price
    side = lambda g, sd: g["consensus"]["home_spread"] * (1 if sd == "home" else -1)
    assert side(next(g for g in s["cfb"] if g["id"] == dog["game_id"]), dog["side"]) >= 0.5
    # Only plus prices on the market's underdog count, and the best value comes first.
    game = lambda i, spread, price, edge: {"id": i, "league": "cfb", "weather_risk": "Low", "consensus": {"home_spread": spread}, "home": {"roster": {"badge": "Stable", "score": 0}}, "away": {"roster": {"badge": "Stable", "score": 0}}, "bets": [{"market": "h2h", "side": "home", "price": price, "edge": edge, "p": 0.4}]}
    pool = [(game("a", 3, 130, 1.0), "home"), (game("b", 3, 140, 2.0), "home"), (game("c", -3, 130, 9.0), "home"), (game("d", 1, -102, 9.0), "home")]
    assert [x[1]["id"] for x in P.outright_options(pool)] == ["b", "a"]

    def flip(d):
        c = d["cfb"]["cards"][1]
        c["side"] = "home" if c["side"] == "away" else "away"
    assert "spread_sign" in run_validator(tmp_path, flip)[1]
    assert "spread_sign" in run_validator(tmp_path, _set(["cfb", "cards", 1, "kind"], "Underdog / Cover of the Week"))[1]
    assert "prices_and_edges" in run_validator(tmp_path, _set(["cfb", "cards", 1, "spread_line"], "+9 (-110)"))[1]


def test_a_prop_moves_to_fanduels_number():
    rows = [{"book": "FanDuel", "market": "player_rush_yds", "side": "Over", "who": "A Back", "point": 44.5, "price": -114}]
    b = {"market": "player_rush_yds", "side": "Over", "who": "A Back", "point": 42.5}
    x = H.leg({"pick": "A Back over 42.5 rushing yards", "price": -110, "book": "BetRivers", "edge": 1.0, "mine": P.quote({}, b, CFG, rows)}, CFG)
    assert (x["pick"], x["price"], x["book"], x["edge"]) == ("A Back over 44.5 rushing yards", -114, "FanDuel", None)
    assert P.quote({}, b | {"who": "Someone Else"}, CFG, rows) is None
    assert P.quote({}, b | {"market": "alternate_spreads"}, CFG, [rows[0] | {"market": "alternate_spreads"}]) is None  # never a different alternate line


@pytest.mark.parametrize("market,stat", [("player_rush_yds", "rush"), ("player_reception_yds", "rec")])
def test_a_player_who_barely_gains_yards_gets_no_yardage_leg(market, stat):
    """Dec 25, 2026: a receiver averaging 1 rushing yard was backed to go over 2.5."""
    def legs(yards):
        games = [{"pass": 0, "rush": 0, "rec": 0, "att": 0, "tgt_share": None, "td": 0} | {stat: yards} for _ in range(8)]
        s = {"players": {"players": {"a player": {"name": "A Player", "team": "CHI", "games": games}}, "def_factor": {"GB": {"rush": 1.0, "rec": 1.0}}}}
        g = {"home": {"key": "CHI"}, "away": {"key": "GB"}, "injuries": {"home": [], "away": []}}
        return P.prop_edges(s, g, "over", [{"who": "A Player", "market": market, "side": "Over", "point": 2.5, "price": 144, "book": "FanDuel"}])
    assert legs(1) == [] and legs(9) == []
    assert len(legs(10)) == 1


@pytest.mark.parametrize("lg", ["nfl", "cfb"])
def test_only_the_nfl_parlay_says_when_fanduel_pays_500_or_less(lg):
    """Both cards are titled "Parlay of the Week", so the note goes by league, not by title."""
    legs = [{"pick": f"T{i} ML", "market": "h2h", "side": "home", "point": None, "price": -110, "book": "B", "edge": 0.0, "p": 0.5, "mine": {"pick": f"T{i} ML", "price": -130, "point": None, "p": 0.5, "edge": 0.0}} for i in range(3)]
    card = {"kind": "Parlay of the Week", "pick_label": "", "matchup": "", "line": "", "book": "B", "model_edge_pct": 0.0, "win_prob": 0.125, "tags": [], "legs": legs, "supporting_metrics": [], "biggest_risk": "", "combined": {"decimal": 6.96, "american": 596, "book_implied_prob": 0.144, "model_joint_prob": 0.125}}
    c = H.multi(card, CFG, lg)
    assert c["combined"]["decimal"] < 6
    assert ("window_note" in c) == (lg == "nfl")
