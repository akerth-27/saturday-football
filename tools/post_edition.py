"""Post one finished edition: merge its pull request once the check passes, then wait until the new page is live.

    python tools/post_edition.py <pull request number>

For scheduled editions only. It refuses a pull request that touches anything but edition files, so design, code and rule changes always wait for Adam.
Safe to run again: a pull request that is already merged is not merged twice.
Exit   0 = the new page is live, so the email may go out. 1 = not live, so send nothing.
"""
from __future__ import annotations
import json, subprocess, sys, time

REPO = "repos/akerth-27/saturday-football"
EDITION = ("out/", "inputs/", "data/", "history_ledger.json")


def gh(path: str, *args: str):
    r = subprocess.run(["gh", "api", f"{REPO}/{path}", *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300])
    return json.loads(r.stdout)


def outside(files: list[dict]) -> list[str]:
    """Changed files that are not part of an edition. A rename counts under both names."""
    names = {n for f in files for n in (f["filename"], f.get("previous_filename")) if n}
    return sorted(n for n in names if not any(n == p or p.endswith("/") and n.startswith(p) for p in EDITION))


def wait_for(sha: str, job: str, minutes: int) -> None:
    """Return when the job passes on this commit. Raise if it fails or takes too long."""
    end = time.monotonic() + 60 * minutes
    while time.monotonic() < end:
        run = max((r for r in gh(f"commits/{sha}/check-runs?per_page=100")["check_runs"] if r["name"] == job and r["conclusion"] != "skipped"), key=lambda r: r["id"], default=None)
        if run and run["status"] == "completed":
            if run["conclusion"] == "success":
                return
            raise RuntimeError(f"the '{job}' job ended as {run['conclusion']}: {run['html_url']}")
        time.sleep(10)
    raise RuntimeError(f"the '{job}' job did not finish within {minutes} minutes")


def post(number: int) -> None:
    pr = gh(f"pulls/{number}")
    if pr["base"]["ref"] != "main" or pr["head"]["repo"]["full_name"] != pr["base"]["repo"]["full_name"]:
        raise RuntimeError("the pull request must go from a branch of this repository to main")
    files = [f for page in range(1, pr["changed_files"] // 100 + 2) for f in gh(f"pulls/{number}/files?per_page=100&page={page}")]
    if len(files) != pr["changed_files"]:
        raise RuntimeError("could not read the full list of changed files")
    if bad := outside(files):
        raise RuntimeError(f"not only an edition, so Adam must merge it. Also changes: {', '.join(bad[:5])}")
    if not any(f["filename"] == "out/index.html" for f in files):
        raise RuntimeError("the pull request does not change the page")
    if pr["merged"]:
        merge = pr["merge_commit_sha"]
    elif pr["state"] != "open":
        raise RuntimeError("the pull request is closed")
    else:
        wait_for(pr["head"]["sha"], "check", 6)
        merge = gh(f"pulls/{number}/merge", "-X", "PUT", "-f", "merge_method=merge", "-f", f"sha={pr['head']['sha']}")["sha"]
    wait_for(merge, "post", 9)


if __name__ == "__main__":
    try:
        post(int(sys.argv[1]))
    except (RuntimeError, KeyError, IndexError, ValueError, OSError) as x:
        print(f"NOT POSTED. Do not send the email. {type(x).__name__}: {x}")
        sys.exit(1)
    print("POSTED. The new page is live, so the email may go out.")
