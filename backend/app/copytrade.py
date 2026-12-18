"""Copy Trading (#/copy, 2 Dec 2026, Marco: «pegues todas as informações desses discords, telegrams... fique sempre a copiar
as tradings que saem, a avisar com antecedência... uma máquina de operar dinheiro»).

Follows traders who post their trades in public channels. The first is the 044 (MSNR method, gold): t.me/livetrading044
(the live trades: «Логика позиции: SL / Entry / TP», the partials, the levels he waits for) and t.me/traderO44 (his
author channel: the weekly premarket, the method). Per PC like the Sala de Trading: ~/.team-agent/copytrade/state.json,
nothing by sync; the alerts go to this PC's person and to the phones subscribed on this Hub.

Every 20 s:
1. **Ler**: the public page of each channel (t.me/s/<canal>), the new posts with their text, photos and TradingView
   snapshots (tradingview.com/x/<id> -> s3.tradingview.com/snapshots/<x>/<id>.png). On the first run, 30 days back,
   quietly (no alerts for the past).
2. **Perceber**: at once by rule (`quick`: the «SL / Entry / TP» lines, the prices written in the text) so a trade rings
   in seconds; then the Claude of this PC (council.ask_claude, the subscription, Read on the images) reads text + charts
   of up to 6 posts in one call: trade, plano, gestão (parcial, stop na entrada, fecho), resultado, contexto or conversa,
   with the numbers only when written in the text or on the chart («zero invenção»: what is not there stays null).
3. **Vigiar**: the levels of his recent posts against gold live. His prices are COMEX gold futures (GC1!, «Gold Futures
   · COMEX» on every chart); the broker's XAUUSD is spot and sits some dollars lower. The difference (`basis`) is
   measured every pass from the two TradingView feeds at the same 5-minute bar (GC1! comes 10 min late without login),
   and every price is shown both ways. Price within `near` dollars of a level: one alert, again only after 2 h.
4. **Seguir**: each trade of his is followed bar by bar on GC1! (his own instrument), with his partials, stop to entry
   and closes as he posts them; the result in R. That is the scoreboard («vale a pena copiar?»).

Copying to a real account is a click in the page (step 9 of plan #216529107), never automatic by default.
"""
from __future__ import annotations

import asyncio
import html as htmlmod
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from . import modulos

log = logging.getLogger(__name__)

DIR = Path(os.environ.get("COPYTRADE_DIR") or Path.home() / ".team-agent" / "copytrade")   # COPYTRADE_DIR: a test folder
STATE = DIR / "state.json"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}

SOURCES = [
    {"id": "tg:livetrading044", "kind": "telegram", "handle": "livetrading044", "name": "044 Live Trading", "trader": "044",
     "role": "trades", "on": True},
    {"id": "tg:traderO44", "kind": "telegram", "handle": "traderO44", "name": "044 Trader", "trader": "044",
     "role": "autor", "on": True},
]
CFG = {"claude": True, "model": "sonnet", "cap": 40, "near": 4.0, "every": 20, "risk": 0.5, "backfill_days": 30, "brief": True, "brief_hour": 6}
GC, XAU = "COMEX:GC1!", "OANDA:XAUUSD"
KEEP_POSTS = 600
KEEP_ALERTS = 120


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def _ts(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0.0


# ------------------------------------------------------------------ numbers and the quick read
NUM = r"(\d{1,2}[ ,]?\d{3}(?:[.,]\d{1,2})?|\d{3,5}(?:[.,]\d{1,2})?)"


def num(s: str) -> float | None:
    """«3,613.6» / «3 613,6» / «3613.6» / «3,500» -> 3613.6 / 3613.6 / 3613.6 / 3500. Gold is in the thousands, so a comma
    or a space followed by three digits is a thousands separator, anything else a decimal point."""
    s = s.strip().replace(" ", " ")
    s = re.sub(r"(?<=\d)[ ,](?=\d{3}(\D|$))", "", s)
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


LINE = {
    "sl": r"(?:\bSL\b|\bstop(?:\s*loss)?\b|стоп)",
    "entry": r"(?:\bentry\b|\bentrada\b|вход)",
    "tp": r"(?:\bTP\d?\b|\btake(?:\s*profit)?\b|тейк|цель)",
}


def quick(text: str) -> dict:
    """What a post says by rule, in milliseconds: a full trade («SL / Entry / TP»), and the prices it names. The Claude
    reads it properly afterwards; this is only so a trade rings at once."""
    out: dict = {}
    for k, word in LINE.items():
        vals = [num(m.group(1)) for m in re.finditer(word + r"\s*[:=\-–]?\s*" + NUM, text, re.I)]
        vals = [v for v in vals if v]
        if vals:
            out[k] = vals if k == "tp" else vals[0]
    if out.get("sl") and out.get("entry"):
        side = "venda" if out["sl"] > out["entry"] else "compra"
        tps = [v for v in out.get("tp", []) if (v < out["entry"]) == (side == "venda")]
        out = {"tipo": "trade", "lado": side, "entrada": out["entry"], "stop": out["sl"], "alvos": tps}
    else:
        out = {}
    prices = []
    for m in re.finditer(NUM, text):
        v = num(m.group(1))
        if v and 500 <= v <= 20000 and v not in prices:
            prices.append(v)
    out["precos"] = prices[:8]
    return out


# ------------------------------------------------------------------ Telegram's public page
def parse_tg(page: str, handle: str) -> list[dict]:
    """The posts of one t.me/s page: id, time, text, photos and the TradingView snapshots linked."""
    posts = []
    for b in page.split('<div class="tgme_widget_message_wrap')[1:]:
        pid = re.search(r'data-post="[^"/]+/(\d+)"', b)
        when = re.search(r'<time[^>]*datetime="([^"]+)"', b)
        if not pid or not when:
            continue
        tx = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', b, re.S)
        text = ""
        if tx:
            text = re.sub(r"<br\s*/?>", "\n", tx.group(1))
            text = htmlmod.unescape(re.sub(r"<[^>]+>", "", text)).strip()
        photos = re.findall(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", b)
        tv = list(dict.fromkeys(re.findall(r"tradingview\.com/x/([A-Za-z0-9]{6,12})", b)))
        video = "tgme_widget_message_video" in b or "tgme_widget_message_voice" in b
        from .memes_ler import tg_media
        md = tg_media(b)
        media = {"url": md.get("video") or md.get("voice"), "dur": md.get("dur", 0)} if (md.get("video") or md.get("voice")) else None
        posts.append({"id": int(pid.group(1)), "at": _iso(datetime.fromisoformat(when.group(1))), "text": text[:4000],
                      "photos": photos[:4], "tv": tv[:4], "video": video, "media": media,
                      "link": f"https://t.me/{handle}/{pid.group(1)}"})
    return posts


def shrink(raw: bytes, base: Path, width: int = 1600) -> Path:
    """A chart small enough for the Claude to read cheaply: TradingView sends 3274 x 2112 PNGs (~1,25 $ a call of six on
    2 Dec); 1600 px JPEG keeps every label legible. Pillow where installed, macOS's own sips, else the original (.png).
    Returns the file written (the Read tool knows an image by its extension)."""
    jpg, png = base.with_suffix(".jpg"), base.with_suffix(".png")
    try:
        from io import BytesIO

        from PIL import Image
        im = Image.open(BytesIO(raw)).convert("RGB")
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        im.save(jpg, "JPEG", quality=82)
        return jpg
    except ImportError:
        pass
    except Exception:
        png.write_bytes(raw)
        return png
    if sys.platform == "darwin":
        import subprocess
        png.write_bytes(raw)
        r = subprocess.run(["sips", "-Z", str(width), "-s", "format", "jpeg", "-s", "formatOptions", "82", str(png), "--out", str(jpg)],
                           capture_output=True, timeout=30)
        if r.returncode == 0 and jpg.exists():
            png.unlink()
            return jpg
        return png
    png.write_bytes(raw)
    return png


def kept(base: Path) -> Path | None:
    return next((f for f in (base.with_suffix(".jpg"), base.with_suffix(".png")) if f.exists()), None)


def tv_png(sid: str) -> str:
    return f"https://s3.tradingview.com/snapshots/{sid[0].lower()}/{sid}.png"


# ------------------------------------------------------------------ the paper book: his trades on his own instrument
def follow(tr: dict, bars: list[tuple], now: float) -> dict:
    """Walks one trade over GC1! 5-minute bars (t, o, h, l, c, ...) from the time it was posted, with the management he
    posted (`mgmt`: [{at, acao, preco, pct}]). Returns the trade with status, the result in R, and the price path."""
    side = 1 if tr["lado"] == "compra" else -1
    entry, sl0 = tr["entrada"], tr["stop"]
    risk = abs(entry - sl0)
    if risk <= 0:
        return {**tr, "status": "invalida", "r": 0.0}
    tps = sorted(tr.get("alvos") or [], key=lambda x: side * x)
    t0 = _ts(tr["at"])
    mg = sorted([m for m in tr.get("mgmt") or [] if not m.get("outra_conta")], key=lambda m: _ts(m["at"]))
    left, real, sl = 1.0, 0.0, sl0
    status = "pendente"
    filled_at = None
    # he posts after he is in (41 min after on 24 Nov, 6 h after on 2 Dec): the last touch of the entry before the post
    look = tr.get("look", 86400)
    for b in bars:
        if t0 - look <= b[0] < t0 + 300 and b[3] <= entry <= b[2]:
            filled_at = b[0]
    if filled_at is not None:
        status = "aberta"
    start = filled_at if filled_at is not None else t0 - 300
    best = worst = 0.0
    last = None
    for b in bars:
        if b[0] < start:
            continue
        t, h, lo, c = b[0], b[2], b[3], b[4]
        last = c
        # the management posted up to this bar
        while mg and _ts(mg[0]["at"]) <= t + 300:
            m = mg.pop(0)
            px = m.get("preco") or c
            if status == "pendente" and m["acao"] in ("fechar", "cancelar"):
                status = "cancelada"
                break
            if status != "aberta":
                continue
            if m["acao"] == "parcial":
                part = min(left, (m.get("pct") or 50) / 100)
                real += part * side * (px - entry) / risk
                left -= part
            elif m["acao"] == "stop_entrada":
                sl = entry
            elif m["acao"] == "mover_stop" and m.get("preco"):
                sl = m["preco"]
            elif m["acao"] == "fechar":
                real += left * side * (px - entry) / risk
                left = 0
            if left <= 1e-9:
                status = "fechada"
        if status in ("cancelada", "fechada"):
            break
        if status == "pendente":
            if t >= t0 - 300 and lo <= entry <= h:
                status, filled_at = "aberta", t
                continue   # the bar of the entry: which came first inside it is unknown
            if t - t0 > 24 * 3600:
                status = "expirou"
                break
            continue
        if t == filled_at:
            continue
        best = max(best, side * ((h if side > 0 else lo) - entry) / risk)
        worst = min(worst, side * ((lo if side > 0 else h) - entry) / risk)
        # the stop first in the same bar (the careful way)
        if side * ((lo if side > 0 else h) - sl) < 0:   # past the stop, not only touching it
            real += left * side * (sl - entry) / risk
            left = 0
            status = "stop" if sl != entry else "entrada"
            break
        while tps and side * ((h if side > 0 else lo) - tps[0]) >= 0:
            tp = tps.pop(0)
            part = left if not tps else left / 2
            real += part * side * (tp - entry) / risk
            left -= part
        if left <= 1e-9:
            status = "alvo"
            break
        if t - (filled_at or t0) > 7 * 86400:
            real += left * side * (c - entry) / risk
            left = 0
            status = "tempo"
            break
    open_r = left * side * ((last or entry) - entry) / risk if status == "aberta" else 0.0
    done = status in ("alvo", "stop", "entrada", "fechada", "tempo")
    return {**tr, "status": status, "r": round(real + open_r, 2), "r_real": round(real, 2), "left": round(left, 2),
            "sl_now": sl, "best": round(best, 2), "worst": round(worst, 2), "filled_at": filled_at, "done": done,
            "risk_pts": round(risk, 2)}


def stats(trades: list[dict]) -> dict:
    done = [t for t in trades if t.get("done")]
    wins = [t for t in done if t["r"] > 0.05]
    total = sum(t["r"] for t in done)
    gw = sum(t["r"] for t in done if t["r"] > 0)
    gl = -sum(t["r"] for t in done if t["r"] < 0)
    eq, peak, dd, curve = 0.0, 0.0, 0.0, []
    for t in sorted(done, key=lambda x: _ts(x["at"])):
        eq += t["r"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
        curve.append(round(eq, 2))
    told = [t for t in trades if t.get("status") == "dita"]
    return {"ditas": len(told), "ditas_r": round(sum(t["r"] for t in told), 2), "n": len(done), "abertas": sum(1 for t in trades if t.get("status") == "aberta"),
            "pendentes": sum(1 for t in trades if t.get("status") == "pendente"),
            "acerto": round(100 * len(wins) / len(done)) if done else None, "r": round(total, 2),
            "pf": round(gw / gl, 2) if gl else None, "dd": round(dd, 2), "curva": curve,
            "media": round(total / len(done), 2) if done else None}


# ------------------------------------------------------------------ the morning brief
BRIEF = """És o analista da mesa de Copy Trading da Empresa AMG. Segues um trader de ouro (o 044, método MSNR: níveis A/V, gaps,
QML, SBR/RBS, storyline). Recebes o que ele publicou nas últimas 48 h (texto em russo, o que se leu dos gráficos, transcrições
dos vídeos), as trades dele em aberto, os níveis que disse e o preço do ouro agora. Quem te lê acabou de acordar, não fala russo
e quer saber em 1 minuto: o que é que ele pensa, o que espera hoje, onde, e o que faz se lá chegar.

ZERO INVENÇÃO: só o que ele disse ou mostrou. Uma ideia tua não entra. Sem preço escrito/dito, nada de preço. Se ele não disse
nada útil, diz isso. Os preços dele são ouro futuros (GC1!); o Hub converte para a corretora, não converta tu.

Responde SÓ com JSON: {"titulo": "6-10 palavras, a ideia dele hoje", "vies": "compra|venda|neutro|espera",
"ideia": "2-3 frases em português de Portugal: o que ele pensa do ouro e porquê, como ele explica",
"cenarios": [{"se": "o que o preço faz", "entao": "o que ele faz/espera"}],
"niveis": [{"preco": n, "lado": "compra|venda|null", "o_que": "o que ele espera lá, 6-12 palavras"}],
"em_jogo": "as trades dele abertas/pendentes em palavras, ou null",
"como_copiar": "o que fazer hoje para copiar: esperar X, entrar em Y com stop Z, ou não fazer nada; só com o que ele disse",
"atencao": "notícia, hora, risco que ele referiu, ou null",
"do_video": "o que veio só dos vídeos/áudios, ou null",
"fontes": ["hora UTC das publicações em que te baseaste"]}"""


# ------------------------------------------------------------------ the Claude reader
READER = """És o leitor da mesa de Copy Trading da Empresa AMG. Lês publicações de um trader de ouro (o 044, método MSNR:
níveis A/V, gaps, QML, SBR/RBS, storyline) escritas em russo, com gráficos do TradingView, e dizes em JSON o que cada uma é.
Vai haver dinheiro real em cima disto: ZERO INVENÇÃO. Um preço só entra se estiver escrito no texto ou legível no gráfico
(etiquetas do eixo, caixas de posição, linhas com nome). O que não está lá fica null. Não completes com conhecimento de trading.
Os preços dele são do ouro em futuros (COMEX GC1!, «Gold Futures · COMEX» no gráfico), salvo se o gráfico disser outro ativo.

Tipos:
- "trade": abriu ou mandou uma posição (entrada + stop, alvos se houver). Uma caixa de posição do TradingView no gráfico também
  conta (entrada = linha do meio, stop = lado vermelho, alvo = lado verde).
- "plano": ainda não entrou; diz os níveis/zonas que espera e o que faz lá («жду НЙ», «от 3700 шорт»). É o aviso antecipado.
- "gestao": JÁ MEXEU numa posição aberta (verbo no passado ou agora): parcial feita («срезал 50%», «зафиксировал часть»), stop
  na entrada («перевел в БУ»), mover stop, fechar, cancelar. Uma intenção («на гэпе срежу 50%», «буду фиксировать») NÃO é
  gestão: é "plano", com o preço/zona em `niveis`.
  Só com uma ação explícita: um gráfico sem ação, um desabafo («сейчас будет делать нервы») ou um comentário NÃO é gestão.
  Ele tem várias contas (depósito pessoal, FTMO, outras props): diz em `conta` de qual fala («челлендж на FTMO» = FTMO).
- "resultado": mostra o resultado (RR) de uma trade. Se trouxer a entrada e o stop dessa trade, põe-nos (e o lado).
- "contexto": leitura de mercado, premarket, notícia, sem trade nem níveis acionáveis.
- "conversa": o resto (vlogs, motivação, publicidade).

Imagens: lê TODAS de uma vez, com várias chamadas Read na mesma resposta (nunca uma por turno), e depois responde.
Vídeos e áudios chegam como transcrição automática: um preço dito em voz só entra se for claro e plausível para o ouro;
na dúvida, fica no `resumo` em palavras e o número fica null.

Responde SÓ com JSON: {"posts": [{"key": "...", "tipo": "...", "ativo": "GC|XAUUSD|SI|...|null", "lado": "compra|venda|null",
"entrada": n|null, "stop": n|null, "alvos": [n], "niveis": [{"preco": n, "lado": "compra|venda|null", "nota": "o que ele espera lá, em 6-12 palavras"}],
"gestao": {"acao": "parcial|stop_entrada|mover_stop|fechar|cancelar", "preco": n|null, "pct": n|null} | null,
"rr": n|null, "do_grafico": true|false, "contrato": "o código escrito no gráfico, ex. GCG2027, ou null",
"conta": "pessoal|FTMO|prop|null", "resumo": "uma ou duas frases em português de Portugal, claras para quem não sabe russo",
"citacao": "o trecho original que decide (curto)"}]}
`do_grafico` = algum número veio só do gráfico. Números sempre como 3641.6 (ponto decimal, sem separador de milhares)."""


class Desk:
    def __init__(self):
        self.st: dict = {}
        self.busy = ""
        self.news = False   # something the open page should hear
        self.pushes: list[tuple[str, str, str]] = []
        self.gc: list[tuple] = []
        self.gc_at = 0.0
        self.contracts: dict[str, list[tuple]] = {}
        self.contracts_at: dict[str, float] = {}
        self.price: dict = {}
        self.client: httpx.AsyncClient | None = None
        self.load()

    # ---------------------------------------------------------------- state
    def load(self):
        try:
            self.st = json.loads(STATE.read_text("utf-8"))
        except (OSError, ValueError):
            self.st = {}
        st = self.st
        st.setdefault("sources", [dict(s) for s in SOURCES])
        st["cfg"] = {**CFG, **st.get("cfg", {})}
        for k in ("posts", "trades", "levels", "alerts"):
            st.setdefault(k, [])
        st.setdefault("last", {})       # source id -> last post id seen
        st.setdefault("spent", {})      # day -> [calls, dollars]
        st.setdefault("seq", 0)
        self.price = st.get("price") or {}   # the last one seen: the page has a price right after a restart

    def save(self):
        self.st["price"] = self.price
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.st, ensure_ascii=False), "utf-8")
        tmp.replace(STATE)

    def cfg(self, k):
        return self.st["cfg"].get(k, CFG.get(k))

    def post(self, key: str) -> dict | None:
        return next((p for p in self.st["posts"] if p["key"] == key), None)

    # ---------------------------------------------------------------- 1. read the channels
    async def read_sources(self):
        for src in self.st["sources"]:
            if not src.get("on") or src["kind"] != "telegram":
                continue
            try:
                await self._read_tg(src)
            except Exception as e:
                src["erro"] = str(e)[:160]
                log.warning("copytrade: %s: %s", src["id"], e)

    async def _page(self, handle: str, before: int | None = None) -> str:
        url = f"https://t.me/s/{handle}" + (f"?before={before}" if before else "")
        r = await self.client.get(url, headers=UA, timeout=20, follow_redirects=True)
        r.raise_for_status()
        return r.text

    async def _read_tg(self, src: dict):
        handle = src["handle"]
        page = await self._page(handle)
        got = parse_tg(page, handle)
        if not got:
            raise RuntimeError("canal vazio ou privado")
        m = re.search(r'<meta property="og:title" content="([^"]*)"', page)
        if m:
            src["title"] = htmlmod.unescape(m.group(1))[:80]
        m = re.search(r'<meta property="og:image" content="([^"]*)"', page)
        if m:
            src["photo"] = m.group(1)
        last = self.st["last"].get(src["id"])
        first_time = last is None
        if first_time:   # 30 days back, quietly
            limit = time.time() - 86400 * self.cfg("backfill_days")
            before = min(p["id"] for p in got)
            for _ in range(25):
                if _ts(min(got, key=lambda p: p["id"])["at"]) < limit:
                    break
                older = parse_tg(await self._page(handle, before), handle)
                if not older:
                    break
                got = older + got
                before = min(p["id"] for p in older)
                await asyncio.sleep(0.6)
            got = [p for p in got if _ts(p["at"]) >= limit]
        new = [p for p in got if last is None or p["id"] > last]
        src["erro"] = ""
        src["lido"] = _iso(_now())
        if not new:
            return
        self.st["last"][src["id"]] = max(p["id"] for p in got)
        for p in sorted(new, key=lambda x: x["id"]):
            key = f'{src["id"]}:{p["id"]}'
            if self.post(key):
                continue
            q = quick(p["text"])
            post = {**p, "key": key, "src": src["id"], "trader": src.get("trader", ""), "role": src.get("role", ""),
                    "quick": q, "read": None, "old": first_time}
            self.st["posts"].append(post)
            if not first_time:
                self.on_new(post)
        self.st["posts"] = sorted(self.st["posts"], key=lambda x: x["at"])[-KEEP_POSTS:]
        self.news = True

    def on_new(self, post: dict):
        """A fresh post: a trade by rule rings at once, before the Claude has read it."""
        q = post["quick"]
        if q.get("tipo") == "trade" and post["role"] == "trades":
            tr = self.add_trade(post, q, "regra")
            if tr:
                self.alert_trade(tr, post)

    # ---------------------------------------------------------------- 2. the Claude reads
    def today(self) -> list:
        d = _now().strftime("%Y-%m-%d")
        sp = self.st["spent"]
        for k in [k for k in sp if k < (_now() - timedelta(days=14)).strftime("%Y-%m-%d")]:
            del sp[k]
        return sp.setdefault(d, [0, 0.0])

    async def read_posts(self):
        if not self.cfg("claude") or not modulos.on("copytrade_ia"):   # Arquivo: o Claude automático só ligado (modulos.py)
            return
        from .tradingroom import council
        if not council.claude_exe():
            return
        # the past only where it pays: 10 days of the trades channel; the rest stays in his words (~0,6 $ a call of charts)
        limit = time.time() - 10 * 86400
        for p in self.st["posts"]:
            if p["read"] is None and p["old"] and (p["role"] != "trades" or _ts(p["at"]) < limit):
                p["read"] = {"tipo": "contexto", "resumo": "", "nao_lido": True}
        todo = [p for p in self.st["posts"] if p["read"] is None and (p["text"] or p["tv"] or p["photos"] or p.get("media"))]
        if not todo:
            return
        day = self.today()
        if day[0] >= self.cfg("cap"):
            return
        # the newest first: what is happening now matters more than the backlog; charts with Sonnet five at a time,
        # text alone ten at a time with Haiku (a tenth of the price)
        fresh = [p for p in todo if not p["old"]] or sorted(todo, key=lambda p: p["at"], reverse=True)
        pics = bool(fresh[0]["tv"] or fresh[0]["photos"])
        batch = [p for p in fresh if bool(p["tv"] or p["photos"]) == pics][:5 if pics else 10]
        model = self.cfg("model") if pics or not batch[0]["old"] else "haiku"
        batch.sort(key=lambda p: p["at"])
        work = DIR / "ler"
        img_dir = work / "img"
        img_dir.mkdir(parents=True, exist_ok=True)
        blocks = []
        imgs = 0
        for p in batch:
            heard = await self.listen(p)
            files = []
            for i, url in enumerate([tv_png(s) for s in p["tv"]] + p["photos"]):
                base = img_dir / f'{p["key"].replace(":", "_")}_{i}'
                try:
                    f = kept(base)
                    if not f:
                        r = await self.client.get(url, headers=UA, timeout=20, follow_redirects=True)
                        r.raise_for_status()
                        f = await asyncio.to_thread(shrink, r.content, base)
                    files.append(str(f.relative_to(work)))
                    imgs += 1
                except Exception:
                    pass
            blocks.append(f'### key: {p["key"]}\ncanal: {p["src"]} ({p["role"]}) · hora UTC: {p["at"]}\n'
                          f'texto:\n{p["text"] or "(sem texto)"}\n' +
                          (f'o que ele diz no vídeo/áudio (transcrição automática, pode errar nomes e números):\n{heard}\n' if heard else "") +
                          (f'imagens (lê-as com a ferramenta Read): {", ".join(files)}\n' if files else ""))
        ctx = [f'- {p["at"][:16]} {p["text"][:160]!r}' for p in self.st["posts"][-12:] if p not in batch]
        opened = [f'- {t["lado"]} entrada {t["entrada"]} stop {t["stop"]} ({t["status"]}, post {t["post"]})'
                  for t in self.st["trades"] if t.get("status") in ("aberta", "pendente")]
        prompt = ("Contexto (publicações anteriores):\n" + "\n".join(ctx[-10:]) +
                  "\n\nPosições dele em aberto que conhecemos:\n" + ("\n".join(opened) or "- nenhuma") +
                  "\n\nPublicações para ler:\n\n" + "\n".join(blocks))
        from .tradingroom import council
        self.busy = "leitor"
        try:
            text, cost = await council.ask_claude(READER, prompt, model, work, timeout=300,
                                                  tools="Read" if imgs else "")
        except Exception as e:
            log.warning("copytrade reader: %s", e)
            for p in batch:
                p["tries"] = p.get("tries", 0) + 1
                if p["tries"] >= 3:
                    p["read"] = {"tipo": "erro", "resumo": str(e)[:200]}
            return
        finally:
            self.busy = ""
        day[0] += 1
        day[1] = round(day[1] + cost, 4)
        got = parse_reader(text)
        for p in batch:
            r = got.get(p["key"])
            if r is None:
                p["tries"] = p.get("tries", 0) + 1
                if p["tries"] >= 3:
                    p["read"] = {"tipo": "conversa", "resumo": ""}
                continue
            p["read"] = r
            self.apply(p, r)
        self.news = True

    async def listen(self, p: dict) -> str:
        """His videos and voice notes, heard on this PC (faster-whisper, the Leitor dos memes' helper); the file is deleted."""
        h = p.get("heard")
        if h is not None or not p.get("media") or not p["media"].get("url"):
            return (h or {}).get("text", "") if isinstance(h, dict) else ""
        from .memes_ouvir import available
        if not available():
            return ""
        if (p["media"].get("dur") or 0) > 20 * 60:
            p["heard"] = {"text": "", "note": "mais de 20 min: não ouvido"}
            return ""
        f = DIR / "ouvir" / f'{p["key"].replace(":", "_")}.mp4'
        f.parent.mkdir(parents=True, exist_ok=True)
        self.busy = "a ouvir o vídeo"
        try:
            r = await self.client.get(p["media"]["url"], headers=UA, timeout=120, follow_redirects=True)
            r.raise_for_status()
            f.write_bytes(r.content)
            backend = Path(__file__).resolve().parent.parent
            proc = await asyncio.create_subprocess_exec(sys.executable, "-m", "app.memes_ouvir", str(f), cwd=str(backend),
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=900)
            j = json.loads(out.decode("utf-8", "replace").strip().splitlines()[-1])
            p["heard"] = {"text": j["text"][:8000], "lang": j.get("lang"), "dur": j.get("dur")}
        except Exception as e:
            p["heard_fails"] = p.get("heard_fails", 0) + 1
            if p["heard_fails"] >= 2:
                p["heard"] = {"text": "", "note": f"não deu para ouvir: {type(e).__name__}"}
            log.info("copytrade ouvir %s: %s", p["key"], e)
        finally:
            self.busy = ""
            f.unlink(missing_ok=True)
        return (p.get("heard") or {}).get("text", "")

    # ---------------------------------------------------------------- the morning brief
    async def make_brief(self, why: str = "manha") -> dict | None:
        """«Acordei, o que é que ele pensa?»: the Claude reads the last 48 h of his posts (text, what was read of the charts,
        what he said in the videos), his open trades and levels and gold now, and says in Portuguese his idea for today."""
        from .tradingroom import council
        if why == "manha" and not modulos.on("copytrade_ia"):   # o resumo automático gasta o plano: só ligado
            return None
        if not council.claude_exe():
            return None
        since = time.time() - 48 * 3600
        posts = [p for p in self.st["posts"] if _ts(p["at"]) >= since]
        if not posts:
            posts = self.st["posts"][-15:]
        lines = []
        for p in posts[-40:]:
            r = p.get("read") if isinstance(p.get("read"), dict) else {}
            h = (p.get("heard") or {}).get("text", "") if isinstance(p.get("heard"), dict) else ""
            lines.append(f'[{p["at"][:16]} UTC · {p["role"]}] {p["text"][:900]}'
                         + (f'\n  (vídeo, transcrição) {h[:1500]}' if h else "")
                         + (f'\n  (leitura: {r.get("tipo")}) {r.get("resumo", "")}' if r.get("resumo") else ""))
        live = [f'- {t["lado"]} entrada {t["entrada"]} stop {t.get("sl_now") or t["stop"]} alvos {t["alvos"]} ({t["status"]})'
                for t in self.st["trades"] if t.get("status") in ("aberta", "pendente")]
        lv = [f'- {x["preco"]} {x.get("lado") or ""} {x.get("nota", "")}' for x in self.st["levels"] if time.time() - _ts(x["at"]) <= 72 * 3600]
        pr = self.price
        prompt = (f'Agora: {_iso(_now())[:16]} UTC. Ouro futuros (GC1!, os preços dele) {pr.get("gc_now")}; XAUUSD spot da corretora '
                  f'{pr.get("xau")}; diferença GC−XAU {pr.get("basis")}.\n\nTrades dele em aberto/pendentes:\n' + ("\n".join(live) or "- nenhuma") +
                  "\n\nNíveis que ele disse (72 h):\n" + ("\n".join(lv) or "- nenhum") +
                  "\n\nPublicações das últimas 48 h (antigas primeiro):\n" + "\n".join(lines))
        system = BRIEF
        self.busy = "resumo do dia"
        try:
            text, cost = await council.ask_claude(system, prompt, self.cfg("model"), DIR, timeout=300, tools="")
        finally:
            self.busy = ""
        day = self.today()
        day[0] += 1
        day[1] = round(day[1] + cost, 4)
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            b = json.loads(m.group(0))
        except ValueError:
            return None
        basis = pr.get("basis")
        for n in b.get("niveis") or []:
            if isinstance(n, dict) and isinstance(n.get("preco"), (int, float)) and basis is not None:
                n["xau"] = round(n["preco"] - basis, 1)
        b.update({"at": _iso(_now()), "why": why, "posts": len(posts), "gc": pr.get("gc_now"), "xau_now": pr.get("xau")})
        self.st["brief"] = b
        self.news = True
        self.alert("resumo", f'044 · {b.get("titulo") or "o dia dele"}', b.get("ideia") or "", brief=True)
        return b

    def brief_due(self) -> bool:
        """Once a day at `brief_hour` (Lisbon = UTC in winter, +1 in summer: good enough at hour level), and again when he
        posts a new plan or context after the last brief."""
        b = self.st.get("brief") or {}
        last = _ts(b["at"]) if b.get("at") else 0
        now = _now()
        hour = self.cfg("brief_hour")
        today_at = now.replace(hour=hour, minute=0, second=0, microsecond=0).timestamp()
        if now.timestamp() >= today_at > last:
            return True
        if time.time() - last < 3 * 3600:
            return False
        return any(_ts(p["at"]) > last and isinstance(p.get("read"), dict) and p["read"].get("tipo") in ("plano", "contexto")
                   and not p["old"] and p["read"].get("resumo") for p in self.st["posts"])

    def apply(self, post: dict, r: dict):
        """What the Claude read becomes trades, management and levels; fresh ones ring."""
        quiet = post["old"]
        if r["tipo"] in ("trade", "resultado") and r.get("entrada") and r.get("stop") and r.get("lado"):
            tr = self.add_trade(post, r, "claude")
            if tr and r["tipo"] == "resultado":
                tr["dele_rr"] = r.get("rr")
                tr["look"] = 2 * 86400   # a result is told after the trade: its entry can be days before   # what he says it made; our book still follows it bar by bar
            if tr and not quiet and r["tipo"] == "trade":
                self.alert_trade(tr, post)
        if r["tipo"] == "gestao" and r.get("gestao"):
            tr = self.target_trade(post)
            if tr:
                m = {**r["gestao"], "at": post["at"], "post": post["key"], "conta": r.get("conta")}
                if r.get("conta") and tr.get("conta") and r["conta"] != tr["conta"]:
                    m["outra_conta"] = True   # he closed it on the FTMO, the trade we follow runs on
                if not any(x.get("post") == post["key"] for x in tr.setdefault("mgmt", [])):
                    tr["mgmt"].append(m)
                if not quiet:
                    self.alert("gestao", f'044 · {GEST.get(m["acao"], m["acao"])}', r.get("resumo") or post["text"][:200],
                               post=post["key"], trade=tr["id"])
        for lv in r.get("niveis") or []:
            if lv.get("preco"):
                self.add_level(post, lv)
        if r["tipo"] == "plano" and not quiet and r.get("niveis"):
            ps = " · ".join(f'{fmt(lv["preco"])} (≈{fmt(self.to_xau(lv["preco"]))})' for lv in r["niveis"][:4] if lv.get("preco"))
            self.alert("plano", "044 · plano: níveis a vigiar", f'{r.get("resumo", "")} {ps}'.strip(), post=post["key"])

    def target_trade(self, post: dict) -> dict | None:
        """The trade a management post talks about: the newest one still open or waiting, posted before it."""
        t = _ts(post["at"])
        live = [x for x in self.st["trades"] if _ts(x["at"]) <= t and x.get("status") in ("aberta", "pendente", None)]
        return max(live, key=lambda x: _ts(x["at"])) if live else None

    def add_trade(self, post: dict, r: dict, how: str) -> dict | None:
        side = r["lado"]
        entry, sl = float(r["entrada"]), float(r["stop"])
        if (side == "compra") != (sl < entry):
            return None
        for x in self.st["trades"]:   # the same trade, told again (the rule first, then the Claude)
            if x["lado"] == side and abs(x["entrada"] - entry) <= 1.0 and abs(_ts(x["at"]) - _ts(post["at"])) < 12 * 3600:
                if how == "claude":
                    x["alvos"] = x.get("alvos") or [float(v) for v in r.get("alvos") or []]
                    x["how"] = "regra+claude" if x["how"] == "regra" else x["how"]
                return None
        tps = list(dict.fromkeys(float(v) for v in r.get("alvos") or []))
        ativo = (r.get("ativo") or "GC").upper()
        if ativo in ("XAUUSD", "XAU") and self.price.get("basis") is not None:   # a spot chart: put it on GC1! to follow it
            b = self.price["basis"]
            entry, sl, tps, ativo = entry + b, sl + b, [v + b for v in tps], "GC"
        self.st["seq"] += 1
        tr = {"id": self.st["seq"], "post": post["key"], "trader": post.get("trader", ""), "at": post["at"], "lado": side,
              "entrada": entry, "stop": sl, "alvos": tps, "ativo": ativo,
              "how": how, "do_grafico": bool(r.get("do_grafico")), "contrato": r.get("contrato"), "conta": r.get("conta"), "basis": self.price.get("basis"), "mgmt": [],
              "status": "pendente"}
        self.st["trades"].append(tr)
        return tr

    def add_level(self, post: dict, lv: dict):
        p = float(lv["preco"])
        for x in self.st["levels"]:
            if abs(x["preco"] - p) <= 0.5 and _ts(post["at"]) - _ts(x["at"]) < 72 * 3600:
                x["nota"] = lv.get("nota") or x["nota"]
                x["at"] = max(x["at"], post["at"])
                return
        self.st["levels"].append({"preco": p, "lado": lv.get("lado"), "nota": (lv.get("nota") or "")[:120],
                                  "post": post["key"], "at": post["at"], "avisado": 0, "tocado": None})
        self.st["levels"] = self.st["levels"][-80:]

    # ---------------------------------------------------------------- 3. gold live and the levels
    async def prices(self):
        from .tradingroom.markets import tv_candles
        need_long = time.time() - self.gc_at > 600 or not self.gc
        bars = {"M5": 5000} if need_long else None
        got = await tv_candles([(GC, "M5"), (XAU, "M5")], seconds=20, bars=bars)
        gc, xau = got.get((GC, "M5")) or [], got.get((XAU, "M5")) or []
        if gc:
            if need_long:
                self.gc, self.gc_at = gc, time.time()
            else:   # the short window on top of the long one
                cut = gc[0][0]
                self.gc = [b for b in self.gc if b[0] < cut] + gc
        if not xau:
            return
        x_by = {b[0]: b[4] for b in xau}
        both = [(b[4], x_by[b[0]]) for b in gc[-40:] if b[0] in x_by]
        if both:
            diffs = sorted(g - x for g, x in both[-12:])
            self.price["basis"] = round(diffs[len(diffs) // 2], 2)
            self.price["basis_at"] = _iso(_now())
        self.price.update({"xau": xau[-1][4], "xau_t": xau[-1][0], "gc": gc[-1][4] if gc else None,
                           "gc_t": gc[-1][0] if gc else None})
        # the futures price now = spot now + the difference (GC1! is 10 min late)
        if self.price.get("basis") is not None:
            self.price["gc_now"] = round(xau[-1][4] + self.price["basis"], 1)

    def to_xau(self, p: float | None) -> float | None:
        b = self.price.get("basis")
        return round(p - b, 1) if p is not None and b is not None else None

    def watch_levels(self):
        g = self.price.get("gc_now")
        if g is None:
            return
        near = float(self.cfg("near"))
        now = time.time()
        for lv in self.st["levels"]:
            if now - _ts(lv["at"]) > 72 * 3600:
                continue
            d = abs(g - lv["preco"])
            if d <= 0.6 and not lv["tocado"]:
                lv["tocado"] = _iso(_now())
            if d <= near and now - lv.get("avisado", 0) > 2 * 3600:
                lv["avisado"] = now
                up = "a subir para" if g < lv["preco"] else "a descer para"
                self.alert("nivel", f'Ouro {up} o nível {fmt(lv["preco"])} do 044',
                           f'Falta {d:.1f} $. Na tua corretora (XAUUSD) ≈ {fmt(self.to_xau(lv["preco"]))}. '
                           f'{lv.get("nota", "")}'.strip(), post=lv["post"])

    # ---------------------------------------------------------------- 4. the book
    def bars_for(self, tr: dict) -> list[tuple]:
        """GC1! rolls (to February in late November): a chart that says GCZ2026 is followed on GCZ2026 itself."""
        c = tr.get("contrato")
        if not c:
            return self.gc
        return self.contracts.get(c) or []   # not here yet: wait for it rather than follow the wrong month

    async def fetch_contracts(self):
        from .tradingroom.markets import tv_candles
        want = {t.get("contrato") for t in self.st["trades"] if t.get("contrato") and not t.get("done")}
        want = [c for c in want if time.time() - self.contracts_at.get(c, 0) > 600]
        if not want:
            return
        got = await tv_candles([(f"COMEX:{c}", "M5") for c in want], seconds=25, bars={"M5": 5000})
        for c in want:
            rows = got.get((f"COMEX:{c}", "M5"))
            if rows:
                self.contracts[c], self.contracts_at[c] = rows, time.time()

    def follow_all(self):
        if not self.gc:
            return
        now = time.time()
        for i, tr in enumerate(self.st["trades"]):
            if tr.get("done") and tr.get("_f") == len(tr.get("mgmt", [])):
                continue
            if (tr.get("ativo") or "GC").upper() not in ("GC", "GC1!", "OURO", "GOLD"):
                tr.update(status="fora", done=False, r=0.0)   # silver or another market: told, not followed on gold
                continue
            if tr.get("dele_rr") is not None:   # only known from his result post: his number, kept apart in the score
                tr.update(status="dita", r=float(tr["dele_rr"]), done=False)
                continue
            was = tr.get("status")
            bars = self.bars_for(tr)
            if not bars:
                continue
            nt = follow(tr, bars, now)
            nt["_f"] = len(nt.get("mgmt", []))
            self.st["trades"][i] = nt
            if was != nt["status"] and nt["done"] and not self.post_old(nt):
                self.alert("fim", f'044 · trade {nt["lado"]} {fmt(nt["entrada"])}: {FIM.get(nt["status"], nt["status"])}',
                           f'Resultado no papel: {nt["r"]:+.2f} R.', trade=nt["id"])

    def post_old(self, tr: dict) -> bool:
        p = self.post(tr["post"])
        return bool(p and p.get("old"))

    # ---------------------------------------------------------------- alerts
    def alert_trade(self, tr: dict, post: dict):
        side = "COMPRA" if tr["lado"] == "compra" else "VENDA"
        x = self.to_xau
        tps = " / ".join(fmt(v) for v in tr["alvos"]) or "—"
        body = (f'Entrada {fmt(tr["entrada"])} · Stop {fmt(tr["stop"])} · Alvo {tps} (ouro futuros).'
                + (f' Na tua corretora ≈ {fmt(x(tr["entrada"]))} / {fmt(x(tr["stop"]))}' if x(tr["entrada"]) else ""))
        self.alert("trade", f"044 abriu {side} no ouro", body, post=post["key"], trade=tr["id"])

    def alert(self, kind: str, title: str, body: str, **extra):
        self.st["seq"] += 1
        a = {"id": self.st["seq"], "kind": kind, "title": title[:140], "body": body[:400], "at": _iso(_now()), **extra}
        self.st["alerts"] = (self.st["alerts"] + [a])[-KEEP_ALERTS:]
        self.pushes.append((kind, title, body))
        self.news = True

    def rebuild(self):
        """Trades and levels made again from what the Claude read (after a fix in the rules), without any alert."""
        self.st["trades"], self.st["levels"] = [], []
        for p in sorted(self.st["posts"], key=lambda x: x["at"]):
            r = p.get("read")
            if isinstance(r, dict) and not r.get("nao_lido"):
                was, p["old"] = p["old"], True
                self.apply(p, r)
                p["old"] = was
            elif p.get("quick", {}).get("tipo") == "trade" and p["role"] == "trades":
                self.add_trade(p, p["quick"], "regra")
        self.follow_all()
        self.save()

    # ---------------------------------------------------------------- the page
    def out(self) -> dict:
        posts = self.st["posts"][-120:][::-1]
        trades = sorted(self.st["trades"], key=lambda t: t["at"], reverse=True)
        now = time.time()
        g = self.price.get("gc_now")
        lv = [{**x, "xau": self.to_xau(x["preco"]), "dist": round(x["preco"] - g, 1) if g else None,
               "ativo": now - _ts(x["at"]) <= 72 * 3600}
              for x in sorted(self.st["levels"], key=lambda x: x["preco"], reverse=True)]
        day = self.today()
        by_trader: dict = {}
        for t in trades:
            by_trader.setdefault(t.get("trader") or "044", []).append(t)
        return {"cfg": self.st["cfg"], "sources": self.st["sources"], "price": self.price, "busy": self.busy,
                "posts": [{k: v for k, v in p.items() if k != "quick"} | {"quick": p.get("quick")} for p in posts],
                "trades": [self._trade_out(t) for t in trades[:80]],
                "levels": lv, "alerts": self.st["alerts"][-30:][::-1],
                "stats": {k: stats(v) for k, v in by_trader.items()},
                "claude": {"today": day[0], "cost": day[1], "cap": self.cfg("cap")},
                "unread": sum(1 for p in self.st["posts"] if p["read"] is None),
                "brief": self.st.get("brief"),
                "heard": sum(1 for p in self.st["posts"] if isinstance(p.get("heard"), dict) and p["heard"].get("text"))}

    def widget(self) -> dict:
        """A few words for the widget: the trade in play (or the wait and the nearest level) and his score."""
        live = [t for t in self.st["trades"] if t.get("status") in ("aberta", "pendente")]
        g = self.price.get("gc_now")
        lv = [x for x in self.st["levels"] if time.time() - _ts(x["at"]) <= 72 * 3600]
        near = min(lv, key=lambda x: abs(x["preco"] - g)) if lv and g else None
        st = stats(self.st["trades"])
        tr = max(live, key=lambda t: t["at"]) if live else None
        return {"ok": True, "xau": self.price.get("xau"),
                "trade": {"lado": tr["lado"], "entrada": tr["entrada"], "xau": self.to_xau(tr["entrada"]), "status": tr["status"],
                          "r": tr.get("r")} if tr else None,
                "nivel": {"preco": near["preco"], "xau": self.to_xau(near["preco"]), "dist": round(near["preco"] - g, 1)} if near else None,
                "acerto": st["acerto"], "r": st["r"], "n": st["n"],
                "ultimo": (self.st["alerts"][-1]["title"] if self.st["alerts"] else None),
                "resumo": {k: (self.st.get("brief") or {}).get(k) for k in ("titulo", "vies", "at")} if self.st.get("brief") else None}

    def _trade_out(self, t: dict) -> dict:
        x = self.to_xau
        return {**{k: v for k, v in t.items() if not k.startswith("_")},
                "xau": {"entrada": x(t["entrada"]), "stop": x(t.get("sl_now") or t["stop"]), "alvos": [x(v) for v in t["alvos"]]}}

    def alerts_after(self, after: int) -> list[dict]:
        return [a for a in self.st["alerts"] if a["id"] > after][-5:]

    # ---------------------------------------------------------------- one pass
    async def step(self):
        if self.client is None:
            self.client = httpx.AsyncClient()
        try:
            await self.prices()
        except Exception as e:
            log.warning("copytrade prices: %s", e)
        await self.read_sources()
        try:
            await self.fetch_contracts()
        except Exception as e:
            log.warning("copytrade contracts: %s", e)
        self.follow_all()
        self.watch_levels()
        self.save()


def plan_copy(tr: dict, gc_now: float, basis: float, gap: float) -> dict:
    """How to copy one of his trades now, in the broker's prices. His prices are gold futures; the broker's = futures −
    basis (futures − OANDA spot, measured live) + gap (broker − OANDA). Market when he is in and gold is still within a
    third of the risk from his entry; a limit at his entry while he waits for it; refused when the entry is gone."""
    side = 1 if tr["lado"] == "compra" else -1
    sl = tr.get("sl_now") or tr["stop"]
    risk = abs(tr["entrada"] - tr["stop"])
    conv = lambda v: round(v - basis + gap, 2)  # noqa: E731
    tp = (tr.get("alvos") or [None])[-1]
    out = {"dir": "buy" if side > 0 else "sell", "sl": conv(sl), "tp": conv(tp) if tp else 0.0, "entry": conv(tr["entrada"])}
    moved = side * (gc_now - tr["entrada"])   # + = gone our way
    pend = "limit" if moved > 0 else "stop"    # a sell above the price waits as a limit, below it as a stop
    if tr.get("status") == "pendente":
        if side * (gc_now - sl) <= 0:
            return {**out, "ok": False, "why": "O preço já está para lá do stop dele."}
        return {**out, "ok": True, "kind": pend}
    if tr.get("status") != "aberta":
        return {**out, "ok": False, "why": "Esta trade já acabou."}
    if side * (gc_now - sl) <= 0:
        return {**out, "ok": False, "why": "O preço já passou o stop dele."}
    if moved > risk / 3:
        return {**out, "ok": True, "kind": pend,
                "note": f"O ouro já andou {moved / risk:.1f} R a favor: fica uma ordem limite na entrada dele, caso volte."}
    return {**out, "ok": True, "kind": "market"}


GEST = {"parcial": "fechou uma parte", "stop_entrada": "stop na entrada", "mover_stop": "mexeu no stop", "fechar": "fechou a posição",
        "cancelar": "cancelou"}
FIM = {"alvo": "alvo atingido", "stop": "bateu no stop", "entrada": "saiu na entrada", "fechada": "fechada por ele",
       "tempo": "fechada ao fim de 7 dias"}


def fmt(v) -> str:
    if v is None:
        return "—"
    return f"{v:,.1f}".replace(",", " ")


def parse_reader(text: str) -> dict[str, dict]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        j = json.loads(m.group(0))
    except ValueError:
        return {}
    out = {}
    for p in j.get("posts") or []:
        if not isinstance(p, dict) or not p.get("key"):
            continue
        tipo = p.get("tipo") if p.get("tipo") in ("trade", "plano", "gestao", "resultado", "contexto", "conversa") else "conversa"

        def f(v):
            try:
                return float(v) if v is not None else None
            except (TypeError, ValueError):
                return None
        g = p.get("gestao") if isinstance(p.get("gestao"), dict) else None
        ct = str(p.get("contrato") or "").upper().strip()
        ct = ct if re.fullmatch(r"GC[FGHJKMNQUVXZ]20\d\d", ct) else None
        conta = str(p.get("conta") or "").strip().lower() or None
        conta = None if conta in ("null", "none") else conta
        if g and g.get("acao") not in GEST:
            g = None
        if g:
            g = {"acao": g["acao"], "preco": f(g.get("preco")), "pct": f(g.get("pct"))}
        out[p["key"]] = {
            "tipo": tipo, "ativo": p.get("ativo"), "lado": p.get("lado") if p.get("lado") in ("compra", "venda") else None,
            "entrada": f(p.get("entrada")), "stop": f(p.get("stop")),
            "alvos": [v for v in (f(x) for x in p.get("alvos") or []) if v],
            "niveis": [{"preco": f(n.get("preco")), "lado": n.get("lado"), "nota": str(n.get("nota") or "")[:120]}
                       for n in p.get("niveis") or [] if isinstance(n, dict) and f(n.get("preco"))],
            "gestao": g, "rr": f(p.get("rr")), "do_grafico": bool(p.get("do_grafico")), "contrato": ct, "conta": conta,
            "resumo": str(p.get("resumo") or "")[:400], "citacao": str(p.get("citacao") or "")[:240]}
    return out


DESK = Desk()


async def tell(kind: str, title: str, body: str):
    """The corner of the Hub hears it by the live event; the phones by web push; the bell of this PC's person."""
    from sqlalchemy import select

    from . import services, webpush
    from .db import SessionLocal
    from .models import User
    try:
        async with SessionLocal() as db:
            users = (await db.execute(select(User))).scalars().all()
            await webpush.to_people(db, [u.id for u in users], title, body, "#/copy")
            me = _me()
            ids = [u.id for u in users if u.username == me]
            if ids:
                await services.notify(db, ids, "copytrade", "high" if kind in ("trade", "gestao") else "medium", title, body,
                                      href="#/copy", directed=kind in ("trade", "gestao", "nivel", "resumo"))   # directed: the widget rings
    except Exception:
        log.exception("copytrade: tell")


def _me() -> str | None:
    """The login of this PC's person: by the VPN address, else the widget's user (the Mac has no Radmin)."""
    try:
        from . import sync
        w = sync.whoami()
        if w:
            return w[1]
    except Exception:
        pass
    try:
        u = json.loads((Path.home() / ".team-agent" / "widget.json").read_text("utf-8")).get("user", "")
        return {"marco": "mark", "kovel": "owner", "david": "david"}.get(u.strip().lower(), u.strip().lower() or None)
    except (OSError, ValueError):
        return None


async def _msnr_morning():
    """David's MSNR mentor: once a day at msnr.HOUR the read by 044 / Billy / general writes itself and rings him."""
    from . import msnr
    from .tradingroom import council
    if not msnr.due():
        return
    msnr.keep("_(разбор собирается…)_", 0)   # marks today first: a failure does not retry every 10 s
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    p = await asyncio.create_subprocess_exec(*msnr.morning_cmd(), cwd=str(msnr.ROOT / "tools"), env=env,
                                             stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        await asyncio.wait_for(p.wait(), 600)
    except asyncio.TimeoutError:
        p.kill()
    text, cost = await council.ask_claude(msnr.SYSTEM, msnr.prompt(DESK.price, collected=True), "sonnet", msnr.ROOT,
                                          timeout=420, tools="")
    if (text or "").strip():
        msnr.keep(text, cost)
        first = next((l.strip("-* ") for l in text.splitlines() if l.strip() and not l.startswith("#")), "")
        await tell("resumo", "Ментор MSNR: утренний разбор готов", first[:200])
    else:
        msnr.keep("_(Claude не ответил — нажми «Новый разбор»)_", 0)


async def reader_loop():
    """The Claude reads apart from the watch: one call can take minutes, the prices and the levels cannot wait."""
    await asyncio.sleep(20)
    while True:
        try:
            await DESK.read_posts()
            DESK.follow_all()
            if DESK.cfg("claude") and DESK.cfg("brief") and DESK.brief_due():
                try:
                    await DESK.make_brief()
                except Exception as e:
                    log.warning("copytrade brief: %s", e)
                    DESK.st["brief"] = {**(DESK.st.get("brief") or {}), "at": _iso(_now()), "erro": str(e)[:200]}
            DESK.save()
            await _msnr_morning()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("copytrade reader")
        await asyncio.sleep(10)


async def loop():
    from .realtime import rt
    await asyncio.sleep(12)
    asyncio.get_running_loop().create_task(reader_loop())
    while True:
        started = time.time()
        try:
            await DESK.step()
            while DESK.pushes:
                await tell(*DESK.pushes.pop(0))
            if DESK.news:
                DESK.news = False
                await rt.publish("copytrade", 0, "team")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("copytrade step")
        await asyncio.sleep(max(5.0, DESK.cfg("every") - (time.time() - started)))
