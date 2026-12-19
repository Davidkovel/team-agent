"""Copy Trading (#/copy): the traders we follow, what they post, the levels and the paper book (app/copytrade.py).
Per PC, nothing by sync."""
from __future__ import annotations

import asyncio
import re
import time

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from .. import modulos
from ..copytrade import DESK, DIR, UA, kept, loop, plan_copy, shrink, tv_png  # noqa: F401  (loop: started by main.py)
from ..db import get_db
from ..models import User
from ..security import user_from_jwt
from .tradingroom import viewer

router = APIRouter(prefix="/api/copy")


@router.get("")
def view(user: User = Depends(viewer)):
    return DESK.out()


@router.get("/widget")
def widget(request: Request):
    """The widget's Copy Trading card (no sign-in: this PC, or a widget with the team key)."""
    from .local import local_or_team_key
    local_or_team_key(request)
    if modulos.muted("copytrade"):   # 19 Dec, David: the card was in the way; «Ligar» in #/arquivo (Avisos) brings it back on this PC
        return {"ok": False}
    return DESK.widget()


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


@router.post("/brief")
async def brief(user: User = Depends(viewer)):
    """«O que é que ele pensa hoje?» agora, sem esperar pela manhã (uma chamada ao Claude deste PC, ~1 min)."""
    if DESK.busy == "resumo do dia":
        raise HTTPException(409, "o resumo já está a ser feito")
    b = await DESK.make_brief("pedido")
    if not b:
        raise HTTPException(503, "sem Claude neste PC ou resposta ilegível")
    DESK.save()
    return b


@router.get("/msnr")
def msnr_view(user: User = Depends(viewer)):
    """MSNR mentor: the knowledge base (044, Billy, options) and the last morning read."""
    from .. import msnr
    return {"kb": msnr.kb(), "brief": msnr.last(), "qa": msnr.qa(), "here": msnr.KB.is_dir(), "hour": msnr.HOUR}


_MSNR_BUSY = {"on": False}


@router.post("/msnr/brief")
def msnr_brief(user: User = Depends(viewer)):
    """Fresh posts of 044 and Billy + the KB → the Claude of this PC writes the read by 044 / Billy / general (~2 min)."""
    from .. import msnr
    from ..tradingroom import council
    if not msnr.KB.is_dir():
        raise HTTPException(404, "a base MSNR só existe no PC do David")
    if _MSNR_BUSY["on"]:
        raise HTTPException(409, "o разбор já está a ser feito")
    _MSNR_BUSY["on"] = True
    try:
        prompt = msnr.prompt(DESK.price)
        text, cost = asyncio.run(council.ask_claude(msnr.SYSTEM, prompt, "sonnet", msnr.ROOT, timeout=420, tools=""))
        if not (text or "").strip():
            raise HTTPException(503, "sem resposta do Claude neste PC")
        return msnr.keep(text, cost)
    finally:
        _MSNR_BUSY["on"] = False


@router.post("/msnr/ask")
def msnr_ask(body: dict = Body(...), user: User = Depends(viewer)):
    """«Что это такое?»: David asks the mentor (a term, a chart he describes, a level); answer from the KB + today's read."""
    from .. import msnr
    from ..tradingroom import council
    q = str(body.get("q") or "").strip()
    img_url = str(body.get("img") or "")
    mode = "full" if body.get("mode") == "full" else "short"
    if not q and not img_url:
        raise HTTPException(400, "пустой вопрос")
    if not msnr.KB.is_dir():
        raise HTTPException(404, "a base MSNR só existe no PC do David")
    img = msnr.save_img(img_url) if img_url.startswith("data:image") else None
    text, _cost = asyncio.run(council.ask_claude(msnr.SYSTEM, msnr.ask_prompt(q, DESK.price, mode, img), "sonnet", msnr.ROOT,
                                                 timeout=420, tools="Read" if img else ""))
    if not (text or "").strip():
        raise HTTPException(503, "sem resposta do Claude neste PC")
    label = (q or "📷 график") + (" · 📷" if img and q else "") + (" · полностью" if mode == "full" else "")
    return {"qa": msnr.remember_qa(label, text)}


@router.post("/rebuild")
def rebuild(body: dict = Body(default={}), user: User = Depends(viewer)):
    """Reads these posts again (keys) and makes the trades and levels again from what was read."""
    for k in body.get("reread") or []:
        p = DESK.post(str(k))
        if p:
            p["read"] = None
            p.pop("tries", None)
    DESK.rebuild()
    return {"ok": True, "trades": len(DESK.st["trades"])}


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


@router.post("/order")
async def copy_order(request: Request, body: dict = Body(...), user: User = Depends(viewer)):
    """Copies one of his trades to an MT5/MetaApi account of the Escritório de Robôs, through the FundedNext ticket (its
    prop guard, its «what you can still lose today» and its only-from-this-PC rule). `send` false = only the preview."""
    from ..tradingroom import fundednext as fn
    from ..tradingroom.robots import OFFICE
    from . import fundednext as fnr
    tr = next((x for x in DESK.st["trades"] if x["id"] == int(body.get("trade") or 0)), None)
    if not tr:
        raise HTTPException(404, "trade desconhecida")
    accs = fn.overview()["accounts"]
    if not accs:
        raise HTTPException(400, "Nenhuma conta ligada. Liga a conta MT5 no painel FundedNext (no PC com o MetaTrader).")
    aid = body.get("account") or accs[0]["id"]
    acc = OFFICE.account(aid)
    if acc is None:
        raise HTTPException(404, "conta desconhecida")
    P = DESK.price
    if P.get("basis") is None or P.get("gc_now") is None or time.time() - (P.get("xau_t") or 0) > 900:
        raise HTTPException(400, "Sem o preço do ouro ao vivo: espera uns segundos.")
    q = await fnr._run(acc, fn.quotes, acc)
    spec = ((q or {}).get("quotes") or {}).get("XAUUSD") if (q or {}).get("ok") else None
    if not spec:
        raise HTTPException(400, (q or {}).get("error") or "A conta não deu a cotação do ouro.")
    gap = round((spec["bid"] + spec["ask"]) / 2 - P["xau"], 2)
    plan = plan_copy(tr, P["gc_now"], P["basis"], gap)
    risk = max(0.1, min(2.0, float(body.get("risk") or DESK.cfg("risk"))))
    preview = {**plan, "gap": gap, "basis": P["basis"], "risk": risk, "account": aid, "symbol": "XAUUSD",
               "bid": spec["bid"], "ask": spec["ask"]}
    if not plan["ok"] or not body.get("send"):
        return {"preview": preview}
    res = await fnr.order(aid, {"symbol": "XAUUSD", "dir": plan["dir"], "kind": plan["kind"], "entry": plan["entry"],
                                "sl": plan["sl"], "tp": plan["tp"], "risk": risk}, request, user)
    tr.setdefault("copias", []).append({"at": _now_iso(), "account": aid, "kind": plan["kind"], "entry": plan["entry"],
                                        "sl": plan["sl"], "tp": plan["tp"], "risk": risk, "ticket": (res.get("result") or {}).get("ticket")})
    DESK.save()
    return {"preview": preview, "sent": res.get("result")}


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
