"""Load SP+ from a saved copy of ESPN's SP+ article (settings.json: sp_plus_url).
    python tools/import_sp_plus.py data/raw page.html
The file is the page's raw HTML, or the JSON a page reader saved with the HTML under "rawHtml".
Run it after `python run.py` and before `python run.py --no-fetch`. If the page is old, changed or unreadable,
nothing is loaded, SP+ stays N/A and the exit code is 1.
"""
import json, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import config
from pipeline.sources import Cache, put_sp_plus

raw, page, now = Path(sys.argv[1]), Path(sys.argv[2]).read_text(encoding="utf-8"), datetime.now(timezone.utc)
cfg, cache, log_f = config.resolve(ROOT, now), Cache(raw), raw / "fetch_log.json"
if page.lstrip().startswith("{"):
    d = json.loads(page)
    page = d.get("rawHtml") or d.get("data", {}).get("rawHtml") or ""
log = json.loads(log_f.read_text()) if log_f.exists() else {}
try:
    lost = put_sp_plus(cache, page, cfg["season_year"], now, cfg["ratings_max_age_days"])
    log["espn_sp"] = {"ok": True}
    print(f"SP+ loaded for {len(cache.read('espn_sp')['data'])} teams." + (f" No school matched: {', '.join(lost)}" if lost else ""))
except Exception as e:  # noqa: BLE001 - a page that cannot be read leaves SP+ at N/A
    (raw / "espn_sp.json").unlink(missing_ok=True)
    log["espn_sp"] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:200]}
    print(f"SP+ NOT LOADED, it will read N/A: {e}")
log_f.write_text(json.dumps(log, indent=1))
sys.exit(0 if log["espn_sp"]["ok"] else 1)
