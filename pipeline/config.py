"""Settings plus everything 'auto' works out from the published schedules."""
from __future__ import annotations
import csv, json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from .common import ET, iso, parse_utc


def slate_start(now: datetime) -> datetime:
    """Run day if it is Saturday, otherwise the coming Saturday 00:00 ET. Never before `now`."""
    d = now.astimezone(ET)
    sat = (d + timedelta(days=(5 - d.weekday()) % 7)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(now, sat)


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


def resolve(root: Path, now: datetime) -> dict:
    cfg = json.loads((root / "config/settings.json").read_text(encoding="utf-8"))
    et = now.astimezone(ET)
    if cfg["season_year"] == "auto":
        cfg["season_year"] = et.year if et.month >= 3 else et.year - 1
    start, y = slate_start(now), str(cfg["season_year"])
    nfl = [(nfl_kick(r), "regular_season" if r["game_type"] == "REG" else "playoffs") for r in _rows(root / "data/raw/nfl_games.csv") if r["season"] == y and r["gameday"]]
    cfb = [(parse_utc(r["start_date"]), "postseason_bowl_cfp" if r["season_type"] == "postseason" else "conf_championships" if "Championship" in (r["notes"] or "") else "regular_season")
           for r in _rows(root / "data/raw/cfb_schedule.csv") if r["start_date"]]
    for lg, games in (("nfl", nfl), ("cfb", cfb)):
        if cfg[f"{lg}_phase"] == "auto":
            cfg[f"{lg}_phase"] = _phase(games, start)
    post = cfg["cfb_phase"] == "postseason_bowl_cfp"
    if cfg["cfb_primetime_window"] == "auto":
        cfg["cfb_primetime_window"] = "sat_to_fri" if post else "saturday_only"
    sat = start.astimezone(ET).replace(hour=0, minute=0, second=0, microsecond=0)
    auto = {"nfl": _next(start, 1, 5),  # Tuesday 05:00 UTC keeps Monday night and drops Thursday
            "cfb": (sat + timedelta(days=6)).replace(hour=23, minute=59) if cfg["cfb_primetime_window"] == "sat_to_fri" else _next(start, 6, 10)}
    cfg["slate_end_utc"] = {lg: cfg["slate_end_utc"].get(lg) or iso(auto[lg]) for lg in ("nfl", "cfb")}
    cfg |= {"run_timestamp_utc": iso(now), "slate_start_utc": iso(start), "preview": now < start}
    return cfg


def odds_windows(cfg: dict, now: datetime) -> dict:
    """Slate end, or seven days out if later, so the Bengals and Ohio State tabs can see a weekday game. Slate rows are cut at slate_end_utc."""
    return {lg: (now, max(parse_utc(cfg["slate_end_utc"][lg]), now + timedelta(hours=168))) for lg in ("nfl", "cfb")}
