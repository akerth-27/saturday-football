"""Weekly run.
  python run.py                fetch everything, build, validate
  python run.py --no-fetch     rebuild from the data/raw cache after editing inputs/
  python run.py --game-day     the main edition if it is due today (Saturday, or Sunday when that Saturday has no regular-season or playoff college game); otherwise a full edition if the Bengals, Bears or Ohio State play today; otherwise stop with exit code 3
  python run.py --publish      after a pass, also record this edition's picks in history_ledger.json
Outputs in out/: dashboard_data.json, dashboard.html, index.html (same page), email_body.html, weekly_snapshot.json, run_report.json
Exit code 0 means every check passed. Anything else means do not post the page and do not send the email.
"""
import argparse, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
import build_dashboard
from pipeline import assemble, config, house, ledger, picks, snapshot, sources
from pipeline.common import iso, parse_utc

ROOT = Path(__file__).resolve().parent


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--no-fetch", action="store_true")
    a.add_argument("--publish", action="store_true")
    a.add_argument("--game-day", action="store_true")
    a.add_argument("--now", help="UTC timestamp to use as the run time (testing)")
    a.add_argument("--draft-status", default="", help="passed through to validate_run.py")
    a = a.parse_args()
    now = parse_utc(a.now) if a.now else datetime.now(timezone.utc)
    raw, out = ROOT / "data/raw", ROOT / "out"
    raw.mkdir(parents=True, exist_ok=True); out.mkdir(exist_ok=True)
    if not a.no_fetch:
        season = config.resolve(ROOT, now)["season_year"]
        log = sources.download_files(raw, season)  # schedules first: phases and windows come from them
        cfg = config.resolve(ROOT, now, a.game_day)
        if a.game_day and not cfg["game_day"] and cfg["preview"]:
            print("NOTHING DUE TODAY: no main edition and no game for our teams. Nothing was built.")
            return 3
        log |= sources.fetch_all(raw, cfg, now, config.odds_windows(cfg, now))
        snapshot.fetch_weather(ROOT, cfg, now, log)
        (raw / "fetch_log.json").write_text(json.dumps(log, indent=1))
        for k, v in log.items():
            if not v["ok"]:
                print(f"MISSING {k}: {v['error']}")
    cfg = config.resolve(ROOT, now, a.game_day)
    if a.game_day and not cfg["game_day"] and cfg["preview"]:
        print("NOTHING DUE TODAY: no main edition and no game for our teams. Nothing was built.")
        return 3
    s = snapshot.build(ROOT, cfg, now)
    read = lambda n: json.loads(f.read_text(encoding="utf-8")) if (f := ROOT / "inputs" / n).exists() else {}
    p = house.apply(picks.make(s, read("podcast_notes.json"), read("editorial.json"), cfg), cfg)
    book = ROOT / "history_ledger.json"
    led = ledger.load(book)
    ledger.settle(led, ROOT, cfg["season_year"], iso(now))
    d = assemble.data(s, p, cfg, ledger.scorecard(led, cfg["season_year"]))
    (out / "weekly_snapshot.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    (out / "dashboard_data.json").write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    build_dashboard.build(d, out)
    todo = sorted({g[x]["name"] for g in s["cfb"] for x in ("home", "away") if not g[x]["roster"]["checked"]})
    if todo:
        print(f"ROSTERS NOT CHECKED ({len(todo)}): {', '.join(todo)}")
    for day, teams in config.game_days(ROOT, now):
        print(f"GAME DAY AHEAD {day}: {', '.join(teams)}")
    code = subprocess.run([sys.executable, str(ROOT / "validate_run.py"), "--dir", str(out), "--root", str(ROOT)] + (["--draft-status", a.draft_status] if a.draft_status else [])).returncode
    ledger.save(led, book)  # results of earlier weeks are kept whatever happens to this edition
    if a.publish and code == 0 and not s["preview"]:
        ledger.publish(led, d, cfg["record_price"]); ledger.save(led, book)
        print("Picks recorded in history_ledger.json")
    elif a.publish:
        print("Picks not recorded: " + ("this is a preview" if s["preview"] else "validation failed"))
    return code


if __name__ == "__main__":
    sys.exit(main())
