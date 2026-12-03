"""Private, local AMG KID activity reporter. No network, text, or call state."""
import argparse
import json
import os
import stat
import tempfile
import time
from pathlib import Path

STATES = ("working", "researching")
AREAS = ("widget", "mobile", "trading", "github", "widget_controls", "widget_appearance",
         "widget_presence", "widget_deploy", "mobile_connection", "github_publish")
DAY = 86400
MAX_AGE = 14 * DAY
MAX_HISTORY = 40
HISTORY_LIMIT = 8192
ROOT = Path.home() / ".team-agent" / "mac"

def safe_read(path, limit):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            s = os.fstat(f.fileno())
            if (not stat.S_ISREG(s.st_mode) or s.st_nlink != 1
                    or s.st_uid != os.geteuid() or stat.S_IMODE(s.st_mode) != 0o600):
                return None
            if not 0 < s.st_size <= limit:
                return None
            raw = f.read(limit + 1)
            if len(raw) != s.st_size:
                return None
            return json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return None

def history(path, now):
    rows = safe_read(path, HISTORY_LIMIT)
    if not isinstance(rows, list) or len(rows) > MAX_HISTORY:
        return []
    return [r for r in rows if isinstance(r, dict)
            and set(r) == {"at", "phase", "area"}
            and type(r["at"]) is int and now - MAX_AGE <= r["at"] <= now
            and r["phase"] in ("started", "finished") and r["area"] in AREAS]

def write(path, data):
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode()
    fd, filename = tempfile.mkstemp(prefix=".kid-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(filename, path)
    finally:
        if os.path.exists(filename):
            os.unlink(filename)

def event(root, phase, area, state, now):
    current = root / "amg-kid-status.json"
    trail = root / "amg-kid-history.json"
    guard = root / "amg-kid-reporter.json"
    if phase not in ("started", "pulse", "finished") or area not in AREAS or state not in STATES:
        raise ValueError("unapproved event")
    # Commands are issued serially. Only the matching work may renew or end a current lease.
    prior = safe_read(guard, 512)
    matched = prior == {"area": area, "state": state}
    visible = safe_read(current, 512)
    active = isinstance(visible, dict) and type(visible.get("expires_at")) is int and visible["expires_at"] > now
    if phase == "pulse" and (not matched or not active):
        return False
    if phase == "finished" and not matched:
        return False
    if phase == "finished":
        current.unlink(missing_ok=True)
        guard.unlink(missing_ok=True)
    else:
        write(current, {"v":1, "state":state, "issued_at":now, "expires_at":now+40})
        write(guard, {"area":area, "state":state})
    if phase != "pulse":
        rows = history(trail, now)
        row = {"at":now, "phase":phase, "area":area}
        if not rows or rows[-1] != row:
            write(trail, (rows + [row])[-MAX_HISTORY:])
    return True

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("started", "pulse", "finished"))
    parser.add_argument("area", choices=AREAS)
    parser.add_argument("state", choices=STATES, default="working", nargs="?")
    args = parser.parse_args()
    if not event(ROOT, args.phase, args.area, args.state, int(time.time())):
        parser.exit(1, "No matching active work.\n")

if __name__ == "__main__":
    main()
