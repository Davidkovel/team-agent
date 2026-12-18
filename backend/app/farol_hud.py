"""O Modo Farol (ex-Modo Jarvis) (18 dez, Marco: «faz muito melhor... empresarial»): o ecrã inteiro com o orbe e os painéis.

Junta o que o Kobi e o OpenJarvis mostram (tempo, agenda, notícias, cotações, o PC) com o que só nós temos: a empresa
ao vivo (as janelas do Claude a trabalhar, tarefas, bloqueios, aprovações, planos) e o briefing falado que diz isso tudo
sem IA, em 2 segundos e sem inventar um número. Cada fonte tem a sua cache e falha sozinha: o painel nunca fica vazio
por causa de uma API em baixo.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from datetime import datetime

import httpx

from . import farol as J

_cache: dict[str, tuple[float, object]] = {}
UA = {"User-Agent": "Mozilla/5.0 (Macintosh) AgenteAMG/1.0"}

# Cotações: cripto (CoinGecko), câmbio (Frankfurter, BCE) e índices e ouro (Yahoo, sem chave).
COINS = (("bitcoin", "BTC"), ("ethereum", "ETH"), ("solana", "SOL"))
INDEXES = (("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq"), ("GC=F", "Ouro"))
NEWS = "https://news.google.com/rss?hl=pt-PT&gl=PT&ceid=PT:pt-150"
WEEKDAYS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")


async def cached(key: str, ttl: float, make):
    """`make()` no máximo de `ttl` em `ttl` segundos; se falhar, a última resposta boa (ou None)."""
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        val = await make()
    except Exception:
        return hit[1] if hit else None
    _cache[key] = (time.time(), val)
    return val


# ------------------------------------------------------------------------------------------------ mercados
async def _markets() -> list[dict]:
    out: list[dict] = []
    async with httpx.AsyncClient(timeout=6, headers=UA) as c:
        async def coins():
            r = (await c.get("https://api.coingecko.com/api/v3/simple/price", params={
                "ids": ",".join(i for i, _ in COINS), "vs_currencies": "usd", "include_24hr_change": "true"})).json()
            return [{"sym": s, "price": r[i]["usd"], "chg": round(r[i].get("usd_24h_change") or 0, 2), "unit": "$"}
                    for i, s in COINS if i in r]

        async def fx():
            r = (await c.get("https://api.frankfurter.dev/v1/latest", params={"base": "EUR", "symbols": "USD"})).json()
            return [{"sym": "EUR/USD", "price": r["rates"]["USD"], "chg": None, "unit": ""}]

        async def idx(code: str, name: str):
            r = (await c.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{code}", params={"range": "1d", "interval": "1d"})).json()
            m = r["chart"]["result"][0]["meta"]
            now, before = float(m["regularMarketPrice"]), float(m.get("chartPreviousClose") or 0)
            return [{"sym": name, "price": now, "chg": round((now - before) / before * 100, 2) if before else None,
                     "unit": "$" if code == "GC=F" else ""}]

        jobs = [coins(), fx()] + [idx(code, name) for code, name in INDEXES]
        for res in await asyncio.gather(*jobs, return_exceptions=True):
            if isinstance(res, list):
                out += res
    if not out:
        raise RuntimeError("sem cotações")
    return out


# -------------------------------------------------------------------------------------------------- notícias
async def _news() -> list[dict]:
    async with httpx.AsyncClient(timeout=6, headers=UA, follow_redirects=True) as c:
        xml = (await c.get(NEWS)).text
    rows = []
    for item in ET.fromstring(xml).iter("item"):
        title = (item.findtext("title") or "").strip()
        src = (item.findtext("source") or "").strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        if title:
            rows.append({"title": title, "source": src, "url": item.findtext("link") or ""})
        if len(rows) >= 6:
            break
    return rows


# ------------------------------------------------------------------------------------------------- o próprio Mac
def _sh(*args: str) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def machine() -> dict:
    """CPU, memória, disco e bateria deste computador, sem psutil (só o que o macOS já traz)."""
    out: dict = {"host": os.uname().nodename.split(".")[0]}
    try:
        out["cpu"] = round(min(100.0, os.getloadavg()[0] / (os.cpu_count() or 1) * 100))
    except OSError:
        pass
    du = shutil.disk_usage(os.path.expanduser("~"))
    out["disk"] = round(du.used / du.total * 100)
    out["disk_free_gb"] = round(du.free / 1e9)
    vm = _sh("vm_stat")
    page = int((re.search(r"page size of (\d+)", vm) or [0, 16384])[1])
    pages = {k: int(v) for k, v in re.findall(r"Pages (\w[\w ]*?):\s+(\d+)", vm)}
    total = int(_sh("sysctl", "-n", "hw.memsize").strip() or 0)
    if total and pages:
        used = (pages.get("active", 0) + pages.get("wired down", 0) + pages.get("occupied by compressor", 0)) * page
        out["mem"] = round(used / total * 100)
        out["mem_gb"] = round(total / 2**30)
    batt = _sh("pmset", "-g", "batt")
    m = re.search(r"(\d+)%;\s*([\w ]+);", batt)
    if m:
        out["battery"] = int(m[1])
        out["charging"] = m[2].strip() in ("charging", "charged", "finishing charge") or "AC Power" in batt
    return out


# ---------------------------------------------------------------------------------------------- agenda e equipa
def agenda_rows() -> list[dict] | None:
    rows = J.agenda(2)
    if rows is None:
        return None
    today = datetime.now().strftime("%Y-%m-%d")
    return [{"title": r.get("title", ""), "start": r["start"], "end": r["end"], "all_day": r.get("all_day", False),
             "today": r["start"][:10] <= today, "where": r.get("location") or ""} for r in rows[:8]]


def team_rows(sessions: list[dict]) -> list[dict]:
    """As janelas do Claude de toda a equipa que ainda contam, as que trabalham primeiro."""
    order = {"working": 0, "waiting": 1, "stalled": 2, "idle": 3}
    live = [s for s in sessions if s.get("state") not in ("ended",)]
    live.sort(key=lambda s: order.get(s.get("state"), 4))
    return [{"who": s.get("name") or s.get("user"), "state": s.get("state"), "project": s.get("project") or "",
             "what": (s.get("topic") or s.get("title") or s.get("request") or "")[:90]} for s in live[:8]]


# ----------------------------------------------------------------------------------------------------- briefing
def _money(p: float) -> str:
    if p >= 1000:
        return f"{p / 1000:.1f} mil".replace(".0 mil", " mil").replace(".", ",")
    return f"{p:.2f}".replace(".", ",")


def briefing(name: str, weather_say: str, agenda: list[dict] | None, pulse: dict, team: list[dict],
             markets: list[dict] | None, now: datetime | None = None) -> str:
    """O bom-dia falado: o tempo, o dia, a empresa e o mercado, em frases curtas. Só números reais, nada inventado."""
    now = now or datetime.now()
    hour = now.hour
    hello = "Bom dia" if hour < 13 else "Boa tarde" if hour < 20 else "Boa noite"
    first = (name or "").split()[0] if name else ""
    parts = [f"{hello}{', ' + first if first else ''}. É {WEEKDAYS[now.weekday()]}, {now.hour} e {now.minute:02d}."]
    if weather_say:
        parts.append(weather_say)
    if agenda is None:
        pass
    else:
        today = [r for r in agenda if r["today"]]
        if not today:
            parts.append("Não tens nada marcado para hoje.")
        else:
            first_ev = today[0]
            when = "o dia todo" if first_ev["all_day"] else f"às {J._hour(first_ev['start'])}"
            more = f" e mais {len(today) - 1}" if len(today) > 1 else ""
            parts.append(f"Hoje tens {first_ev['title']} {when}{more}.")
    working = sum(1 for t in team if t["state"] == "working")
    bits = []
    if working:
        bits.append(f"{working} {'janela do Claude a trabalhar' if working == 1 else 'janelas do Claude a trabalhar'}")
    if pulse.get("tasks"):
        bits.append(f"{pulse['tasks']} tarefas abertas")
    if pulse.get("blocked"):
        bits.append(f"{pulse['blocked']} bloqueada{'s' if pulse['blocked'] > 1 else ''}")
    if pulse.get("approvals"):
        bits.append(f"{pulse['approvals']} aprovaç{'ões' if pulse['approvals'] > 1 else 'ão'} à tua espera")
    if bits:
        parts.append("Na empresa: " + ", ".join(bits) + ".")
    btc = next((m for m in markets or [] if m["sym"] == "BTC"), None)
    if btc:
        chg = btc.get("chg") or 0
        way = "a subir" if chg > 0.3 else "a descer" if chg < -0.3 else "estável"
        parts.append(f"Bitcoin nos {_money(btc['price'])} dólares, {way}{f' {abs(chg):.1f}%'.replace('.', ',') if way != 'estável' else ''}.")
    if pulse.get("approvals"):
        parts.append("Queres que comece pelas aprovações?")
    elif pulse.get("blocked"):
        parts.append("Queres ver o que está bloqueado?")
    return " ".join(parts)
