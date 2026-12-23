"""Convert DraftKings and ESPN records pulled through a Claude connector into the same
data/raw cache the direct fetchers write. Used when the API hosts or keys are not available.
    python tools/import_connector_data.py data/raw export1.json [export2.json ...]
"""
import json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.common import NFL_TABS, iso, parse_utc
from pipeline.sources import Cache

cache = Cache(Path(sys.argv[1]))
MARK = {"Moneyline": "h2h", "Spread": "spreads", "Total": "totals"}
PROPS = {"Passing Yards O/U": "player_pass_yds", "Receiving Yards O/U": "player_reception_yds", "Rushing Yards O/U": "player_rush_yds"}


def ts(d): return iso(datetime.fromtimestamp(d["observed_at_ms"] / 1000, timezone.utc))


def dk_events(d):
    out = []
    for e in d["events"]:
        if e["status"] != "NOT_STARTED":
            continue
        side = {p["name"]: p["venue_role"].lower() for p in e["participants"]}
        b = {}
        for m in e["markets"]:
            k = MARK.get(m["name"])
            s = {(side.get(x["label"]) or x["label"].lower()): x for x in m["selections"]}
            px = lambda n: s[n]["odds"]["american_value"]
            if k == "h2h" and {"home", "away"} <= s.keys():
                b[k] = {"home": px("home"), "away": px("away")}
            elif k == "spreads" and {"home", "away"} <= s.keys():
                b[k] = {"home_point": s["home"]["points"], "home": px("home"), "away": px("away")}
            elif k == "totals" and {"over", "under"} <= s.keys():
                b[k] = {"point": s["over"]["points"], "over": px("over"), "under": px("under")}
        nm = {v: k for k, v in side.items()}
        out.append({"event_id": e["id"], "home": nm["home"], "away": nm["away"], "commence": iso(parse_utc(e["start_date"][:19] + "Z")), "books": {"DraftKings": b | {"key": "draftkings"}}})
    return out


def espn(e):
    st = {"in": "in", "post": "post", "pre": "pre"}[e["status"]["state"]]
    v = e.get("venue") or {}
    r = {"id": e["event_id"], "commence": iso(parse_utc(e["start_time"])), "status": st, "neutral": e["neutral_site"], "venue": v.get("name"), "city": v.get("city"),
         "state": v.get("state"), "indoor": v.get("indoor"), "broadcast": " / ".join(e.get("broadcasts") or []) or None, "note": None}
    for c in e["competitors"]:
        rec = next((x["summary"] for x in c["records"] or [] if x["type"] == "total"), None)
        r[c["home_away"]] = {"abbr": c["abbreviation"], "location": c["location"], "full": c["display_name"], "rank": c["rank"], "record": rec,
                             "score": int(c["score"]) if st == "post" and c["score"] is not None else None}
    return r


props, prop_ts = {}, None
for f in sys.argv[2:]:
    for call in json.loads(Path(f).read_text())["data"]["alexandria"]:
        d, cap = call.get("data"), call["capability"].split("/")[-1]
        if not d:
            continue
        if cap == "league_events":
            cache.put("odds_nfl" if d["league_id"] == "88808" else "odds_cfb", "DraftKings (Ohio)", dk_events(d), ts(d))
        elif cap == "scoreboard":
            cache.put("espn_nfl" if d["league"]["slug"] == "nfl" else "espn_cfb", "ESPN scoreboard", [espn(e) for e in d["events"]], ts(d))
        elif cap == "team_schedule" and d["events"]:
            cache.put("espn_osu", "ESPN team schedule", [espn(e) for e in d["events"]], ts(d))
        elif cap == "injuries" and d["league"] == "nfl":
            cache.put("injuries_nfl", "ESPN injury report", [{"team": t["display_name"], "player": i["display_name"], "pos": i["position"], "status": i["status"], "date": i["date"], "note": i["short_comment"]}
                                                             for t in d["teams"] for i in t["injuries"]], ts(d))
        elif cap == "event_markets":
            prop_ts = ts(d)
            mine = [k for k, (_, full, _) in NFL_TABS.items() if any(p["name"].endswith(full.split()[-1]) for p in d["event"]["participants"])]
            for m in d["markets"]:
                k = next((v for n, v in PROPS.items() if m["name"].endswith(n)), {"Anytime TD Scorer": "player_anytime_td", "Spread Alternate": "alternate_spreads"}.get(m["name"]))
                for s in m["selections"] if k else []:
                    who = m["name"].rsplit(" ", 3)[0] if k in PROPS.values() else s["label"]
                    row = {"market": k, "side": s["label"] if k in PROPS.values() else ("Yes" if k == "player_anytime_td" else s["label"]), "who": who, "point": s.get("points"), "price": s["odds"]["american_value"], "book": "DraftKings"}
                    for t in mine:
                        props.setdefault(t, []).append(row)
for t, rows in props.items():
    cache.put(f"props_{t.lower()}", "DraftKings (Ohio)", rows, prop_ts)
print(sorted(x.name for x in cache.root.glob("*.json")))
