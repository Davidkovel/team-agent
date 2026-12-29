"""Integração OpenJarvis -> Farol: Briefing «Bom dia, Marco», Conector Google (Gmail + Calendar),
Fluxo de Aprovação de Ferramentas e Agendador Recorrente.

Atribuição Apache-2.0:
A arquitetura do briefing matinal (digest por secções), o fluxo de refresh OAuth 2.0 (1-shot 401 refresh),
o registo SQLite de aprovações pendentes (pending_actions) e o agendador de rotinas foram adaptados de
OpenJarvis (https://github.com/open-jarvis/OpenJarvis, Stanford, Apache License 2.0).
Nenhuma shell sem sandbox nem modelos locais foram importados; o TTS mantém-se pt-PT (Duarte/Raquel)
e a entrada de voz mantém-se crua sem correção automática.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import sqlite3
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import crm as CRM
from . import farol as F
from . import farol_hud as HUD
from .models import Approval, MailThread, Task, User

log = logging.getLogger("team.farol.openjarvis")

TZ_LISBON = ZoneInfo("Europe/Lisbon")
GOOGLE_CLIENT_FILE = F.HOME / "google_client.json"
GOOGLE_TOKEN_FILE = F.HOME / "google_oauth.json"
APPROVALS_DB = F.HOME / "approvals.db"
SCHEDULER_FILE = F.HOME / "scheduler.json"
LAST_BRIEFING_FILE = F.HOME / "briefing_last.json"

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/userinfo.email",
]
GOOGLE_REDIRECT_URI = "http://127.0.0.1:8000/api/farol/google/callback"
_OAUTH_STATES: dict[str, float] = {}

WEEKDAYS_PT = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")
MONTHS_PT = ("", "janeiro", "fevereiro", "março", "abril", "maio", "junho",
             "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")

# Redação rigorosa de códigos privados / OTP / PIN — nunca lidos em voz alta nem expostos no cartão
_OTP_PAT = re.compile(
    r"(?:c[oó]digo|code|otp|pin|verificw*|token|seguran[cç]a|password|passe|chave)[^\n]{0,24}?\b\d{4,8}\b"
    r"|\b\d{4,8}\b[^\n]{0,24}?(?:c[oó]digo|code|otp|pin|verificw*)",
    re.I,
)
_IMPORTANT_MAIL_PAT = re.compile(
    r"\b(fatura|invoice|pagamento|payment|vencimento|prazo|deadline|atraso|overdue|cliente|client|"
    r"proposta|proposal|reuni[aã]o|meeting|contrato|contract|banco|klarna|reconfinance|cetelem|"
    r"shopify|baredesk|ten\s*fold|urgente|urgent|aviso|alerta|cobran[cç]a|recibo|receipt|encomenda|order)\b",
    re.I,
)
_PROMO_SKIP_PAT = re.compile(
    r"\b(unsubscribe|newsletter|promo[cç][aã]o|desconto|black\s*friday|noreply@.*marketing|digest\s+weekly)\b",
    re.I,
)


def _redact_private_codes(text: str) -> str:
    if not text:
        return ""
    cleaned = _OTP_PAT.sub("[código privado omitido]", text)
    return " ".join(cleaned.split())[:220]


def _write_private_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text())
    except Exception:
        pass
    return default


# ==============================================================================
# 1. CONECTOR GOOGLE (OAuth 2.0 + Refresh 401 adaptado de OpenJarvis)
# ==============================================================================

def _google_client() -> tuple[str, str]:
    cid = os.environ.get("FAROL_GOOGLE_CLIENT_ID", "").strip()
    csec = os.environ.get("FAROL_GOOGLE_CLIENT_SECRET", "").strip()
    if cid and csec:
        return cid, csec
    raw = _read_json(GOOGLE_CLIENT_FILE, {}) or {}
    if isinstance(raw, dict):
        # Suporta formato direto {"client_id", "client_secret"} ou JSON do Google Cloud {"installed"/"web": {...}}
        inner = raw.get("installed") or raw.get("web") or raw
        if isinstance(inner, dict):
            return str(inner.get("client_id") or "").strip(), str(inner.get("client_secret") or "").strip()
    return "", ""


def google_status() -> dict[str, Any]:
    cid, csec = _google_client()
    tok = _read_json(GOOGLE_TOKEN_FILE, {}) or {}
    has_token = bool(tok.get("access_token") or tok.get("refresh_token"))
    return {
        "connected": has_token,
        "email": str(tok.get("email") or ""),
        "has_client": bool(cid and csec),
        "scopes": tok.get("scopes") or GOOGLE_SCOPES,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "client_file": str(GOOGLE_CLIENT_FILE),
        "setup_hint": (
            "" if (cid and csec) else
            "Guarda o ficheiro OAuth Desktop/Web do Google Cloud em ~/.team-agent/farol/google_client.json "
            "(client_id + client_secret com redirect http://127.0.0.1:8000/api/farol/google/callback) "
            "e clica em Ligar Google."
        ),
    }


def google_auth_url(redirect_uri: str = GOOGLE_REDIRECT_URI) -> dict[str, Any]:
    cid, csec = _google_client()
    if not (cid and csec):
        return {
            "ok": False,
            "error": "Falta configurar as credenciais OAuth do Google em ~/.team-agent/farol/google_client.json.",
            "status": google_status(),
        }
    state = secrets.token_urlsafe(24)
    now = time.time()
    for k, ts in list(_OAUTH_STATES.items()):
        if now - ts > 600:
            _OAUTH_STATES.pop(k, None)
    _OAUTH_STATES[state] = now
    params = {
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(GOOGLE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return {"ok": True, "url": f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}", "state": state}


async def google_exchange_code(code: str, state: str = "", redirect_uri: str = GOOGLE_REDIRECT_URI) -> dict[str, Any]:
    if state and state not in _OAUTH_STATES:
        return {"ok": False, "error": "Estado OAuth inválido ou expirado. Tenta novamente."}
    _OAUTH_STATES.pop(state, None)
    cid, csec = _google_client()
    if not (cid and csec):
        return {"ok": False, "error": "Credenciais OAuth Google em falta."}
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post(GOOGLE_TOKEN_URL, data={
            "code": code,
            "client_id": cid,
            "client_secret": csec,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        })
        if r.status_code != 200:
            return {"ok": False, "error": f"Google recusou o código ({r.status_code})."}
        data = r.json()
        email_addr = ""
        try:
            u = await c.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {data.get('access_token', '')}"},
            )
            if u.status_code == 200:
                email_addr = str(u.json().get("email") or "")
        except Exception:
            pass
    prev = _read_json(GOOGLE_TOKEN_FILE, {}) or {}
    payload = {
        "access_token": data.get("access_token", ""),
        "refresh_token": data.get("refresh_token") or prev.get("refresh_token", ""),
        "expires_at": int(time.time()) + int(data.get("expires_in") or 3600),
        "email": email_addr or prev.get("email", ""),
        "scopes": GOOGLE_SCOPES,
        "updated_at": int(time.time()),
    }
    _write_private_json(GOOGLE_TOKEN_FILE, payload)
    return {"ok": True, "email": payload["email"]}


def google_disconnect() -> dict[str, Any]:
    try:
        if GOOGLE_TOKEN_FILE.exists():
            GOOGLE_TOKEN_FILE.unlink()
    except OSError:
        pass
    return {"ok": True, "status": google_status()}


async def _google_refresh_token() -> str:
    tok = _read_json(GOOGLE_TOKEN_FILE, {}) or {}
    refresh = str(tok.get("refresh_token") or "").strip()
    cid, csec = _google_client()
    if not (refresh and cid and csec):
        return ""
    async with httpx.AsyncClient(timeout=12) as c:
        r = await c.post(GOOGLE_TOKEN_URL, data={
            "client_id": cid,
            "client_secret": csec,
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        })
        if r.status_code != 200:
            log.warning("google refresh failed: %s", r.status_code)
            return ""
        data = r.json()
    new_tok = str(data.get("access_token") or "").strip()
    if new_tok:
        tok["access_token"] = new_tok
        tok["expires_at"] = int(time.time()) + int(data.get("expires_in") or 3600)
        tok["updated_at"] = int(time.time())
        _write_private_json(GOOGLE_TOKEN_FILE, tok)
    return new_tok


async def _google_get(url: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    tok = _read_json(GOOGLE_TOKEN_FILE, {}) or {}
    access = str(tok.get("access_token") or "").strip()
    if not access:
        access = await _google_refresh_token()
    if not access:
        return None
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(url, params=params, headers={"Authorization": f"Bearer {access}"})
        if r.status_code == 401:
            access = await _google_refresh_token()
            if not access:
                return None
            r = await c.get(url, params=params, headers={"Authorization": f"Bearer {access}"})
        if r.status_code != 200:
            log.warning("google api %s -> %s", url, r.status_code)
            return None
        return r.json()


async def fetch_google_calendar_today(now: datetime | None = None) -> tuple[bool, list[dict[str, Any]]]:
    st = google_status()
    if not st["connected"]:
        return False, []
    now = now or datetime.now(TZ_LISBON)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    data = await _google_get(
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
        params={
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 12,
        },
    )
    if not data:
        return True, []
    events: list[dict[str, Any]] = []
    for item in data.get("items") or []:
        if item.get("status") == "cancelled":
            continue
        s = item.get("start") or {}
        e = item.get("end") or {}
        all_day = "date" in s and "dateTime" not in s
        raw_start = s.get("dateTime") or s.get("date") or ""
        time_label = "Dia todo"
        if not all_day and len(raw_start) >= 16:
            time_label = raw_start[11:16]
        events.append({
            "time": time_label,
            "title": str(item.get("summary") or "Evento sem título")[:90],
            "all_day": all_day,
            "place": str(item.get("location") or "")[:60],
            "start": raw_start,
            "end": e.get("dateTime") or e.get("date") or "",
            "source": "google",
        })
    return True, events


async def fetch_gmail_important(limit: int = 5) -> tuple[bool, list[dict[str, Any]]]:
    st = google_status()
    if not st["connected"]:
        return False, []
    listing = await _google_get(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages",
        params={
            "q": "is:unread newer_than:2d -category:promotions -category:social -category:forums",
            "maxResults": 12,
        },
    )
    if not listing:
        return True, []
    msgs = listing.get("messages") or []
    if not msgs:
        return True, []

    async def _one(mid: str) -> dict[str, Any] | None:
        d = await _google_get(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}",
            params={"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]},
        )
        if not d:
            return None
        hdrs = {h["name"].lower(): h["value"] for h in (d.get("payload") or {}).get("headers") or [] if "name" in h}
        frm = hdrs.get("from", "")
        subj = hdrs.get("subject", "(sem assunto)")
        snip = d.get("snippet", "")
        blob = f"{frm} {subj} {snip}"
        if _PROMO_SKIP_PAT.search(blob) and not _IMPORTANT_MAIL_PAT.search(blob):
            return None
        important = bool(_IMPORTANT_MAIL_PAT.search(blob))
        sender_clean = re.sub(r"<[^>]+>", "", frm).strip().strip('"') or frm[:40]
        return {
            "id": mid,
            "from": sender_clean[:50],
            "subject": _redact_private_codes(subj)[:90],
            "snippet": _redact_private_codes(snip)[:120],
            "important": important,
            "source": "gmail",
        }

    details = await asyncio.gather(*(_one(m["id"]) for m in msgs[:8]), return_exceptions=True)
    rows = [x for x in details if isinstance(x, dict)]
    rows.sort(key=lambda x: (not x["important"], x["from"]))
    return True, rows[:limit]


# ==============================================================================
# 2. BRIEFING «BOM DIA, MARCO» (Morning Digest)
# ==============================================================================

def _crm_snapshot() -> dict[str, Any]:
    try:
        b = CRM.board()
        leads = b.get("leads") or []
        open_leads = [c for c in leads if c.get("stage") not in ("fechou", "nao")]
        now_ts = time.time()
        stalled = [c for c in open_leads if (c.get("parado") or 0) > 0]
        overdue = [c for c in open_leads if ((c.get("proxima") or {}).get("quando") or 9e12) < now_ts]
        stalled.sort(key=lambda c: -(c.get("parado") or 0))
        overdue.sort(key=lambda c: ((c.get("proxima") or {}).get("quando") or 9e12))
        top = overdue[0] if overdue else (stalled[0] if stalled else (open_leads[0] if open_leads else None))
        return {
            "available": True,
            "open": len(open_leads),
            "stalled": len(stalled),
            "overdue": len(overdue),
            "top_lead": {
                "nome": top.get("nome", ""),
                "stage": top.get("stage", ""),
                "parado": top.get("parado", 0),
                "proxima": (top.get("proxima") or {}).get("texto", ""),
            } if top else None,
        }
    except Exception as e:
        log.warning("briefing crm snapshot: %s", e)
        return {"available": False, "open": 0, "stalled": 0, "overdue": 0, "top_lead": None}


async def _tasks_and_mail_snapshot(user: User, db: AsyncSession | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    tasks_info = {"open": 0, "mine": 0, "blocked": 0, "late": 0, "approvals": 0, "top_blocker": "", "top_task": ""}
    hub_mail: list[dict[str, Any]] = []
    if db is None:
        return tasks_info, hub_mail
    try:
        from .routers.work import OPEN_STATUSES, visible_tasks
        # Mesma fonte do painel (pulse): estados abertos, sem as tarefas mandadas para o lixo.
        rows = (await db.execute(visible_tasks(select(Task).where(Task.status.in_(OPEN_STATUSES)), user).order_by(desc(Task.id)).limit(200))).scalars().all()
        now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
        open_rows = list(rows)
        mine = [t for t in open_rows if t.assignee_id == user.id]
        blocked = [t for t in open_rows if t.status == "blocked"]
        late = [t for t in open_rows if getattr(t, "due_at", None) and t.due_at < now_naive]
        app_rows = (await db.execute(select(Approval).where(Approval.status == "pending").limit(50))).scalars().all()
        tasks_info.update({
            "open": len(open_rows),
            "mine": len(mine),
            "blocked": len(blocked),
            "late": len(late),
            "approvals": len(app_rows),
            "top_blocker": blocked[0].title[:80] if blocked else "",
            "top_task": (mine[0].title if mine else (open_rows[0].title if open_rows else ""))[:80],
        })
    except Exception as e:
        log.warning("briefing tasks snapshot: %s", e)
    try:
        mrows = (await db.execute(
            select(MailThread).where(MailThread.status.in_(("replied", "needs_reply", "pending"))).order_by(desc(MailThread.last_in_at)).limit(5)
        )).scalars().all()
        for m in mrows:
            hub_mail.append({
                "from": (m.nome or m.email or "Lead Ten Fold")[:50],
                "subject": f"Resposta Ten Fold ({m.ramo or 'CRM'})",
                "snippet": f"Estado: {m.status}",
                "important": True,
                "source": "tenfold_mail",
            })
    except Exception as e:
        log.warning("briefing hub mail snapshot: %s", e)
    return tasks_info, hub_mail


def _mac_agenda_today(now: datetime) -> list[dict[str, Any]]:
    rows = HUD.agenda_rows() or []
    today_iso = now.strftime("%Y-%m-%d")
    out: list[dict[str, Any]] = []
    for r in rows:
        start = str(r.get("start") or "")
        if not (r.get("today") or start[:10] == today_iso):
            continue
        all_day = bool(r.get("all_day"))
        tlabel = "Dia todo" if all_day else (start[11:16] if len(start) >= 16 else "")
        out.append({
            "time": tlabel or "Hoje",
            "title": str(r.get("title") or "")[:90],
            "all_day": all_day,
            "place": str(r.get("where") or "")[:60],
            "start": start,
            "end": str(r.get("end") or ""),
            "source": "mac",
        })
    return out


def _pick_priority(crm: dict[str, Any], tasks: dict[str, Any], emails: list[dict[str, Any]], events: list[dict[str, Any]]) -> str:
    if crm.get("overdue") and crm.get("top_lead"):
        tl = crm["top_lead"]
        return f"Dar seguimento comercial a {tl['nome']} no CRM da Ten Fold (ação em atraso)."
    if tasks.get("blocked") and tasks.get("top_blocker"):
        return f"Desbloquear a tarefa «{tasks['top_blocker']}»."
    if emails:
        e0 = emails[0]
        return f"Rever o email de {e0['from']}: {e0['subject']}."
    if crm.get("stalled") and crm.get("top_lead"):
        tl = crm["top_lead"]
        return f"Retomar contacto com {tl['nome']} (parado há {tl['parado']} dias no CRM)."
    if tasks.get("approvals"):
        return f"Rever {tasks['approvals']} aprovaç{'ões' if tasks['approvals'] > 1 else 'ão'} pendente{'s' if tasks['approvals'] > 1 else ''} no Hub."
    if events:
        ev = events[0]
        return f"Preparar {ev['title']} ({ev['time']})."
    if tasks.get("top_task"):
        return f"Avançar na tarefa «{tasks['top_task']}»."
    return "Rever os leads quentes da Ten Fold e definir o bloco de foco principal do dia."


async def build_briefing(user: User, db: AsyncSession | None = None) -> dict[str, Any]:
    """Constrói o briefing completo «Bom dia, Marco» com dados reais, sem inventar nada."""
    now = datetime.now(TZ_LISBON)
    cfg = (_read_json(F.HOME / 'config.json', {}) or {})
    place = str(cfg.get("place") or "Benedita, Alcobaça")
    lat = float(cfg.get("lat") or 39.423)
    lon = float(cfg.get("lon") or -8.972)

    async def _weather():
        async def _fetch():
            async with httpx.AsyncClient(timeout=8) as client:
                f = (await client.get("https://api.open-meteo.com/v1/forecast", params={
                    "latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code",
                    "timezone": "auto", "forecast_days": 3,
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                })).json()
            say, card = F.weather_say(f, 0, place)
            return {"say": say, **card}
        return await HUD.cached(f"w:{lat:.2f}:{lon:.2f}", 900, _fetch)

    weather, gcal_res, gmail_res, crm_snap, (tasks_snap, hub_mail) = await asyncio.gather(
        _weather(),
        fetch_google_calendar_today(now),
        fetch_gmail_important(limit=4),
        asyncio.to_thread(_crm_snapshot),
        _tasks_and_mail_snapshot(user, db),
    )

    gcal_connected, gcal_events = gcal_res
    gmail_connected, gmail_rows = gmail_res
    mac_events = _mac_agenda_today(now)

    # Junta eventos do Google Calendar e do Calendário Mac sem duplicar títulos
    seen_titles: set[str] = set()
    events: list[dict[str, Any]] = []
    for ev in gcal_events + mac_events:
        key = (ev["title"].strip().lower(), ev["time"])
        if key in seen_titles or not ev["title"].strip():
            continue
        seen_titles.add(key)
        events.append(ev)
    events.sort(key=lambda e: (e["all_day"], e["time"]))

    emails = (gmail_rows + hub_mail)[:5]
    pending_tool_approvals = APPROVAL_STORE.list_pending()
    priority = _pick_priority(crm_snap, tasks_snap, emails, events)

    # Texto falado natural em pt-PT (~30-45 s lido pelo Duarte, zero emojis, zero códigos privados)
    first = ((user.display_name or user.username or "Marco").split()[0])
    if first.lower() == "mark":
        first = "Marco"
    hour = now.hour
    hello = "Bom dia" if hour < 13 else "Boa tarde" if hour < 20 else "Boa noite"
    date_label = f"{WEEKDAYS_PT[now.weekday()]}, {now.day} de {MONTHS_PT[now.month]}"
    parts = [f"{hello}, {first}. Hoje é {date_label}, {now.hour} e {now.minute:02d}."]

    if isinstance(weather, dict) and weather.get("say"):
        parts.append(str(weather["say"]).strip())

    if events:
        if len(events) == 1:
            e0 = events[0]
            when = "o dia todo" if e0["all_day"] else f"às {e0['time']}"
            parts.append(f"Na agenda de hoje tens {e0['title']} {when}.")
        else:
            e0 = events[0]
            when = "o dia todo" if e0["all_day"] else f"às {e0['time']}"
            parts.append(f"Na agenda tens {len(events)} compromissos hoje, a começar por {e0['title']} {when}.")
    else:
        if gcal_connected:
            parts.append("Não tens eventos marcados na agenda para hoje.")
        else:
            parts.append("No calendário local não há eventos para hoje.")

    if gmail_connected:
        if gmail_rows:
            imp = [m for m in gmail_rows if m.get("important")]
            pick = imp[0] if imp else gmail_rows[0]
            extra = f" e mais {len(gmail_rows) - 1} por ler" if len(gmail_rows) > 1 else ""
            parts.append(f"No Gmail tens um email relevante de {pick['from']} sobre {pick['subject']}{extra}.")
        else:
            parts.append("No Gmail não tens emails importantes por ler.")
    elif hub_mail:
        parts.append(f"Na caixa da Ten Fold tens {len(hub_mail)} resposta{'s' if len(hub_mail) > 1 else ''} de cliente por rever.")

    if crm_snap.get("available"):
        crm_bits = [f"{crm_snap['open']} negócios ativos"]
        if crm_snap["overdue"]:
            crm_bits.append(f"{crm_snap['overdue']} em atraso")
        if crm_snap["stalled"]:
            crm_bits.append(f"{crm_snap['stalled']} parados")
        parts.append("Na Ten Fold: " + ", ".join(crm_bits) + ".")

    t_bits = []
    if tasks_snap["open"]:
        t_bits.append(f"{tasks_snap['open']} tarefas abertas")
    if tasks_snap["blocked"]:
        t_bits.append(f"{tasks_snap['blocked']} bloqueada{'s' if tasks_snap['blocked'] > 1 else ''}")
    total_approvals = tasks_snap["approvals"] + len(pending_tool_approvals)
    if total_approvals:
        t_bits.append(f"{total_approvals} aprovaç{'ões' if total_approvals > 1 else 'ão'} à espera")
    if t_bits:
        parts.append("Nas operações: " + ", ".join(t_bits) + ".")

    parts.append(f"Prioridade sugerida: {priority}")
    spoken = " ".join(p.strip() for p in parts if p and p.strip())

    weather_summary = ""
    if isinstance(weather, dict):
        now_t = weather.get("now")
        sky = weather.get("sky") or ""
        if now_t is not None:
            weather_summary = f"{round(float(now_t))}° · {sky}" if sky else f"{round(float(now_t))}°"
        elif weather.get("say"):
            weather_summary = str(weather["say"])[:60]

    crm_line = (
        f"Ten Fold: {crm_snap['open']} ativos"
        + (f" · {crm_snap['overdue']} atrasados" if crm_snap["overdue"] else "")
        + (f" · {crm_snap['stalled']} parados" if crm_snap["stalled"] else "")
    ) if crm_snap.get("available") else "Ten Fold: sem dados locais"

    tasks_line = (
        f"Tarefas: {tasks_snap['open']} abertas"
        + (f" · {tasks_snap['blocked']} bloqueadas" if tasks_snap["blocked"] else "")
        + (f" · {total_approvals} aprovações" if total_approvals else "")
    )
    emails_line = (
        f"Gmail: {len(gmail_rows)} importante{'s' if len(gmail_rows) != 1 else ''}" if gmail_connected
        else (f"Ten Fold Mail: {len(hub_mail)} por rever" if hub_mail else "Google não ligado (Ligar no Painel)")
    )

    card = {
        "kind": "briefing",
        "app": "briefing",
        "title": "Hoje",
        "sub": f"{date_label.capitalize()} · {place}",
        "sky": weather_summary,
        "now": weather.get("now") if isinstance(weather, dict) else None,
        "code": weather.get("code", 0) if isinstance(weather, dict) else 0,
        "text": priority,
        "events": events[:6],
        "emails": emails[:4],
        "gmail_connected": gmail_connected,
        "gcal_connected": gcal_connected,
        "crm_line": crm_line,
        "tasks_line": tasks_line,
        "emails_line": emails_line,
        "priority": priority,
    }

    payload = {
        "at": int(time.time()),
        "date_label": date_label,
        "place": place,
        "weather": weather if isinstance(weather, dict) else {},
        "events": events,
        "emails": emails,
        "gmail_connected": gmail_connected,
        "gcal_connected": gcal_connected,
        "google": google_status(),
        "crm": crm_snap,
        "tasks": tasks_snap,
        "pending_approvals": len(pending_tool_approvals),
        "priority": priority,
        "spoken": spoken,
        "card": card,
    }
    try:
        LAST_BRIEFING_FILE.parent.mkdir(parents=True, exist_ok=True)
        LAST_BRIEFING_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    except Exception:
        pass
    return payload


def last_briefing() -> dict[str, Any] | None:
    d = _read_json(LAST_BRIEFING_FILE)
    return d if isinstance(d, dict) else None


# ==============================================================================
# 3. FLUXO DE APROVAÇÃO DE FERRAMENTAS (adaptado de OpenJarvis approval_store.py)
# ==============================================================================

class ApprovalStore:
    """SQLite-backed store para ações de risco que exigem Aprovar/Negar explícito."""

    def __init__(self, db_path: Path = APPROVALS_DB) -> None:
        self.db_path = db_path
        self._init()

    def _conn(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._conn() as c:
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_actions (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    command_text TEXT NOT NULL,
                    tier TEXT NOT NULL DEFAULT 'high',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at INTEGER NOT NULL,
                    decided_at INTEGER
                )
                """
            )
            c.commit()

    def create(self, category: str, reason: str, command_text: str, tier: str = "high") -> dict[str, Any]:
        aid = uuid.uuid4().hex[:12]
        now = int(time.time())
        with self._conn() as c:
            c.execute(
                "INSERT INTO pending_actions (id, category, reason, command_text, tier, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (aid, category, reason, command_text[:500], tier, now),
            )
            c.commit()
        return self.get(aid) or {"id": aid, "category": category, "reason": reason, "command_text": command_text, "status": "pending", "created_at": now}

    def get(self, aid: str) -> dict[str, Any] | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM pending_actions WHERE id = ?", (aid,)).fetchone()
        return dict(row) if row else None

    def list_pending(self, limit: int = 20) -> list[dict[str, Any]]:
        cutoff = int(time.time()) - 86400
        with self._conn() as c:
            c.execute("UPDATE pending_actions SET status = 'expired' WHERE status = 'pending' AND created_at < ?", (cutoff,))
            rows = c.execute(
                "SELECT * FROM pending_actions WHERE status = 'pending' ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            c.commit()
        return [dict(r) for r in rows]

    def list_recent(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT * FROM pending_actions ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def decide(self, aid: str, approve: bool) -> dict[str, Any] | None:
        status = "approved" if approve else "denied"
        now = int(time.time())
        with self._conn() as c:
            cur = c.execute(
                "UPDATE pending_actions SET status = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
                (status, now, aid),
            )
            c.commit()
            if cur.rowcount == 0:
                return self.get(aid)
        return self.get(aid)


APPROVAL_STORE = ApprovalStore()


# ==============================================================================
# 4. AGENDADOR DIÁRIO E LEMBRETES RECORRENTES (adaptado de OpenJarvis scheduler)
# ==============================================================================

DEFAULT_BRIEFING_SCHEDULE = {
    "enabled": True,
    "hour": 10,
    "minute": 0,
    "tz": "Europe/Lisbon",
    "last_run_date": "",
}


def get_schedule() -> dict[str, Any]:
    cfg = (_read_json(F.HOME / 'config.json', {}) or {})
    bs = cfg.get("briefing_schedule")
    if not isinstance(bs, dict):
        bs = dict(DEFAULT_BRIEFING_SCHEDULE)
    else:
        bs = {**DEFAULT_BRIEFING_SCHEDULE, **bs}
    sched = _read_json(SCHEDULER_FILE, {}) or {}
    reminders = sched.get("reminders") if isinstance(sched.get("reminders"), list) else []
    return {"briefing": bs, "reminders": reminders}


def save_schedule(briefing: dict[str, Any] | None = None, reminders: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    cur = get_schedule()
    if isinstance(briefing, dict):
        bs = dict(cur["briefing"])
        if "enabled" in briefing:
            bs["enabled"] = bool(briefing["enabled"])
        if "hour" in briefing:
            bs["hour"] = max(0, min(23, int(briefing["hour"])))
        if "minute" in briefing:
            bs["minute"] = max(0, min(59, int(briefing["minute"])))
        if "last_run_date" in briefing:
            bs["last_run_date"] = str(briefing["last_run_date"])[:10]
        cfg = (_read_json(F.HOME / 'config.json', {}) or {})
        cfg["briefing_schedule"] = bs
        F.HOME.mkdir(parents=True, exist_ok=True)
        (F.HOME / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
        cur["briefing"] = bs
    if isinstance(reminders, list):
        clean: list[dict[str, Any]] = []
        for r in reminders[:20]:
            if not isinstance(r, dict):
                continue
            label = " ".join(str(r.get("label") or "").split())[:140]
            if not label:
                continue
            clean.append({
                "id": str(r.get("id") or uuid.uuid4().hex[:8]),
                "label": label,
                "hour": max(0, min(23, int(r.get("hour", 10)))),
                "minute": max(0, min(59, int(r.get("minute", 0)))),
                "enabled": bool(r.get("enabled", True)),
                "last_run_date": str(r.get("last_run_date") or "")[:10],
            })
        SCHEDULER_FILE.parent.mkdir(parents=True, exist_ok=True)
        SCHEDULER_FILE.write_text(json.dumps({"reminders": clean}, ensure_ascii=False, indent=2))
        cur["reminders"] = clean
    return cur


def check_due_schedule(now: datetime | None = None) -> list[dict[str, Any]]:
    """Verifica se está na hora do briefing diário ou de algum lembrete recorrente. Idempotente por dia."""
    now = now or datetime.now(TZ_LISBON)
    today = now.strftime("%Y-%m-%d")
    cur = get_schedule()
    due: list[dict[str, Any]] = []

    bs = cur["briefing"]
    if bs.get("enabled") and bs.get("last_run_date") != today:
        if now.hour == int(bs.get("hour", 10)) and int(bs.get("minute", 0)) <= now.minute <= int(bs.get("minute", 0)) + 2:
            bs["last_run_date"] = today
            save_schedule(briefing=bs)
            due.append({"kind": "briefing"})

    changed = False
    rems = cur["reminders"]
    for r in rems:
        if not r.get("enabled") or r.get("last_run_date") == today:
            continue
        if now.hour == int(r.get("hour", 10)) and int(r.get("minute", 0)) <= now.minute <= int(r.get("minute", 0)) + 2:
            r["last_run_date"] = today
            changed = True
            due.append({"kind": "reminder", "text": f"Lembrete: {r['label']}"})
    if changed:
        save_schedule(reminders=rems)
    return due
