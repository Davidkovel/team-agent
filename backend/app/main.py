import asyncio
import logging
import os
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from .config import settings
from . import claude_hooks, claude_kit, modulos, espelho, health, limits, mail, migrate, push, recall_share, selfupdate, sync, webpush
from .db import SessionLocal, engine
from .models import User
from .radar import loop as radar_loop
from .realtime import rt
from .routers import agent, agents, ai, analytics, auth, hub, local, markets, messages, office, photos, ponto, tasks, team, trading, week, work, ws
from .memes import loop as memes_loop
from .routers import memes, mprofile
from .routers import cerebro, farol
from .routers import modulos as modulos_router
from .routers import affiliates, anuncios, angariacao, conversas, copytrade, crm, emails, etsy, fundednext, gap, newsadd, plans, radar, robots, sinal, skills, tradingroom, vinted
from .security import hash_password
from .services import (AWAY, ONLINE_VIA, PENDING_ONLINE, SOFT_VIA, dashboard_open, hub_seen, log_activity, purge_trash, save_agent_state,
                       widget_recent)

log = logging.getLogger("team.backend")

SEED_USERS = [
    ("owner", "Owner", "owner", settings.owner_password),
    ("mark", "Mark", "member", settings.mark_password),
    ("david", "David", "member", settings.david_password),
]


# Logins stay owner/mark/david; the names people see are the real ones. In team mode nobody outranks anybody.
TEAM_NAMES = {"owner": "Kovel", "mark": "Marco", "david": "David"}


async def seed():
    async with SessionLocal() as db:
        if (await db.execute(select(User).limit(1))).scalar_one_or_none():
            return
        for username, name, role, password in SEED_USERS:
            db.add(User(username=username, display_name=name, role=role, password_hash=hash_password(password)))
        await db.commit()
        log.warning("Seeded users owner/mark/david - set *_PASSWORD env vars before first start in production")


async def sync_team_names():
    if not settings.team_mode:
        return
    async with SessionLocal() as db:
        for user in (await db.execute(select(User))).scalars():
            name = TEAM_NAMES.get(user.username)
            if name:
                user.display_name, user.role = name, "owner"
        await db.commit()


async def offline_watcher():
    """The one place that writes presence changes to the database, in order: who just came online through the Hub or
    widget, and who is gone (their presence key expired or was cleared)."""
    while True:
        await asyncio.sleep(2)
        try:
            for user_id in list(PENDING_ONLINE):
                PENDING_ONLINE.discard(user_id)
                if await rt.store.get_presence(user_id) is None:
                    continue  # came and went within a couple of seconds: nothing worth writing down
                rt.online.add(user_id)
                async with SessionLocal() as db:
                    user = await db.get(User, user_id)
                    await save_agent_state(db, user_id, "ONLINE")
                    await log_activity(db, user, "hub_online", f"{user.display_name} ficou online")
            for user_id in list(rt.online):
                if await rt.store.get_presence(user_id) is not None:
                    continue
                if user_id not in AWAY and (widget_recent(user_id) or dashboard_open(user_id)):
                    # the agent went quiet but the Hub/widget is still open: still online, nothing to announce
                    await hub_seen(user_id, "widget" if widget_recent(user_id) else "hub")
                    continue
                rt.online.discard(user_id)
                by_hub = ONLINE_VIA.pop(user_id, "agent") in SOFT_VIA
                async with SessionLocal() as db:
                    user = await db.get(User, user_id)
                    await save_agent_state(db, user_id, "OFFLINE")  # "visto há" = when they left, not when they came
                    await log_activity(db, user, "hub_offline" if by_hub else "agent_offline",
                                       f"{user.display_name} saiu" if by_hub else f"{user.display_name} desligou o agente")
                await rt.publish("presence", user_id, "team")
        except Exception:
            log.exception("presence watcher")  # keep going: one bad tick must not stop the bookkeeping


def _port_taken() -> bool:
    """A Hub already answers on this port. uvicorn only tries the port after the startup below, so a second Hub used to run
    everything, fail to bind, and stay alive holding the database and copying files next to the real one."""
    argv = sys.argv
    if "--port" not in argv[:-1]:
        return False
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", int(argv[argv.index("--port") + 1]))) == 0


@asynccontextmanager
async def lifespan(app: FastAPI):
    if _port_taken():
        os._exit(0)
    await migrate.upgrade(engine)  # creates what is missing, never drops; backs the database up before changing it
    if settings.sync:
        await sync.prepare()  # before the first write: ids and the change log depend on it
    await seed()
    await sync_team_names()
    async with SessionLocal() as db:
        await purge_trash(db)  # what sat in the task bin past its hours while the Hub was off
    await rt.start()
    if settings.sync:  # the real Hub of a PC (the widget starts it with SYNC=1), never a test or a second Hub
        await asyncio.to_thread(claude_hooks.install, None, settings.claude_office, None, settings.claude_skills)
    watcher = asyncio.create_task(offline_watcher())
    syncing = asyncio.create_task(sync.loop()) if settings.sync else None
    updating = asyncio.create_task(selfupdate.loop())
    pushing = asyncio.create_task(webpush.loop())
    limiting = asyncio.create_task(limits.loop())
    measuring = asyncio.create_task(health.loop()) if settings.sync else None  # the real Hub of a PC: Saúde
    watching = None  # Mercados: alerts and SEC filings, now a module of the Arquivo (modulos.py)
    if settings.sync:
        modulos.register("mercados", trading.loop)
    # cada um com o seu interruptor em #/arquivo e no widget (modulos.py): ligados de origem, cada PC desliga o que não usa
    sala = settings.sync or os.environ.get("TRADING_ROOM") == "1"
    if sala:
        modulos.register("sala", tradingroom.loop)     # Sala de Trading
        modulos.register("robos", robots.loop)         # Escritório de Robôs: the accounts
        modulos.register("sinal", sinal.loop)          # Sinal na notícia: BUY/SELL the second a US figure is out
        modulos.register("reforco", newsadd.loop)      # Reforço na notícia: the ladder on the MT5 account
        modulos.register("gap", gap.loop)              # Gap da manhã: the gaps on the MT5 account's quotes
    if sala or os.environ.get("COPYTRADE") == "1":
        modulos.register("copytrade", copytrade.loop)  # Copy Trading: the 044's channels
    kit = asyncio.create_task(claude_kit.loop()) if settings.sync else None  # idle until the PC's person turns it on (Trabalho › Kit do Claude)
    factory = asyncio.create_task(etsy.loop()) if settings.sync else None  # Fábrica Etsy: idle until this PC's person turns it on
    if settings.sync:
        modulos.register("emails", mail.loop)  # E-mails: sends, reads answers, updates the CRM
        modulos.register("angariacao", angariacao.loop)  # Angariação: closes page visits, warms the CRM, alerts
    recalling = asyncio.create_task(recall_share.loop()) if settings.sync else None  # the Claude conversations to the person's own other computers
    mirroring = asyncio.create_task(espelho.loop()) if settings.sync else None  # the person's work, also on their cloud
    radaring = asyncio.create_task(radar_loop()) if settings.sync else None  # Radar: confirms again, weekly, who is still open
    vinting = None  # Arquivo: só corre ligado em #/arquivo (modulos.py)
    if settings.sync:
        modulos.register("vinted", vinted.loop)
    anunciando = None  # Arquivo: só corre ligado em #/arquivo (modulos.py)
    if settings.sync:
        modulos.register("anuncios", anuncios.loop)
    memeing = None  # Memecoins: Arquivo, só corre ligado em #/arquivo (modulos.py); MEMES=1 força
    if settings.sync or os.environ.get("MEMES") == "1":
        modulos.register("memes", memes_loop)
        if os.environ.get("MEMES") == "1" and not modulos.on("memes"):
            modulos._start("memes")
    try:
        cleared = await modulos.clear_muted()
        if cleared:
            log.info("avisos calados marcados como lidos: %s", cleared)
    except Exception:
        log.exception("clear_muted")
    # Farol: warns when a Claude session on this PC finishes, fails or needs its person
    farol_watch = asyncio.create_task(farol.watch()) if settings.sync or os.environ.get("FAROL_WATCH") == "1" else None
    vida_watch = asyncio.create_task(farol.vida_watch())   # timers e lembretes do Farol (lê um ficheiro pequeno; nada sem Farol)
    yield
    if farol_watch:
        farol_watch.cancel()
    vida_watch.cancel()
    modulos.stop_all()
    if memeing:
        memeing.cancel()
    if vinting:
        vinting.cancel()
    if anunciando:
        anunciando.cancel()
    if mirroring:
        mirroring.cancel()
    if radaring:
        radaring.cancel()
    if recalling:
        recalling.cancel()
    if factory:
        factory.cancel()
    if kit:
        kit.cancel()
    if watching:
        watching.cancel()
    if measuring:
        measuring.cancel()
    limiting.cancel()
    updating.cancel()
    pushing.cancel()
    watcher.cancel()
    if syncing:
        syncing.cancel()
    await rt.stop()


app = FastAPI(title="Team Agent Backend", lifespan=lifespan)
for module in (auth, hub, tasks, team, agent, agents, ai, work, analytics, week, ponto, local, markets, trading, office, plans, skills, messages, photos, selfupdate, ws, sync, push, webpush):
    app.include_router(module.router)
app.include_router(cerebro.router)  # Cérebro: tudo o que as IAs da empresa fazem, e o pedido que vai para a melhor
app.include_router(modulos_router.router)  # Arquivo: os módulos que só correm quando ligados (modulos.py)
app.include_router(farol.router)  # Farol: o agente pessoal de um botão (mac/farol.swift, #/farol)
app.include_router(tradingroom.router)  # Sala de Trading
app.include_router(robots.router)  # Escritório de Robôs
app.include_router(newsadd.router)  # Reforço na notícia
app.include_router(sinal.router)  # Sinal na notícia
app.include_router(copytrade.router)  # Copy Trading: seguir as trades do 044 (Telegram) com avisos e livro em papel
app.include_router(gap.router)  # Gap da manhã
app.include_router(fundednext.router)  # Painel FundedNext
app.include_router(etsy.router)  # Fábrica Etsy
app.include_router(radar.router)  # Radar: a máquina de prospeção
app.include_router(crm.router)  # CRM: o seguimento do Radar até ao negócio
app.include_router(angariacao.router)  # Angariação: códigos, rascunhos, temperatura (página CRM)
app.include_router(angariacao.public)  # /go?r=AG-0001 e /api/go/t: a página de cada empresa, aberta sem login
app.include_router(emails.router)  # E-mails: do Radar à resposta do cliente
app.include_router(emails.relay)
app.include_router(affiliates.router)  # Afiliados: os programas, os links e as comissões
app.include_router(memes.router)  # Memecoins: Robin, Oráculo, Lucius, Batman e o Motor GMGN
app.include_router(mprofile.router)  # Market Profile: a pesquisa do market-profile-bot (FDAX, NQ)
app.include_router(anuncios.router)  # Radar de Anúncios: o que a Meta mostra e aguenta dias no ar (UZ, PT, UA)
app.include_router(vinted.router)  # Vinted Radar: artigos abaixo do preço de mercado (coletor Selenium deste PC)
app.include_router(claude_kit.router)  # plugins and personal skills between the PCs that turned it on
app.include_router(claude_kit.panel)  # Trabalho › Kit do Claude: every PC, and the button to turn it on here
app.include_router(conversas.router)  # Claude no telemóvel: a conversa que continua o trabalho
app.include_router(espelho.router)  # Espelho: the computer's folders on the person's cloud, both ways
app.include_router(recall_share.router)  # one Claude memory on the person's own computers (the Mac's conversations in the cloud)

@app.middleware("http")
async def always_fresh(request, call_next):
    """The Hub's pages and scripts are revalidated on every load (a 304 when nothing changed): the iPhone app, which Safari
    caches hard, then always shows the version this computer has, the moment it has it."""
    response = await call_next(request)
    if not request.url.path.startswith(("/api", "/ws")) and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-cache"
    return response


if Path(settings.frontend_dir).is_dir():
    app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="dashboard")
