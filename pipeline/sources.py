"""Fetch every raw input and cache it, normalised, under data/raw/.

Each cache file is {"source", "fetched_at", "data"}. A source that fails is
recorded as missing; nothing is ever filled in for it.
Environment: ODDS_API_KEY, CFBD_API_KEY (both optional, both recommended).
"""
from __future__ import annotations
import html, json, os, re, unicodedata, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from .common import ET, NFL_TABS, iso, parse_utc

UA = {"User-Agent": "saturday-football-dashboard/1.0"}
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
CFBFASTR = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/cfbfastR_cfb_pbp"
CFB_SCHED = "https://raw.githubusercontent.com/sportsdataverse/cfbfastR-data/main/schedules/csv"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/football"
ODDS = "https://api.the-odds-api.com/v4/sports"
CFBD = "https://api.collegefootballdata.com"


CREDITS: dict = {}  # The Odds API quota headers from the latest call


def get(url: str, headers: dict | None = None, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA | (headers or {})), timeout=timeout) as r:
        for k in ("remaining", "used", "last"):
            if r.headers.get(f"x-requests-{k}") is not None:
                CREDITS[k] = int(float(r.headers[f"x-requests-{k}"]))
        return r.read()


def last_modified(url: str) -> str | None:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA, method="HEAD"), timeout=30) as r:
        return r.headers.get("Last-Modified")


def get_json(url: str, headers: dict | None = None):
    return json.loads(get(url, headers))


class Cache:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.log: dict[str, dict] = {}

    def put(self, name: str, source: str, data, fetched_at: str | None = None):
        doc = {"source": source, "fetched_at": fetched_at or iso(datetime.now(timezone.utc)), "data": data}
        (self.root / f"{name}.json").write_text(json.dumps(doc))

    def read(self, name: str):
        f = self.root / f"{name}.json"
        return json.loads(f.read_text()) if f.exists() else None

    def fetch(self, name: str, source: str, fn):
        """Run fn and cache it. On failure, drop the old copy so stale odds can never be used."""
        try:
            self.put(name, source, fn())
            self.log[name] = {"ok": True}
        except Exception as e:  # noqa: BLE001 - every failure is reported, none is hidden
            (self.root / f"{name}.json").unlink(missing_ok=True)
            # urllib errors do not carry the URL, but strip query strings anyway: keys live there.
            self.log[name] = {"ok": False, "error": re.sub(r"\?\S+", "", f"{type(e).__name__}: {e}")[:200]}


def need_key(name: str) -> str:
    v = os.environ.get(name, "").strip()  # a pasted key often carries a stray space
    if not v:
        raise RuntimeError(f"{name} is not set")
    return v


# ---------- files used as-is ----------
def download_files(root: Path, season: int) -> dict:
    files = {
        "nfl_games.csv": f"{NFLVERSE}/schedules/games.csv",
        f"nfl_pbp_{season}.parquet": f"{NFLVERSE}/pbp/play_by_play_{season}.parquet",
        f"nfl_pbp_{season-1}.parquet": f"{NFLVERSE}/pbp/play_by_play_{season-1}.parquet",
        "nfl_snaps.csv": f"{NFLVERSE}/snap_counts/snap_counts_{season}.csv",
        "nfl_players.csv": f"{NFLVERSE}/stats_player/stats_player_week_{season}.csv",
        f"cfb_pbp_{season}.parquet": f"{CFBFASTR}/play_by_play_{season}.parquet",
        "cfb_schedule.csv": f"{CFB_SCHED}/cfb_schedules_{season}.csv",
    }
    log = {}
    for n, u in files.items():
        try:
            (root / n).write_bytes(get(u, timeout=300))
            log[n] = {"ok": True, "source": u, "fetched_at": iso(datetime.now(timezone.utc))}
            if "releases" in u:
                log[n]["published"] = last_modified(u)
        except Exception as e:  # noqa: BLE001
            log[n] = {"ok": False, "source": u, "error": f"{type(e).__name__}: {e}"[:200]}
    return log


# ---------- The Odds API ----------
def _books(ev: dict) -> dict:
    h, a, out = ev["home_team"], ev["away_team"], {}
    for b in ev.get("bookmakers", []):
        rec = {}
        for m in b["markets"]:
            o = {x["name"]: x for x in m["outcomes"]}
            if m["key"] == "h2h" and h in o and a in o:
                rec["h2h"] = {"home": o[h]["price"], "away": o[a]["price"]}
            elif m["key"] == "spreads" and h in o and a in o:
                rec["spreads"] = {"home_point": o[h]["point"], "home": o[h]["price"], "away": o[a]["price"]}
            elif m["key"] == "totals" and "Over" in o and "Under" in o:
                rec["totals"] = {"point": o["Over"]["point"], "over": o["Over"]["price"], "under": o["Under"]["price"]}
        if rec:
            out[b["title"]] = rec | {"key": b["key"]}
    return out


def _book_param(cfg: dict) -> str:
    """Ten books or fewer count as one region, whichever regions they come from."""
    books = cfg["book_allowlist"] + cfg["sharp_books"]
    if len(books) > 10:
        raise RuntimeError(f"{len(books)} books requested; more than 10 doubles the credit cost")
    return ",".join(books)


def odds_api(sport: str, cfg: dict, frm: datetime, to: datetime) -> list[dict]:
    q = urllib.parse.urlencode({"apiKey": need_key("ODDS_API_KEY"), "bookmakers": _book_param(cfg), "markets": "h2h,spreads,totals", "oddsFormat": "american",
                                "commenceTimeFrom": iso(frm), "commenceTimeTo": iso(to)})
    return [{"event_id": e["id"], "home": e["home_team"], "away": e["away_team"], "commence": e["commence_time"], "books": _books(e)}
            for e in get_json(f"{ODDS}/{sport}/odds?{q}")]


# Point markets only for college. Team yardage markets are never requested: Ohio bars them.
POINT_MARKETS = ["alternate_spreads", "alternate_totals", "team_totals", "spreads_h1", "totals_h1", "spreads_q1", "totals_q1"]
PLAYER_MARKETS = ["player_pass_yds", "player_rush_yds", "player_reception_yds", "player_anytime_td"]


def odds_api_event(sport: str, event_id: str, cfg: dict, player_props: bool) -> list[dict]:
    """Props, alternate and first-half lines for ONE game (the team tabs only)."""
    mk = (["alternate_spreads", "alternate_totals"] + PLAYER_MARKETS) if player_props else POINT_MARKETS
    q = urllib.parse.urlencode({"apiKey": need_key("ODDS_API_KEY"), "bookmakers": ",".join(cfg["book_allowlist"]), "markets": ",".join(mk), "oddsFormat": "american"})
    ev = get_json(f"{ODDS}/{sport}/events/{event_id}/odds?{q}")
    return [{"market": m["key"], "side": o["name"], "who": o.get("description"), "point": o.get("point"), "price": o["price"], "book": b["title"]}
            for b in ev.get("bookmakers", []) for m in b["markets"] for o in m["outcomes"]]


# ---------- ESPN public scoreboard ----------
def _espn_event(e: dict) -> dict:
    c = e["competitions"][0]
    v = c.get("venue", {})
    out = {"id": str(e["id"]), "commence": iso(parse_utc(e["date"])), "status": e["status"]["type"]["state"],
           "neutral": bool(c.get("neutralSite")), "venue": v.get("fullName"), "city": v.get("address", {}).get("city"),
           "state": v.get("address", {}).get("state"), "country": v.get("address", {}).get("country"), "tbd": c.get("timeValid") is False, "indoor": v.get("indoor"),
           "broadcast": " / ".join(n for b in c.get("broadcasts", []) for n in b.get("names", [])) or None,
           "note": next((n.get("headline") for n in c.get("notes", []) if n.get("headline")), None)}
    for x in c["competitors"]:
        t = x["team"]
        rk = (x.get("curatedRank") or {}).get("current")
        rec = next((r["summary"] for r in x.get("records", []) if r.get("type") in ("total", None) or r.get("name") == "overall"), None)
        out[x["homeAway"]] = {"abbr": t["abbreviation"], "location": t.get("location"), "full": t["displayName"],
                              "rank": rk if rk and rk <= 25 else None, "record": rec,
                              "score": int(x["score"]) if e["status"]["type"]["state"] == "post" and x.get("score") not in (None, "") else None}
    return out


def espn_scoreboard(league: str, start: datetime, days: int) -> list[dict]:
    """One request per Eastern date: the feed rejects date ranges."""
    extra = "&groups=80" if league == "college-football" else ""
    out = {}
    for i in range(days + 1):
        d = (start.astimezone(ET) + timedelta(days=i)).strftime("%Y%m%d")
        for e in get_json(f"{ESPN}/{league}/scoreboard?dates={d}&limit=300{extra}")["events"]:
            out[str(e["id"])] = _espn_event(e)
    return sorted(out.values(), key=lambda e: e["commence"])


def espn_team_schedule(league: str, team_id: str, season: int) -> list[dict]:
    out = []
    for st in (2, 3):
        for e in get_json(f"{ESPN}/{league}/teams/{team_id}/schedule?season={season}&seasontype={st}").get("events", []):
            c = e["competitions"][0]
            r = {"id": str(e["id"]), "commence": iso(parse_utc(e["date"])), "status": c["status"]["type"]["state"], "broadcast": None}
            for x in c["competitors"]:
                s = x.get("score")
                r[x["homeAway"]] = {"location": x["team"].get("location"), "full": x["team"]["displayName"], "abbr": x["team"]["abbreviation"],
                                    "score": int(s["value"]) if isinstance(s, dict) and "value" in s else None}
            out.append(r)
    return out


def espn_injuries() -> list[dict]:
    out = []
    for t in get_json(f"{ESPN}/nfl/injuries")["injuries"]:
        for i in t.get("injuries", []):
            a = i["athlete"]
            out.append({"team": t["displayName"], "player": a["displayName"], "pos": (a.get("position") or {}).get("abbreviation"),
                        "status": i["status"], "date": i["date"], "note": i.get("shortComment")})
    return out


# ---------- CFB ratings (paths checked against api.collegefootballdata.com/api-docs.json, v5.34) ----------
def cfbd(path: str, **q) -> list:
    h = {"Authorization": f"Bearer {need_key('CFBD_API_KEY')}", "Accept": "application/json"}
    rows = get_json(f"{CFBD}{path}?{urllib.parse.urlencode(q)}", h)
    if not rows:
        raise RuntimeError(f"{path} returned no rows")
    return rows


def cfbd_ratings(kind: str, season: int) -> dict:
    key = {"sp": "rating", "srs": "rating", "elo": "elo", "fpi": "fpi", "core": "overall"}[kind]
    return {r["team"]: r[key] for r in cfbd(f"/ratings/{kind}", year=season) if r.get("team") and r.get(key) is not None}


def cfbd_resume(season: int) -> dict:
    """ESPN resume ranks carried on the FPI endpoint: Game Control and Strength of Record."""
    return {r["team"]: {"game_control": (r.get("resumeRanks") or {}).get("gameControl"), "sor_rank": (r.get("resumeRanks") or {}).get("strengthOfRecord")} for r in cfbd("/ratings/fpi", year=season)}


def cfbd_teams(season: int) -> dict:
    return {r["school"]: {"lat": (r.get("location") or {}).get("latitude"), "lon": (r.get("location") or {}).get("longitude"), "tz": (r.get("location") or {}).get("timezone")} for r in cfbd("/teams/fbs", year=season)}


def cfbd_cfp_ranks(season: int) -> dict:
    wk = max((w for w in cfbd("/rankings", year=season, poll="cfp") if w["polls"]), key=lambda w: (w["seasonType"] == "postseason", w["week"]))
    return {r["school"]: r["rank"] for p in wk["polls"] if "playoff" in p["poll"].lower() for r in p["ranks"]}


def cfbd_advanced(season: int) -> dict:
    """Second source for metrics the play-by-play file could not supply."""
    out = {}
    for r in cfbd("/stats/season/advanced", year=season, excludeGarbageTime="true"):
        t = out[r["team"]] = {}
        for side, k in (("offense", "off"), ("defense", "def")):
            o = r[side]
            t |= {f"{k}_line_yards": o.get("lineYards"), f"{k}_success": o.get("successRate"), f"{k}_finish": o.get("pointsPerOpportunity"), f"{k}_havoc": (o.get("havoc") or {}).get("total")}
    return out


def cfbd_havoc(season: int) -> dict:
    tot: dict = {}
    for r in cfbd("/stats/game/havoc", year=season):
        for side, k in (("offense", "off"), ("defense", "def")):
            o = r.get(side) or {}
            n = tot.setdefault(r["team"], {}).setdefault(k, [0.0, 0.0])
            n[0] += o.get("totalHavocEvents") or 0; n[1] += o.get("totalPlays") or 0
    return {t: {f"{k}_havoc": e / p if p else None for k, (e, p) in v.items()} for t, v in tot.items()}


def cfbd_returning(season: int) -> dict:
    return {r["team"]: r.get("percentPPA") for r in cfbd("/player/returning", year=season)}


def cfbd_lines(season: int, phase: str) -> dict:
    """Opening and latest lines by game, used for openers and for closing line value."""
    st = "postseason" if phase == "postseason_bowl_cfp" else "regular"
    out = {}
    for g in cfbd("/lines", year=season, seasonType=st):
        ls = [x for x in g.get("lines", []) if x.get("spread") is not None]
        if ls:
            x = next((x for x in ls if x["provider"].lower().startswith("draftkings")), ls[0])
            out[str(g["id"])] = {k: x.get(k) for k in ("provider", "spread", "spreadOpen", "overUnder", "overUnderOpen", "homeMoneyline", "awayMoneyline")}
    return out


# ---------- SP+ and FPI straight from ESPN, used when CFBD has not supplied them ----------
def _fresh(published: str, now: datetime, max_days: int, what: str):
    age = now - parse_utc(published)
    if age > timedelta(days=max_days):
        raise RuntimeError(f"{what} was last updated {age.days} days ago; the limit is {max_days}")


def espn_fpi(season: int, now: datetime, max_days: int) -> dict:
    """The feed behind espn.com/college-football/fpi. The value is found by its name, never by its position on the page."""
    d = get_json(f"https://site.api.espn.com/apis/fitt/v3/sports/football/college-football/powerindex?region=us&lang=en&season={season}&limit=300")
    if d["requestedSeason"]["year"] != season:
        raise RuntimeError(f"ESPN returned {d['requestedSeason']['year']} FPI, not {season}")
    _fresh(d["lastUpdated"], now, max_days, "ESPN FPI")
    i, out = next(c for c in d["categories"] if c["name"] == "fpi")["names"].index("fpi"), {}
    for r in d["teams"]:
        v = next(c for c in r["categories"] if c["name"] == "fpi")["values"][i]
        if v is not None:
            out[r["team"]["displayName"].removesuffix(r["team"]["name"]).strip()] = round(float(v), 1)
    if len(out) < 100:
        raise RuntimeError(f"ESPN FPI: read only {len(out)} teams")
    return out


# ESPN's SP+ table shortens many school names. Anything not listed here must match a school name exactly.
SP_NAMES = {"jmu": "James Madison", "n dakota state": "North Dakota State", "ga southern": "Georgia Southern", "s carolina": "South Carolina", "jax state": "Jacksonville State", "n carolina": "North Carolina", "wmu": "Western Michigan",
            "miss state": "Mississippi State", "la tech": "Louisiana Tech", "fau": "Florida Atlantic", "va tech": "Virginia Tech", "ecu": "East Carolina", "w virginia": "West Virginia", "kennesaw": "Kennesaw State", "mtsu": "Middle Tennessee",
            "fiu": "Florida International", "coastal caro": "Coastal Carolina", "s alabama": "South Alabama", "ga tech": "Georgia Tech", "boston coll": "Boston College", "cmu": "Central Michigan", "wash state": "Washington State",
            "wku": "Western Kentucky", "so miss": "Southern Miss", "odu": "Old Dominion", "emu": "Eastern Michigan", "bgsu": "Bowling Green", "n mex state": "New Mexico State", "ulm": "UL Monroe", "sac state": "Sacramento State",
            "n illinois": "Northern Illinois", "usf": "South Florida", "umass": "Massachusetts", "miami ohio": "Miami (OH)", "appalachian state": "App State", "niu": "Northern Illinois", "utsa": "UTSA"}


def _school(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9& ]", "", s.replace("-", " ")).strip()
    return re.sub(r" st$", " state", s)


def parse_sp_plus(page: str, season: int, schools: set[str], now: datetime, max_days: int) -> tuple[dict, str, list[str]]:
    """Ratings, publish date and unmatched names from the raw HTML of ESPN's SP+ article. Raises instead of guessing."""
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S)
    if not title or "SP+" not in title[1] or str(season) not in title[1]:
        raise RuntimeError(f"this is not ESPN's {season} SP+ page")
    stamp = re.search(r'"dateModified"\s*:\s*"([^"]+)"', page) or re.search(r'name="DC\.date\.issued"\s+content="([^"]+)"', page)
    if not stamp:
        raise RuntimeError("the SP+ page shows no date")
    _fresh(stamp[1], now, max_days, "ESPN SP+")
    known, out, lost = {_school(x): x for x in schools}, {}, []
    for t in re.findall(r"<table.*?</table>", page, re.S):
        rows = [[html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)] for r in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S)]
        if not rows or rows[0][:2] != ["Team", "Rating"]:
            continue
        for r in rows[1:]:
            m = re.fullmatch(r"\d+\.\s*(.+?)\s*\(\d+-\d+\)", r[0])
            if not m or len(r) != len(rows[0]):
                raise RuntimeError(f"unexpected SP+ row: {r[:2]}")
            k = _school(m[1])
            team = known.get(k) or known.get(_school(SP_NAMES.get(k, "")))
            if not team:
                lost.append(m[1])
            elif team in out:
                raise RuntimeError(f"two SP+ rows matched {team}")
            else:
                out[team] = float(r[1].replace("\u2212", "-"))
    if len(out) < 100:
        raise RuntimeError(f"ESPN SP+: read only {len(out)} teams")
    return out, stamp[1], lost


def fbs_schools(root: Path) -> set[str]:
    import csv
    with (root / "cfb_schedule.csv").open(encoding="utf-8") as f:
        return {r[f"{s}_team"] for r in csv.DictReader(f) for s in ("home", "away") if r[f"{s}_division"] == "fbs"}


def put_sp_plus(c: Cache, page: str, season: int, now: datetime, max_days: int) -> list[str]:
    out, stamp, lost = parse_sp_plus(page, season, fbs_schools(c.root), now, max_days)
    d = parse_utc(stamp).astimezone(ET)
    c.put("espn_sp", f"ESPN SP+ ({d:%b} {d.day})", out)
    return lost


def _table(url: str) -> list[list[str]]:
    html = get(url).decode("utf-8", "replace")
    return [[re.sub(r"<[^>]+>", "", c).replace("&nbsp;", " ").replace("&amp;", "&").strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)] for r in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)]


def bcf(page: str, want: tuple) -> dict:
    """One BCF Toys table. Columns are found by header name, so a layout change fails loudly instead of misreading."""
    rows = _table(f"https://bcftoys.com/{page}")
    hd = next((r for r in rows if "Team" in r and want[0] in r), None)
    if not hd or any(c not in hd for c in want):
        raise RuntimeError(f"{page}: expected columns not found")
    out = {}
    for r in rows:
        if len(r) == len(hd) and r != hd:
            try:
                out[r[hd.index("Team")]] = {c: float(r[hd.index(c)]) for c in want}
            except ValueError:
                continue
    if len(out) < 100:
        raise RuntimeError(f"{page}: parsed only {len(out)} teams")
    return out


def bcf_all(season: int) -> dict:
    """In-season FEI. The pfei page is a preseason projection, so it is only a fallback before fei exists."""
    try:
        fei, src = bcf(f"{season}-fei", ("FEI", "OFEI", "DFEI", "SFEI", "ELS", "GLS", "ALS", "EWD", "GWD", "AWD")), "fei"
    except Exception:  # noqa: BLE001
        fei, src = bcf(f"{season}-pfei", ("FEI", "OFEI", "DFEI", "SFEI", "ELS", "GLS", "ALS", "EWD", "GWD", "AWD")), "pfei"
    fpv = bcf(f"{season}-fpv", ("NFP", "OFP", "DFP")) if src == "fei" else {}
    return {t: v | fpv.get(t, {}) | {"table": src} for t, v in fei.items()}


# ---------- weather ----------
def geocode(city: str, state: str | None, country: str | None = None) -> tuple[float, float]:
    us = country in (None, "", "USA", "United States")
    hits = get_json("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({"name": city, "count": 20} | ({"country_code": "US"} if us else {}))).get("results", [])
    full = US_STATES.get(state or "", state)
    h = next((x for x in hits if (x.get("admin1") == full if us else x.get("country") == country)), None)
    if not h:
        raise RuntimeError(f"cannot place {city}, {state or country}")
    return h["latitude"], h["longitude"]


def open_meteo(lat: float, lon: float, t: datetime) -> dict:
    q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "hourly": "temperature_2m,precipitation_probability,precipitation,wind_speed_10m,wind_gusts_10m",
                                "temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "precipitation_unit": "inch", "timeformat": "unixtime", "timezone": "UTC",
                                "start_date": f"{t:%Y-%m-%d}", "end_date": f"{t + timedelta(hours=4):%Y-%m-%d}"})
    h = get_json(f"https://api.open-meteo.com/v1/forecast?{q}")["hourly"]
    i = h["time"].index(int(t.replace(minute=0, second=0).timestamp()))
    hrs = slice(i, i + 4)
    return {"temp_f": round(h["temperature_2m"][i]), "wind_mph": round(max(h["wind_speed_10m"][hrs])), "gust_mph": round(max(h["wind_gusts_10m"][hrs])),
            "precip_pct": max(x or 0 for x in h["precipitation_probability"][hrs]), "precip_in": round(sum(x or 0 for x in h["precipitation"][hrs]), 2), "source": "Open-Meteo"}


def nws(lat: float, lon: float, t: datetime) -> dict:
    """US backup. The hourly feed reaches about six and a half days and has no rain amount."""
    u = get_json(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}")["properties"]["forecastHourly"]
    ps = [p for p in get_json(u)["properties"]["periods"] if t - timedelta(hours=1) < parse_utc(p["startTime"]) < t + timedelta(hours=4)]
    if not ps:
        raise RuntimeError("kickoff is beyond the forecast range")
    wind = lambda p: max(int(x) for x in re.findall(r"\d+", p["windSpeed"]) or [0])
    return {"temp_f": ps[0]["temperature"], "wind_mph": max(map(wind, ps)), "gust_mph": None, "precip_pct": max((p["probabilityOfPrecipitation"]["value"] or 0) for p in ps), "precip_in": None, "source": "National Weather Service"}


def forecast(lat: float, lon: float, commence: str) -> dict:
    t = parse_utc(commence)
    try:
        return open_meteo(lat, lon, t)
    except Exception as e:  # noqa: BLE001
        try:
            return nws(lat, lon, t)
        except Exception as e2:  # noqa: BLE001
            raise RuntimeError(f"Open-Meteo: {e}; National Weather Service: {e2}") from e2


US_STATES = dict(zip("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split(),
    "Alabama,Alaska,Arizona,Arkansas,California,Colorado,Connecticut,Delaware,Florida,Georgia,Hawaii,Idaho,Illinois,Indiana,Iowa,Kansas,Kentucky,Louisiana,Maine,Maryland,Massachusetts,Michigan,Minnesota,Mississippi,Missouri,Montana,Nebraska,Nevada,New Hampshire,New Jersey,New Mexico,New York,North Carolina,North Dakota,Ohio,Oklahoma,Oregon,Pennsylvania,Rhode Island,South Carolina,South Dakota,Tennessee,Texas,Utah,Vermont,Virginia,Washington,West Virginia,Wisconsin,Wyoming,District of Columbia".split(",")))


# ---------- podcasts ----------
def podcast_descriptions(shows: dict, now: datetime, days: int) -> dict:
    """Episode descriptions from the past few days. Raw text only: inputs/podcast_notes.json is written from it by a reader, never guessed."""
    import xml.etree.ElementTree as X
    from email.utils import parsedate_to_datetime
    out = {"feeds": {}, "episodes": []}
    for show, v in shows.items():
        try:
            feed = v["feed"]
            if not feed:
                hits = get_json("https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": show, "media": "podcast", "limit": 5}))["results"]
                feed = next(h["feedUrl"] for h in hits if h.get("feedUrl") and h.get("collectionName", "").lower().startswith(show.lower()[:18]))
            for it in X.fromstring(get(feed)).iter("item"):
                d = parsedate_to_datetime(it.findtext("pubDate"))
                d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)  # "-0000" is parsed without a zone
                if now - timedelta(days=days) <= d <= now:
                    out["episodes"].append({"show": show, "episode_title": it.findtext("title"), "published_at_utc": iso(d), "source_url": it.findtext("link") or feed, "description": re.sub(r"<[^>]+>", " ", it.findtext("description") or "")[:4000]})
            out["feeds"][show] = "ok"
        except Exception as e:  # noqa: BLE001
            out["feeds"][show] = f"unavailable ({type(e).__name__})"
    if not any(x == "ok" for x in out["feeds"].values()):
        raise RuntimeError("no podcast feed could be read")
    return out


def fetch_all(root: Path, cfg: dict, now: datetime, windows: dict) -> dict:
    """windows: {league: (first kickoff, last kickoff)} for the odds calls."""
    c, s = Cache(root), cfg["season_year"]
    for lg, sport in (("nfl", "americanfootball_nfl"), ("cfb", "americanfootball_ncaaf")):
        if cfg[f"{lg}_phase"] != "offseason":
            c.fetch(f"odds_{lg}", "The Odds API", lambda sport=sport, lg=lg: odds_api(sport, cfg, *windows[lg]))
    since = now - timedelta(days=6)
    c.fetch("espn_nfl", "ESPN scoreboard", lambda: espn_scoreboard("nfl", since, 17))
    c.fetch("espn_cfb", "ESPN scoreboard", lambda: espn_scoreboard("college-football", since, 17))
    c.fetch("espn_osu", "ESPN team schedule", lambda: espn_team_schedule("college-football", "194", s))
    c.fetch("injuries_nfl", "ESPN injury report", espn_injuries)
    for k in ("sp", "fpi", "srs", "elo", "core"):
        c.fetch(f"cfbd_{k}", "CollegeFootballData", lambda k=k: cfbd_ratings(k, s))
    for k, fn in (("resume", cfbd_resume), ("teams", cfbd_teams), ("cfp", cfbd_cfp_ranks), ("advanced", cfbd_advanced), ("havoc", cfbd_havoc), ("returning", cfbd_returning)):
        c.fetch(f"cfbd_{k}", "CollegeFootballData", lambda fn=fn: fn(s))
    c.fetch("cfbd_lines", "CollegeFootballData", lambda: cfbd_lines(s, cfg["cfb_phase"]))
    c.fetch("espn_fpi", "ESPN FPI", lambda: espn_fpi(s, now, cfg["ratings_max_age_days"]))
    # www.espn.com is not reachable from here, so the weekly run saves the page and loads it with tools/import_sp_plus.py.
    (root / "espn_sp.json").unlink(missing_ok=True)
    c.log["espn_sp"] = {"ok": False, "error": "not loaded yet: save the page, then run tools/import_sp_plus.py"}
    c.fetch("fei", "BCF Toys", lambda: bcf_all(s))
    c.fetch("podcast_raw", "Podcast RSS", lambda: podcast_descriptions(cfg["podcasts"]["nfl"] | cfg["podcasts"]["cfb"], now, cfg["podcast_max_age_days"]))
    # Single-game markets: the team tabs only.
    for name, src, sport, team, props in (*((f"props_{k.lower()}", "odds_nfl", "americanfootball_nfl", full, True) for k, (_, full, _) in NFL_TABS.items()),
                                          ("props_osu", "odds_cfb", "americanfootball_ncaaf", "Ohio State Buckeyes", cfg["prop_mode"] == "national_fun")):
        ev = next((e for e in (c.read(src) or {}).get("data", []) if team in (e["home"], e["away"]) and now < parse_utc(e["commence"]) <= now + timedelta(hours=168)), None)
        if ev:
            c.fetch(name, "The Odds API", lambda: odds_api_event(sport, ev["event_id"], cfg, props))
        else:
            (root / f"{name}.json").unlink(missing_ok=True)
    if CREDITS:
        c.put("odds_credits", "The Odds API", dict(CREDITS))
    return c.log
