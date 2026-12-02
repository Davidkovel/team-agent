"""Copy Trading (#/copy): the traders we follow, what they post, the levels and the paper book (app/copytrade.py).
Per PC, nothing by sync."""
from __future__ import annotations

import asyncio
import re

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..copytrade import DESK, DIR, UA, kept, loop, shrink, tv_png  # noqa: F401  (loop: started by main.py)
from ..db import get_db
from ..models import User
from ..security import user_from_jwt
from .tradingroom import viewer

router = APIRouter(prefix="/api/copy")


@router.get("")
def view(user: User = Depends(viewer)):
    return DESK.out()


@router.get("/alert")
def alert(after: int = 0, user: User = Depends(viewer)):
    """The alerts after this id (the corner of the Hub asks on each live event). after=0: only the newest id."""
    if after <= 0:
        a = DESK.st["alerts"]
        return {"last": a[-1]["id"] if a else 0, "items": []}
    items = DESK.alerts_after(after)
    return {"last": items[-1]["id"] if items else after, "items": items}


CFG_KEYS = {"claude": bool, "near": float, "model": str, "risk": float, "cap": int}


@router.post("/cfg")
def cfg(body: dict = Body(...), user: User = Depends(viewer)):
    for k, kind in CFG_KEYS.items():
        if k in body:
            try:
                v = kind(body[k])
            except (TypeError, ValueError):
                raise HTTPException(422, f"valor inválido: {k}")
            if k == "near" and not 0.5 <= v <= 50:
                raise HTTPException(422, "distância entre 0,5 e 50 $")
            if k == "risk" and not 0.1 <= v <= 2:
                raise HTTPException(422, "risco entre 0,1 e 2 %")
            if k == "model" and v not in ("haiku", "sonnet", "opus"):
                raise HTTPException(422, "modelo desconhecido")
            DESK.st["cfg"][k] = v
    DESK.save()
    return DESK.st["cfg"]


@router.post("/source")
def add_source(body: dict = Body(...), user: User = Depends(viewer)):
    """A public Telegram channel: its handle or its t.me link."""
    raw = str(body.get("handle") or "").strip()
    m = re.search(r"(?:t\.me/(?:s/)?)?@?([A-Za-z0-9_]{4,40})/?$", raw)
    if not m:
        raise HTTPException(422, "escreve o @ do canal ou o link t.me")
    handle = m.group(1)
    sid = f"tg:{handle}"
    if any(s["id"].lower() == sid.lower() for s in DESK.st["sources"]):
        raise HTTPException(409, "esse canal já está na lista")
    role = body.get("role") if body.get("role") in ("trades", "autor") else "trades"
    DESK.st["sources"].append({"id": sid, "kind": "telegram", "handle": handle, "name": str(body.get("name") or handle)[:60],
                               "trader": str(body.get("trader") or handle)[:30], "role": role, "on": True})
    DESK.save()
    return {"ok": True, "id": sid}


@router.post("/source/{sid}")
def edit_source(sid: str, body: dict = Body(...), user: User = Depends(viewer)):
    s = next((s for s in DESK.st["sources"] if s["id"] == sid), None)
    if not s:
        raise HTTPException(404, "fonte desconhecida")
    if "on" in body:
        s["on"] = bool(body["on"])
    if body.get("remove"):
        DESK.st["sources"].remove(s)
    DESK.save()
    return {"ok": True}


@router.post("/reread")
def reread(body: dict = Body(...), user: User = Depends(viewer)):
    p = DESK.post(str(body.get("key") or ""))
    if not p:
        raise HTTPException(404, "publicação desconhecida")
    p["read"] = None
    p.pop("tries", None)
    DESK.save()
    return {"ok": True}


@router.get("/img/{key}/{n}")
async def img(key: str, n: int, token: str = Query(...), db: AsyncSession = Depends(get_db)):
    """A chart of a post (the TradingView snapshot or the photo), kept on this PC; the token is in the address (<img>)."""
    if not await user_from_jwt(token, db):
        raise HTTPException(401, "Invalid token")
    await db.commit()
    p = DESK.post(key)
    urls = ([tv_png(s) for s in p["tv"]] + p["photos"]) if p else []
    if not 0 <= n < len(urls):
        raise HTTPException(404, "imagem desconhecida")
    base = DIR / "ler" / "img" / f'{key.replace(":", "_")}_{n}'
    f = kept(base)
    if not f:
        base.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient() as c:
            r = await c.get(urls[n], headers=UA, timeout=20, follow_redirects=True)
        if r.status_code != 200:
            raise HTTPException(404, "imagem indisponível")
        f = await asyncio.to_thread(shrink, r.content, base)
    kind = "image/jpeg" if f.read_bytes()[:3] == b"\xff\xd8\xff" else "image/png"
    return FileResponse(f, media_type=kind, headers={"Cache-Control": "private, max-age=604800"})
