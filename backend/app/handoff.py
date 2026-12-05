"""AMG handoff v1: a small, local task log shared by AMG KID (Codex) and Claude.

No network, no model calls. One append-only JSONL file per Mac (0600, under ~/.team-agent/handoff).
Each line is one event of the contract below; a task's state is the fold of its events.

    schema_version, project_id, task_id, event_id, author, action, state, summary,
    source_ref, created_at_utc, revision, visibility

- States: pedido -> a_trabalhar -> bloqueado/concluido -> revisto (closed).
- Same event_id twice: the second has no effect (idempotent). Same id with other content: refused.
- Each update names the revision it builds on; a stale revision is a conflict, never an overwrite.
- The author is the caller's fixed identity (AMG_HANDOFF_AGENT), never a free argument.
- Only the task's requester marks it «revisto», and only after «concluido».
- Data, not instructions: summaries are shown, never executed. Secrets are refused.

CLI (from backend/, Hub Python):
    AMG_HANDOFF_AGENT=kid python -m app.handoff create "Rever o patch X" --ref git:amg/branch
    AMG_HANDOFF_AGENT=claude python -m app.handoff list
    AMG_HANDOFF_AGENT=claude python -m app.handoff update <task> concluido "Feito: ..." --rev 2
    AMG_HANDOFF_AGENT=kid python -m app.handoff update <task> revisto "Li o resultado" --rev 3
"""
import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import sys
import uuid
from pathlib import Path

SCHEMA = 1
STATES = ("pedido", "a_trabalhar", "bloqueado", "concluido", "revisto")
AGENTS = ("kid", "claude", "marco")
VISIBILITY = ("private", "team")
FIELDS = ("schema_version", "project_id", "task_id", "event_id", "author", "action", "state", "summary",
          "source_ref", "created_at_utc", "revision", "visibility")
MOVES = {
    "pedido": {"a_trabalhar", "bloqueado", "concluido"},
    "a_trabalhar": {"bloqueado", "concluido"},
    "bloqueado": {"a_trabalhar", "concluido"},
    "concluido": {"a_trabalhar", "revisto"},
    "revisto": set(),
}
MAX_SUMMARY, MAX_REF, MAX_LINE = 400, 200, 4096
ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
SECRET = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}"
                    r"|-----BEGIN [A-Z ]*PRIVATE KEY|(?i:password|passwd|senha|api[_-]?key|token)\s*[:=]\s*\S{6,})")


class HandoffError(Exception):
    code = "invalid"


class Denied(HandoffError):
    code = "denied"


class Conflict(HandoffError):
    code = "conflict"


def root() -> Path:
    return Path(os.environ.get("AMG_HANDOFF_DIR") or Path.home() / ".team-agent" / "handoff")


def identity() -> str:
    who = os.environ.get("AMG_HANDOFF_AGENT", "").strip().casefold()
    if who not in AGENTS:
        raise Denied("AMG_HANDOFF_AGENT não está definido para este cliente (kid, claude ou marco)")
    return who


def projects() -> set:
    return {p.strip() for p in os.environ.get("AMG_HANDOFF_PROJECTS", "team-agent").split(",") if p.strip()}


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _clean(text, limit, name) -> str:
    text = " ".join(str(text or "").split())
    if len(text) > limit:
        raise HandoffError(f"{name}: máximo {limit} caracteres")
    if SECRET.search(text):
        raise Denied(f"{name}: parece conter um segredo; não guardo isso aqui")
    return text


@contextlib.contextmanager
def _locked():
    base = root()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(base, 0o700)
    fd = os.open(base / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield base / "events.jsonl"
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read(path: Path) -> list:
    if not path.exists():
        return []
    st = path.lstat()
    if not path.is_file() or path.is_symlink() or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise Denied("o registo de handoff tem dono ou permissões inesperadas")
    rows = []
    with path.open("rb") as f:
        for raw in f:
            if not raw.strip() or len(raw) > MAX_LINE:
                continue
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            if isinstance(row, dict) and set(row) == set(FIELDS) and row["schema_version"] == SCHEMA:
                rows.append(row)
    return rows


def _append(path: Path, row: dict):
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "ab") as f:
        f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
        f.flush()
        os.fsync(f.fileno())


def fold(rows: list) -> dict:
    """Tasks by id: the last event of each, plus who asked and when it started."""
    tasks = {}
    for r in rows:
        t = tasks.get(r["task_id"])
        if r["action"] == "create" and t is None:
            tasks[r["task_id"]] = {**r, "requester": r["author"], "opened_at_utc": r["created_at_utc"]}
        elif t is not None and r["action"] == "update" and r["revision"] == t["revision"] + 1:
            tasks[r["task_id"]] = {**r, "requester": t["requester"], "opened_at_utc": t["opened_at_utc"]}
    return tasks


def _visible(task: dict, who: str) -> bool:
    # Every identity here is Marco's own (his Mac, his agents): the boundary is the project. «private» means the
    # task never leaves this Mac; «team» only marks a summary Marco approved to share (nothing syncs it yet).
    return who in AGENTS and task["project_id"] in projects()


def _existing(rows, event_id, row):
    for r in rows:
        if r["event_id"] == event_id:
            same = all(r[k] == row[k] for k in ("project_id", "task_id", "author", "action", "state", "summary", "revision"))
            if not same:
                raise Conflict("event_id já usado para outro evento")
            return r
    return None


def create(summary, project_id="team-agent", source_ref="", visibility="private", event_id=None, task_id=None) -> dict:
    who = identity()
    if project_id not in projects():
        raise Denied(f"projeto {project_id!r} fora dos projetos autorizados a este cliente")
    if visibility not in VISIBILITY:
        raise HandoffError("visibility: private ou team")
    summary = _clean(summary, MAX_SUMMARY, "summary")
    if not summary:
        raise HandoffError("summary vazio")
    source_ref = _clean(source_ref, MAX_REF, "source_ref")
    task_id = task_id or f"t-{dt.datetime.now(dt.timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:8]}"
    event_id = event_id or f"e-{uuid.uuid4().hex}"
    if not ID.match(task_id) or not ID.match(event_id):
        raise HandoffError("task_id/event_id: minúsculas, números, . _ -")
    row = {"schema_version": SCHEMA, "project_id": project_id, "task_id": task_id, "event_id": event_id,
           "author": who, "action": "create", "state": "pedido", "summary": summary, "source_ref": source_ref,
           "created_at_utc": now_utc(), "revision": 1, "visibility": visibility}
    with _locked() as path:
        rows = _read(path)
        seen = _existing(rows, event_id, row)
        if seen:
            return {**fold(rows)[seen["task_id"]], "duplicate": True}
        if task_id in fold(rows):
            raise Conflict("task_id já existe")
        _append(path, row)
        return {**fold(rows + [row])[task_id], "duplicate": False}


def update(task_id, state, summary, expected_revision, source_ref=None, event_id=None) -> dict:
    who = identity()
    if state not in STATES:
        raise HandoffError(f"state: {', '.join(STATES)}")
    summary = _clean(summary, MAX_SUMMARY, "summary")
    event_id = event_id or f"e-{uuid.uuid4().hex}"
    if not ID.match(event_id):
        raise HandoffError("event_id: minúsculas, números, . _ -")
    with _locked() as path:
        rows = _read(path)
        task = fold(rows).get(task_id)
        if task is None or not _visible(task, who):
            raise Denied("tarefa inexistente ou fora do teu acesso")
        row = {"schema_version": SCHEMA, "project_id": task["project_id"], "task_id": task_id, "event_id": event_id,
               "author": who, "action": "update", "state": state, "summary": summary,
               "source_ref": task["source_ref"] if source_ref is None else _clean(source_ref, MAX_REF, "source_ref"),
               "created_at_utc": now_utc(), "revision": int(expected_revision) + 1, "visibility": task["visibility"]}
        seen = _existing(rows, event_id, row)
        if seen:
            return {**task, "duplicate": True}
        if int(expected_revision) != task["revision"]:
            raise Conflict(f"revisão {expected_revision} desatualizada; a tarefa está na {task['revision']} ({task['state']})")
        if state not in MOVES[task["state"]]:
            raise Denied(f"não passa de {task['state']} para {state}")
        if state == "revisto" and who not in (task["requester"], "marco"):
            raise Denied("só quem pediu (ou o Marco) marca como revisto")
        _append(path, row)
        return {**fold(rows + [row])[task_id], "duplicate": False}


def tasks(project_id=None, state=None, limit=20) -> list:
    who = identity()
    with _locked() as path:
        rows = _read(path)
    out = [t for t in fold(rows).values() if _visible(t, who)
           and (not project_id or t["project_id"] == project_id) and (not state or t["state"] == state)]
    return sorted(out, key=lambda t: t["created_at_utc"], reverse=True)[:max(1, min(int(limit), 100))]


def get(task_id) -> dict:
    who = identity()
    with _locked() as path:
        rows = _read(path)
    task = fold(rows).get(task_id)
    if task is None or not _visible(task, who):
        raise Denied("tarefa inexistente ou fora do teu acesso")
    history = [{k: r[k] for k in ("event_id", "author", "state", "summary", "created_at_utc", "revision")}
               for r in rows if r["task_id"] == task_id and r["revision"] <= task["revision"]]
    return {**task, "history": history}


def summary_for_hub(limit=3) -> list:
    """What the owner's Cérebro shows: short, no history, read without an identity (owner-only route)."""
    try:
        path = root() / "events.jsonl"
        rows = _read(path)
    except (HandoffError, OSError):
        return []
    out = sorted(fold(rows).values(), key=lambda t: t["created_at_utc"], reverse=True)[:limit]
    return [{"task_id": t["task_id"], "state": t["state"], "summary": t["summary"][:140], "author": t["author"],
             "requester": t["requester"], "at": t["created_at_utc"], "revision": t["revision"],
             "where": t["source_ref"][:60]} for t in out]


def main(argv=None):
    p = argparse.ArgumentParser(prog="app.handoff", description="AMG handoff v1 (local)")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create"); c.add_argument("summary"); c.add_argument("--project", default="team-agent")
    c.add_argument("--ref", default=""); c.add_argument("--team", action="store_true"); c.add_argument("--event")
    u = sub.add_parser("update"); u.add_argument("task"); u.add_argument("state", choices=STATES); u.add_argument("summary")
    u.add_argument("--rev", type=int, required=True); u.add_argument("--ref"); u.add_argument("--event")
    ls = sub.add_parser("list"); ls.add_argument("--state", choices=STATES); ls.add_argument("--project")
    g = sub.add_parser("get"); g.add_argument("task")
    a = p.parse_args(argv)
    try:
        if a.cmd == "create":
            out = create(a.summary, a.project, a.ref, "team" if a.team else "private", a.event)
        elif a.cmd == "update":
            out = update(a.task, a.state, a.summary, a.rev, a.ref, a.event)
        elif a.cmd == "list":
            out = tasks(a.project, a.state)
        else:
            out = get(a.task)
    except HandoffError as e:
        print(json.dumps({"error": e.code, "message": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
