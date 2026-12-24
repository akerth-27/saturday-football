"""Settings plus everything 'auto' works out from the published schedules."""
from __future__ import annotations
import csv, json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from .common import ET, TEAM_TABS, iso, parse_utc


# One entry per team tab. "short" is what the notices, email and subject call the team.
TEAMS = [{"tab": tab, "short": full.split()[-1] if lg == "nfl" else key, "league": lg, "key": key} for key, (tab, full, lg) in TEAM_TABS.items()]


def college_saturday(cfb: list[dict], sat: date) -> bool:
    """Does this Saturday, Eastern Time, have a regular-season or College Football Playoff game? Other bowls do not count."""
    return any((r["season_type"] == "regular" or "College Football Playoff" in (r["notes"] or "")) and parse_utc(r["start_date"]).astimezone(ET).date() == sat for r in cfb)


def main_day(cfb: list[dict], now: datetime) -> date:
    """The day of this week's main edition: Saturday, or Sunday when that Saturday has no college game that counts. Today or later."""
    today = now.astimezone(ET).date()
    sat = today - timedelta(days=1) if today.weekday() == 6 else today + timedelta(days=5 - today.weekday())
    # Without a schedule nobody knows, so it stays on Saturday.
    day = lambda s: s if not cfb or college_saturday(cfb, s) else s + timedelta(days=1)
    return day(sat) if day(sat) >= today else day(sat + timedelta(days=7))


def slate_start(cfb: list[dict], now: datetime) -> datetime:
    """Now on the day of the main edition, otherwise 00:00 ET on the coming one."""
    return max(now, datetime.combine(main_day(cfb, now), time(), ET))


def _next(start: datetime, weekday: int, hour_utc: int) -> datetime:
    """First `weekday` at `hour_utc` strictly after start (Monday is 0)."""
    d = start.astimezone(timezone.utc).replace(hour=hour_utc, minute=0, second=0, microsecond=0)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d if d > start else d + timedelta(days=7)


def nfl_kick(r: dict) -> datetime:
    return datetime.fromisoformat(f"{r['gameday']}T{r['gametime'] or '13:00'}").replace(tzinfo=ET)


def _rows(f: Path) -> list[dict]:
    return list(csv.DictReader(f.open(encoding="utf-8"))) if f.exists() else []


def _phase(games: list[tuple], start: datetime) -> str:
    """Phase of the next seven days, or of the next scheduled game when that week is empty."""
    up = sorted(g for g in games if g[0] > start)
    if not up or up[0][0] - start > timedelta(days=30):
        return "offseason"
    week = [p for t, p in up if t < start + timedelta(days=7)]
    return max(set(week), key=week.count) if week else up[0][1]


NFL_ROUND = {"WC": "Wild Card", "DIV": "Divisional", "CON": "Conference Championship", "SB": "Super Bowl"}


def nfl_week(r: dict) -> str:
    """"Week 16", or the name of the playoff round."""
    return NFL_ROUND.get(r.get("game_type")) or f"Week {r.get('week', '?')}"


def slate_label(nfl: list[dict], start: datetime, end: datetime) -> str:
    """The NFL week or round of this slate, for the email subject. In a playoff gap it is the next round; with no NFL near, the date."""
    up = sorted((r for r in nfl if nfl_kick(r) > start), key=nfl_kick)
    if up and (nfl_kick(up[0]) <= end or up[0]["game_type"] in NFL_ROUND):
        return nfl_week(up[0])
    d = start.astimezone(ET)
    return f"{d:%B} {d.day}"


def playing_today(nfl: list[dict], cfb: list[dict], now: datetime) -> list[str]:
    """Short names of our teams with a kickoff later today, Eastern Time."""
    games = {"nfl": [(nfl_kick(r), r["home_team"], r["away_team"]) for r in nfl], "cfb": [(parse_utc(r["start_date"]), r["home_team"], r["away_team"]) for r in cfb]}
    day = now.astimezone(ET).date()
    return [t["short"] for t in TEAMS if any(t["key"] in (h, a) and k > now and k.astimezone(ET).date() == day for k, h, a in games[t["league"]])]


def game_days(root: Path, now: datetime, days: int = 6) -> list[tuple[str, list[str]]]:
    """Weekdays after today on which one of our teams plays, from the cached schedules. Weekends have their own runs."""
    nfl, cfb = [r for r in _rows(root / "data/raw/nfl_games.csv") if r["gameday"]], [r for r in _rows(root / "data/raw/cfb_schedule.csv") if r["start_date"]]
    day = now.astimezone(ET).replace(hour=0, minute=0, second=0, microsecond=0)
    ds = [day + timedelta(days=i) for i in range(1, days + 1)]
    return [(f"{d:%Y-%m-%d}", t) for d in ds if d.weekday() < 5 and (t := playing_today(nfl, cfb, d))]


def resolve(root: Path, now: datetime, game_day: bool = False) -> dict:
    """game_day: on a day without a main edition, make a full edition from now on if one of our teams plays today."""
    cfg = json.loads((root / "config/settings.json").read_text(encoding="utf-8"))
    et = now.astimezone(ET)
    if cfg["season_year"] == "auto":
        cfg["season_year"] = et.year if et.month >= 3 else et.year - 1
    y = str(cfg["season_year"])
    nfl_rows = [r for r in _rows(root / "data/raw/nfl_games.csv") if r["season"] == y and r["gameday"]]
    cfb_rows = [r for r in _rows(root / "data/raw/cfb_schedule.csv") if r["start_date"]]
    cfg["game_day"] = playing_today(nfl_rows, cfb_rows, now) if game_day and et.date() != main_day(cfb_rows, now) else []
    start = now if cfg["game_day"] else slate_start(cfb_rows, now)
    nfl = [(nfl_kick(r), "regular_season" if r["game_type"] == "REG" else "playoffs") for r in nfl_rows]
    cfb = [(parse_utc(r["start_date"]), "postseason_bowl_cfp" if r["season_type"] == "postseason" else "conf_championships" if "Championship" in (r["notes"] or "") else "regular_season")
           for r in cfb_rows]
    for lg, games in (("nfl", nfl), ("cfb", cfb)):
        if cfg[f"{lg}_phase"] == "auto":
            cfg[f"{lg}_phase"] = _phase(games, start)
    post = cfg["cfb_phase"] == "postseason_bowl_cfp"
    if cfg["cfb_primetime_window"] == "auto":
        cfg["cfb_primetime_window"] = "sat_to_fri" if post else "saturday_only"
    day = start.astimezone(ET).replace(hour=23, minute=59, second=0, microsecond=0)
    fri = day + timedelta(days=(4 - day.weekday()) % 7)
    if start.astimezone(ET).weekday() != 5 and not any(start < t <= fri for t, _ in cfb):
        fri += timedelta(days=7)  # no bowl is left before this Friday, so show the next week of bowls
    auto = {"nfl": _next(start, 1, 5),  # Tuesday 05:00 UTC keeps Monday night and drops Thursday
            "cfb": fri if cfg["cfb_primetime_window"] == "sat_to_fri" else _next(start, 6, 10)}
    cfg["slate_end_utc"] = {lg: cfg["slate_end_utc"].get(lg) or iso(auto[lg]) for lg in ("nfl", "cfb")}
    cfg["slate_label"] = slate_label(nfl_rows, start, parse_utc(cfg["slate_end_utc"]["nfl"]))
    cfg |= {"run_timestamp_utc": iso(now), "slate_start_utc": iso(start), "preview": now < start}
    return cfg


def odds_windows(cfg: dict, now: datetime) -> dict:
    """Slate end, or seven days out if later, so the team tabs can see a weekday game. Slate rows are cut at slate_end_utc."""
    return {lg: (now, max(parse_utc(cfg["slate_end_utc"][lg]), now + timedelta(hours=168))) for lg in ("nfl", "cfb")}
