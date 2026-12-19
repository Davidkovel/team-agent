"""Módulos do Hub que só correm quando a pessoa do PC os liga (18 dez, David: «o AMG Hub faz muito... ao ligar não
quero que arranque tanta coisa nem que gaste tokens; o que não usamos fica guardado num sítio, não apagado»).

Cada módulo daqui é um ciclo em segundo plano (ou o Claude automático de um ciclo). Desligado por omissão: o Hub arranca
sem ele, a página dele fica em «06 · Arquivo» e continua a abrir. Ligar/desligar em `#/arquivo` (`routers/modulos.py`)
vale só para este PC e fica em `~/.team-agent/modulos.json`; ligar arranca o ciclo logo, sem reiniciar o Hub.
"""
import asyncio
import json
import logging
from pathlib import Path
from typing import Awaitable, Callable

log = logging.getLogger(__name__)
FILE = Path.home() / ".team-agent" / "modulos.json"

# id -> (nome, o que faz, o que custa ligado, página)
MODS = {
    "memes": ("Memecoins", "Os agentes que vigiam DEX, Telegram, Reddit e X e dão nota às moedas.",
              "Pedidos de minuto a minuto e o Leitor com o Claude (até 40 chamadas Sonnet por dia).", "memes"),
    "copytrade_ia": ("Copy Trading: Claude", "O Claude lê sozinho as publicações e os gráficos do 044 e faz o resumo da manhã.",
                     "Até 40 chamadas Sonnet por dia. Desligado, as trades e os níveis continuam a chegar.", "copy"),
    "radar_ia": ("Radar: Claude sozinho", "Volta a confirmar, todas as semanas, quem ainda está aberto nas pesquisas guardadas.",
                 "Chamadas ao Claude sem ninguém pedir. Desligado, o Radar procura e confirma só quando carregas.", "radar"),
    "mercados": ("Mercados: alertas", "Vigia os alertas de preço e os investidores seguidos (SEC).",
                 "Um pedido à TradingView e à SEC de poucos em poucos minutos.", "mercados"),
    "vinted": ("Vinted Radar", "Mantém o coletor do Vinted a correr no modo «Contínuo».", "Um processo à parte no PC.", "vinted"),
    "anuncios": ("Anúncios em alta", "Volta a ligar o coletor dos anúncios da Meta.", "Um processo à parte no PC.", "anuncios"),
}

# Os ciclos que já corriam antes de haver interruptores (19 dez, David: «cada um com um botão, como uma alavanca»). Ligados de
# origem, para nada parar no PC de quem os usa (os robôs do Marco); cada pessoa desliga no seu. id -> o mesmo que em cima.
DE_ORIGEM = {
    "sala": ("Sala de Trading", "Os preços, os setups e as reuniões dos agentes.", "Pedidos de preços de 20 em 20 segundos.", "trading"),
    "robos": ("Robôs das contas", "Lê as contas MT5 e, em automático, gere as ordens dos robôs.",
              "Não desligues com trades dos robôs abertas: deixam de ser geridas.", "robos"),
    "sinal": ("Sinal na notícia", "BUY ou SELL no segundo em que sai um número dos EUA.", "Um pedido ao calendário de poucos em poucos segundos perto da hora.", "sinal"),
    "reforco": ("Reforço na notícia", "A escada de ordens na conta MT5.", "Só trabalha com uma posição aberta.", "reforco"),
    "gap": ("Gap da manhã", "Vigia os gaps nas cotações da conta MT5.", "Leve.", "gap"),
    "copytrade": ("Copy Trading · 044", "Lê os canais do 044 e segue as trades em papel.", "Pedidos ao Telegram de minuto a minuto.", "copy"),
    "emails": ("E-mails", "Envia os e-mails marcados, lê as respostas e atualiza o CRM.", "Desligado, nada é enviado nem lido.", "emails"),
    "angariacao": ("Angariação", "Segue as visitas às páginas e avisa quando um contacto aquece.", "Leve.", "crm"),
}

# avisos que ninguém lia (18 dez, de 18 out a 17 dez: memes 1 lido em 36 367, freelance 0 em 1515, gap 7 em 371, copytrade 0
# em 104, etsy 0 em 5) - David: «se não os lemos, para que chegam?». Calados = o notify() não os escreve nem os manda ao
# telemóvel; «Ligar» em #/arquivo volta a deixá-los chegar neste PC.
AVISOS = {
    "memes": "Memecoins: moedas com nota alta",
    "freelance": "Freelance: encomendas novas do bot",
    "gap": "Gap da manhã",
    "copytrade": "Copy Trading: trades e níveis do 044, e o cartão no widget",
    "etsy": "Fábrica Etsy: lotes prontos",
}


def muted(kind: str) -> bool:
    return kind in AVISOS and kind not in set(_read().get("avisos_on") or [])


def switch_aviso(kind: str, value: bool) -> None:
    if kind not in AVISOS:
        raise KeyError(kind)
    d = _read()
    now = set(d.get("avisos_on") or [])
    d["avisos_on"] = sorted((now | {kind}) if value else (now - {kind}))
    _write(d)


def _write(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d), "utf-8")


async def clear_muted() -> int:
    """At the Hub's start: the unread backlog of the muted kinds is marked read, so the bell shows only what matters."""
    from datetime import datetime, timezone
    from sqlalchemy import update
    from .db import SessionLocal
    from .models import Notification
    from datetime import timedelta
    from sqlalchemy import or_
    kinds = [k for k in AVISOS if muted(k)]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    stale = Notification.created_at < now - timedelta(days=14)   # unread for two weeks = nobody will read it
    async with SessionLocal() as db:
        res = await db.execute(update(Notification).where(Notification.read_at.is_(None), or_(Notification.kind.in_(kinds), stale))
                               .values(read_at=now))
        await db.commit()
        return res.rowcount or 0


_factories: dict[str, Callable[[], Awaitable]] = {}
_tasks: dict[str, asyncio.Task] = {}


def _read() -> dict:
    try:
        return json.loads(FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def on(name: str) -> bool:
    if name in DE_ORIGEM:
        return name not in set(_read().get("off") or [])
    return name in set(_read().get("on") or [])


def register(name: str, factory: Callable[[], Awaitable]) -> None:
    """Called at the Hub's start: the loop runs now only if the module is on, else waits for «Ligar»."""
    _factories[name] = factory
    if on(name):
        _start(name)


def _start(name: str) -> None:
    f = _factories.get(name)
    if f and not (name in _tasks and not _tasks[name].done()):
        _tasks[name] = asyncio.create_task(f())


def _stop(name: str) -> None:
    task = _tasks.pop(name, None)
    if task:
        task.cancel()


def switch(name: str, value: bool) -> None:
    if name not in MODS and name not in DE_ORIGEM:
        raise KeyError(name)
    d = _read()
    key, put = ("off", not value) if name in DE_ORIGEM else ("on", value)
    now = set(d.get(key) or [])
    d[key] = sorted((now | {name}) if put else (now - {name}))
    _write(d)
    _start(name) if value else _stop(name)
    log.info("módulo %s %s", name, "ligado" if value else "desligado")


def listing() -> list[dict]:
    return [{"id": k, "name": n, "what": w, "cost": c, "page": p, "on": on(k),
             "running": k in _tasks and not _tasks[k].done(), "here": k in _factories or k.endswith("_ia")}
            for k, (n, w, c, p) in {**DE_ORIGEM, **MODS}.items()]


def engine(value: bool) -> None:
    """START/STOP. Desligar estaciona tudo neste PC, módulos e avisos, e guarda o que estava a andar; ligar volta a pôr isso.
    A base do Hub (sincronizar, atualizar) e as skills não passam por aqui."""
    if not value:
        mods, avs = [k for k in {**DE_ORIGEM, **MODS} if on(k)], [k for k in AVISOS if not muted(k)]
        if not mods and not avs:
            return   # já parado: não se perde o que estava antes
        for k in mods:
            switch(k, False)
        for k in avs:
            switch_aviso(k, False)
        _write({**_read(), "antes": mods + [f"aviso:{k}" for k in avs]})
        return
    for k in _read().get("antes") or []:
        try:
            switch_aviso(k[6:], True) if k.startswith("aviso:") else switch(k, True)
        except KeyError:
            pass   # um módulo que já não existe
    _write({k: v for k, v in _read().items() if k != "antes"})


def can_restart() -> bool:
    return bool(_read().get("antes"))


def avisos() -> list[dict]:
    return [{"id": k, "name": n, "on": not muted(k)} for k, n in AVISOS.items()]


def stop_all() -> None:
    for name in list(_tasks):
        _stop(name)
