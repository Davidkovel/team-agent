"""Endpoints for the desktop widget running on the same computer as the server.

The widget has no login, so these only answer requests that come from this machine (like /api/local/week).
Anyone on the network must use the normal, token-protected endpoints instead.
"""
import asyncio
import hmac
import ipaddress
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import commits, ponto, sync, week
from ..config import settings
from ..db import get_db
from ..models import Approval, Memory, Notification, Task, User
from ..realtime import rt
from ..security import make_jwt, sees_all
from ..services import WIDGET_SEEN, hub_seen, notify, set_away, iso, usage_fields, usage_numbers

router = APIRouter(prefix="/api/local")

LOCAL_HOSTS = ("127.0.0.1", "::1", "localhost")


def only_local(request: Request):
    """This computer, or a widget on one of the trusted networks (WIDGET_NETWORKS, e.g. the team's VPN)."""
    host = request.client.host if request.client else ""
    if host in LOCAL_HOSTS:
        return
    try:
        addr = ipaddress.ip_address(host)
        if any(addr in ipaddress.ip_network(n.strip(), strict=False) for n in settings.widget_networks.split(",") if n.strip()):
            return
    except ValueError:
        pass
    raise HTTPException(403, "Only available from the server computer")


def local_or_team_key(request: Request):
    """Presence only: the server computer, or another computer's widget that knows TEAM_KEY."""
    key = request.headers.get("x-team-key", "")
    if settings.team_key and hmac.compare_digest(key.encode(), settings.team_key.encode()):
        return
    only_local(request)


class WidgetPing(BaseModel):
    user: str  # login (owner/mark/david) or the name people see (Kovel/Marco/David)


@router.get("/news", dependencies=[Depends(only_local)])
async def local_news(days: int = 2, db: AsyncSession = Depends(get_db)):
    """For the hook that starts each Claude window (scripts/claude_contexto.py): what was finished and written down lately
    anywhere, the phone, the cloud's agents and the other computers included (it all arrives here by sync), so a window
    opened on the Mac knows what was done while it was closed (4 Nov, David: «o PC tenha a memória do telemóvel»)."""
    since = datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 14)))
    tasks = (await db.execute(select(Task).where(Task.status.in_(("COMPLETED", "FAILED", "WAITING_APPROVAL", "NEEDS_HELP", "REVIEW")),
                                                 Task.trashed_at.is_(None), Task.updated_at >= since)
                              .order_by(Task.updated_at.desc()).limit(10))).unique().scalars().all()
    notes = (await db.execute(select(Memory).where(Memory.category != "TAREFAS", Memory.updated_at >= since)
                              .order_by(Memory.updated_at.desc()).limit(8))).scalars().all()

    def short(text: str | None, size: int) -> str:
        text = " ".join((text or "").split())
        return text if len(text) <= size else text[:size - 1].rstrip() + "…"

    return {
        "tasks": [{"id": t.id, "title": t.title, "status": t.status, "for": t.assignee.display_name if t.assignee else "",
                   "result": short(t.result or t.blocked_reason, 220)} for t in tasks],
        "notes": [{"category": m.category, "title": m.title, "content": short(m.content, 200)} for m in notes],
    }


@router.get("/team")
async def local_team(request: Request, db: AsyncSession = Depends(get_db)):
    """Who is online right now, for the widget's icons. Works with no agent and no login."""
    local_or_team_key(request)
    out = []
    week_cost, meters, budget = await usage_numbers(db)
    clocked = await ponto.punches(db)
    clocks = await ponto.rows(db)
    # what is waiting for each person: counts only, the widget opens the Hub for the rest
    waiting = dict((await db.execute(select(Approval.user_id, func.count(Approval.id)).where(Approval.status == "PENDING")
                                     .group_by(Approval.user_id))).all())
    unread = dict((await db.execute(select(Notification.user_id, func.count(Notification.id)).where(Notification.read_at.is_(None))
                                    .group_by(Notification.user_id))).all())
    # the task each one said "Estou a fazer" on, for the widget's "A fazer agora"
    doing = {t.assignee_id: {"id": t.id, "title": t.title, "since": iso(t.doing_since)} for t in (await db.execute(
        select(Task).where(Task.doing_since.is_not(None), Task.status != "COMPLETED", Task.trashed_at.is_(None)))).unique().scalars()}
    for u in (await db.execute(select(User).order_by(User.id))).scalars():
        presence = await rt.store.get_presence(u.id)
        out.append({"user": u.username, "name": u.display_name, "online": presence is not None, "doing": doing.get(u.id),
                    "status": presence["status"] if presence else "OFFLINE",
                    "task": presence.get("task", "") if presence else "",
                    "via": (presence.get("via") or "agent") if presence else None,
                    "ponto": iso(clocked.get(u.id)),  # when they clocked in today, or None
                    "ponto_state": ponto.state(clocks.get(u.id)),  # running or stopped, and the hours so far
                    "approvals": sum(waiting.values()) if sees_all(u) else waiting.get(u.id, 0),  # the ones this person may decide
                    "unread": unread.get(u.id, 0),
                    **usage_fields(u.id, week_cost, meters, budget)})
    return out


@router.get("/live")
async def local_live(request: Request, db: AsyncSession = Depends(get_db)):
    """What each partner is doing, for the widget's central de comando (23 Oct, Marco: «só diz Kovel, David e Marco, nem
    sequer diz nada»): their Claude windows of the last day (how many work or wait, and the latest one's subject), the tasks
    still open for them, the unread messages, and the tasks the team finished today."""
    local_or_team_key(request)
    from .office import SHOWN, _state, _topic, _wait   # the Escritório's own reading of a window
    from ..models import ClaudeSession
    now = datetime.now(timezone.utc)
    cut = datetime.fromtimestamp(now.timestamp() - SHOWN, timezone.utc)
    windows: dict[int, list] = {}
    for r in (await db.execute(select(ClaudeSession).where(ClaudeSession.updated_at >= cut)
                               .order_by(ClaudeSession.updated_at.desc()))).scalars():
        windows.setdefault(r.user_id, []).append(r)
    open_tasks = dict((await db.execute(select(Task.assignee_id, func.count(Task.id)).where(
        Task.status.not_in(("COMPLETED", "CANCELLED")), Task.trashed_at.is_(None)).group_by(Task.assignee_id))).all())
    messages = dict((await db.execute(select(Notification.user_id, func.count(Notification.id)).where(
        Notification.kind == "message", Notification.read_at.is_(None)).group_by(Notification.user_id))).all())
    # what the minimized clock shows when its Tarefas or Mensagens is clicked (28 Oct, Marco: «como é que uma pessoa vai ver as
    # tarefas ou a quantidade de tarefas?»): the newest few of each, the urgent tasks first
    rank = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
    task_list: dict[int, list] = {}
    for t in (await db.execute(select(Task).where(Task.status.not_in(("COMPLETED", "CANCELLED")), Task.trashed_at.is_(None))
                               .order_by(Task.updated_at.desc()))).unique().scalars():
        task_list.setdefault(t.assignee_id, []).append(t)
    message_list: dict[int, list] = {}
    for n in (await db.execute(select(Notification).where(Notification.kind == "message", Notification.read_at.is_(None))
                               .order_by(Notification.created_at.desc()))).scalars():
        if len(message_list.setdefault(n.user_id, [])) < 4:
            message_list[n.user_id].append({"title": n.title, "body": (n.body or "")[:140], "href": n.href, "at": iso(n.created_at)})
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    done_today = (await db.execute(select(func.count(Task.id)).where(Task.completed_at >= midnight))).scalar() or 0
    from .. import limits
    plan = await limits.team(db)   # each one's Claude 5 h and week, as their own PC last wrote them
    people = []
    for u in (await db.execute(select(User).order_by(User.id))).scalars():
        rows = windows.get(u.id, [])
        states = [_state(r) for r in rows]
        live = [(r, s) for r, s in zip(rows, states) if s in ("working", "waiting")]
        latest, state = live[0] if live else (rows[0], states[0]) if rows else (None, "")
        if latest is None:   # nothing in the last day: their last window, so the row still says what they last did
            latest = (await db.execute(select(ClaudeSession).where(ClaudeSession.user_id == u.id)
                                       .order_by(ClaudeSession.updated_at.desc()).limit(1))).scalars().first()
            state = "ended" if latest else ""
        people.append({"user": u.username, "name": u.display_name,
                       "working": states.count("working"), "waiting": states.count("waiting"),
                       "topic": _topic(latest) if latest else "", "project": latest.project if latest else "",
                       "state": state, "wait": _wait(latest, state) if latest else "",
                       "action": latest.action if latest and state == "working" else "",
                       "at": iso(latest.updated_at) if latest else None,
                       "tasks": open_tasks.get(u.id, 0), "messages": messages.get(u.id, 0), "limits": plan.get(u.username),
                       "task_list": [{"id": t.id, "title": t.title, "status": t.status, "priority": t.priority,
                                      "doing": t.doing_since is not None}
                                     for t in sorted(task_list.get(u.id, []), key=lambda t: (t.doing_since is None, rank.get(t.priority, 2)))[:5]],
                       "message_list": message_list.get(u.id, []),
                       # the tokens of each window of the last day, the biggest first (Marco: «quero ter sempre o controlo dos
                       # tokens que tu gastares»)
                       "tokens": sum(r.tokens or 0 for r in rows),
                       "token_windows": [{"key": r.key, "topic": _topic(r), "project": r.project, "tokens": r.tokens or 0, "state": st,
                                          "model": r.model or "", "action": r.action if st == "working" else ""}
                                         for r, st in sorted(zip(rows, states), key=lambda rs: -(rs[0].tokens or 0))[:8]],
                       # each window working or waiting, for the widget's «Claude agora» (Marco: «quero ter controlo... não
                       # quero uma stream, mas quando estás a mexer no widget quero saber»)
                       # with what it was asked and its last answer, so the widget shows the prompt in its own card instead of
                       # opening the Escritório (30 Oct, Marco: «quando eu clico ali para ver o prompt... maximiza logo e buga»)
                       "windows": [{"key": r.key, "topic": _topic(r), "project": r.project, "state": s, "wait": _wait(r, s),
                                    "action": r.action if s == "working" else "", "since": iso(r.since),
                                    "ask": (r.request or r.prompt or "")[:1500], "result": r.result or ""} for r, s in live[:4]]})
    return {"people": people, "done_today": done_today}


CAPTION = {"message": "MENSAGEM PARA TI", "copytrade": "COPY TRADING · 044"}   # the widget card's small capitals; a task keeps its own


@router.get("/notices")
async def local_notices(request: Request, user: str, after: int | None = None, db: AsyncSession = Depends(get_db)):
    """The tasks that were sent (to anyone) since notice `after`, for the widget of `user` to show.

    Without `after` nothing is returned, only `latest`: a widget that has just started remembers where it is and does not
    replay old news. Each item says whether it is `directed` at this person (the widget rings for those)."""
    local_or_team_key(request)
    person = await _person(db, user)
    mine = (Notification.user_id == person.id, Notification.kind.in_(("task_new", "message", "copytrade")))   # a message is a card too (Mensagens); a trade of the 044 too (Copy Trading)
    if sync.ACTIVE:  # ids are not in arrival order between computers: count by when each one got here
        latest, found = await sync.notices(db, Notification, mine, after)
        return {"latest": latest, "items": [{"id": seq, "title": n.title, "body": n.body, "href": n.href, "directed": bool(n.directed),
                                             "caption": CAPTION.get(n.kind), "created_at": iso(n.created_at)} for seq, n in found]}
    latest = (await db.execute(select(func.max(Notification.id)).where(*mine))).scalar() or 0
    rows = [] if after is None else (await db.execute(select(Notification).where(*mine, Notification.id > after)
                                                      .order_by(Notification.id))).scalars()
    return {"latest": latest, "items": [{"id": n.id, "title": n.title, "body": n.body, "href": n.href, "directed": bool(n.directed),
                                         "caption": CAPTION.get(n.kind), "created_at": iso(n.created_at)} for n in rows]}


@router.get("/inbox")
async def local_inbox(request: Request, user: str, limit: int = 3, db: AsyncSession = Depends(get_db)):
    """The widget's mini history (the full one is in the Hub): what `user` has not read yet, newest first, then the newest
    already read to fill it, so it never goes blank once everything is read. Each item says whether it was read."""
    local_or_team_key(request)
    person = await _person(db, user)
    limit = min(max(limit, 1), 20)
    newest = (Notification.created_at.desc(), Notification.id.desc())
    unread = (Notification.user_id == person.id, Notification.read_at.is_(None))
    count = (await db.execute(select(func.count(Notification.id)).where(*unread))).scalar() or 0
    rows = list((await db.execute(select(Notification).where(*unread).order_by(*newest).limit(limit))).scalars())
    if len(rows) < limit:
        rows += (await db.execute(select(Notification).where(Notification.user_id == person.id, Notification.read_at.is_not(None))
                                  .order_by(*newest).limit(limit - len(rows)))).scalars()
    return {"unread": count, "items": [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "href": n.href,
                                        "read": n.read_at is not None, "created_at": iso(n.created_at)} for n in rows]}


class InboxRead(BaseModel):
    user: str
    ids: list[int]


@router.post("/inbox/read")
async def local_inbox_read(body: InboxRead, request: Request, db: AsyncSession = Depends(get_db),
                           x_team_widget: str | None = Header(None)):
    """A notification opened from the widget: read, there and on the Hub's bell. Only that person's own."""
    user = await widget_user(WidgetPing(user=body.user), request, db, x_team_widget)
    rows = (await db.execute(select(Notification).where(Notification.user_id == user.id, Notification.id.in_(body.ids),
                                                        Notification.read_at.is_(None)))).scalars().all()
    now = datetime.now(timezone.utc)
    for n in rows:
        n.read_at = now
    await db.commit()
    if rows:
        await rt.publish("notification", user.id)
    return {"read": len(rows)}


class InboxDelete(BaseModel):
    user: str
    ids: list[int] = []
    all: bool = False


@router.post("/inbox/delete")
async def local_inbox_delete(body: InboxDelete, request: Request, db: AsyncSession = Depends(get_db),
                             x_team_widget: str | None = Header(None)):
    """Notifications cleared from the widget (one, or `all` of them): gone for good, here, on the Hub's bell and, by sync,
    on the other computers. Only that person's own."""
    user = await widget_user(WidgetPing(user=body.user), request, db, x_team_widget)
    mine = select(Notification).where(Notification.user_id == user.id)
    if not body.all:
        mine = mine.where(Notification.id.in_(body.ids))
    rows = (await db.execute(mine)).scalars().all()
    for n in rows:
        await db.delete(n)  # one by one through the session, so sync sees each delete and passes it on
    await db.commit()
    if rows:
        await rt.publish("notification", user.id)
    return {"deleted": len(rows)}


async def _person(db: AsyncSession, name: str) -> User:
    """The user a widget names, by login (mark) or by the name people see (Marco)."""
    wanted = name.strip().lower()
    person = next((u for u in (await db.execute(select(User))).scalars() if wanted in (u.username.lower(), u.display_name.lower())), None)
    if not person:
        raise HTTPException(404, "Unknown user")
    return person


async def widget_user(body: WidgetPing, request: Request, db: AsyncSession, x_team_widget: str | None) -> User:
    """The person a widget speaks for. The custom header keeps web pages from calling these endpoints."""
    local_or_team_key(request)
    if x_team_widget != "1":
        raise HTTPException(403, "Widget only")
    return await _person(db, body.user)


@router.post("/presence")
async def local_presence(body: WidgetPing, request: Request, db: AsyncSession = Depends(get_db),
                         x_team_widget: str | None = Header(None)):
    """The widget on this computer says "this person is here"."""
    user = await widget_user(body, request, db, x_team_widget)
    WIDGET_SEEN[user.id] = time.time()
    await hub_seen(user.id, "widget")
    return {"ok": True, "name": user.display_name}


class LocalNotice(WidgetPing):
    title: str
    body: str = ""
    href: str = ""
    kind: str = "freelance"
    severity: str = "medium"


@router.post("/notify")
async def local_notify(body: LocalNotice, request: Request, db: AsyncSession = Depends(get_db),
                       x_team_widget: str | None = Header(None)):
    """A program on this computer (the freelance watcher) rings one person: bell, widget and phone.
    This computer only, not the trusted networks: nobody else's PC may write notifications here."""
    host = request.client.host if request.client else ""
    if host not in LOCAL_HOSTS or x_team_widget != "1":
        raise HTTPException(403, "Only available from the server computer")
    user = await _person(db, body.user)
    await notify(db, [user.id], body.kind[:30], body.severity, body.title, body.body[:2000], body.href[:200], directed=True)
    return {"ok": True}


class AwayPing(WidgetPing):
    away: bool


@router.post("/away")
async def local_away(body: AwayPing, request: Request, db: AsyncSession = Depends(get_db),
                     x_team_widget: str | None = Header(None)):
    """The widget's "Ficar offline / Ficar online" switch, to try the notifications the others get."""
    user = await widget_user(body, request, db, x_team_widget)
    await set_away(user.id, body.away)
    return {"ok": True, "away": body.away}


@router.post("/session")
async def local_session(body: WidgetPing, request: Request, db: AsyncSession = Depends(get_db),
                        x_team_widget: str | None = Header(None)):
    """A signed-in Hub session for the person at that widget, so the Hub opens with no password when it is not
    on this computer (no IP sign-in there) and no agent is running. The team key is the proof."""
    return {"token": make_jwt(await widget_user(body, request, db, x_team_widget))}


@router.post("/ponto")
async def local_ponto(body: WidgetPing, request: Request, db: AsyncSession = Depends(get_db),
                      x_team_widget: str | None = Header(None)):
    """Clock in from the widget, for the person sitting at that computer."""
    return await ponto.punch(db, await widget_user(body, request, db, x_team_widget))


@router.post("/ponto/stop")
async def local_ponto_stop(body: WidgetPing, request: Request, db: AsyncSession = Depends(get_db),
                           x_team_widget: str | None = Header(None)):
    """Stop the clock from the widget, for the person sitting at that computer."""
    return await ponto.stop(db, await widget_user(body, request, db, x_team_widget))


@router.get("/commits")
async def local_commits(request: Request, db: AsyncSession = Depends(get_db)):
    """The last few commits and the team member behind each, for the widget's quiet "somebody sent a change" card."""
    local_or_team_key(request)
    users = list((await db.execute(select(User).order_by(User.id))).scalars())
    alias_map = week.aliases()
    out = []
    for c in await asyncio.to_thread(commits.recent, 8):
        person = week.person_for(c["author"], users, alias_map)
        out.append({"sha": c["sha"], "user": person.username if person else None, "name": person.display_name if person else c["author"],
                    "message": c["message"], "date": c["date"], "repo": c.get("repo", "")})
    return out
