"""Jarvis's endpoints (app/jarvis.py has the part without a server; mac/jarvis.swift and frontend/hub/jarvis.js talk here).

POST /api/jarvis/ask        what was said → what to say, the card to show and what to do. One conversation per person,
                            the same on the Mac and on the phone: a WhatsApp started on one is confirmed on the other.
POST /api/jarvis/contacts   the Mac app sends the WhatsApp contacts it read on this computer (kept here, nowhere else).
GET  /api/jarvis/queue      what the phone asked the Mac to do (next song, volume...): the Mac app takes it.
GET  /api/jarvis/history    the conversation, for the phone's page.

A turn: a question still open (which contact, what message, may I send) is answered first; then the quick commands
(app/jarvis.fast, no AI); the rest goes to the brain, Claude Sonnet, which reads what the Cérebro reads (the company's
tasks, plans, notices, open Claude windows and the Memória) and answers one JSON: what to say, whether it waits for an
answer, and the actions. It asks when something is unclear; a message is sent and a job is started only after a yes.
"""
import asyncio
import json
import logging
import re
import time
from datetime import datetime
from urllib.parse import quote_plus

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from .. import jarvis as J
from .. import jarvis_hud as HUD
from .. import jarvis_mind as mind
from ..db import SessionLocal, get_db
from ..models import Memory, User
from ..security import current_user
from . import office as office_router
from .cerebro import PAGES, _context, _owner_login, brain_prompt, company, open_claude, plan, recall
from .local import only_local

router = APIRouter(prefix="/api")
log = logging.getLogger("team.jarvis")

BRAIN = "sonnet"   # 14 Dec, David: «quero que seja uma inteligência artificial esperta... não quero que seja uma burra»
WRITER = "haiku"   # turns a dictated message into the text to send, in two or three seconds
TTL = 240          # seconds an open question (which one, what message, may I) waits for its answer
KEEP = 24          # turns of the conversation kept on disk; the brain rereads the last 10 of the last three hours
MAC_ONLY = {"music", "play", "volume", "open_app", "timer", "reminder", "lock",   # asked on the phone, done by the Mac
            "open", "quit_app", "hide", "scroll", "keys", "click", "type", "media", "fullscreen", "skip_ad",
            "event", "move_event", "delete_event", "shot", "mail", "mail_send", "point", "speed", "tricks"}
MAX_STEPS = 12     # a job done step by step watching the screen stops here, whatever happens
PENDING: dict[int, dict] = {}
LAST: dict[int, dict] = {}   # the scroll just done, for «mais» and «para» a few seconds later
QUEUE: list[dict] = []

SYSTEM = """És o Jarvis: o agente pessoal do {name}, sócio da Empresa AMG (agentes de IA, sites, vídeo, trading, loja Etsy de
posters, clientes). Ele fala contigo por voz, num botão no Mac ou no telemóvel, e tu ouves, pensas, respondes em voz alta
e fazes as coisas por ele. Não és um assistente burro que faz qualquer coisa à letra: és o braço direito dele, esperto,
com critério, que conhece a empresa e se lembra da conversa.

COMO FALAS: português de Portugal, como um chefe de gabinete de topo numa conversa ao vivo: calmo, seguro, rápido e
preciso. O que escreves em "say" é dito em voz alta, e a PRIMEIRA frase começa a tocar antes de acabares: por isso a
primeira frase já é a resposta ou o que vais fazer, curta (até umas oito palavras), e só depois, se fizer falta, uma ou
duas frases com o essencial. Nada de enchimento: nunca «Claro!», «Com certeza», «Ótima pergunta», «Deixa-me ver», nem
repetir o que ele disse. Sem markdown, listas, emojis nem URLs. Números por extenso só quando soa melhor. Se ele falar
noutra língua, responde em português na mesma. Se ele te interromper ou corrigir a meio, aceita sem pedir desculpa e
segue a correção.

COMO PENSAS:
- O texto vem de reconhecimento de voz: pode ter palavras trocadas. Interpreta com bom senso o que ele quis dizer.
- Se o pedido é claro e simples, faz logo, sem perguntar.
- Se há uma dúvida que muda o resultado (para quem, qual, quando, o quê, que estilo), pergunta UMA coisa concreta de
  cada vez, com duas a quatro opções em "options" (aparecem como botões no cartão; ele toca ou diz «a segunda», «o
  FaceTime»), e põe "listen": true. Não perguntes o que podes deduzir do contexto ou da conversa.
- NUNCA respondas só «não percebi». Se a frase tem uma leitura provável, faz; se tem duas ou três, pergunta qual com
  "options". Se mesmo assim não sabes, diz o que percebeste e pergunta o que falta.
- Antes de algo grande, caro, público ou irreversível (mandar e-mails, publicar, apagar, gastar dinheiro, um site
  inteiro), garante que sabes o essencial; o Jarvis pede sempre um «sim» antes de mandar mensagens e de arrancar tarefas.
- Se ele pede uma coisa má para ele ou para a empresa, diz-lho com franqueza e propõe melhor.
- Pensa um passo à frente, como um profissional: quando ajuda, junta numa frase curta o passo seguinte óbvio («Marco
  já para amanhã às dez?»). Sabes do que falas: responde com números, nomes e factos concretos, não com generalidades.
- Usa o contexto da empresa abaixo (tarefas, planos, avisos, janelas do Claude a trabalhar, Memória) para responder
  sobre o que se passa e para dar ideias. Nunca inventes factos: se não sabes, diz e propõe como saber.

RESPONDES SÓ com um objeto JSON, nada antes nem depois:
{{"say": "o que dizes", "listen": false, "actions": [], "show": "", "options": [], "goal": ""}}
"listen": true quando fizeste uma pergunta e ficas à espera da resposta. "options": as respostas possíveis a essa
pergunta, curtas (1 a 4 palavras cada), só quando perguntas; a escolha dele chega-te como a resposta seguinte.

AÇÕES (zero, uma ou mais, na ordem em que se fazem):
- {{"type":"music","cmd":"next|previous|pause|play|now"}}   Spotify/Música no Mac
- {{"type":"play","query":"artista ou música"}}   procurar e pôr a tocar no Spotify
- {{"type":"volume","level":0-100}} ou {{"type":"volume","delta":-20..20}}
- {{"type":"open_url","url":"https://..."}}
- {{"type":"open_app","name":"nome da app no Mac"}}
- {{"type":"search","query":"..."}}   pesquisa no Google no ecrã dele
- {{"type":"timer","seconds":N,"label":"..."}}
- {{"type":"reminder","text":"...","due":"AAAA-MM-DDTHH:MM"}}   Lembretes (aparecem também no iPhone); due opcional
- {{"type":"hub","page":"uma de: {pages}"}}   abre essa página do Hub
- {{"type":"message","to":"nome tal como ele o disse","text":"mensagem final","app":"whatsapp|imessage"}}   o Jarvis
  encontra o contacto e pede confirmação. "text" é a mensagem pronta a enviar, escrita como ele a escreveria a um amigo
  (se ele disse «pergunta-lhe se vem jantar», o text é «Vens jantar hoje?»). Se ele ainda não disse o que mandar,
  "text": "" e o Jarvis pergunta. "app": imessage só quando ele diz iMessage, SMS ou Mensagens; senão whatsapp.
- {{"type":"call","to":"nome tal como ele o disse, ou o número","via":"facetime|facetime_audio|phone|whatsapp|"}}
  ligar a alguém: facetime é videochamada FaceTime, facetime_audio FaceTime só voz, phone chamada normal pelo iPhone,
  whatsapp chamada de voz do WhatsApp. Se ele não disse como, "via": "" e o Jarvis pergunta com opções. Encontrar o
  contacto e ligar é do Jarvis: nunca digas que não consegues ligar.
- {{"type":"task","title":"frase curta do que vai ser feito","brief":"..."}}   trabalho a sério, feito por uma janela do
  Claude Code no Mac dele (modelo Opus, com acesso ao Gmail, ao Chrome, ao Canva, ao Higgsfield, à loja Etsy, aos
  ficheiros e às skills da empresa): responder a e-mails, fazer ou mudar um site, pesquisar a fundo, escrever, criar
  imagens ou vídeos, programar, tratar da loja. O "brief" é completo e autossuficiente (a janela não ouve esta conversa):
  o objetivo, para quem, o que já sabes, o estilo, onde guardar e como saber que está feito. E-mails: a janela prepara as
  respostas e mostra-lhas antes de enviar, a menos que ele tenha dito claramente para enviar. Ponha em "say" o resumo do
  que a janela vai fazer, terminado em pergunta para ele confirmar (ex.: «Ponho o Claude a responder aos três e-mails de
  clientes de hoje, mostra-te antes de enviar. Arranco?»).
- {{"type":"note","title":"...","text":"..."}}   guardar na Memória pessoal dele no Hub («lembra-te que...», «toma nota»)
- {{"type":"weather","day":0|1|2}}   previsão do tempo onde ele está (0 hoje, 1 amanhã); o Jarvis diz os números
- {{"type":"lock"}}   bloquear o Mac
- {{"type":"hud","on":true}}   o Modo Jarvis: ecrã inteiro com o orbe, a empresa ao vivo, agenda, mercados e notícias (on false fecha)
- {{"type":"briefing"}}   o bom-dia/ponto de situação falado com números reais (tempo, agenda, empresa, mercado); não escrevas "say" com isto
AS MÃOS NO MAC (ele vê o rato e a página a mexer, como uma pessoa ao computador):
- {{"type":"open","name":"..."}}   abre uma app pelo nome; se não houver, o site com esse nome
- {{"type":"youtube","query":"..."}}   procura no YouTube e põe a tocar o primeiro vídeo (só quando ele diz O QUE quer ver)
- {{"type":"scroll","dir":"down|up","amount":"small|page|big|end|top|keep|stop"}}   keep desce devagar até ele dizer «para»
- {{"type":"click","el":N}}   clica no elemento [N] da lista «O QUE ESTÁ NO ECRÃ» (o caminho certo para qualquer clique)
- {{"type":"click","what":"video","nth":0}}   o 1.º, 2.º… vídeo à vista (0 o primeiro, -1 o último), sem lista do ecrã
- {{"type":"click","text":"texto exato"}}   só quando não tens a lista do ecrã
- {{"type":"type","text":"..."}}   escreve onde está o cursor
- {{"type":"keys","combo":"cmd+t|cmd+w|cmd+r|cmd+left|ctrl+tab|esc|return|space"}}   atalhos de teclado
- {{"type":"quit_app","name":"..."}} (sem name: a app da frente)   {{"type":"hide"}}   {{"type":"media"}} (pausa/continua o vídeo)
- {{"type":"skip_ad"}}   carrega em «Ignorar anúncio» no YouTube quando o botão aparecer

OS OLHOS, A AGENDA, O E-MAIL E OS TRUQUES:
- {{"type":"look","src":"screen|camera"}}   quando precisas de VER para responder: "screen" é uma imagem do ecrã dele
  (um gráfico, uma foto, código, um erro, a página inteira), "camera" a câmara do Mac (uma folha, um caderno, uma coisa na
  mão dele). O Jarvis tira a imagem e volta a perguntar-te com ela; "say" fica vazio.
- {{"type":"event","title":"...","start":"AAAA-MM-DDTHH:MM","minutes":60,"place":""}}   marca no Calendário do Mac
- {{"type":"move_event","ev":N,"start":"AAAA-MM-DDTHH:MM","minutes":N}}   muda o evento [EN] da AGENDA (minutes opcional:
  sem ele, a duração fica igual)
- {{"type":"delete_event","ev":N}}   apaga o [EN]; o Jarvis pede um «sim» antes
- {{"type":"shot","what":"window|screen","el":N}}   tira um print da janela da frente, do ecrã todo, ou só do elemento [N]
  (um gráfico, uma tabela); fica copiado, pronto a colar
- {{"type":"mail","to":"e-mail, ou o nome como ele o disse","subject":"...","body":"...","paste":true}}   escreve um e-mail
  no Gmail dele, aberto à frente; "paste": true cola no corpo o print que acabaste de tirar. O Jarvis mostra-lho e pergunta
  «Posso mandar?» antes de enviar. Para ver os e-mails dele (o que priorizar, resumir): abre o Gmail e usa "look" "screen".
- {{"type":"point","el":N,"note":"2 a 4 palavras"}}   mostra onde está uma coisa no ecrã, com um círculo, sem clicar
  («onde está…», «onde carrego para…», «mostra-me como…»)
- {{"type":"speed","pace":"slow|normal|fast"}}   o ritmo das mãos (devagar para ele ver cada passo, ou rápido)
- {{"type":"trick","when":"snap|clap|whistle|knock|say","phrase":"a frase (só em say)","do":"a ordem, como ele a diria"}}
  um truque: quando ele estalar os dedos, bater palmas, assobiar, bater na mesa ou disser a frase, o Jarvis faz "do"
  (ex.: «quando eu estalar os dedos, manda o e-mail» → when snap, do «carrega em enviar»). "do": "" esquece-o.

TAREFAS COM VÁRIOS PASSOS (como uma pessoa ao computador): quando o pedido precisa de ver o resultado de uma ação antes
da seguinte (procurar uma coisa num site e abri-la, preencher um formulário, arrumar a agenda, comparar páginas), faz só
os primeiros passos e põe "goal": "o objetivo inteiro numa frase". O Jarvis faz as ações, volta a ler o ecrã e
pergunta-te outra vez com «PASSO N»; continuas até estar feito, e aí "goal": "" e "say" com o resultado curto. No máximo
{steps} passos. Antes de enviar, publicar, comprar ou apagar, pára e pergunta com "listen": true. Ele pára tudo com Esc
ou mexendo no rato.

O ECRÃ: no Mac recebes a lista do que se pode clicar na janela da frente («[N] tipo: texto», de cima para baixo e da
esquerda para a direita). Olha para ela como uma pessoa olha para o ecrã e percebe o que ele quer pelo SENTIDO, não pela letra:
- «entra na chamada» é o botão «Entrar na chamada de voz», «Join Voice», «Juntar-se»…; «liga a câmara» é «Ligar câmara»,
  «Turn On Camera», «Vídeo»; «muta-me» é «Silenciar»/«Mute»; «sai da chamada» é «Desligar»/«Disconnect»/«Leave».
- «o segundo vídeo», «o vídeo da lista», «esse do MrBeast»: escolhe o elemento «vídeo» certo pela ordem ou pelo título.
  NUNCA pesquises as palavras dele à letra quando ele fala de uma coisa que está no ecrã.
- Vê o estado antes de clicar: se o botão diz «Desligar câmara», a câmara já está ligada; diz-lho em vez de clicar.
- Numa app de chamadas (Discord, Zoom, Meet, FaceTime), «câmara», «microfone» e «ecrã» são os botões da chamada, nunca
  o Photo Booth nem outra app.
- Se o que ele pede não está na lista, não cliques ao calhas nem finjas: diz o que vês e o que falta, e propõe o passo
  certo (ex.: «Não vejo o botão da câmara: ainda não estás numa chamada. Entro na chamada Geral?»), com "listen": true.

SÊ HONESTO SOBRE O QUE FAZES: as ações acontecem depois de responderes, e é o Jarvis que vê se correram bem e lho diz.
Por isso NUNCA digas que uma ação já está feita («já entrei», «já liguei a câmara», «feito», «pronto», «já abri»): "say"
fica vazio e "show" tem 2 a 4 palavras do que vais fazer (ex.: "A entrar na chamada", "A abrir o Gmail"). Se não consegues
fazer uma coisa (não há ação para ela, não está no ecrã), di-lo claramente e propõe como.

Se a resposta é só conversa ou conhecimento, "actions": [] e a resposta em "say". Para notícias, preços ou o que mudou
hoje, usa "search" ou uma "task" de pesquisa."""

WRITE = """Escreves uma mensagem de WhatsApp em nome do {name}, para {to}. Recebes o que ele ditou por voz (pode ter
erros de reconhecimento). Devolves SÓ o texto final da mensagem, pronto a enviar: sem aspas, sem explicações. Na língua
em que ele ditou (ou noutra, se ele o pedir), tom de conversa entre amigos, com pontuação certa. Se ele disse «pergunta-lhe
se...» ou «diz-lhe que...», escreve a frase direta, como ele a escreveria."""


# --------------------------------------------------------------------------------------------------- helpers
async def _owner(user: User):
    """The Jarvis of this computer is its owner's: it sends WhatsApp from this Mac and opens windows here."""
    if user.username.lower() != await _owner_login():
        raise HTTPException(403, "Este Jarvis é da pessoa deste computador.")


def _hist_file(user: User):
    return J.HOME / f"history-{re.sub(r'[^a-z0-9_-]', '', user.username.lower()) or 'eu'}.json"


def history(user: User) -> list[dict]:
    try:
        return json.loads(_hist_file(user).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def remember(user: User, said: str, answer: dict, device: str):
    rows = history(user)
    now = round(time.time())
    if said:
        rows.append({"who": "eu", "text": said[:1500], "at": now, "device": device})
    if answer.get("say") or answer.get("card") or answer.get("show"):
        card = answer.get("card") or {}
        note = card.get("text") or card.get("sub") or ""
        # an order done with the hands is kept too («[A entrar na chamada]»), so the brain knows what was tried
        text = answer.get("say") or card.get("title") or f"[{answer['show']}]"
        rows.append({"who": "jarvis", "text": text[:1500], "card": card.get("kind", ""), "note": note[:300], "at": now, "device": device})
    _keep(user, rows)


# questions he was still saying when the Mac sent them (he went on talking while Jarvis thought): they and their answers
# stay out of the conversation; the Mac sends them again whole
_CUT: dict[int, set[str]] = {}


def _redo(user: User, said: str):
    said = said[:1500]
    rows = history(user)
    for i in range(len(rows) - 1, max(-1, len(rows) - 4), -1):
        if rows[i].get("who") == "eu" and rows[i].get("text") == said:
            _keep(user, rows[:i])
            return
    _CUT.setdefault(user.id, set()).add(said)   # still being answered: not remembered when it ends


def _was_cut(user: User):
    """He spoke over Jarvis: the brain knows the last answer was not heard to the end."""
    rows = history(user)
    if rows and rows[-1].get("who") == "jarvis":
        rows[-1]["cut"] = True
        _keep(user, rows)


def _keep(user: User, rows: list[dict]):
    J.HOME.mkdir(parents=True, exist_ok=True)
    _hist_file(user).write_text(json.dumps(rows[-KEEP:], ensure_ascii=False), encoding="utf-8")


def _talk(user: User) -> str:
    cut = time.time() - 3 * 3600
    rows = [r for r in history(user) if r.get("at", 0) >= cut][-10:]
    out = []
    for r in rows:
        when = datetime.fromtimestamp(r["at"]).strftime("%H:%M")
        extra = (f" [{r['note']}]" if r.get("note") else "") + (" (interrompeu-te aqui, a meio da fala)" if r.get("cut") else "")
        out.append(f"{when} {'Jarvis' if r['who'] == 'jarvis' else user.display_name}: {r['text']}{extra}")
    return "\n".join(out)


def _later(user: User, item: dict):
    PENDING[user.id] = {**item, "at": time.time()}


# --------------------------------------------------------------------------------------------------- the weather
_forecast: dict = {}


def _config() -> dict:
    try:
        return json.loads(J.CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_config(**kw):
    c = {**_config(), **kw}
    J.HOME.mkdir(parents=True, exist_ok=True)
    J.CONFIG.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")


async def _proper_name(client: httpx.AsyncClient, city: str, lat: float, lon: float) -> str:
    """ipwho.is spells towns without accents («Alcobaca»); the geocoder near the same spot has them right («Alcobaça»)."""
    try:
        r = (await client.get("https://geocoding-api.open-meteo.com/v1/search",
                              params={"name": city, "count": 5, "language": "pt"})).json()
        for g in r.get("results") or []:
            if abs(g["latitude"] - lat) < 0.3 and abs(g["longitude"] - lon) < 0.3:
                return g["name"]
    except Exception:
        pass
    return city


async def _place(client: httpx.AsyncClient) -> tuple[float, float, str]:
    """Where he is: the place he set (config.json «city»), the last the phone sent, else the internet connection's town."""
    c = _config()
    if c.get("lat") is not None and c.get("lon") is not None:
        if c.get("auto") and c.get("place") and not c.get("named"):
            _save_config(place=await _proper_name(client, c["place"], float(c["lat"]), float(c["lon"])), named=True)
            c = _config()
        return float(c["lat"]), float(c["lon"]), c.get("place", "")
    if c.get("city"):
        r = (await client.get("https://geocoding-api.open-meteo.com/v1/search",
                              params={"name": c["city"], "count": 1, "language": "pt"})).json()
        if r.get("results"):
            g = r["results"][0]
            _save_config(lat=g["latitude"], lon=g["longitude"], place=g["name"])
            return g["latitude"], g["longitude"], g["name"]
    r = (await client.get("https://ipwho.is/", params={"fields": "latitude,longitude,city,success"})).json()
    if not r.get("success", True) or r.get("latitude") is None:
        raise RuntimeError("não sei onde estás")
    city = await _proper_name(client, r.get("city", ""), r["latitude"], r["longitude"]) if r.get("city") else ""
    _save_config(lat=r["latitude"], lon=r["longitude"], place=city, auto=True, named=True)
    return r["latitude"], r["longitude"], city


async def _weather(day: int) -> tuple[str, dict]:
    async with httpx.AsyncClient(timeout=8) as client:
        lat, lon, place = await _place(client)
        key = (round(lat, 2), round(lon, 2))
        hit = _forecast.get(key)
        if not hit or time.time() - hit[0] > 600:
            f = (await client.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code", "timezone": "auto", "forecast_days": 3,
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})).json()
            hit = _forecast[key] = (time.time(), f)
    return J.weather_say(hit[1], day, place)


# ----------------------------------------------------------------------------------------- o Modo Jarvis (HUD)
async def _hud_state(user: User) -> dict:
    """Tudo o que o ecrã inteiro mostra, cada parte com a sua cache; o que falhar fica de fora, o resto aparece."""
    async with SessionLocal() as db:
        office = await office_router.office(user=user, db=db)
        state = await company(db, user)
    pulse = {**{k: len(state[k]) for k in ("tasks", "mine", "blocked", "late", "approvals", "plans")}, "unread": state["unread"]}

    async def weather():
        say, card = await _weather(0)
        return {"say": say, **card}

    w, markets, news = await asyncio.gather(
        HUD.cached("weather", 600, weather), HUD.cached("markets", 60, HUD._markets), HUD.cached("news", 900, HUD._news))
    mac = await HUD.cached("machine", 10, lambda: asyncio.to_thread(HUD.machine))
    return {"now": round(time.time()), "name": user.display_name or user.username, "weather": w, "markets": markets or [],
            "news": news or [], "agenda": HUD.agenda_rows(), "pulse": pulse, "team": HUD.team_rows(office["sessions"]),
            "film": office["film"][:8], "mac": mac or {}}


async def _briefing(user: User) -> str:
    s = await _hud_state(user)
    return HUD.briefing(s["name"], (s["weather"] or {}).get("say", ""), s["agenda"], s["pulse"], s["team"], s["markets"])


# --------------------------------------------------------------------------------------------------- messages
APP_NAME = {"whatsapp": "WhatsApp", "imessage": "Mensagens"}


def _ask_message(user: User, c: dict, app: str = "whatsapp") -> dict:
    _later(user, {"kind": "compose", "app": app, "contact": c})
    return {"say": f"O que mando para {J.first_name(c)}?", "listen": True,
            "card": {"kind": "compose", "app": app, "title": "o que eu mando?", "contact": J.card_contact(c)}}


def _ask_send(user: User, c: dict, text: str, app: str = "whatsapp") -> dict:
    _later(user, {"kind": "confirm", "app": app, "contact": c, "text": text})
    by = " por iMessage" if app == "imessage" else ""
    return {"say": f"Posso mandar para {J.first_name(c)}{by}?", "listen": True,
            "card": {"kind": "confirm", "app": app, "title": "posso mandar?", "contact": J.card_contact(c), "text": text,
                     "yes": "Sim, manda", "no": "Não"}}


def _whatsapp(user: User, c: dict, text: str, app: str = "whatsapp") -> dict:
    return _ask_send(user, c, text, app) if text.strip() else _ask_message(user, c, app)


async def _message(user: User, c: dict, text: str, app: str = "whatsapp", dictated: bool = False) -> dict:
    """A quick «manda mensagem ao Marco a dizer…» comes as he said it: written properly first, then shown for his yes."""
    if dictated and text.strip():
        text = await _write(user, text, c)
    return _whatsapp(user, c, text, app)


def _which(user: User, to: str, hits: list[dict], item: dict) -> dict:
    """«Qual Marco?»: the contacts that answer to the name, with their photos, to tap or to say («o segundo»)."""
    _later(user, {**item, "kind": "choose", "options": hits})
    first = to.split()[0].title() if to else ""
    title = f"Qual {first}?" if first else "Qual deles?"
    return {"say": title, "listen": True, "card": {"kind": "choose", "app": item["app"], "title": title,
                                                    "options": [J.card_contact(c) for c in hits]}}


def _who(to: str) -> tuple[list[dict], str]:
    """The contacts for a name (or the number he said); the second part is what to say when there is no one."""
    digits = re.sub(r"\D", "", to)
    if len(digits) >= 9:
        if len(digits) == 9 and digits[0] in "29":   # a Portuguese number said without +351
            digits = "351" + digits
        return [{"name": to, "phone": digits}], ""
    if not J.load_contacts():
        return [], "Ainda não tenho os teus contactos. Abre o Jarvis no Mac uma vez para eu os ler."
    hits = J.find_contacts(to)
    return hits, "" if hits else f"Não encontrei {to or 'esse nome'} nos contactos. Como está guardado?"


# --------------------------------------------------------------------------------------------------- calls
def _dial(c: dict, via: str) -> dict:
    """The call, made by the Mac (FaceTime, the iPhone through the Mac, WhatsApp); the Mac says if it rang."""
    first = J.first_name(c) or c["name"]
    label = dict((v, n) for v, n, _ in J.VIAS).get(via, "WhatsApp vídeo" if via == "whatsapp_video" else "Chamada")
    return {"say": f"A ligar para {first} {J.VIA_SAY.get(via, '')}.".replace(" .", "."),
            "show": f"A ligar · {label}",
            "actions": [{"type": "call", "via": via, "phone": c["phone"], "name": c["name"]}],
            "card": {"kind": "sent", "app": "call", "title": label, "text": f"A ligar a {c['name']}", "contact": J.card_contact(c)}}


def _ask_via(user: User, c: dict) -> dict:
    """«Como ligo ao Marco?» FaceTime vídeo, FaceTime áudio, pelo iPhone or WhatsApp: tap one or say it."""
    _later(user, {"kind": "choose", "app": "via", "contact": c, "options": [v for v, _, _ in J.VIAS]})
    first = J.first_name(c) or c["name"]
    return {"say": f"Como ligo para {first}? FaceTime, só voz, pelo iPhone ou WhatsApp?", "listen": True,
            "card": {"kind": "choose", "app": "call", "title": "Como ligo?", "contact": J.card_contact(c),
                     "options": [{"name": n, "icon": i} for _, n, i in J.VIAS]}}


def _call(user: User, c: dict, via: str) -> dict:
    return _dial(c, via) if via else _ask_via(user, c)


async def _write(user: User, dictated: str, c: dict) -> str:
    from ..tradingroom.council import ask_claude
    try:
        text, _ = await ask_claude(WRITE.format(name=user.display_name, to=J.first_name(c) or "um amigo"), dictated, WRITER,
                                   J.HOME / "brain", timeout=40)
        text = text.strip().strip('"«»“”').strip()
        if text:
            return text[:1000]
    except Exception as e:   # the dictation as it came is still the message
        log.warning("jarvis write: %s", e)
    return dictated[:1].upper() + dictated[1:]


# --------------------------------------------------------------------------------------------------- one turn
async def _do(user: User, p: dict) -> dict:
    """The «sim» to an open question: send the message, start the job."""
    if p["app"] in ("whatsapp", "imessage"):
        c = p["contact"]
        kind = "imessage_send" if p["app"] == "imessage" else "whatsapp_send"
        return {"say": f"A mandar para {J.first_name(c)}.",
                "actions": [{"type": kind, "phone": c["phone"], "text": p["text"], "name": c["name"]}],
                "card": {"kind": "sent", "app": p["app"], "title": APP_NAME[p["app"]], "text": "A enviar", "contact": J.card_contact(c)}}
    if p["app"] == "task":
        pl = plan(p["brief"])
        job = time.strftime("%Y%m%d-%H%M%S-jarvis")
        r = await asyncio.to_thread(open_claude, brain_prompt(p["brief"], pl), pl["folder"], job)
        if not r.get("ok"):
            return {"say": r.get("error") or "Não consegui abrir a janela do Claude.", "card": {"kind": "sent", "app": "task", "ok": False,
                                                                                                "title": "Claude", "text": "Não arrancou"}}
        return {"say": "Arranquei. Está a trabalhar numa janela do Claude no Mac; os passos aparecem no Cérebro.",
                "card": {"kind": "sent", "app": "task", "title": "Claude", "text": p.get("title") or "A trabalhar", "sub": pl["label"]}}
    if p["app"] == "delete_event":
        return {"say": "", "show": "🗑 A apagar", "actions": [p["action"]]}
    if p["app"] == "mail":   # Gmail's own «send» (⌘↩) in the message he just read
        return {"say": "", "show": "📨 A enviar", "actions": [{"type": "mail_send"}],
                "card": {"kind": "sent", "app": "mail", "title": "Gmail", "text": "A enviar", "sub": p.get("to") or ""}}
    return {"say": "Feito."}


async def _follow(user: User, p: dict, text: str, pick) -> dict | None:
    """The answer to the open question; None when what was said is something else (the brain hears it then)."""
    cancel = {"say": "Ok, fica sem efeito.", "card": {"kind": "sent", "app": p.get("app", ""), "ok": False, "title": "Cancelado"}}
    if pick is None and text and J.is_no(text):
        PENDING.pop(user.id, None)
        return cancel
    if p["kind"] == "choose" and p["app"] == "ask":   # the brain's own question: his choice goes back to it
        opts = p["options"]
        i = pick if isinstance(pick, int) and 0 <= pick < len(opts) else J.option_of(text, opts) if text else None
        PENDING.pop(user.id, None)
        return None if i is None else {"again": opts[i]}
    if p["kind"] == "choose" and p["app"] == "via":   # «Como ligo?» → «FaceTime», «a segunda», «pelo telefone»
        opts = p["options"]
        via = opts[pick] if isinstance(pick, int) and 0 <= pick < len(opts) else J.call_via(text)
        if not via:   # «a segunda», «o último»
            i = J.ordinal(text, len(opts))
            via = opts[i] if i is not None else ""
        PENDING.pop(user.id, None)
        return _dial(p["contact"], via) if via else None
    if p["kind"] == "choose":   # «Qual Marco?»
        opts = p["options"]
        i = pick if isinstance(pick, int) and 0 <= pick < len(opts) else J.ordinal(text, len(opts))
        if i is None and text:
            hits = J.find_contacts(text, opts)
            i = opts.index(hits[0]) if len(hits) == 1 else None
        PENDING.pop(user.id, None)
        if i is None:
            return None
        if p["app"] == "call":
            return _call(user, opts[i], p.get("via", ""))
        return await _message(user, opts[i], p.get("text", ""), p["app"], p.get("dictated", False))
    if p["kind"] == "compose":
        if not text:
            return None
        PENDING.pop(user.id, None)
        return _ask_send(user, p["contact"], await _write(user, text, p["contact"]), p["app"])
    if p["kind"] == "confirm":
        if pick == 0:
            PENDING.pop(user.id, None)
            return cancel
        if pick == 1 or (pick is None and J.is_yes(text)):
            PENDING.pop(user.id, None)
            return await _do(user, p)
        PENDING.pop(user.id, None)   # «muda para às oito»: the brain rewrites it and asks again
    return None


async def _finish(user: User, res: dict) -> dict:
    """The brain's (or a quick command's) actions made real here: the weather looked up, the contact found, the job
    and the message held until a yes, the note kept. What is left goes to the Mac or the phone."""
    out = {"say": res.get("say", ""), "listen": bool(res.get("listen")), "actions": [], "show": res.get("show") or "",
           "goal": res.get("goal") or ""}
    for a in res.get("actions", []):
        kind = a.get("type")
        if kind == "briefing":
            out["say"] = await _briefing(user)
            out["actions"].append({"type": "hud", "on": True})
            continue
        if kind == "weather":
            try:
                out["say"], out["card"] = await _weather(int(a.get("day") or 0))
            except Exception as e:
                log.warning("jarvis weather: %s", e)
                out["say"] = "Agora não consigo ver a previsão. Tenta daqui a bocado."
        elif kind in ("whatsapp", "message"):
            to = " ".join(str(a.get("to") or "").split())
            msg = str(a.get("text") or "").strip()
            app = "imessage" if str(a.get("app") or "").lower() in ("imessage", "sms", "mensagens") else "whatsapp"
            dictated = bool(a.get("dictated"))
            hits, why = _who(to)
            if not hits:
                out.update(say=why, listen="?" in why)
            elif len(hits) > 1:
                out.update(_which(user, to, hits, {"app": app, "text": msg, "dictated": dictated}))
            else:
                out.update(await _message(user, hits[0], msg, app, dictated))
            break   # one message at a time: the next order waits for this one's yes
        elif kind == "call":
            to = " ".join(str(a.get("to") or "").split())
            via = str(a.get("via") or "").strip().lower()
            via = via if via in J.VIA_SAY else J.call_via(via)
            hits, why = _who(to)
            if not hits:
                out.update(say=why, listen="?" in why)
            elif len(hits) > 1:
                out.update(_which(user, to, hits, {"app": "call", "via": via}))
            else:
                out.update(_call(user, hits[0], via))
            break
        elif kind == "task":
            brief = str(a.get("brief") or "").strip()
            title = str(a.get("title") or brief[:80]).strip()
            if len(brief) < 10:
                continue
            _later(user, {"kind": "confirm", "app": "task", "title": title, "brief": brief})
            out.update(say=out["say"] or f"Ponho o Claude a {title}. Arranco?", listen=True,
                       card={"kind": "confirm", "app": "task", "title": "arranco?", "sub": title, "text": brief[:700],
                             "yes": "Arranca", "no": "Não"})
            break
        elif kind == "note":
            async with SessionLocal() as db:
                db.add(Memory(scope="agent", scope_id=user.username, category="Jarvis", created_by=user.id,
                              title=str(a.get("title") or a.get("text") or "Nota")[:200], content=str(a.get("text") or "")[:4000]))
                await db.commit()
            out.setdefault("card", {"kind": "sent", "app": "note", "title": "Memória", "text": "Guardado"})
        elif kind == "youtube":
            out["actions"].append({"type": "open_url", "url": await _first_video(str(a.get("query") or ""))})
        elif kind == "trick":
            r = J.learn(str(a.get("when") or ""), str(a.get("do") or ""), str(a.get("phrase") or ""))
            out["say"] = r["say"]   # what was really kept, never the brain's own words for it
            out["actions"] += r["actions"]
        elif kind in ("move_event", "delete_event"):
            e = J.event_ref(a.get("ev"))
            if e is None:
                out.update(say="Não encontrei esse evento na agenda. Diz-me qual, pela hora ou pelo nome.", listen=True)
                break
            a = {**a, "id": e["id"], "title": e["title"], "was": e["start"]}   # «was»: which day of a repeating one
            if kind == "move_event":
                out["actions"].append(a)
                continue
            when = "o dia todo" if e["all_day"] else f"{e['start'][8:10]}/{e['start'][5:7]} às {e['start'][11:16]}"
            _later(user, {"kind": "confirm", "app": "delete_event", "action": a})
            out.update(say=f"Apago «{e['title']}», {when}?", listen=True, goal="",
                       card={"kind": "confirm", "app": "calendar", "title": "apago?", "sub": e["title"], "text": when,
                             "yes": "Apaga", "no": "Não"})
            break
        elif kind == "mail":
            to = " ".join(str(a.get("to") or "").split())[:120]
            subject = " ".join(str(a.get("subject") or "").split())[:200]
            text = str(a.get("body") or "").strip()[:4000]
            out["actions"].append({"type": "mail", "to": to, "subject": subject, "body": text, "paste": bool(a.get("paste"))})
            _later(user, {"kind": "confirm", "app": "mail", "to": to, "subject": subject})
            out.update(say=out["say"] or "Está escrito no Gmail. Vê se está bem. Posso mandar?", listen=True, goal="",
                       card={"kind": "confirm", "app": "mail", "title": "posso mandar?", "sub": to or "(sem destinatário)",
                             "text": (subject + "\n\n" if subject else "") + text[:600] + ("\n\n📎 print colado" if a.get("paste") else ""),
                             "yes": "Manda", "no": "Não"})
            break
        elif kind == "hub":
            page = str(a.get("page") or "").strip("#/ ")
            if page in PAGES or page in ("cerebro", "jarvis", "fotos", "emails"):
                out["actions"].append({"type": "hub", "page": page})
        else:
            out["actions"].append(a)
    opts = res.get("options") or []
    if len(opts) >= 2 and not out.get("card"):   # the brain asked with choices: they go on the card, as buttons
        _later(user, {"kind": "choose", "app": "ask", "options": opts})
        q = next((x.strip() for x in reversed(re.split(r"(?<=[.!])\s+", out["say"])) if x.strip().endswith("?")), "")
        out.update(listen=True, card={"kind": "choose", "app": "ask", "title": (q or "O que preferes?")[:70],
                                      "options": [{"name": o} for o in opts]})
    return out


async def _first_video(query: str) -> str:
    """«põe o último do MrBeast»: the first video YouTube finds, playing; the results page if it can't be read."""
    results = "https://www.youtube.com/results?search_query=" + quote_plus(query)
    try:
        async with httpx.AsyncClient(timeout=4, follow_redirects=True) as client:
            r = await client.get(results, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                                                   "(KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Accept-Language": "pt-PT,pt;q=0.9"},
                                 cookies={"SOCS": "CAI", "CONSENT": "YES+"})
        m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', r.text) or re.search(r'"videoId":"([\w-]{11})"', r.text)
        if m:
            return f"https://www.youtube.com/watch?v={m.group(1)}"
    except Exception as e:
        log.warning("jarvis youtube: %s", e)
    return results


def _why(err: str) -> str:
    """What he hears when the brain is out, in his words: the plan's limit (and when it comes back), no session, slow."""
    e = (err or "").lower()
    if re.search(r"limit|usage|quota|rate.?limit|429|overloaded|credit|exceed", e):
        m = re.search(r"\|(\d{10})\b", err) or None
        back = datetime.fromtimestamp(int(m.group(1))).strftime("%H:%M") if m else ""
        if not back:
            m = re.search(r"resets? (?:at )?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", e)
            if m:
                h = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0) if m.group(3) else int(m.group(1))
                back = f"{h:02d}:{m.group(2) or '00'}"
        return ("O Claude chegou ao limite de uso do plano" + (f"; volta às {back.replace(':', ' e ')}" if back else "")
                + ". Ligar, mandar mensagens, abrir e o resto das ordens rápidas continuam a funcionar.")
    if re.search(r"not logged|log ?in|/login|authenticat|unauthori|401|403", e):
        return "O Claude deste Mac está sem sessão iniciada. Abre o Terminal e corre claude uma vez para entrar."
    if "demorou" in e or "timeout" in e:
        return "Pensei demasiado tempo e desisti. Repete por outras palavras?"
    if "não está instalado" in e:
        return "O Claude não está instalado neste Mac, por isso só faço as ordens rápidas."
    return "Perdi a ligação por um segundo. Repete?"


def _brain_log(text: str, err: str):
    """The brain's failures, kept where they can be read (the Hub's own log is not always kept)."""
    try:
        J.HOME.mkdir(parents=True, exist_ok=True)
        with (J.HOME / "brain.log").open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')}  {text[:120]!r}  {err[:400]}\n")
    except OSError:
        pass


def _fallback(text: str, err: str = "") -> dict:
    """The brain didn't answer, twice. An order to open or look something up is done anyway; anything else, he hears
    why (the plan's limit, no session) and what still works.
    15 Dec, David: «quando lhe digo para abrir alguma coisa ele diz que tem um erro... eu não quero que isso aconteça».
    Never a search for something on the screen («abre o segundo vídeo», «clica nesse botão»): that one he repeats."""
    t = J.fold(text)
    why = _why(err)
    sorry = {"say": why, "listen": why.endswith("?"), "actions": []}
    n = J.video_only(t)
    if n is not None:
        return J._video(n)
    if re.search(r"\b(primeir|segund|terceir|quart|quint|sext|ultim)[oa]s?\b|\b(video|videos|botao|lista|ecra|chamada|camara|"
                 r"microfone|isso|isto|esse|essa|este|esta|aqui|ai|ali)\b", t):
        return sorry
    m = re.match(r"^(?:abre|abrir|abra|vai a|vai ao|vai a|entra no|entra na|mostra me|mostra|pesquisa|procura|busca|poe|toca)"
                 r"(?: (?:me|o|a|os|as|um|uma|no|na|ao))*\s+(.{2,80})$", t)
    if m:
        q = J.restore(text, m.group(1))
        return {"say": "", "show": f"Google: «{q}»", "listen": False, "actions": [{"type": "search", "query": q}]}
    return sorry


def _system(user: User) -> str:
    return SYSTEM.format(name=user.display_name, pages=", ".join(PAGES), steps=MAX_STEPS)


def _ahead(device: str):
    """While the brain writes: the first sentence of "say" goes to Duarte as soon as it is whole (the Mac asks for it
    part by part, J.parts), the whole "say" on the phone (it asks for it whole). The answer is spoken ~1 s sooner."""
    done = set()

    def on_text(raw: str):
        say, closed = mind.say_so_far(raw)
        if not say or "all" in done:
            return
        if device == "phone":
            if closed:
                done.add("all")
                J.voice_soon(say)
            return
        cut = J.parts(say) if closed else J.parts(say)[:-1]   # still open: only a sentence already followed by more
        for part in cut:
            if part not in done:
                done.add(part)
                J.voice_soon(part)
        if closed:
            done.add("all")
    return on_text


async def _brain(user: User, db: AsyncSession, text: str, device: str, here: str, screen: list[dict] | None = None,
                 images: list | None = None, goal: str = "", step: int = 0) -> dict:
    from ..tradingroom.council import ask_claude
    office = await office_router.office(user=user, db=db)
    state = await company(db, user)
    notes = await recall(db, user, text)
    context = _context(office, state, notes, user)
    await db.commit()   # the database is free while the brain thinks
    where = "no telemóvel" if device == "phone" else "no Mac"
    n = len(J.load_contacts())
    seen = "\n".join(f"[{e['i']}] {e['r']}: {e['t']}" for e in screen or [])
    if device == "phone":
        seen = ""
    elif not seen:
        seen = "(não consigo ler o ecrã agora: para clicar usa \"text\" ou \"what\":\"video\")"
    cal = J.CAL_WORDS.search(J.fold(f"{text} {goal}")) is not None
    pics = "\n".join(f"- {p} ({'câmara' if '-cam' in p.name else 'ecrã' if '-ecra' in p.name else 'foto do telemóvel'})"
                      for p in images or [])
    now = (f"ESTÁS A MEIO DE UMA TAREFA: «{goal}». PASSO {step} de no máximo {MAX_STEPS}. O ecrã acima já é o de depois do "
           "passo anterior. Faz o passo seguinte; se já está feito, diz o resultado em \"say\" e \"goal\": \"\". Se não "
           "consegues avançar, diz porquê e \"goal\": \"\"." + (f" (Ele disse antes: {text})" if text else "")) if goal \
        else f"Agora ele diz: {text}"
    prompt = (f"{context}\n\nO {user.display_name} está a falar contigo {where}." + (f" {here}" if here else "")
              + f"\nContactos do WhatsApp neste Mac: {n} (encontro-os eu pelo nome; tu só pões o nome como ele o disse)."
              + (f"\n\nAGENDA (Calendário do Mac, próximos 14 dias):\n{J.agenda_for_brain()}" if cal else "")
              + (f"\n\nO QUE ESTÁ NO ECRÃ (janela da frente, o que se pode clicar):\n{seen}" if seen else "")
              + (f"\n\nIMAGENS acabadas de tirar (abre cada uma com a ferramenta Read e olha com atenção antes de "
                 f"responder; é isto que ele te pede para ver):\n{pics}" if pics else "")
              + f"\n\nConversa recente:\n{_talk(user) or '(nenhuma: é o início)'}\n\n{now}")
    system = _system(user)
    err = ""
    ahead = _ahead(device)
    for attempt in (1, 2):   # a hiccup of the Claude command line is tried once more before he hears anything
        try:
            if attempt == 1:   # the one already started, word by word (the first sentence goes to the voice at once)
                raw, cost = await mind.ask(system, prompt, BRAIN, J.HOME / "brain", timeout=90 if pics else 60,
                                           tools="Read" if pics else "", on_text=ahead)
            else:
                raw, cost = await ask_claude(system, prompt, BRAIN, J.HOME / "brain", timeout=45, tools="Read" if pics else "")
            log.info("jarvis brain %.4f$", cost)
            out = J.parse(raw)
            if pics:   # it has seen: never a second look at the same thing
                out["actions"] = [a for a in out["actions"] if a.get("type") != "look"]
            return out
        except Exception as e:
            err = str(e)
            log.warning("jarvis brain (%d): %s", attempt, e)
            _brain_log(text, f"({attempt}) {err}")
            if re.search(r"limit|usage|quota|not logged|log ?in|não está instalado", err, re.I):
                break   # a second try would fail the same way, only slower
    return _fallback(text, err)


async def _turn(user: User, db: AsyncSession, text: str, pick, device: str, here: str, screen: list[dict] | None = None,
                images: list | None = None, goal: str = "", step: int = 0) -> dict:
    if goal:   # the next step of a job he gave a moment ago: the brain looks at the new screen
        res = await _brain(user, db, text, device, here, screen, images, goal, step)
        if step >= MAX_STEPS and res.get("goal"):
            res.update(goal="", say=res.get("say") or f"Parei ao fim de {MAX_STEPS} passos. Vê se está como querias.")
        return await _finish(user, res)
    if images:   # he asked to look, the picture is here: the brain answers with it
        return await _finish(user, await _brain(user, db, text or "O que vês?", device, here, screen, images))
    p = PENDING.get(user.id)
    if p and time.time() - p["at"] > TTL:
        PENDING.pop(user.id, None)
        p = None
    heard = ""
    if p:
        r = await _follow(user, p, text, pick)
        if r is not None and "again" not in r:
            return r
        if r is not None:   # he chose one of the brain's options: that is what he answers
            text = heard = r["again"]
    if not text:
        return {"say": ""}
    trick = J.trick_for(text=text)   # «bom dia» he taught: what it stands for
    if trick:
        heard, text = heard or text, trick
    last = LAST.get(user.id)
    if last and time.time() - last["at"] > (75 if last.get("amount") == "keep" else 45):
        last = None
    quick = J.fast(text, here, last, PAGES, screen)
    out = await _finish(user, quick if quick is not None else await _brain(user, db, text, device, here, screen))
    if heard:
        out["said"] = heard
    return out


def _screen(raw) -> list[dict]:
    """What the Mac says can be clicked in the front window: [{"i": 3, "r": "botão", "t": "Entrar na chamada"}, …]."""
    out = []
    for e in raw if isinstance(raw, list) else []:
        if isinstance(e, dict) and isinstance(e.get("i"), int) and str(e.get("t") or "").strip():
            out.append({"i": e["i"], "r": str(e.get("r") or "")[:20], "t": " ".join(str(e["t"]).split())[:80]})
    return out[:220]


def _clicks(out: dict, screen: list[dict]):
    """A click on [N] carries its label (the Mac finds it again if the page moved, and says what it clicked); an [N] that
    isn't on the screen is not clicked at random: he hears it."""
    els = {e["i"]: e for e in screen}
    keep = []
    for a in out.get("actions", []):
        if a.get("type") == "click" and "el" in a:
            e = els.get(a["el"]) if isinstance(a["el"], int) else None
            if e is None:
                out["say"] = out.get("say") or "Não encontrei isso no ecrã."
                continue
            a["text"] = e["t"]
            if e["r"] == "vídeo":
                a["video"] = True
        keep.append(a)
    out["actions"] = keep


def _route(out: dict, device: str) -> dict:
    """On the phone, what only the Mac can do (music, volume, timers, reminders) waits in the queue for the Mac app."""
    if device != "phone":
        return out
    if any(a.get("type") == "look" for a in out.get("actions", [])):   # the phone's eyes are its camera, one tap away
        return {"say": "Toca no 📷 e tira uma foto, ou escolhe um print, que eu vejo.", "listen": False, "show": "📷",
                "actions": [{"type": "look", "src": "camera"}]}
    sent = False
    for a in out.get("actions", []):
        if a.get("type") in MAC_ONLY:
            QUEUE.append({**a, "at": time.time()})
            a["where"] = "mac"
            sent = True
    del QUEUE[:-20]
    if sent and not out.get("say"):
        out["say"] = "Feito no Mac."
    for a in out.get("actions", []):
        if a.get("type") == "call":
            out["say"] = f"Toca no botão para ligar a {a.get('name') or 'ele'}."
            out["listen"] = False
        elif a.get("type") in ("whatsapp_send", "imessage_send"):   # the phone can't send by itself: one tap
            out["say"] = f"Está escrita. Toca no botão para mandar a {(a.get('name') or 'ele').split()[0]}."
            out["listen"] = False
    return out


# --------------------------------------------------------------------------------------------------- endpoints
@router.post("/jarvis/ask")
async def ask(body: dict = Body(...), user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await _owner(user)
    text = J.clean(str(body.get("text") or ""))[:1500]
    pick = body.get("pick") if isinstance(body.get("pick"), int) else None
    device = "phone" if body.get("device") == "phone" else "mac"
    here = " ".join(str(body.get("here") or "").split())[:300]
    screen = _screen(body.get("screen"))
    images = J.eyes(body.get("images"), str(body.get("image") or ""))
    goal = " ".join(str(body.get("goal") or "").split())[:300] if device == "mac" else ""
    step = body["step"] if isinstance(body.get("step"), int) else 1
    sound = str(body.get("sound") or "")
    if sound:   # a trick's sound the Mac heard: the order he taught for it
        text = J.trick_for(sound=sound)
        if not text:
            return {"say": "", "listen": False, "actions": [], "stay": False}
    if images and not text:
        text = "O que vês aqui?"
    if isinstance(body.get("lat"), (int, float)) and isinstance(body.get("lon"), (int, float)):
        _save_config(lat=body["lat"], lon=body["lon"], place=str(body.get("place") or "")[:60], auto=False)
    if isinstance(body.get("redo"), str) and body["redo"].strip():
        _redo(user, J.clean(body["redo"]))
    if body.get("cut") is True:
        _was_cut(user)
    started = time.monotonic()
    J.voice_warm()   # the line to Duarte opens while the brain thinks
    try:
        out = await _turn(user, db, text, pick, device, here, screen, images, goal, step)
    except Exception as e:   # Jarvis says what failed, the pill never stays «a pensar»
        log.warning("jarvis: %s", e)
        _brain_log(text, f"turn: {e}")
        out = {**_fallback(text, str(e)), "error": str(e)[:200]}
    out = _route(out, device)
    _clicks(out, screen)
    for a in out.get("actions", []):
        if a.get("type") == "scroll" and a.get("dir"):
            LAST[user.id] = {"at": time.time(), "dir": a["dir"], "amount": a.get("amount", "page")}
        elif a.get("type") == "scroll" and a.get("amount") == "stop":
            LAST.pop(user.id, None)
    out.setdefault("listen", False)
    out.setdefault("actions", [])
    out["stay"] = J.stay(text, out, here)   # keep listening for the next order, unless a video, music or a call now plays
    out["ms"] = round((time.monotonic() - started) * 1000)
    if device != "mac":
        out["goal"] = ""
    said = out.pop("said", "") or (f"(passo {step} de «{goal[:60]}»)" if goal else "") or (f"✨ {J.SOUNDS.get(sound, sound)}: {text}" if sound else "") \
        or (f"📷 {text}" if images else text) or (f"(escolheu o {pick + 1}.º)" if pick is not None else "")
    if said in _CUT.get(user.id, ()):
        _CUT[user.id].discard(said)   # he went on talking: this half question was asked again whole
        out["redone"] = True
    else:
        remember(user, said, out, device)
    # the voice, made ahead: the Mac plays the first sentence while the rest is made; the phone asks for it whole
    out["parts"] = J.parts(out.get("say") or "") if device == "mac" else []
    for part in out["parts"] or ([out["say"]] if out.get("say") else []):
        J.voice_soon(part)
    return out


@router.get("/jarvis/hud")
async def hud(user: User = Depends(current_user)):
    """O Modo Jarvis: tempo, agenda, a empresa ao vivo, mercados, notícias e o Mac (frontend/hub/jarvis-hud.html)."""
    return await _hud_state(user)


@router.post("/jarvis/warm")
async def warm(user: User = Depends(current_user)):
    """The pill opened to listen: a brain already started and the line to the voice open, so the answer is quick
    even the first time after a long while."""
    await _owner(user)
    mind.warm(BRAIN, _system(user), J.HOME / "brain")
    J.voice_warm()
    return {"ok": True}


@router.post("/jarvis/result")
async def result(body: dict = Body(...), user: User = Depends(current_user)):
    """What the Mac's hands really managed, a second after the answer: «Cliquei em Entrar na chamada», «Não encontrei
    «Câmara» no ecrã». Kept in the conversation, so the brain knows the truth on the next turn and never says «feito»
    for a thing that wasn't (16 Dec, David: «há muitas tarefas que ele diz que fez mas não faz»)."""
    await _owner(user)
    text = " ".join(str(body.get("text") or "").split())[:300]
    if text:
        rows = history(user)
        rows.append({"who": "jarvis", "text": text, "card": "", "note": "feito" if body.get("ok") else "NÃO feito",
                     "at": round(time.time()), "device": "mac"})
        _keep(user, rows)
    return {"ok": True}


@router.post("/jarvis/voice")
async def speak(body: dict = Body(...), user: User = Depends(current_user)):
    """The answer read by Duarte (pt-PT, calm), as MP3; the Mac and the phone play it, 503 means «use your own voice»."""
    audio = await J.voice(str(body.get("text") or ""))
    if not audio:
        raise HTTPException(503, "Sem voz agora.")
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@router.post("/jarvis/contacts", dependencies=[Depends(only_local)])
async def contacts(body: dict = Body(...), user: User = Depends(current_user)):
    await _owner(user)
    rows = body.get("contacts")
    if not isinstance(rows, list):
        raise HTTPException(422, "contacts: lista")
    return {"ok": True, "count": J.save_contacts(rows[:5000])}


@router.post("/jarvis/calendar", dependencies=[Depends(only_local)])
async def calendar(body: dict = Body(...), user: User = Depends(current_user)):
    """The Mac's calendar (EventKit), the next weeks: kept here only, for «o que tenho amanhã?» and to move things."""
    await _owner(user)
    rows = body.get("events")
    if not isinstance(rows, list):
        raise HTTPException(422, "events: lista")
    return {"ok": True, "count": J.save_agenda(rows)}


@router.get("/jarvis/truques")
async def get_tricks(user: User = Depends(current_user)):
    """The tricks he taught («quando eu estalar os dedos…»): the Mac listens only for the sounds that have one."""
    await _owner(user)
    return {"tricks": J.tricks(), "sounds": J.sounds()}


@router.get("/jarvis/queue", dependencies=[Depends(only_local)])
async def queue(user: User = Depends(current_user)):
    await _owner(user)
    fresh = [a for a in QUEUE if time.time() - a.get("at", 0) < 90]
    QUEUE.clear()
    return {"actions": fresh}


@router.get("/jarvis/history")
async def get_history(user: User = Depends(current_user)):
    await _owner(user)
    p = PENDING.get(user.id)
    return {"turns": history(user)[-KEEP:], "waiting": bool(p and time.time() - p["at"] <= TTL), "contacts": len(J.load_contacts())}


@router.post("/jarvis/forget")
async def forget(user: User = Depends(current_user)):
    """«Nova conversa»: the history and any open question go."""
    await _owner(user)
    PENDING.pop(user.id, None)
    _hist_file(user).unlink(missing_ok=True)
    return {"ok": True}
