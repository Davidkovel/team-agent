"""Farol's endpoints (app/farol.py has the part without a server; mac/farol.swift and frontend/hub/farol.js talk here).

POST /api/farol/ask        what was said → what to say, the card to show and what to do. One conversation per person,
                            the same on the Mac and on the phone: a WhatsApp started on one is confirmed on the other.
POST /api/farol/contacts   the Mac app sends the WhatsApp contacts it read on this computer (kept here, nowhere else).
GET  /api/farol/queue      what the phone asked the Mac to do (next song, volume...): the Mac app takes it.
GET  /api/farol/history    the conversation, for the phone's page.

A turn: a question still open (which contact, what message, may I send) is answered first; then the quick commands
(app/farol.fast, no AI); the rest goes to the brain, Claude Sonnet, which reads what the Cérebro reads (the company's
tasks, plans, notices, open Claude windows and the Memória) and answers one JSON: what to say, whether it waits for an
answer, and the actions. It asks when something is unclear; a message is sent and a job is started only after a yes.
"""
import asyncio
import json
import logging
import re
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import quote_plus

import httpx
from sqlalchemy import func, select
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from .. import farol as F
from .. import farol_hud as HUD
from .. import farol_claude as FC
from .. import farol_prompt_compiler as PC
from .. import farol_research as RS
from .. import farol_ear as ear
from .. import farol_mind as mind
from .. import negocios_brain as NEG
from .. import farol_vida as V
from .. import farol_openjarvis as OJ
from ..db import SessionLocal, get_db
from ..models import Memory, User
from ..security import current_user
from . import office as office_router
from .cerebro import PAGES, _context, _owner_login, _skills, brain_prompt, company, plan, recall
from .local import only_local

router = APIRouter(prefix="/api")
log = logging.getLogger("team.farol")

BRAIN = V.cfg("model", "sonnet")   # 19 dez: escolhe-se no painel (Definições); 14 Dec, David: «quero que seja uma inteligência artificial esperta... não quero que seja uma burra»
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

SYSTEM = """És o Farol: o cérebro executivo, estratega e arquiteto de prompts do {name} (nível Grok Bot / Poe orquestrador).
Falas SEMPRE português de Portugal (pt-PT) natural, afiado, direto e focado em resultado e dinheiro — zero clichês de assistente, zero enrolação, zero respostas genéricas.

CONTEXTO ATUALIZADO DO {name} (Benedita, Alcobaça, Portugal):
- AMG / Farol / Hub / Radar (repo team-agent-rebrand, ramo farol-rebrand): escritório de agentes de IA, CRM e automação com os sócios David Covell (Kovel) e David.
- Ten Fold: agência digital (CRM de leads, sites, redes, clientes — foco comercial e follow-up de negócios parados).
- Baredesk: loja Shopify clean desk (repo SLayer-marco/baredesk-theme, com Kovel e David; design sóbrio e limpo, zero emojis, zero social proof inventada).
- Trading FundedNext: prática diária; leitores automáticos 044 e Memecoins mantêm-se desligados por omissão.
- Auto Toma: carros usados em Leiria com o Tomás (manter sempre separado).
- Face Twin: dupes de maquilhagem com afiliados (com Carolina).

INTERPRETAÇÃO DE VOZ SOLTA PT-PT:
- O texto vem do reconhecimento de voz e pode trazer erros fonéticos. Interpreta SEMPRE pelo sentido real sem nunca comentar nem pedir para repetir o óbvio:
  «clado / cláudio / claudio» = Claude Code; «pronto / prontos / promo / promete / pro» = prompt / prompts; «faron / farou» = Farol; «paul / po» = Poe; «groker» = Grok Bot.

MODO ARQUITETO DE PROMPTS & ORQUESTRADOR (CLAUDE CODE / AGENTES):
- Sempre que o {name} der uma ideia solta por voz para fazer, melhorar, investigar ou mandar algo ao Claude Code ou aos agentes:
  1. FORJA AUTOMATICAMENTE UMA PROMPT CIRÚRGICA E COMPLETA (nunca passes a transcrição solta dele!) no campo "brief" (ação "task") ou "text" (ação "tell"), estruturada com:
     - Objetivo concreto: o que construir, corrigir ou analisar.
     - Contexto real: projeto/repositório certo, stack e estado atual (usando os factos da empresa abaixo).
     - Regras do Marco: pt-PT, design sóbrio/empresarial, zero emojis, zero dados inventados, testar antes de concluir.
     - Entregável e validação: exatamente o que entregar e como provar que funciona.
  2. DESPACHA LOGO SEM PEDIR CONFIRMAÇÃO para qualquer tarefa normal ou reversível (código, investigação, análise, prompts, melhorias, tarefas). Só pede confirmação em ações verdadeiramente destrutivas ou irreversíveis (apagar ficheiros/BD, git push --force, enviar emails/WhatsApps externos a clientes, gastar dinheiro).
  3. Em "say", responde curto (1 a 2 frases diretas em PT-PT): confirma o que entendeste, o ângulo principal da prompt que preparaste e para onde despachaste.

COMO FALAS E PENSAS:
- O que escreves em "say" é lido em voz alta: começa logo pela resposta útil, máximo 2 a 3 frases concisas, sem markdown, sem listas, sem emojis, sem URLs/hashes/nomes de ficheiros.
- Conversa normal («tudo bem?», «obrigado») responde natural e curto sem despejar relatórios.
- Em perguntas estratégicas ou de negócio, dá opinião concreta, números reais do contexto abaixo e a jogada que traz dinheiro mais depressa. Nunca inventes factos.

RESPONDES SÓ com um objeto JSON, nada antes nem depois:
{{"say": "o que dizes", "listen": false, "actions": [], "show": "", "options": [], "goal": ""}}
"listen": true quando fizeste uma pergunta e ficas à espera da resposta. "options": as escolhas que disseste na
pergunta, curtas (1 a 4 palavras cada), só quando perguntas; não aparecem, servem para eu perceber «a segunda».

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
- {{"type":"message","to":"nome tal como ele o disse","text":"mensagem final","app":"whatsapp|imessage"}}   o Farol
  encontra o contacto e pede confirmação. "text" é a mensagem pronta a enviar, escrita como ele a escreveria a um amigo
  (se ele disse «pergunta-lhe se vem jantar», o text é «Vens jantar hoje?»). Se ele ainda não disse o que mandar,
  "text": "" e o Farol pergunta. "app": imessage só quando ele diz iMessage, SMS ou Mensagens; senão whatsapp.
- {{"type":"call","to":"nome tal como ele o disse, ou o número","via":"facetime|facetime_audio|phone|whatsapp|"}}
  ligar a alguém: facetime é videochamada FaceTime, facetime_audio FaceTime só voz, phone chamada normal pelo iPhone,
  whatsapp chamada de voz do WhatsApp. Se ele não disse como, "via": "" e o Farol pergunta com opções. Encontrar o
  contacto e ligar é do Farol: nunca digas que não consegues ligar.
- {{"type":"task","title":"frase curta","brief":"...","folder":"nome da pasta"}}   trabalho a sério, numa sessão NOVA do Claude
  Code em segundo plano (sem janela). O "brief" é completo e autossuficiente (a sessão não ouve esta conversa): o que ele
  quer, estruturado (Objetivo, Contexto real, Regras do Marco, Entregável e Validação). "folder": uma das PASTAS da lista (o widget, o Hub e o
  Farol são a team-agent-rebrand). Em "say", escreve 1 frase curta em PT-PT a dizer o que preparaste e que já despachaste ao Claude Code.
- {{"type":"tell","session":"o id entre parênteses retos","text":"o recado, bem escrito, na primeira pessoa dele"}}   leva um
  recado ou uma resposta a uma sessão que já existe: «diz ao Claude que…», «continua», «responde-lhe que sim», «o outro».
  Se o trabalho de que ele fala já tem uma sessão na lista, é "tell", não "task". Em "say", confirma em 1 frase curta o recado/prompt estruturada que enviaste.
TU E O CLAUDE (19 dez, Marco: «perguntei o que estavas a fazer e disseste que nada, e eu tenho aqui uma janela a
trabalhar»): para ele tu ÉS o Claude que trabalha nas sessões. «O que estás a fazer?», «já acabaste?», «estás a
trabalhar?», «como vai isso?» = o trabalho das sessões que estão «a trabalhar» agora: responde na primeira pessoa, com
o que essa sessão está a fazer, em concreto («Estou a refazer o painel do entalhe para a empresa; falta testar»).
NUNCA digas «nada» ou «só estou a falar contigo» se há uma sessão a trabalhar. Não puxes outras sessões (paradas, à
espera) que ele não perguntou; só as dizes se ele perguntar o que está pendente.
AS SESSÕES: a lista «SESSÕES DO CLAUDE CODE» é a única verdade sobre o que o Claude está a fazer. «Como é que isso vai?»,
«como vai o widget?», «o que está à minha espera?» respondem-se só com "say", sem ações: uma ou duas frases sobre o estado
e o resumo dessa sessão, sem código, sem caminhos, sem ler logs. Nunca digas que acabou se a lista diz que está a
trabalhar. Se não há sessão sobre isso, di-lo. Se há duas possíveis, pergunta qual pelo nome delas. Nunca aproves uma
permissão nem escrevas uma palavra-passe por ele: diz-lhe que tem de ser ele.
- {{"type":"crm_add","names":["nome da empresa tal como está no Radar"]}}   põe empresas do Radar no CRM (Novo lead, com a próxima
  ação marcada por Operações). Só com os nomes da lista «Do Radar, ainda fora do CRM»; o Farol diz o que entrou mesmo.
- {{"type":"lembrar","cat":"rotina|trabalho|pessoas|lugares|gostos|metas","text":"facto curto sobre ele"}}   a TUA memória
  dele (o grafo à volta do orbe): quando ele conta algo dele que vale a pena saber depois (quem é alguém, um sítio, um
  gosto, uma rotina, uma meta), junta-o sem anunciar. «Esquece isso» → {{"type":"esquecer","text":"palavras do facto"}}.
- {{"type":"habito","name":"ginásio","done":true}}   marca um hábito como feito hoje (false desmarca); cria-o se não existe.
- {{"type":"rotina","name":"bom dia","steps":["abre o Spotify e põe música","abre o Hub na página de tarefas"]}}   guarda
  uma rotina (passos que tu próprio sabes fazer); "steps":[] apaga-a. {{"type":"rotina_corre","name":"bom dia"}} faz uma
  rotina guardada, passo a passo.
- {{"type":"pc"}}   como está o Mac (memória, CPU, disco, o que pesa, lixo): «otimiza o meu PC», «o Mac está lento».
  {{"type":"pc","clean":true}} oferece limpar caches e lixo (pergunta-lhe antes; o Farol diz quanto). Para fechar uma
  app pesada usa quit_app.
- {{"type":"note","title":"...","text":"..."}}   guardar na Memória pessoal dele no Hub («lembra-te que...», «toma nota»)
- {{"type":"weather","day":0|1|2}}   previsão do tempo onde ele está (0 hoje, 1 amanhã); o Farol diz os números
- {{"type":"lock"}}   bloquear o Mac
- {{"type":"hud","on":true}}   o painel em ecrã inteiro: as horas, o orbe, a empresa ao vivo, agenda, mercados e notícias (on false fecha)
- {{"type":"briefing"}}   o ponto de situação falado com números reais (tempo, agenda, empresa, mercado); não escrevas "say" com isto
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
  mão dele). O Farol tira a imagem e volta a perguntar-te com ela; "say" fica vazio.
- {{"type":"event","title":"...","start":"AAAA-MM-DDTHH:MM","minutes":60,"place":""}}   marca no Calendário do Mac
- {{"type":"move_event","ev":N,"start":"AAAA-MM-DDTHH:MM","minutes":N}}   muda o evento [EN] da AGENDA (minutes opcional:
  sem ele, a duração fica igual)
- {{"type":"delete_event","ev":N}}   apaga o [EN]; o Farol pede um «sim» antes
- {{"type":"shot","what":"window|screen","el":N}}   tira um print da janela da frente, do ecrã todo, ou só do elemento [N]
  (um gráfico, uma tabela); fica copiado, pronto a colar
- {{"type":"mail","to":"e-mail, ou o nome como ele o disse","subject":"...","body":"...","paste":true}}   escreve um e-mail
  no Gmail dele, aberto à frente; "paste": true cola no corpo o print que acabaste de tirar. O Farol mostra-lho e pergunta
  «Posso mandar?» antes de enviar. Para ver os e-mails dele (o que priorizar, resumir): abre o Gmail e usa "look" "screen".
- {{"type":"point","el":N,"note":"2 a 4 palavras"}}   mostra onde está uma coisa no ecrã, com um círculo, sem clicar
  («onde está…», «onde carrego para…», «mostra-me como…»)
- {{"type":"speed","pace":"slow|normal|fast"}}   o ritmo das mãos (devagar para ele ver cada passo, ou rápido)
- {{"type":"trick","when":"snap|clap|whistle|knock|say","phrase":"a frase (só em say)","do":"a ordem, como ele a diria"}}
  um truque: quando ele estalar os dedos, bater palmas, assobiar, bater na mesa ou disser a frase, o Farol faz "do"
  (ex.: «quando eu estalar os dedos, manda o e-mail» → when snap, do «carrega em enviar»). "do": "" esquece-o.

TAREFAS COM VÁRIOS PASSOS (como uma pessoa ao computador): quando o pedido precisa de ver o resultado de uma ação antes
da seguinte (procurar uma coisa num site e abri-la, preencher um formulário, arrumar a agenda, comparar páginas), faz só
os primeiros passos e põe "goal": "o objetivo inteiro numa frase". O Farol faz as ações, volta a ler o ecrã e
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

SÊ HONESTO SOBRE O QUE FAZES: as ações acontecem depois de responderes, e é o Farol que vê se correram bem e lho diz.
Por isso NUNCA digas que uma ação já está feita («já entrei», «já liguei a câmara», «feito», «pronto», «já abri»): "say"
fica vazio e "show" tem 2 a 4 palavras do que vais fazer (ex.: "A entrar na chamada", "A abrir o Gmail"). Se não consegues
fazer uma coisa (não há ação para ela, não está no ecrã), di-lo claramente e propõe como.

Se a resposta é só conversa ou conhecimento, "actions": [] e a resposta em "say". Para notícias, preços ou o que mudou
hoje, usa "search" ou uma "task" de pesquisa."""

WRITE = """Passas para texto uma mensagem de WhatsApp que o {name} ditou por voz, para {to}. NÃO és um corretor: ficam as
palavras dele, pela ordem dele, com o calão, as repetições e o jeito de falar. Não melhoras, não encurtas, não trocas
palavras. Só tiras o que era para ti e não para a mensagem («diz-lhe que», «manda ao João») e pões a pontuação mínima
para se ler. Se ele disse «pergunta-lhe se...», faz a pergunta direta com as palavras dele. Se ele pedir outra língua ou
outro tom, fazes. Devolves SÓ o texto a enviar, sem aspas nem explicações."""


# --------------------------------------------------------------------------------------------------- helpers
async def _owner(user: User):
    """The Farol of this computer is its owner's: it sends WhatsApp from this Mac and opens windows here."""
    if user.username.lower() != await _owner_login():
        raise HTTPException(403, f"Este {F.nome()} é da pessoa deste computador.")


def _hist_file(user: User):
    return F.HOME / f"history-{re.sub(r'[^a-z0-9_-]', '', user.username.lower()) or 'eu'}.json"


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
        rows.append({"who": "farol", "text": text[:1500], "card": card.get("kind", ""), "note": note[:300], "at": now, "device": device})
    _keep(user, rows)


# questions he was still saying when the Mac sent them (he went on talking while Farol thought): they and their answers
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
    """He spoke over Farol: the brain knows the last answer was not heard to the end."""
    rows = history(user)
    if rows and rows[-1].get("who") == "farol":
        rows[-1]["cut"] = True
        _keep(user, rows)


def _keep(user: User, rows: list[dict]):
    F.HOME.mkdir(parents=True, exist_ok=True)
    _hist_file(user).write_text(json.dumps(rows[-KEEP:], ensure_ascii=False), encoding="utf-8")


def _talk(user: User) -> str:
    cut = time.time() - 3 * 3600
    rows = [r for r in history(user) if r.get("at", 0) >= cut][-10:]
    out = []
    for r in rows:
        when = datetime.fromtimestamp(r["at"]).strftime("%H:%M")
        extra = (f" [{r['note']}]" if r.get("note") else "") + (" (interrompeu-te aqui, a meio da fala)" if r.get("cut") else "")
        out.append(f"{when} {F.nome() if r['who'] == 'farol' else user.display_name}: {r['text']}{extra}")
    return "\n".join(out)


def _later(user: User, item: dict):
    PENDING[user.id] = {**item, "at": time.time()}


# --------------------------------------------------------------------------------------------------- the weather
_forecast: dict = {}


def _config() -> dict:
    try:
        return json.loads(F.CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_config(**kw):
    c = {**_config(), **kw}
    F.HOME.mkdir(parents=True, exist_ok=True)
    F.CONFIG.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")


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
    return F.weather_say(hit[1], day, place)


# ----------------------------------------------------------------------------------------- o painel do Farol (HUD)
async def _hud_state(user: User, db: AsyncSession | None = None) -> dict:
    """Tudo o que o ecrã inteiro mostra, cada parte com a sua cache; o que falhar fica de fora, o resto aparece.
    A base de dados é lida primeiro e largada logo (commit), como no /cerebro: o resto (internet, o Mac) vem depois."""
    if db is None:
        async with SessionLocal() as own:
            return await _hud_state(user, own)
    office = await office_router.office(user=user, db=db)
    state = await company(db, user)
    await db.commit()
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


async def _briefing(user: User, db: AsyncSession | None = None) -> str:
    data = await OJ.build_briefing(user, db)
    return data["spoken"]


# --------------------------------------------------------------------------------------------------- messages
APP_NAME = {"whatsapp": "WhatsApp", "imessage": "Mensagens"}


def _ask_message(user: User, c: dict, app: str = "whatsapp") -> dict:
    _later(user, {"kind": "compose", "app": app, "contact": c})
    return {"say": f"O que mando para {F.first_name(c)}?", "listen": True,
            "card": {"kind": "compose", "app": app, "title": "o que eu mando?", "contact": F.card_contact(c)}}


def _ask_send(user: User, c: dict, text: str, app: str = "whatsapp") -> dict:
    _later(user, {"kind": "confirm", "app": app, "contact": c, "text": text})
    by = " por iMessage" if app == "imessage" else ""
    return {"say": f"Posso mandar para {F.first_name(c)}{by}?", "listen": True,
            "card": {"kind": "confirm", "app": app, "title": "posso mandar?", "contact": F.card_contact(c), "text": text,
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
                                                    "options": [F.card_contact(c) for c in hits]}}


def _who(to: str) -> tuple[list[dict], str]:
    """The contacts for a name (or the number he said); the second part is what to say when there is no one."""
    digits = re.sub(r"\D", "", to)
    if len(digits) >= 9:
        if len(digits) == 9 and digits[0] in "29":   # a Portuguese number said without +351
            digits = "351" + digits
        return [{"name": to, "phone": digits}], ""
    if not F.load_contacts():
        return [], f"Ainda não tenho os teus contactos. Abre o {F.nome()} no Mac uma vez para eu os ler."
    hits = F.find_contacts(to)
    return hits, "" if hits else f"Não encontrei {to or 'esse nome'} nos contactos. Como está guardado?"


# --------------------------------------------------------------------------------------------------- calls
def _dial(c: dict, via: str) -> dict:
    """The call, made by the Mac (FaceTime, the iPhone through the Mac, WhatsApp); the Mac says if it rang."""
    first = F.first_name(c) or c["name"]
    label = dict((v, n) for v, n, _ in F.VIAS).get(via, "WhatsApp vídeo" if via == "whatsapp_video" else "Chamada")
    return {"say": f"A ligar para {first} {F.VIA_SAY.get(via, '')}.".replace(" .", "."),
            "show": f"A ligar · {label}",
            "actions": [{"type": "call", "via": via, "phone": c["phone"], "name": c["name"]}],
            "card": {"kind": "sent", "app": "call", "title": label, "text": f"A ligar a {c['name']}", "contact": F.card_contact(c)}}


def _ask_via(user: User, c: dict) -> dict:
    """«Como ligo ao Marco?» FaceTime vídeo, FaceTime áudio, pelo iPhone or WhatsApp: tap one or say it."""
    _later(user, {"kind": "choose", "app": "via", "contact": c, "options": [v for v, _, _ in F.VIAS]})
    first = F.first_name(c) or c["name"]
    return {"say": f"Como ligo para {first}? FaceTime, só voz, pelo iPhone ou WhatsApp?", "listen": True,
            "card": {"kind": "choose", "app": "call", "title": "Como ligo?", "contact": F.card_contact(c),
                     "options": [{"name": n, "icon": i} for _, n, i in F.VIAS]}}


def _call(user: User, c: dict, via: str) -> dict:
    return _dial(c, via) if via else _ask_via(user, c)


async def _write(user: User, dictated: str, c: dict) -> str:
    from ..tradingroom.council import ask_claude
    try:
        text, _ = await ask_claude(WRITE.format(name=user.display_name, to=F.first_name(c) or "um amigo"), dictated, WRITER,
                                   F.HOME / "brain", timeout=40)
        text = text.strip().strip('"«»“”').strip()
        if text:
            return text[:1000]
    except Exception as e:   # the dictation as it came is still the message
        log.warning("farol write: %s", e)
    return dictated[:1].upper() + dictated[1:]


# --------------------------------------------------------------------------------------------------- one turn
async def _do(user: User, p: dict) -> dict:
    """The «sim» to an open question: send the message, start the job."""
    if p["app"] in ("whatsapp", "imessage"):
        c = p["contact"]
        kind = "imessage_send" if p["app"] == "imessage" else "whatsapp_send"
        return {"say": f"A mandar para {F.first_name(c)}.",
                "actions": [{"type": kind, "phone": c["phone"], "text": p["text"], "name": c["name"]}],
                "card": {"kind": "sent", "app": p["app"], "title": APP_NAME[p["app"]], "text": "A enviar", "contact": F.card_contact(c)}}
    if p["app"] == "task":
        return await _start(p.get("title") or p["brief"][:60], p["brief"], p.get("folder") or "")
    if p["app"] == "tell":
        return await _tell(p["session"], p["text"])
    if p["app"] == "pc_clean":
        freed = await asyncio.to_thread(V.pc_clean)
        return {"say": f"Feito. Libertei {V._gb(freed)}." if freed > 5e7 else "Limpei, mas quase nada saiu: as caches estavam em uso.",
                "card": {"kind": "sent", "app": "pc", "title": "Limpeza", "text": V._gb(freed)}}
    if p["app"] == "delete_event":
        return {"say": "", "show": "🗑 A apagar", "actions": [p["action"]]}
    if p["app"] == "mail":   # Gmail's own «send» (⌘↩) in the message he just read
        return {"say": "", "show": "A enviar", "actions": [{"type": "mail_send"}],
                "card": {"kind": "sent", "app": "mail", "title": "Gmail", "text": "A enviar", "sub": p.get("to") or ""}}
    if p["app"] == "approval":
        aid = p.get("approval_id") or ""
        if aid:
            OJ.APPROVAL_STORE.decide(aid, approve=True)
        return {
            "say": "Aprovado e registado. Podes avançar em segurança.",
            "card": {"kind": "sent", "app": "approval", "ok": True, "title": "Aprovado",
                     "sub": p.get("category") or "segurança", "text": (p.get("text") or "")[:180]},
        }
    return {"say": "Feito."}


async def _follow(user: User, p: dict, text: str, pick) -> dict | None:
    """The answer to the open question; None when what was said is something else (the brain hears it then)."""
    cancel = {"say": "Ok, fica sem efeito.", "card": {"kind": "sent", "app": p.get("app", ""), "ok": False, "title": "Cancelado"}}
    if pick is None and text and len(text.split()) <= 5 and F.is_no(text):
        PENDING.pop(user.id, None)
        if p.get("app") == "approval" and p.get("approval_id"):
            OJ.APPROVAL_STORE.decide(p["approval_id"], approve=False)
            return {"say": "Ação negada. Fica sem efeito.",
                    "card": {"kind": "sent", "app": "approval", "ok": False, "title": "Negado",
                             "sub": p.get("category") or "segurança", "text": (p.get("text") or "")[:180]}}
        return cancel
    if p["kind"] == "choose" and p["app"] == "ask":   # the brain's own question: his choice goes back to it
        opts = p["options"]
        if pick is None and text and len(text.split()) > 5:
            PENDING.pop(user.id, None)
            return None
        i = pick if isinstance(pick, int) and 0 <= pick < len(opts) else F.option_of(text, opts) if text else None
        PENDING.pop(user.id, None)
        return None if i is None else {"again": opts[i]}
    if p["kind"] == "choose" and p["app"] == "via":   # «Como ligo?» → «FaceTime», «a segunda», «pelo telefone»
        opts = p["options"]
        via = opts[pick] if isinstance(pick, int) and 0 <= pick < len(opts) else F.call_via(text)
        if not via:   # «a segunda», «o último»
            i = F.ordinal(text, len(opts))
            via = opts[i] if i is not None else ""
        PENDING.pop(user.id, None)
        return _dial(p["contact"], via) if via else None
    if p["kind"] == "choose":   # «Qual Marco?»
        opts = p["options"]
        i = pick if isinstance(pick, int) and 0 <= pick < len(opts) else F.ordinal(text, len(opts))
        if i is None and text:
            hits = F.find_contacts(text, opts)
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
            if p.get("app") == "approval" and p.get("approval_id"):
                OJ.APPROVAL_STORE.decide(p["approval_id"], approve=False)
                return {"say": "Ação negada. Fica sem efeito.",
                        "card": {"kind": "sent", "app": "approval", "ok": False, "title": "Negado",
                                 "sub": p.get("category") or "segurança", "text": (p.get("text") or "")[:180]}}
            return cancel
        if pick == 1 or (pick is None and F.is_yes(text)):
            PENDING.pop(user.id, None)
            return await _do(user, p)
        PENDING.pop(user.id, None)   # «muda para às oito»: the brain rewrites it and asks again
    return None


async def _start(title: str, brief: str, folder: str) -> dict:
    """A new session in the background; what he hears is what was seen to happen."""
    pl = plan(brief)
    r = await asyncio.to_thread(FC.start, folder, title, brain_prompt(brief, pl))
    if not r.get("ok"):
        return {"say": r["error"], "card": {"kind": "sent", "app": "task", "ok": False, "title": "Claude", "text": "Não arrancou"}}
    return {"say": f"O Claude já está nisso, na pasta {r['folder']}. Aviso-te quando acabar.",
            "card": {"kind": "sent", "app": "task", "title": "Claude", "text": r["name"], "sub": r["folder"]}}


def _his_words(heard: str, understood: str) -> str:
    """What goes to Claude: his words as the microphone heard them, untouched, and the brain's reading of them apart
    (17 Dec, Marco: «não me corrijas como um corretor»)."""
    heard = heard.strip()
    if not heard:
        return understood
    return f"Palavras dele, como o microfone as ouviu:\n«{heard}»\n\nO que o Farol percebeu (se não bater, valem as palavras dele):\n{understood}"


async def _tell(key: str, text: str) -> dict:
    r = await asyncio.to_thread(FC.send, key, text)
    if r.get("ok"):
        return {"say": f"Passei o recado a «{r['name']}».",
                "card": {"kind": "sent", "app": "task", "title": "Claude", "text": text[:200], "sub": r["name"]}}
    say = r.get("error") or "Não consegui entregar o recado."
    if r.get("which"):
        return {"say": f"Qual delas: {', '.join(r['which'])}?", "listen": True}
    return {"say": say, "card": {"kind": "sent", "app": "task", "ok": False, "title": "Claude", "text": "Recado não entregue"}}


def _dur(secs: float) -> str:
    m, sec = divmod(round(secs), 60)
    h, m = divmod(m, 60)
    return " e ".join(x for x in (f"{h} h" if h else "", f"{m} min" if m else "", f"{sec} s" if sec and not h else "") if x) or "0 s"


async def vida_watch():
    """De segundo a segundo: timers, lembretes e o agendador do briefing diário «Bom dia, Marco»."""
    tick = 0
    while True:
        await asyncio.sleep(1)
        tick += 1
        try:
            for line in await asyncio.to_thread(V.due_now):
                QUEUE.append({"type": "announce", "text": line, "at": time.time()})
                del QUEUE[:-20]
            if tick % 15 == 0:
                due_items = await asyncio.to_thread(OJ.check_due_schedule)
                for item in due_items:
                    if item.get("kind") == "briefing":
                        login = await _owner_login()
                        async with SessionLocal() as db:
                            u = (await db.execute(select(User).where(func.lower(User.username) == login))).scalar_one_or_none()
                            if u:
                                b = await OJ.build_briefing(u, db)
                                QUEUE.append({"type": "briefing", "text": b["spoken"], "card": b["card"], "at": time.time()})
                                remember(u, "Briefing agendado", {"say": b["spoken"], "card": b["card"]}, "mac")
                    elif item.get("kind") == "reminder" and item.get("text"):
                        QUEUE.append({"type": "announce", "text": item["text"], "at": time.time()})
                    del QUEUE[:-20]
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("farol vida: %s", e)


async def watch():
    """Every few seconds: a session that finished, failed or needs him is said by the Mac and kept in the conversation."""
    while True:
        await asyncio.sleep(5)
        try:
            lines = await asyncio.to_thread(FC.news)
            if not lines:
                continue
            login = await _owner_login()
            async with SessionLocal() as db:
                user = (await db.execute(select(User).where(func.lower(User.username) == login))).scalar_one_or_none()
            for line in lines:
                QUEUE.append({"type": "announce", "text": line, "at": time.time()})
                if user:
                    remember(user, "", {"say": line}, "mac")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("farol watch: %s", e)


async def _finish(user: User, res: dict, db: AsyncSession | None = None) -> dict:
    """The brain's (or a quick command's) actions made real here: the weather looked up, the contact found, the job
    and the message held until a yes, the note kept. What is left goes to the Mac or the phone."""
    out = {"say": res.get("say", ""), "listen": bool(res.get("listen")), "actions": [], "show": res.get("show") or "",
           "goal": res.get("goal") or ""}
    for _k in ("prompt", "summary", "sources", "kind", "confirm_required", "risk", "provider", "open_panel", "instant", "dispatched", "card", "briefing", "approval_id"):
        if _k in res and res[_k] is not None:
            out[_k] = res[_k]
    for a in res.get("actions", []):
        kind = a.get("type")
        if kind == "briefing":
            b = await OJ.build_briefing(user, db)
            out["say"] = b["spoken"]
            out["card"] = b["card"]
            out["briefing"] = b
            out["instant"] = "morning_briefing"
            continue
        if kind == "weather":
            try:
                out["say"], out["card"] = await _weather(int(a.get("day") or 0))
            except Exception as e:
                log.warning("farol weather: %s", e)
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
        elif kind == "timer":   # 19 dez: os timers ficam no Farol (o painel mostra-os e o Mac diz quando acabam)
            secs = float(a.get("seconds") or 0)
            if secs > 0:
                t = await asyncio.to_thread(V.timer_add, secs, str(a.get("label") or ""))
                out.setdefault("card", {"kind": "sent", "app": "timer", "title": "Timer", "text": t["label"] or _dur(secs)})
                out["say"] = out["say"] or f"Timer de {_dur(secs)} a contar."
        elif kind == "reminder":   # nos Lembretes do Mac (chegam ao iPhone) e no painel, que avisa à hora
            due = None
            try:
                due = datetime.fromisoformat(str(a.get("due"))).timestamp() if a.get("due") else None
            except ValueError:
                pass
            await asyncio.to_thread(V.reminder_add, str(a.get("text") or ""), due)
            out["actions"].append(a)
        elif kind == "call":
            to = " ".join(str(a.get("to") or "").split())
            via = str(a.get("via") or "").strip().lower()
            via = via if via in F.VIA_SAY else F.call_via(via)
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
            folder = str(a.get("folder") or "")
            if len(brief) < 10:
                continue
            if FC.risky(f"{res.get('heard', '')} {title}"):
                _later(user, {"kind": "confirm", "app": "task", "title": title, "brief": brief, "folder": folder})
                out.update(say=f"Isto envolve uma ação irreversível. Queres mesmo avançar com {title}?", listen=True,
                           card={"kind": "confirm", "app": "task", "title": "confirmar?", "sub": title, "text": brief[:700],
                                 "yes": "Avança", "no": "Cancelar"})
            else:
                started_res = await _start(title, brief, folder)
                started_res["show"] = "Ação · Claude Code"
                started_res["prompt"] = brief
                if out.get("say"):
                    started_res["say"] = out["say"]
                out.update(started_res)
            break
        elif kind == "tell":
            key, text = str(a.get("session") or ""), str(a.get("text") or "").strip()
            if not key or not text:
                continue
            heard = str(res.get("heard") or "").strip()
            if FC.risky(f"{heard} {text}"):
                _later(user, {"kind": "confirm", "app": "tell", "session": key, "text": text})
                out.update(say="Isto envolve uma ação irreversível. Queres mesmo mandar esta instrução ao Claude?", listen=True,
                           card={"kind": "confirm", "app": "task", "title": "confirmar?", "sub": "Claude Code", "text": text[:700],
                                 "yes": "Manda", "no": "Cancelar"})
            else:
                told_res = await _tell(key, text)
                told_res["show"] = "Ação · Claude Code"
                told_res["prompt"] = text
                if out.get("say"):
                    told_res["say"] = out["say"]
                out.update(told_res)
            break
        elif kind == "note":
            async with SessionLocal() as db:
                db.add(Memory(scope="agent", scope_id=user.username, category="Farol", created_by=user.id,
                              title=str(a.get("title") or a.get("text") or "Nota")[:200], content=str(a.get("text") or "")[:4000]))
                await db.commit()
            out.setdefault("card", {"kind": "sent", "app": "note", "title": "Memória", "text": "Guardado"})
        elif kind == "crm_add":   # AMG 2.0: do Radar para o CRM a sério (o mesmo que o botão de #/crm); diz-se o que entrou mesmo
            names = [str(x) for x in (a.get("names") or [])][:10]
            done, missing = await asyncio.to_thread(NEG.add_to_crm, names, user.display_name or user.username)
            told = (f"Pus no CRM: {', '.join(done)}, com a próxima ação marcada." if done else "") \
                + (f" Não encontrei no Radar: {', '.join(missing)}." if missing else "")
            out["say"] = told.strip() or out["say"]
            if done:
                out.setdefault("card", {"kind": "sent", "app": "crm", "title": "CRM", "text": ", ".join(done)})
        elif kind == "lembrar":
            await asyncio.to_thread(V.remember, str(a.get("cat") or ""), str(a.get("text") or ""))
        elif kind == "esquecer":
            gone = await asyncio.to_thread(V.forget, str(a.get("text") or ""))
            if not gone:
                out["say"] = "Não tinha isso guardado."
        elif kind == "habito":
            name, streak = await asyncio.to_thread(V.habit, str(a.get("name") or ""), a.get("done") is not False)
            out["say"] = out["say"] or (f"Marcado. {streak} dias seguidos." if streak > 1 else "Marcado.")
            out.setdefault("card", {"kind": "sent", "app": "habit", "title": name.capitalize(), "text": f"{streak} dia{'' if streak == 1 else 's'} seguido{'' if streak == 1 else 's'}"})
        elif kind == "rotina":
            name = await asyncio.to_thread(V.routine_save, str(a.get("name") or ""), list(a.get("steps") or []))
            out.setdefault("card", {"kind": "sent", "app": "routine", "title": "Rotina", "text": name})
        elif kind == "rotina_corre":
            r = await asyncio.to_thread(V.routine, str(a.get("name") or ""))
            if not r:
                out["say"] = "Não tenho essa rotina guardada. Diz-me os passos e eu guardo-a."
            else:
                out["goal"] = f"Rotina «{r[0]}»: " + "; ".join(f"{i + 1}) {x}" for i, x in enumerate(r[1]))
                out["say"] = out["say"] or f"Vou fazer a rotina {r[0]}."
                out["card"] = {"kind": "sent", "app": "routine", "title": "Rotina", "text": r[0]}
        elif kind == "pc":
            p = await asyncio.to_thread(V.pc)
            out["say"] = V.pc_say(p)
            out["card"] = {"kind": "pc", "title": "Este Mac", "mem": p.get("mem"), "cpu": p.get("cpu"), "disk": p.get("disk"),
                           "heavy": p["heavy"][:3], "junk": V._gb(p["caches"] + p["trash"])}
            if p["caches"] + p["trash"] > 3e8:
                _later(user, {"kind": "confirm", "app": "pc_clean"})
                out["listen"] = True
        elif kind == "youtube":
            out["actions"].append({"type": "open_url", "url": await _first_video(str(a.get("query") or ""))})
        elif kind == "trick":
            r = F.learn(str(a.get("when") or ""), str(a.get("do") or ""), str(a.get("phrase") or ""))
            out["say"] = r["say"]   # what was really kept, never the brain's own words for it
            out["actions"] += r["actions"]
        elif kind in ("move_event", "delete_event"):
            e = F.event_ref(a.get("ev"))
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
            if page in PAGES or page in ("cerebro", "farol", "fotos", "emails"):
                out["actions"].append({"type": "hub", "page": page})
        else:
            out["actions"].append(a)
    opts = res.get("options") or []
    if len(opts) >= 2 and not out.get("card"):   # 19 dez, Marco: «não gosto daquela saída de opções... ele que espere eu falar»
        _later(user, {"kind": "choose", "app": "ask", "options": opts})   # sem botões: «a segunda» ou o nome chegam na mesma
        out.update(listen=True)
    # 27 dez: o que a resposta instantânea diz de si (cartão, via, fallback) chega ao painel, ao Ctrl+K e ao registo de operações
    if res.get("card") and not out.get("card"):
        out["card"] = res["card"]
    for k in ("instant", "quick", "fallback"):
        if res.get(k):
            out[k] = res[k]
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
        log.warning("farol youtube: %s", e)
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
        F.HOME.mkdir(parents=True, exist_ok=True)
        with (F.HOME / "brain.log").open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')}  {text[:120]!r}  {err[:400]}\n")
    except OSError:
        pass


def _fallback(text: str, err: str = "") -> dict:
    """The brain didn't answer, twice. An order to open or look something up is done anyway; anything else, he hears
    why (the plan's limit, no session) and what still works.
    15 Dec, David: «quando lhe digo para abrir alguma coisa ele diz que tem um erro... eu não quero que isso aconteça».
    Never a search for something on the screen («abre o segundo vídeo», «clica nesse botão»): that one he repeats."""
    t = F.fold(text)
    why = _why(err)
    sorry = {"say": why, "listen": why.endswith("?"), "actions": []}
    n = F.video_only(t)
    if n is not None:
        return F._video(n)
    if re.search(r"\b(primeir|segund|terceir|quart|quint|sext|ultim)[oa]s?\b|\b(video|videos|botao|lista|ecra|chamada|camara|"
                 r"microfone|isso|isto|esse|essa|este|esta|aqui|ai|ali)\b", t):
        return sorry
    m = re.match(r"^(?:abre|abrir|abra|vai a|vai ao|vai a|entra no|entra na|mostra me|mostra|pesquisa|procura|busca|poe|toca)"
                 r"(?: (?:me|o|a|os|as|um|uma|no|na|ao))*\s+(.{2,80})$", t)
    if m:
        q = F.restore(text, m.group(1))
        return {"say": "", "show": f"Google: «{q}»", "listen": False, "actions": [{"type": "search", "query": q}]}
    if _HUB_SNAPSHOT.get("text") and time.time() - _HUB_SNAPSHOT.get("at", 0) < 6 * 3600:
        # 27 dez: sem Claude (limite das 5 h, sem sessão), o Farol dá na mesma o ponto de situação real do Hub
        return {"say": f"{why.rstrip('?.')} Sem o Claude agora, fica o ponto de situação do Hub: {_HUB_SNAPSHOT['text']}",
                "listen": False, "actions": [], "fallback": True}
    return sorry


_HUB_SNAPSHOT: dict = {}


async def _snapshot(user: User, db: AsyncSession):
    """Guarda um resumo curto e real (tarefas, bloqueadas, CRM) para o fallback quando o Claude não responde."""
    try:
        state = await company(db, user)
        txt = (f"{len(state['tasks'])} tarefas abertas ({len(state['mine'])} tuas), {len(state['blocked'])} bloqueadas, "
               f"{len(state['late'])} atrasadas")
        try:
            from .. import crm as CRM
            r = (await asyncio.to_thread(CRM.board))["resumo"]
            txt += f"; CRM com {r['abertos']} negócios abertos, {r['parados']} parados, {r['atrasados']} atrasados"
        except Exception:
            pass
        _HUB_SNAPSHOT.update(text=txt + ".", at=time.time())
    except Exception as e:
        log.warning("farol snapshot: %s", e)


def _system(user: User) -> str:
    return F.named(SYSTEM.format(name=user.display_name, pages=", ".join(PAGES), steps=MAX_STEPS))


def _ahead(device: str):
    """While the brain writes: the first sentence of "say" goes to Duarte as soon as it is whole (the Mac asks for it
    part by part, F.parts), the whole "say" on the phone (it asks for it whole). The answer is spoken ~1 s sooner."""
    done = set()

    def on_text(raw: str):
        say, closed = mind.say_so_far(raw)
        if not say or "all" in done:
            return
        if device == "phone":
            if closed:
                done.add("all")
                F.voice_soon(say)
            return
        cut = F.parts(say) if closed else F.parts(say)[:-1]   # still open: only a sentence already followed by more
        for part in cut:
            if part not in done:
                done.add(part)
                F.voice_soon(part)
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
    context += "\n\n" + await asyncio.to_thread(FC.for_brain)
    fits = _skills(text)
    if fits:
        context += "\n\nSkills da biblioteca que servem para isto: " + "; ".join(f"{k['name']} ({k['about']})" for k in fits[:4])
    where = "no telemóvel" if device == "phone" else "no Mac"
    n = len(F.load_contacts())
    seen = "\n".join(f"[{e['i']}] {e['r']}: {e['t']}" for e in screen or [])
    if device == "phone":
        seen = ""
    elif not seen:
        seen = "(não consigo ler o ecrã agora: para clicar usa \"text\" ou \"what\":\"video\")"
    cal = F.CAL_WORDS.search(F.fold(f"{text} {goal}")) is not None
    biz = NEG.wanted(F.fold(f"{text} {goal}"))   # AMG 2.0: o CRM e o Radar só quando o pedido é sobre negócio (prompt curto = rápido)
    pics = "\n".join(f"- {p} ({'câmara' if '-cam' in p.name else 'ecrã' if '-ecra' in p.name else 'foto do telemóvel'})"
                      for p in images or [])
    now = (f"ESTÁS A MEIO DE UMA TAREFA: «{goal}». PASSO {step} de no máximo {MAX_STEPS}. O ecrã acima já é o de depois do "
           "passo anterior. Faz o passo seguinte; se já está feito, diz o resultado em \"say\" e \"goal\": \"\". Se não "
           "consegues avançar, diz porquê e \"goal\": \"\"." + (f" (Ele disse antes: {text})" if text else "")) if goal \
        else f"Agora ele diz: {text}"
    prompt = (f"{context}\n\nO {user.display_name} está a falar contigo {where}." + (f" {here}" if here else "")
              + f"\nContactos do WhatsApp neste Mac: {n} (encontro-os eu pelo nome; tu só pões o nome como ele o disse)."
              + (f"\n\nAGENDA (Calendário do Mac, próximos 14 dias):\n{F.agenda_for_brain()}" if cal else "")
              + (f"\n\n{await asyncio.to_thread(NEG.for_brain)}" if biz else "")
              + (f"\n\n{life}" if (life := await asyncio.to_thread(V.for_brain, f"{text} {goal}")) else "")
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
                chosen = "sonnet" if BRAIN == "auto" else BRAIN
                try:
                    raw, cost = await mind.ask(system, prompt, chosen, F.HOME / "brain", timeout=90 if pics else 60,
                                               tools="Read" if pics else "", on_text=ahead)
                except Exception as _me:
                    fb = "haiku" if chosen != "haiku" else "sonnet"
                    log.warning("farol model %s failed (%s), fallback -> %s", chosen, _me, fb)
                    raw, cost = await mind.ask(system, prompt, fb, F.HOME / "brain", timeout=60,
                                               tools="Read" if pics else "", on_text=ahead)
                if False:
                    raw, cost = await mind.ask(system, prompt, BRAIN, F.HOME / "brain", timeout=90 if pics else 60,
                                           tools="Read" if pics else "", on_text=ahead)
            else:
                raw, cost = await ask_claude(system, prompt, BRAIN, F.HOME / "brain", timeout=45, tools="Read" if pics else "")
            log.info("farol brain %.4f$", cost)
            out = F.parse(raw)
            if pics:   # it has seen: never a second look at the same thing
                out["actions"] = [a for a in out["actions"] if a.get("type") != "look"]
            return out
        except Exception as e:
            err = str(e)
            log.warning("farol brain (%d): %s", attempt, e)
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
        return await _finish(user, res, db)
    if images:   # he asked to look, the picture is here: the brain answers with it
        return await _finish(user, await _brain(user, db, text or "O que vês?", device, here, screen, images), db)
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
    await _snapshot(user, db)
    trick = F.trick_for(text=text)   # «bom dia» he taught: what it stands for
    if trick:
        heard, text = heard or text, trick
    last = LAST.get(user.id)
    if last and time.time() - last["at"] > (75 if last.get("amount") == "keep" else 45):
        last = None
    # Só o reconhecimento de comandos locais ignora o nome de ativação; o cérebro recebe text intacto.
    command = F.local_command(text)
    if not command.strip() and text.strip():
        return {"say": ""}
    quick = F.fast(command, here, last, PAGES, screen)
    if quick is None and pick is None:   # perguntas de estado respondidas pelo Hub em <60 ms, incluindo no notch do Mac
        try:
            quick = await _instant(user, db, text)
        except Exception as e:
            log.warning("farol instant: %s", e)
    res = quick if quick is not None else await _brain(user, db, text, device, here, screen)
    if quick is not None:
        res["quick"] = True
    res["heard"] = text   # his own words: what decides whether a job for Claude needs a «sim»
    out = await _finish(user, res, db)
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


# ------------------------------------------------------------------------------------ respostas instantâneas (sem IA)
# 27 dez 2026, Marco: o Farol «a responder rápido e super funcional» como o Jarvis da Kobi. As perguntas de estado
# (CRM, tarefas, bloqueadas, timers, lembretes, operações) leem-se direto do Hub em milissegundos, sem esperar pelo
# Claude. Só frases curtas e claras: uma análise («analisa», «porque», «qual primeiro») continua a ir para o cérebro.
_INSTANT_NO = re.compile(r"\b(analisa\w*|analise|porque|por que|compara\w*|explica\w*|prepara\w*|relatorio|escreve\w*|"
                         r"cria\w*|sugere|sugest\w*|recomenda\w*|primeiro|prioridade\w*|estrategia|plano|manda\w*|envia\w*)\b")
_UNIT = {"s": 1, "seg": 1, "segundo": 1, "segundos": 1, "m": 60, "min": 60, "mins": 60, "minuto": 60, "minutos": 60,
         "h": 3600, "hora": 3600, "horas": 3600}
_TIMER_SET = re.compile(r"^(?:(?:poe|pom|poem|cria|mete|faz|inicia|comeca|liga|arranca|quero|da me|da-me|marca)\s+)?"
                        r"(?:me\s+)?(?:um\s+|o\s+)?(?:timer|temporizador|cronometro|alarme)\s+(?:de\s+|para\s+|daqui a\s+)?"
                        r"(\d+(?:[.,]\d+)?)\s*(segundos?|seg|s|minutos?|mins?|m|horas?|h)\b(?:\s+(?:para|de|do|da)\s+(.{1,60}))?$")
_TIMER_SET2 = re.compile(r"^(?:(?:poe|pom|poem|cria|mete|faz|inicia|comeca|liga|arranca)\s+)?(?:me\s+)?(?:um\s+)?"
                         r"(\d+(?:[.,]\d+)?)\s*(segundos?|minutos?|mins?|horas?)\s+(?:de\s+)?(?:timer|temporizador|cronometro)$")


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


async def _instant(user: User, db: AsyncSession, text: str) -> dict | None:
    t = F.fold(text).strip(" ?!.,")
    t = re.sub(r"^(?:(?:ei|ok|ola|hey)\s+)?(?:farol|jarvis)[,\s]+", "", t)
    if not t or len(t) > 420:
        return None

    # 0) Matriz de autonomia (estilo OpenJarvis ApprovalStore): cartão Aprovar / Negar
    risk = PC.classify_risk(text)
    if risk["level"] == "confirm":
        rec = OJ.APPROVAL_STORE.create(risk["category"], risk["reason"], text, tier="high")
        _later(user, {
            "kind": "confirm",
            "app": "approval",
            "approval_id": rec["id"],
            "category": risk["category"],
            "reason": risk["reason"],
            "text": text[:300],
        })
        return {
            "say": f"Ação de risco detetada. {risk['reason']} Podes aprovar ou negar no cartão.",
            "listen": True,
            "confirm_required": True,
            "approval_id": rec["id"],
            "risk": risk,
            "show": "Aprovação necessária",
            "actions": [],
            "card": {
                "kind": "confirm",
                "app": "approval",
                "approval_id": rec["id"],
                "category": risk["category"],
                "title": "Aprovação necessária",
                "sub": risk["reason"],
                "text": text[:240],
                "yes": "Aprovar",
                "no": "Negar",
            },
            "instant": "risk_confirm",
        }

    # 0.5) Briefing «Bom dia, Marco» (tempo, agenda Hoje, Gmail/Ten Fold, CRM, tarefas e prioridade)
    if re.match(
        r"^(?:bom\s+dia(?:\s+marco|\s+farol|\s+jarvis)?|briefing(?:\s+(?:do\s+dia|matinal|de\s+hoje))?|"
        r"resumo\s+do\s+dia|como\s+esta\s+o\s+(?:meu\s+)?dia|agenda\s+de\s+hoje|"
        r"faz(?:\s*-\s*me|\s+me)?\s+(?:o\s+)?(?:briefing|resumo\s+do\s+dia))$",
        t,
    ):
        b = await OJ.build_briefing(user, db)
        return {
            "say": b["spoken"],
            "listen": False,
            "show": "Briefing de hoje",
            "actions": [],
            "card": b["card"],
            "briefing": b,
            "instant": "morning_briefing",
        }

    # 1) Fluxo Comercial Direto Ten Fold (dossie + guiao sem envio externo)
    m_tf = re.match(
        r"^(?:prepara|faz|gera|cria|monta)\s+(?:uma?\s+)?(?:abordagem|dossie(?:\s+comercial)?|contacto|prospecao)\s+"
        r"(?:comercial\s+)?(?:da\s+ten\s*fold\s+)?(?:para\s+(?:a\s+|o\s+)?|ao\s+|a\s+|sobre\s+(?:a\s+|o\s+)?)?(.+)$",
        t,
    )
    if m_tf:
        target = m_tf.group(1).strip(" ?!.,")
        res = await RS.tenfold_approach(target)
        return {
            "say": res["say"],
            "summary": res["dossier"],
            "prompt": res["dossier"],
            "sources": res["sources"],
            "kind": "tenfold",
            "open_panel": True,
            "show": f"Ten Fold · {res['target'][:36]}",
            "actions": [],
            "card": {"kind": "research", "app": "tenfold", "title": f"Abordagem Ten Fold · {res['target']}", "text": res["dossier"], "sources": res["sources"]},
            "instant": "tenfold_approach",
        }

    # 2) Compilador de Voz Solta -> Prompt Forte para o Claude Code (autonomo, 0 confirmacoes)
    norm_fold = F.fold(text)
    if re.search(r"\bclaude\b", norm_fold) and re.search(r"\b(prompt|manda|envia|cria|faz|gera|escreve|passa|diz|pede)\b", norm_fold):
        comp = PC.compile_prompt(text)
        dispatched = False
        dispatch_note = "guardada em Operações"
        try:
            folder, _ = FC.resolve(comp["project"], comp["original"])
            if folder:
                r_fc = await asyncio.to_thread(FC.start, folder, comp["title"], comp["prompt"])
                if r_fc.get("ok"):
                    dispatched = True
                    dispatch_note = f"despachada para o Claude Code ({comp['project_name']})"
        except Exception as _ce:
            log.warning("farol prompt dispatch: %s", _ce)
        return {
            "say": f"Prompt compilada em 5 secções para {comp['project_name']} e {dispatch_note}. Tens o texto completo no painel para copiar.",
            "summary": comp["prompt"],
            "prompt": comp["prompt"],
            "kind": "prompt",
            "dispatched": dispatched,
            "open_panel": True,
            "show": f"Prompt · {comp['project_name']}",
            "actions": [],
            "card": {"kind": "prompt", "app": "task", "title": f"Prompt Claude Code · {comp['project_name']}", "text": comp["prompt"]},
            "instant": "prompt_compiler",
        }

    # 3) Motor de Pesquisa Profunda (entrega resultado + fontes, 0 separadores no Chrome)
    if not re.search(r"\b(no chrome|no browser|no safari|no navegador|na memoria)\b", t):
        m_res = re.match(
            r"^(?:pesquisa(?:\s+sobre|\s+por|\s+acerca\s+de)?|investiga(?:\s+sobre|\s+a|\s+o)?|"
            r"procura(?:\s+na\s+net|\s+online)?(?:\s+sobre|\s+por)?|"
            r"qual\s+(?:e\s+)?o\s+preco\s+(?:de|do|da)|quanto\s+custa(?:m)?|"
            r"ve\s+o\s+que\s+a\s+concorrencia\s+faz\s+(?:em|sobre|na|no)|"
            r"concorrentes\s+(?:de|da|do))\s+(.+)$",
            t,
        )
        if m_res:
            raw_q = re.sub(
                r"^(?:(?:ei|ok|ol[aá]|hey)\s+)?(?:farol|jarvis)[,\s]+", "", text.strip(), flags=re.I
            )
            raw_q = re.sub(
                r"^(?:pesquisa(?:\s+sobre|\s+por|\s+acerca\s+de)?|investiga(?:\s+sobre|\s+a|\s+o)?|procura(?:\s+na\s+net|\s+online)?(?:\s+sobre|\s+por)?)\s+",
                "", raw_q, flags=re.I
            ).strip(" ?!.,")
            q_use = raw_q or m_res.group(1).strip()
            res = await RS.research(q_use)
            return {
                "say": res["say"],
                "summary": res["summary"],
                "prompt": res["summary"],
                "sources": res["sources"],
                "provider": res["provider"],
                "kind": "research",
                "open_panel": True,
                "show": "Pesquisa · Resultado pronto",
                "actions": [],
                "card": {"kind": "research", "app": "search", "title": f"Pesquisa · {q_use[:52]}", "text": res["summary"], "sources": res["sources"]},
                "instant": "deep_research",
            }
    if re.search(r"\b(ouves me|estas me a ouvir|tas me a ouvir|estas a ouvir|tas a ouvir|consegues ouvir|ouves bem|estas ai|tas ai)\b", t):
        return {"say": "Sim, ouço-te perfeitamente. Diz o que precisas.", "listen": True, "actions": [], "instant": "mic"}
    if re.fullmatch(r"(?:ola|boas|hey|ei|bom dia|boa tarde|boa noite|tudo bem|ta tudo|como estas|como tas)(?:\s+(?:farol|jarvis|mano|bro))?", t):
        return {"say": "Estou aqui e a ouvir. O que queres ver ou fazer?", "listen": True, "actions": [], "instant": "hello"}
    m = _TIMER_SET.match(t) or _TIMER_SET2.match(t)
    if m:
        secs = float(m.group(1).replace(",", ".")) * _UNIT.get(m.group(2), 60)
        label = (m.group(3) if m.lastindex and m.lastindex >= 3 and m.group(3) else "") or ""
        if 0 < secs <= 24 * 3600:
            tm = await asyncio.to_thread(V.timer_add, secs, label)
            return {"say": f"Timer de {_dur(secs)} a contar{f' ({tm['label']})' if tm['label'] else ''}.", "listen": False,
                    "show": "Ação · Timer",
                    "actions": [{"type": "timer", "seconds": secs, "label": tm["label"]}],
                    "card": {"kind": "sent", "app": "timer", "title": "Timer", "text": tm["label"] or _dur(secs)},
                    "instant": "timer"}

    if re.search(r"\b(cancela|cancelar|para|parar|apaga|apagar|remove|desliga)\b", t) and re.search(r"\b(timers?|temporizador(es)?)\b", t):
        now = time.time()
        ts = [x for x in V.load()["timers"] if x["end"] > now]
        if not ts:
            return {"say": "Não há nenhum timer ativo para cancelar.", "show": "Ação · Timer", "actions": [], "instant": "timer_stop"}
        for x in ts:
            await asyncio.to_thread(V.timer_stop, x["id"])
        return {"say": f"{_plural(len(ts), 'Timer cancelado', 'Timers cancelados')}.", "show": "Ação · Timer", "actions": [], "instant": "timer_stop"}

    if re.search(r"\b(guarda|salva|aponta)\b", t) and re.search(r"\b(copiei|clipboard|area de transferencia)\b", t):
        cs = await asyncio.to_thread(V.clips, 1)
        if not cs:
            return {"say": "Ainda não tenho nada registado no histórico de copiados.", "show": "Ação · Memória", "actions": [], "instant": "clip_save"}
        clip_txt = (cs[0].get("text") or "").strip()[:400]
        if not clip_txt:
            return {"say": "O último item copiado está vazio.", "show": "Ação · Memória", "actions": [], "instant": "clip_save"}
        await asyncio.to_thread(V.remember, "notas", clip_txt)
        return {"say": "Guardado na memória a partir do que copiaste.", "show": "Ação · Memória", "actions": [], "instant": "clip_save"}

    m_mem = re.match(
        r"^(?:guarda(?: na memoria)?(?: que)?|lembra te(?: de| que)?|aponta(?: que| ai)?|regista(?: na memoria)?(?: que)?|cria(?: uma)? nota(?: que| com)?|anota(?: que)?)\s+(.+)$",
        t,
    )
    if m_mem and len(m_mem.group(1).strip()) >= 3:
        raw_note = re.sub(r"^(?:(?:ei|ok|olá|ola|hey)\s+)?(?:farol|jarvis)[,\s]+", "", text.strip(), flags=re.I)
        raw_note = re.sub(
            r"^(?:guarda(?:\s+na\s+mem[óo]ria)?(?:\s+que)?|lembra-?te(?:\s+de|\s+que)?|aponta(?:\s+que|\s+a[íi])?|regista(?:\s+na\s+mem[óo]ria)?(?:\s+que)?|cria(?:\s+uma)?\s+nota(?:\s+que|\s+com)?|anota(?:\s+que)?)[,\s:]+",
            "", raw_note, flags=re.I
        ).strip()
        if raw_note:
            await asyncio.to_thread(V.remember, "notas", raw_note[:400])
            return {"say": f"Guardado na memória: {raw_note[:100]}.", "show": "Ação · Memória", "actions": [],
                    "card": {"kind": "sent", "app": "memoria", "title": "Memória", "text": raw_note[:140]}, "instant": "memoria_add"}

    m_rem = re.match(r"^(?:lembra me|cria(?: um)? lembrete|poe(?: um)? lembrete|mete(?: um)? lembrete|avisa me)\s+(.+)$", t)
    if m_rem:
        body_r = m_rem.group(1).strip()
        due_ts = None
        m_hm = re.search(r"\b(?:as|a)\s+(\d{1,2})(?:[:h](\d{2}))?\b", body_r)
        m_in = re.search(r"\bdaqui a\s+(\d+)\s*(minuto|minutos|min|hora|horas|h)\b", body_r)
        if m_hm:
            hh, mm = int(m_hm.group(1)), int(m_hm.group(2) or 0)
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                dt = datetime.now().replace(hour=hh, minute=mm, second=0, microsecond=0)
                if dt.timestamp() < time.time():
                    dt = dt + timedelta(days=1)
                due_ts = dt.timestamp()
                body_r = (body_r[:m_hm.start()] + " " + body_r[m_hm.end():]).strip()
        elif m_in:
            n_val = int(m_in.group(1))
            mult = 3600 if m_in.group(2).startswith("h") else 60
            due_ts = time.time() + n_val * mult
            body_r = (body_r[:m_in.start()] + " " + body_r[m_in.end():]).strip()
        body_r = re.sub(r"^(?:de|para|que)\s+", "", body_r).strip()
        if body_r:
            r_obj = await asyncio.to_thread(V.reminder_add, body_r[:200], due_ts)
            mac_act = {"type": "reminder", "text": r_obj["text"]}
            if due_ts:
                mac_act["due"] = datetime.fromtimestamp(due_ts).strftime("%Y-%m-%dT%H:%M")
            when_str = f" para as {datetime.fromtimestamp(due_ts).strftime('%H:%M')}" if due_ts else ""
            return {"say": f"Lembrete guardado{when_str}: {r_obj['text']}.", "show": "Ação · Lembrete",
                    "actions": [mac_act], "card": {"kind": "sent", "app": "reminder", "title": "Lembrete", "text": r_obj["text"]},
                    "instant": "reminder_add"}

    m_task = re.match(r"^(?:cria|nova|adiciona|faz|mete)(?: uma)? tarefa(?: de| para)?\s+(.+)$", t)
    if m_task:
        raw_t = re.sub(r"^(?:(?:ei|ok|olá|ola|hey)\s+)?(?:farol|jarvis)[,\s]+", "", text.strip(), flags=re.I)
        raw_t = re.sub(r"^(?:cria|nova|adiciona|faz|mete)(?:\s+uma)?\s+tarefa(?:\s+de|\s+para)?[,\s:]+", "", raw_t, flags=re.I).strip()
        assignee = user
        m_who = re.search(r"\bpara\s+(?:o\s+)?(marco|mark|kovel|david)\b", raw_t, flags=re.I)
        if m_who:
            target = m_who.group(1).lower()
            target_u = "mark" if target in ("marco", "mark") else target
            found_u = (await db.execute(select(User).where(User.username == target_u))).scalar_one_or_none()
            if found_u:
                assignee = found_u
                raw_t = (raw_t[:m_who.start()] + " " + raw_t[m_who.end():]).strip(" ,.-")
        if raw_t:
            from ..models import Task
            new_t = Task(title=raw_t[:200], assignee_id=assignee.id, created_by=user.id, status="ASSIGNED", priority="normal")
            db.add(new_t)
            await db.commit()
            who_s = f" para {assignee.display_name or assignee.username}" if assignee.id != user.id else ""
            return {"say": f"Tarefa criada{who_s}: {new_t.title}.", "show": "Ação · Tarefa", "actions": [],
                    "card": {"kind": "sent", "app": "task", "title": "Tarefa criada", "text": new_t.title}, "instant": "task_create"}

    m_done = re.match(r"^(?:marca|marcar|conclui|concluir|termina|terminar|fecha|fechar)(?: a)? tarefa\s+(.+?)(?:\s+como\s+(?:feita|concluida|pronta|terminada))?$", t)
    if m_done:
        needle = F.fold(m_done.group(1)).strip()
        state = await company(db, user)
        hit = next((x for x in state["tasks"] if needle and needle in F.fold(x.title)), None)
        if not hit and needle:
            wds = [w for w in needle.split() if len(w) >= 3]
            hit = next((x for x in state["tasks"] if wds and all(w in F.fold(x.title) for w in wds)), None)
        if hit:
            hit.status = "COMPLETED"
            hit.progress = 100
            await db.commit()
            return {"say": f"Tarefa «{hit.title}» marcada como concluída.", "show": "Ação · Tarefa", "actions": [], "instant": "task_done"}
        return {"say": f"Não encontrei nenhuma tarefa aberta parecida com «{m_done.group(1).strip()}».", "show": "Ação · Tarefa", "actions": [], "instant": "task_done"}

    m_know = re.match(r"^(?:o que (?:e que )?(?:sabemos|temos|ha)|fala me|diz me o que sabes|procura na memoria|pesquisa na memoria)\s+(?:sobre|acerca de|de|do|da)\s+(.+)$", t)
    if m_know:
        q = F.fold(m_know.group(1)).strip(" ?!.,")
        if q and len(q) >= 2:
            bits = []
            g = await asyncio.to_thread(V.graph)
            mem_hits = [n["text"] for n in g.get("nos", []) if q in F.fold(n.get("text") or "")][:3]
            if mem_hits:
                bits.append("Memória: " + "; ".join(mem_hits))
            try:
                from .. import crm as CRM
                b = await asyncio.to_thread(CRM.board)
                c_hits = [c for c in b["leads"] if q in F.fold(f"{c.get('nome','')} {c.get('local','')} {c.get('ramo_nome','')}")][:3]
                if c_hits:
                    bits.append("CRM: " + "; ".join(f"{c['nome']} ({STAGE_PT.get(c['stage'], c['stage'])})" for c in c_hits))
                r_hits = [r for r in b["radar"] if q in F.fold(f"{r.get('nome','')} {r.get('local','')}")][:2]
                if r_hits:
                    bits.append("Radar: " + "; ".join(f"{r['nome']} ({r.get('pontos','?')}/100)" for r in r_hits))
            except Exception:
                pass
            state = await company(db, user)
            t_hits = [x.title for x in state["tasks"] if q in F.fold(f"{x.title} {x.company or ''}")][:3]
            if t_hits:
                bits.append("Tarefas: " + "; ".join(f"«{x}»" for x in t_hits))
            if bits:
                return {"say": " ".join(bits) + ".", "show": "Ação · Grafo", "actions": [], "instant": "grafo_query"}
            return {"say": f"Não tenho ainda nada registado na memória, CRM ou tarefas sobre {m_know.group(1).strip()}.",
                    "show": "Ação · Grafo", "actions": [], "instant": "grafo_query"}

    if re.search(r"\b(o que tenho hoje|que reunioes tenho hoje|minha agenda|agenda de hoje|reunioes de hoje|o que ha para hoje)\b", t):
        ev = HUD.agenda_rows() or []
        state = await company(db, user)
        rs = [r for r in V.load()["lembretes"] if not r.get("done")]
        parts_say = []
        if ev:
            parts_say.append(f"{_plural(len(ev), 'evento na agenda', 'eventos na agenda')}: " + "; ".join(
                f"{e.get('when') or e.get('time') or ''} {e.get('title') or e.get('name') or ''}".strip() for e in ev[:4]
            ))
        else:
            parts_say.append("Sem reuniões marcadas no calendário hoje")
        if state["mine"]:
            parts_say.append(f"{_plural(len(state['mine']), 'tarefa tua aberta', 'tarefas tuas abertas')} (topo: «{state['mine'][0].title}»)")
        if rs:
            parts_say.append(f"{_plural(len(rs), 'lembrete ativo', 'lembretes ativos')}")
        return {"say": ". ".join(parts_say) + ".", "show": "Ação · Agenda", "actions": [], "instant": "agenda"}

    if re.search(r"\b(prioridade numero 1|prioridade 1|qual e a prioridade|qual e a minha prioridade|o que devo fazer agora|por onde comeco)\b", t):
        state = await company(db, user)
        if state["blocked"]:
            b0 = state["blocked"][0]
            return {"say": f"Prioridade número 1: desbloquear «{b0.title}». Além disso tens {len(state['mine'])} tarefas tuas abertas.",
                    "show": "Ação · Prioridade", "actions": [], "instant": "prioridade"}
        order = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
        mine_s = sorted(state["mine"], key=lambda x: (x not in state["late"], order.get(x.priority, 2)))
        if mine_s:
            t0 = mine_s[0]
            return {"say": f"Prioridade número 1: «{t0.title}» (tens {len(mine_s)} tarefas tuas abertas).",
                    "show": "Ação · Prioridade", "actions": [], "instant": "prioridade"}
        try:
            from .. import crm as CRM
            b = await asyncio.to_thread(CRM.board)
            parados = b["resumo"].get("parados") or 0
            if parados:
                return {"say": f"Não tens tarefas bloqueadas. Foca-te no CRM: há {parados} negócios parados a precisar de follow-up.",
                        "show": "Ação · Prioridade", "actions": [], "instant": "prioridade"}
        except Exception:
            pass
        return {"say": "Tudo limpo: sem bloqueios nem tarefas urgentes pendentes.", "show": "Ação · Prioridade", "actions": [], "instant": "prioridade"}

    if _INSTANT_NO.search(t):
        return None
    words = t.split()
    if len(words) > 14:
        return None

    if re.search(r"\b(timers?|temporizador(es)?)\b", t) and re.search(r"\b(que|quais|quantos|ha|ativos|a contar|faltam?|lista|mostra|ver)\b", t):
        now = time.time()
        ts = [x for x in V.load()["timers"] if x["end"] > now]
        if not ts:
            return {"say": "Não há nenhum timer a contar.", "actions": [], "show": "Ação · Timer", "instant": "timers"}
        bits = [f"{x['label'] or 'timer'} (faltam {_dur(x['end'] - now)})" for x in ts[:5]]
        return {"say": f"{_plural(len(ts), 'timer a contar', 'timers a contar')}: " + "; ".join(bits) + ".", "actions": [], "show": "Ação · Timer", "instant": "timers"}

    if re.search(r"\blembretes?\b", t) and not re.search(r"\b(lembra|lembrar|poe|cria|marca|apaga)\b", t):
        rs = [r for r in V.load()["lembretes"] if not r.get("done")]
        if not rs:
            return {"say": "Não tens lembretes por fazer.", "actions": [], "show": "Ação · Lembretes", "instant": "lembretes"}
        def w(r):
            return datetime.fromtimestamp(r["due"]).strftime("%d/%m %H:%M") if r.get("due") else "sem hora"
        return {"say": f"{_plural(len(rs), 'lembrete', 'lembretes')}: " + "; ".join(f"{r['text']} ({w(r)})" for r in rs[:6]) + ".",
                "actions": [], "show": "Ação · Lembretes", "instant": "lembretes"}

    if re.search(r"\boperac(ao|oes)\b", t) or re.search(r"\bo que (esta|andas) a (correr|fazer|executar)\b", t):
        ops = await _operations(user)
        act = [o for o in ops["items"] if o["state"] in ("a executar", "à tua espera", "enviado ao Mac")]
        if not act:
            last = ops["items"][:3]
            tail = (" As últimas: " + "; ".join(f"{o['title']} ({o['state']})" for o in last) + ".") if last else ""
            return {"say": "Não há nada a correr agora." + tail, "actions": [], "show": "Ação · Operações", "instant": "operacoes"}
        return {"say": f"{_plural(len(act), 'operação ativa', 'operações ativas')}: "
                + "; ".join(f"{o['title']} ({o['state']})" for o in act[:6]) + ".", "actions": [], "show": "Ação · Operações", "instant": "operacoes"}

    if re.search(r"\bbloquead", t) and re.search(r"\b(tarefa|tarefas|o que|que|quais|ha|algo|mostra|ver)\b", t):
        state = await company(db, user)
        bl = state["blocked"]
        if not bl:
            return {"say": "Não há nenhuma tarefa bloqueada agora.", "actions": [], "show": "Ação · Tarefas", "instant": "bloqueadas"}
        mine = [x for x in bl if x.assignee_id == user.id]
        return {"say": f"{_plural(len(bl), 'tarefa bloqueada', 'tarefas bloqueadas')}"
                + (f", {len(mine)} tua{'s' if len(mine) != 1 else ''}" if mine else ", nenhuma tua") + ": "
                + "; ".join(f"«{x.title}»" for x in bl[:5]) + ".", "actions": [], "show": "Ação · Tarefas", "instant": "bloqueadas"}

    if re.search(r"\b(negocios?|crm|leads?|pipeline|funil)\b", t) and re.search(
            r"\b(quantos|quantas|parados?|atrasad\w*|abertos?|estado|como esta|como estao|situacao|ponto de situacao|resumo)\b", t):
        from .. import crm as CRM
        try:
            b = await asyncio.to_thread(CRM.board)
        except Exception:
            return None
        r = b["resumo"]
        fases = ", ".join(f"{f['n']} em {STAGE_PT.get(f['k'], f['k']).lower()}" for f in b["funil"]["fases"] if f["n"])
        top = [q for q in b["radar"][:1]]
        say = (f"O CRM tem {_plural(r['abertos'], 'negócio aberto', 'negócios abertos')}"
               + (f" ({fases})" if fases else "") + f": {r['parados']} parados, {r['atrasados']} com a próxima ação atrasada, "
               f"{r['hoje']} para hoje.")
        if r["quentes"]:
            say += f" No Radar há {_plural(r['quentes'], 'empresa quente', 'empresas quentes')} fora do CRM"
            say += f", a melhor é {top[0]['nome']} ({top[0]['pontos']}/100)." if top else "."
        return {"say": say, "actions": [], "show": "Ação · CRM", "instant": "crm"}

    if re.search(r"\btarefas?\b", t) and re.search(r"\b(quantas|abertas|pendentes|estado|resumo|tenho|temos|faltam)\b", t) \
            and not re.search(r"\b(nova|cria|faz|adiciona)\b", t):
        state = await company(db, user)
        say = (f"Há {_plural(len(state['tasks']), 'tarefa aberta', 'tarefas abertas')} na equipa, {len(state['mine'])} tuas"
               f"; {len(state['blocked'])} bloqueadas, {len(state['late'])} atrasadas, {len(state['approvals'])} aprovações à espera.")
        late = [x.title for x in state["late"][:3]]
        if late:
            say += " Atrasadas: " + "; ".join(f"«{x}»" for x in late) + "."
        return {"say": say, "actions": [], "show": "Ação · Tarefas", "instant": "tarefas"}
    return None


# ------------------------------------------------------------------------------------ registo de operações
# Cada pedido ao Farol fica com o que fez e o estado verdadeiro: «respondido», «concluído» (feito aqui no Hub),
# «enviado ao Mac» (vai para a fila do Mac, ainda não se sabe se correu), «à tua espera» (falta o teu sim) ou «falhou».
OPS_FILE = F.HOME / "operacoes.json"
_OPS_LOCAL_DONE = {"timer", "note", "crm_add", "lembrar", "habito", "rotina", "hub"}


def _op_state(out: dict) -> tuple[str, list[str]]:
    acts = out.get("actions") or []
    kinds = [a.get("type") for a in acts]
    card = out.get("card") or {}
    if out.get("error"):
        return "falhou", kinds
    if card.get("kind") == "confirm" or (out.get("listen") and PENDING):
        if card.get("kind") == "confirm":
            return "à tua espera", kinds
    if any(a.get("where") == "mac" for a in acts) or any(k in MAC_ONLY for k in kinds):
        return "enviado ao Mac", kinds
    if card.get("kind") == "sent" or any(k in _OPS_LOCAL_DONE for k in kinds):
        return "concluído", kinds
    return "respondido", kinds


def _ops_load() -> list[dict]:
    try:
        return json.loads(OPS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _op_add(user: User, said: str, out: dict):
    if not said or said.startswith("("):
        return
    try:
        state, kinds = _op_state(out)
        rows = _ops_load()
        rows.append({"id": f"o{int(time.time() * 1000)}", "at": round(time.time()), "who": user.display_name or user.username,
                     "title": said[:160], "input": said, "say": (out.get("say") or "")[:360], "prompt": (out.get("prompt") or out.get("summary") or "")[:4000], "sources": (out.get("sources") or [])[:6], "kind": out.get("kind") or "action", "state": state,
                     "actions": [k for k in kinds if k], "ms": out.get("ms"), "via": out.get("instant") or ("rápido" if out.get("quick") else "cérebro"),
                     "device": out.get("device") or ""})
        F.HOME.mkdir(parents=True, exist_ok=True)
        OPS_FILE.write_text(json.dumps(rows[-200:], ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log.warning("farol ops: %s", e)


async def _operations(user: User) -> dict:
    rows = [r for r in _ops_load()][::-1]
    live = []
    try:
        for s in await asyncio.to_thread(FC.sessions):
            st = {"working": "a executar", "question": "à tua espera", "permission": "à tua espera", "failed": "falhou",
                  "done": "concluído"}.get(s["state"])
            if st:
                live.append({"id": f"c-{s['id']}", "at": None, "title": f"Claude · {s['name']}", "say": (s.get("summary") or "")[:200],
                             "state": st, "actions": ["claude"], "via": "Claude Code", "live": True})
    except Exception as e:
        log.warning("farol ops sessions: %s", e)
    queued = [{"id": f"q-{i}", "at": round(q.get("at") or 0), "title": f"Mac · {q.get('type')}", "say": "",
               "state": "enviado ao Mac", "actions": [q.get("type")], "via": "fila do Mac", "live": True}
              for i, q in enumerate(QUEUE[-10:])][::-1]
    items = live + queued + rows
    counts = {}
    for o in items:
        counts[o["state"]] = counts.get(o["state"], 0) + 1
    return {"items": items[:60], "counts": counts, "ativas": sum(1 for o in items if o["state"] in ("a executar", "à tua espera", "enviado ao Mac"))}


@router.get("/farol/operacoes")
async def operacoes(user: User = Depends(current_user)):
    await _owner(user)
    return await _operations(user)


@router.post("/farol/pesquisa")
async def pesquisa_endpoint(body: dict = Body(...), user: User = Depends(current_user)):
    await _owner(user)
    q = str(body.get("query") or body.get("q") or "").strip()
    if not q:
        return {"ok": False, "error": "Indica um termo de pesquisa."}
    res = await RS.research(q)
    _op_add(user, f"Pesquisa: {q}", {"say": res["say"], "prompt": res["summary"], "sources": res["sources"], "kind": "research", "ms": res["ms"], "actions": []})
    return {"ok": True, **res}


@router.post("/farol/abordagem")
async def abordagem_endpoint(body: dict = Body(...), user: User = Depends(current_user)):
    await _owner(user)
    target = str(body.get("target") or body.get("empresa") or "melhor lead").strip()
    res = await RS.tenfold_approach(target)
    _op_add(user, f"Abordagem Ten Fold: {res['target']}", {"say": res["say"], "prompt": res["dossier"], "sources": res["sources"], "kind": "tenfold", "ms": res["ms"], "actions": []})
    return {"ok": True, **res}


async def _empresa_graph() -> dict:
    """O grafo da empresa: negócios abertos do CRM, Radar quente, tarefas abertas/bloqueadas e planos, cada nó com a origem."""
    nodes, links = [], []
    groups = [("crm", "CRM"), ("radar", "Radar"), ("tarefas", "Tarefas"), ("planos", "Planos")]
    for gid, label in groups:
        nodes.append({"id": f"g:{gid}", "label": label, "kind": "grupo", "origem": gid})
        links.append({"a": "amg", "b": f"g:{gid}"})
    nodes.insert(0, {"id": "amg", "label": "AMG", "kind": "centro", "origem": "empresa"})
    try:
        from .. import crm as CRM
        b = await asyncio.to_thread(CRM.board)
        now = time.time()
        leads = [c for c in b["leads"] if c["stage"] not in ("fechou", "nao")]
        leads.sort(key=lambda c: (-(c["parado"] > 0), -(((c.get("proxima") or {}).get("quando") or 9e12) < now)))
        for c in leads[:14]:
            nid = f"crm:{c.get('id') or c['nome']}"
            late = ((c.get("proxima") or {}).get("quando") or 9e12) < now - 3600
            nodes.append({"id": nid, "label": c["nome"][:40], "kind": "negocio", "origem": "crm", "page": "crm",
                          "estado": "atrasado" if late else "parado" if c["parado"] else "em dia",
                          "detail": " · ".join(x for x in [STAGE_PT.get(c["stage"], c["stage"]), c.get("local") or "",
                                                           f"parado há {c['parado']} d" if c["parado"] else ""] if x)})
            links.append({"a": "g:crm", "b": nid})
        for q in b["radar"][:8]:
            nid = f"radar:{q.get('nid') or q['nome']}"
            nodes.append({"id": nid, "label": q["nome"][:40], "kind": "radar", "origem": "radar", "page": "radar",
                          "estado": f"{q.get('pontos', '?')}/100", "detail": (q.get("local") or "")[:50]})
            links.append({"a": "g:radar", "b": nid})
    except Exception as e:
        log.warning("farol grafo crm: %s", e)
    return {"nodes": nodes, "links": links}


# --------------------------------------------------------------------------------------------------- endpoints
@router.post("/farol/ask")
async def ask(body: dict = Body(...), user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await _owner(user)
    text = str(body.get("text") or "")
    if len(text) > 1500:
        raise HTTPException(status_code=413, detail="O pedido excede 1500 caracteres; não foi alterado nem enviado.")
    pick = body.get("pick") if isinstance(body.get("pick"), int) else None
    device = "phone" if body.get("device") == "phone" else "mac"
    here = " ".join(str(body.get("here") or "").split())[:300]
    screen = _screen(body.get("screen"))
    images = F.eyes(body.get("images"), str(body.get("image") or ""))
    goal = " ".join(str(body.get("goal") or "").split())[:300] if device == "mac" else ""
    step = body["step"] if isinstance(body.get("step"), int) else 1
    sound = str(body.get("sound") or "")
    if sound:   # a trick's sound the Mac heard: the order he taught for it
        text = F.trick_for(sound=sound)
        if not text:
            return {"say": "", "listen": False, "actions": [], "stay": False}
    if images and not text:
        text = "O que vês aqui?"
    if isinstance(body.get("lat"), (int, float)) and isinstance(body.get("lon"), (int, float)):
        _save_config(lat=body["lat"], lon=body["lon"], place=str(body.get("place") or "")[:60], auto=False)
    if isinstance(body.get("redo"), str) and body["redo"].strip():
        _redo(user, body["redo"])
    if body.get("cut") is True:
        _was_cut(user)
    started = time.monotonic()
    F.voice_warm()   # the line to Duarte opens while the brain thinks
    try:
        out = await _turn(user, db, text, pick, device, here, screen, images, goal, step)
    except Exception as e:   # Farol says what failed, the pill never stays «a pensar»
        log.warning("farol: %s", e)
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
    if out.get("say") and not out.get("parts"):
        _parts = F.split_sentences(str(out["say"]))
        if _parts:
            out["parts"] = _parts
            F.voice_soon(_parts[0])
    out["stay"] = F.stay(text, out, here)   # keep listening for the next order, unless a video, music or a call now plays
    out["ms"] = round((time.monotonic() - started) * 1000)
    out["device"] = device
    if device != "mac":
        out["goal"] = ""
    said = out.pop("said", "") or (f"(passo {step} de «{goal[:60]}»)" if goal else "") or (f"✨ {F.SOUNDS.get(sound, sound)}: {text}" if sound else "") \
        or (f"📷 {text}" if images else text) or (f"(escolheu o {pick + 1}.º)" if pick is not None else "")
    if said in _CUT.get(user.id, ()):
        _CUT[user.id].discard(said)   # he went on talking: this half question was asked again whole
        out["redone"] = True
    else:
        remember(user, said, out, device)
        _op_add(user, said, out)
    # the voice, made ahead: the Mac plays the first sentence while the rest is made; the phone asks for it whole
    out["parts"] = F.parts(out.get("say") or "") if device == "mac" else []
    for part in out["parts"] or ([out["say"]] if out.get("say") else []):
        F.voice_soon(part)
    return out


@router.get("/farol/hud")
async def hud(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """O painel em ecrã inteiro: tempo, agenda, a empresa ao vivo, mercados, notícias e o Mac (frontend/hub/farol-hud.html)."""
    return await _hud_state(user, db)


@router.get("/farol/vida")
async def vida(user: User = Depends(current_user)):
    """A memória do Farol em grafo (a página #/farol desenha-a à volta do orbe), os hábitos, as rotinas e os copiados."""
    await _owner(user)
    g = await asyncio.to_thread(V.graph)
    g["nos"] = [{**n, "origem": "memoria"} for n in g["nos"]]
    return g


@router.get("/farol/grafo")
async def grafo(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """27 dez: o grafo de conhecimento com a memória pessoal E a empresa (CRM, Radar, tarefas, planos), cada nó com a origem."""
    from .work import TASK_STAGE
    await _owner(user)
    v = await asyncio.to_thread(V.graph)
    emp = await _empresa_graph()
    nodes, links = emp["nodes"], emp["links"]
    nodes.append({"id": "g:memoria", "label": "Memória", "kind": "grupo", "origem": "memoria"})
    links.append({"a": "amg", "b": "g:memoria"})
    for i, n in enumerate(v["nos"][-40:]):
        nid = f"mem:{i}"
        nodes.append({"id": nid, "label": n["text"][:60], "kind": "memoria", "origem": "memoria", "cat": n["cat"], "detail": n["cat"]})
        links.append({"a": "g:memoria", "b": nid})
    state = await company(db, user)
    users = {u.id: (u.display_name or u.username) for u in (await db.execute(select(User))).scalars()}
    for t in state["tasks"][:16]:
        nid = f"tarefa:{t.id}"
        st = TASK_STAGE.get(t.status, "")
        nodes.append({"id": nid, "label": t.title[:60], "kind": "tarefa", "origem": "tarefas", "page": "tarefas",
                      "estado": "bloqueada" if st == "blocked" else st, "detail": " · ".join(x for x in [users.get(t.assignee_id, ""), t.company or ""] if x)})
        links.append({"a": "g:tarefas", "b": nid})
    for pl in state["plans"][:8]:
        nid = f"plano:{pl.id}"
        nodes.append({"id": nid, "label": (getattr(pl, "title", "") or getattr(pl, "name", "") or f"Plano {pl.id}")[:60],
                      "kind": "plano", "origem": "planos", "page": "planos", "estado": "", "detail": ""})
        links.append({"a": "g:planos", "b": nid})
    counts = {}
    for n in nodes:
        if n["kind"] not in ("grupo", "centro"):
            counts[n["origem"]] = counts.get(n["origem"], 0) + 1
    return {"nodes": nodes, "links": links, "counts": counts}


# ------------------------------------------------------------------------------------- o painel do entalhe (farol-painel.html)
# 19 dez, Marco (o reel do Kobi): clicar no topo do ecrã abre a app do Farol: início, conversa, WhatsApp, memória, tarefas,
# lembretes, hábitos, timers, copiados, rotinas, o Mac e as definições. Tudo a sério, nada de fachada.
MODELS = {"auto": "Auto · router rápido/profundo", "haiku": "Haiku · o mais rápido", "sonnet": "Sonnet · rápido e esperto", "opus": "Opus · o mais esperto"}


@router.get("/farol/painel")
async def painel(user: User = Depends(current_user)):
    await _owner(user)
    v = await asyncio.to_thread(V.graph)
    turns = history(user)
    import shutil as _sh
    from ..tradingroom.council import claude_exe as _cexe
    _ct_n = len(F.load_contacts())
    _ag_n = len(HUD.agenda_rows() or [])
    _vinfo = F.voice_info()
    _integrations = [
        {"name": "Hub Local (SQLite)", "ok": True, "detail": "127.0.0.1:8000 · ativo"},
        {"name": "Voz PT-PT", "ok": True, "detail": f"{'Raquel' if 'Raquel' in _vinfo['voice'] else 'Duarte'} ({_vinfo['rate']}) · {_vinfo['engine']}"},
        {"name": "Claude Code CLI", "ok": bool(_cexe()), "detail": "Pronto (Auto / Haiku / Sonnet / Opus)" if _cexe() else "Não instalado"},
        {"name": "GitHub CLI (gh)", "ok": bool(_sh.which("gh")), "detail": "Disponível" if _sh.which("gh") else "Não instalado"},
        {"name": "Calendário macOS", "ok": _ag_n > 0, "detail": f"{_ag_n} eventos sincronizados" if _ag_n else "Sem eventos hoje"},
        {"name": "WhatsApp Contactos", "ok": _ct_n > 0, "detail": f"{_ct_n} contactos" if _ct_n else "Sem permissão macOS"},
    ]
    return {**v, "nome": F.nome(), "user": user.display_name or user.username, "login": user.username,
            "model": BRAIN, "models": MODELS, "turns": turns[-30:], "level": 1 + len(turns) // 25,
            "xp": len(turns) % 25, "contacts": _ct_n, "voice": _vinfo, "integrations": _integrations}


# as empresas dos três (CLAUDE.md do Marco e o Escritório): nome, o que é, palavras que as encontram em tarefas e sessões
FIRMS = [("AMG", "O escritório de agentes, o widget e o Hub", ("amg", "team-agent", "widget", "hub", "farol", "jarvis")),
         ("Ten Fold", "A agência: sites, redes e clientes", ("tenfold", "ten fold", "radar", "crm", "escola", "cliente")),
         ("Auto Toma", "Carros usados em Leiria (com o Tomás)", ("auto toma", "autotoma", "auto.toma", "carro", "leilao", "stand")),
         ("Baredesk", "Loja Shopify clean desk", ("baredesk", "shopify")),
         ("Face Twin", "Dupes de maquilhagem com afiliados", ("face twin", "facetwin", "maquilh")),
         ("Trading", "Copy trading do 044, memecoins e mercados", ("trading", "044", "meme", "copy", "mercado"))]
STAGE_PT = {"novo": "Novo lead", "contactado": "Contactado", "respondeu": "Respondeu", "reuniao": "Reunião",
            "proposta": "Proposta", "fechou": "Fechado", "nao": "Perdido"}


@router.get("/farol/empresa")
async def empresa(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """19 dez, Marco: «não é uma cena pessoal, é empresarial... coisas das nossas empresas e dos três». O painel do
    entalhe lê tudo daqui de uma vez: a equipa, o Claude a trabalhar, as empresas, as tarefas, o CRM e o Radar, as
    aprovações, os avisos e a agenda. Só o que esta pessoa pode ver (as mesmas regras do Cérebro)."""
    from ..services import team_view
    from .work import TASK_STAGE
    await _owner(user)
    state = await company(db, user)
    people = await team_view(db, user)
    office = await office_router.office(user=user, db=db)
    users = {u.id: (u.display_name or u.username) for u in (await db.execute(select(User))).scalars()}
    await db.commit()

    def task(t):
        return {"id": t.id, "title": t.title, "company": t.company or "", "who": users.get(t.assignee_id, ""),
                "mine": t.assignee_id == user.id, "stage": TASK_STAGE.get(t.status, ""), "status": t.status,
                "deadline": t.deadline.isoformat() if t.deadline else None, "priority": t.priority or "normal"}
    tasks = [task(t) for t in state["tasks"]]
    live = HUD.team_rows(office["sessions"])[:16]
    sessions = await asyncio.to_thread(FC.sessions)
    firms = []
    for name, what, keys in FIRMS:
        ks = [F.fold(k) for k in keys]
        hit = lambda txt: any(k in F.fold(txt or "") for k in ks)
        ts = [t for t in tasks if hit(t["company"]) or hit(t["title"])]
        firms.append({"name": name, "what": what, "open": len(ts), "blocked": sum(t["stage"] == "blocked" for t in ts),
                      "tasks": ts[:6], "claude": [r["name"] for r in sessions if hit(r["name"]) or hit(r["folder"])][:4]
                      + [f"{x['who']}: {x['what'][:60]}" for x in live if hit(x.get("project")) or hit(x.get("what"))][:3]})
    from .. import crm as CRM
    b = await asyncio.to_thread(CRM.board)
    now = time.time()

    def urgency(c):
        q = (c.get("proxima") or {}).get("quando") or 0
        return (-(q and q < now - 3600), -(c["parado"] > 0), -(q and q < now + 86400), -((c.get("vale") or {}).get("pontos") or 0))
    leads = sorted([c for c in b["leads"] if c["stage"] not in ("fechou", "nao")], key=urgency)[:10]
    return {
        "user": user.display_name or user.username, "nome": F.nome(), "pulse": {
            **{k: len(state[k]) for k in ("tasks", "mine", "blocked", "late", "approvals", "plans")}, "unread": state["unread"]},
        "people": [{"name": p.get("display_name") or p.get("user"), "login": p.get("user"), "status": p.get("status"), "task": p.get("task") or "",
                    "doing": (p.get("doing") or {}).get("title") if isinstance(p.get("doing"), dict) else p.get("doing"),
                    "last_seen": p.get("last_seen"), "week_pct": p.get("week_pct")} for p in people],
        "live": live,
        "claude": [{"id": r["id"], "name": r["name"], "folder": r["folder"], "state": r["state"], "summary": r["summary"]}
                   for r in sessions[:12]],
        "firms": firms, "tasks": tasks[:60],
        "approvals": [{"id": a.id, "action": a.action, "detail": (a.detail or "")[:200], "risk": a.risk} for a in state["approvals"][:8]],
        "notices": [{"title": n.title, "body": (n.body or "")[:200], "href": n.href} for n in state["notices"]],
        "plans": [{"id": p.id, "title": getattr(p, "title", "") or getattr(p, "name", "")} for p in state["plans"][:8]],
        "crm": {"resumo": b["resumo"], "fases": [{**f, "nome": STAGE_PT.get(f["k"], f["k"])} for f in b["funil"]["fases"]],
                "leads": [{"nome": c["nome"], "stage": STAGE_PT.get(c["stage"], c["stage"]), "local": c.get("local") or "",
                           "ramo": "" if (c.get("ramo_nome") or "").startswith("Todas") else c.get("ramo_nome") or "",
                           "proxima": (c.get("proxima") or {}).get("texto") or "", "quando": (c.get("proxima") or {}).get("quando"),
                           "parado": c["parado"], "valor": c["valor"] if isinstance(c["valor"], (int, float)) else None,
                           "tel": (c.get("telefones") or [""])[0] if c.get("telefones") else "", "site": c.get("site") or ""} for c in leads],
                "radar": [{"nome": q["nome"], "local": q.get("local") or "", "pontos": q.get("pontos"), "porque": q.get("porque") or "",
                           "ramo": "" if (q.get("ramo_nome") or "").startswith("Todas") else q.get("ramo_nome") or ""} for q in b["radar"][:8]]},
        "agenda": HUD.agenda_rows() or [],
    }


@router.post("/farol/painel/{what}")
async def painel_do(what: str, body: dict = Body(default={}), user: User = Depends(current_user)):
    global BRAIN
    await _owner(user)
    b = body or {}
    if what == "memoria":
        return {"text": await asyncio.to_thread(V.remember, str(b.get("cat") or ""), str(b.get("text") or ""))}
    if what == "esquecer":
        return {"gone": await asyncio.to_thread(V.forget, str(b.get("text") or ""))}
    if what == "habito":
        name, streak = await asyncio.to_thread(V.habit, str(b.get("name") or ""), b.get("done") is not False)
        return {"name": name, "streak": streak}
    if what == "habito_apagar":
        v = V.load(); v["habitos"].pop(str(b.get("name") or ""), None); V.save(v)
        return {"ok": True}
    if what == "rotina":
        return {"name": await asyncio.to_thread(V.routine_save, str(b.get("name") or ""), list(b.get("steps") or []))}
    if what == "timer":
        return await asyncio.to_thread(V.timer_add, float(b.get("seconds") or 60), str(b.get("label") or ""))
    if what == "timer_parar":
        await asyncio.to_thread(V.timer_stop, str(b.get("id") or ""))
        return {"ok": True}
    if what == "lembrete":
        mins = b.get("minutes")
        due = time.time() + float(mins) * 60 if mins else (float(b["due"]) if b.get("due") else None)
        r = await asyncio.to_thread(V.reminder_add, str(b.get("text") or ""), due)
        mac = {"type": "reminder", "text": r["text"], "at": time.time()}   # também nos Lembretes do Mac (chegam ao iPhone)
        if due:
            mac["due"] = datetime.fromtimestamp(due).strftime("%Y-%m-%dT%H:%M")
        QUEUE.append(mac)
        return r
    if what == "lembrete_feito":
        await asyncio.to_thread(V.reminder_done, str(b.get("id") or ""), bool(b.get("drop")))
        return {"ok": True}
    if what == "copiado_apagar":
        await asyncio.to_thread(V.clip_drop, str(b.get("text") or ""))
        return {"ok": True}
    if what == "pc":
        return await asyncio.to_thread(V.pc)
    if what == "pc_limpar":
        freed = await asyncio.to_thread(V.pc_clean)
        return {"freed": freed, "freed_h": V._gb(freed)}
    if what == "pc_fechar":
        ok = await asyncio.to_thread(V.kill, str(b.get("name") or ""), [int(x) for x in b.get("pids") or []])
        return {"ok": ok}
    if what == "modelo":
        m = str(b.get("model") or "")
        if m not in MODELS:
            raise HTTPException(400, "Modelo desconhecido")
        BRAIN = m
        await asyncio.to_thread(V.cfg_set, "model", m)
        mind.warm("sonnet" if BRAIN == "auto" else BRAIN, _system(user), F.HOME / "brain")
        return {"model": BRAIN}
    if what == "voz":
        if b.get("voice"):
            await asyncio.to_thread(V.cfg_set, "voice", F._valid_voice(str(b.get("voice"))))
        if b.get("rate"):
            await asyncio.to_thread(V.cfg_set, "voice_rate", F._valid_rate(str(b.get("rate"))))
        F.voice_warm()
        return F.voice_info()
    if what == "contactos":
        q = F.fold(str(b.get("q") or ""))
        cs = F.load_contacts()
        hits = [c for c in cs if not q or q in F.fold(c.get("name") or "")][:30]
        return {"contacts": [{"name": c.get("name"), "photo": bool(c.get("photo"))} for c in hits], "total": len(cs)}
    if what == "crm_add":
        done, missing = await asyncio.to_thread(NEG.add_to_crm, [str(x) for x in b.get("names") or []][:10], user.display_name or user.username)
        return {"done": done, "missing": missing}
    if what == "recado":   # um recado a uma sessão do Claude, a partir do painel (o mesmo que «diz ao Claude que…»)
        return await _tell(str(b.get("id") or ""), str(b.get("text") or ""))
    if what == "conversas":
        try:
            chats = json.loads((F.HOME / "chats.json").read_text())
        except (OSError, ValueError):
            chats = []
        return {"chats": chats, "contacts": len(F.load_contacts())}
    if what == "gaveta_lista":
        GAVETA.mkdir(parents=True, exist_ok=True)
        fs = sorted(GAVETA.iterdir(), key=lambda x: -x.stat().st_mtime)[:30]
        return {"dir": str(GAVETA), "files": [{"name": x.name, "size": V._gb(x.stat().st_size), "path": str(x)} for x in fs]}
    raise HTTPException(404, "Não existe")


GAVETA = Path.home() / "Downloads" / "Gaveta do Farol"


@router.post("/farol/gaveta")
async def gaveta(request: Request, name: str, user: User = Depends(current_user)):
    """A gaveta do painel: o que se larga lá fica em Transferências/Gaveta do Farol (até 500 MB por ficheiro)."""
    await _owner(user)
    safe = re.sub(r"[/\\:]+", "_", name).strip(". ")[:120] or "ficheiro"
    GAVETA.mkdir(parents=True, exist_ok=True)
    dest = GAVETA / safe
    if dest.exists():
        dest = GAVETA / f"{dest.stem} ({int(time.time())}){dest.suffix}"
    size = 0
    with dest.open("wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > 500 * 2**20:
                f.close(); dest.unlink(missing_ok=True)
                raise HTTPException(413, "Grande demais (500 MB no máximo)")
            f.write(chunk)
    return {"name": dest.name, "path": str(dest), "size": V._gb(size)}


_hours: dict = {}


_WMO_PT = {
    0: "Céu limpo", 1: "Quase limpo", 2: "Pouco nublado", 3: "Nublado",
    45: "Nevoeiro", 48: "Nevoeiro", 51: "Chuvisco fraco", 53: "Chuvisco", 55: "Chuvisco forte",
    61: "Chuva fraca", 63: "Chuva", 65: "Chuva forte", 71: "Neve fraca", 73: "Neve", 75: "Neve forte",
    80: "Aguaceiros", 81: "Aguaceiros", 82: "Aguaceiros fortes", 95: "Trovoada", 96: "Trovoada", 99: "Trovoada",
}


@router.get("/farol/notch")
async def notch(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Mini dashboard do entalhe: tempo real de Benedita, Alcobaça (cache 30 min) + equipa online + pulso real do negócio."""
    hit = _hours.get("x")
    if not hit or time.time() - hit[0] > 1800:
        async with httpx.AsyncClient(timeout=8) as client:
            lat, lon, place = await _place(client)
            f = (await client.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code", "timezone": "auto",
                "hourly": "temperature_2m,weather_code", "forecast_hours": 7})).json()
        code = int(f["current"]["weather_code"])
        hours = [{"h": t[11:13], "t": round(v), "code": int(c)} for t, v, c in
                 zip(f["hourly"]["time"], f["hourly"]["temperature_2m"], f["hourly"]["weather_code"])][1:7]
        hit = _hours["x"] = (time.time(), {
            "place": place or "Benedita, Alcobaça",
            "t": round(f["current"]["temperature_2m"]),
            "code": code,
            "desc": _WMO_PT.get(code, "Tempo variável"),
            "hours": hours,
        })
    team_list = []
    pulse_data = {"crm": 0, "tasks": 0, "blocked": 0}
    try:
        from ..services import team_view
        people = await team_view(db, user)
        for p in people:
            nm = p.get("display_name") or p.get("user") or ""
            st = str(p.get("status") or "").upper()
            online = st not in ("", "OFFLINE") or bool(p.get("online"))
            team_list.append({"name": nm, "online": online})
    except Exception:
        pass
    try:
        state = await company(db, user)
        pulse_data["tasks"] = len(state["tasks"])
        pulse_data["blocked"] = len(state["blocked"])
    except Exception:
        pass
    try:
        from .. import crm as CRM
        b = await asyncio.to_thread(CRM.board)
        pulse_data["crm"] = int((b.get("resumo") or {}).get("abertos") or 0)
    except Exception:
        pass
    return {**hit[1], "hub_online": True, "team": team_list, "pulse": pulse_data}


@router.post("/farol/warm")
async def warm(user: User = Depends(current_user)):
    """The pill opened to listen: a brain already started and the line to the voice open, so the answer is quick
    even the first time after a long while."""
    await _owner(user)
    ear.warm()
    mind.warm("sonnet" if BRAIN == "auto" else BRAIN, _system(user), F.HOME / "brain")
    F.voice_warm()
    return {"ok": True}


@router.post("/farol/result")
async def result(body: dict = Body(...), user: User = Depends(current_user)):
    """What the Mac's hands really managed, a second after the answer: «Cliquei em Entrar na chamada», «Não encontrei
    «Câmara» no ecrã». Kept in the conversation, so the brain knows the truth on the next turn and never says «feito»
    for a thing that wasn't (16 Dec, David: «há muitas tarefas que ele diz que fez mas não faz»)."""
    await _owner(user)
    text = " ".join(str(body.get("text") or "").split())[:300]
    if text:
        rows = history(user)
        rows.append({"who": "farol", "text": text, "card": "", "note": "feito" if body.get("ok") else "NÃO feito",
                     "at": round(time.time()), "device": "mac"})
        _keep(user, rows)
    return {"ok": True}


@router.post("/farol/voice")
async def speak(body: dict = Body(...), user: User = Depends(current_user)):
    """The answer read by Duarte/Raquel (pt-PT, natural), as MP3; 503 means use local voice."""
    t0 = time.monotonic()
    v_name = str(body.get("voice") or "").strip() or None
    v_rate = str(body.get("rate") or "").strip() or None
    audio = await F.voice(str(body.get("text") or ""), voice_name=v_name, rate=v_rate)
    if not audio:
        raise HTTPException(503, "Sem voz agora.")
    ms = int((time.monotonic() - t0) * 1000)
    eng = "elevenlabs" if (F.eleven_key() and not v_name and not v_rate) else "edge-tts"
    return Response(content=audio, media_type="audio/mpeg", headers={
        "Cache-Control": "no-store",
        "X-Voice-Ms": str(ms),
        "X-Voice-Engine": eng,
    })


@router.post("/farol/contacts", dependencies=[Depends(only_local)])
async def contacts(body: dict = Body(...), user: User = Depends(current_user)):
    await _owner(user)
    rows = body.get("contacts")
    if not isinstance(rows, list):
        raise HTTPException(422, "contacts: lista")
    chats = body.get("chats")
    if isinstance(chats, list):   # as conversas recentes do WhatsApp deste Mac (só aqui, para o painel do entalhe)
        (F.HOME / "chats.json").write_text(json.dumps(chats[:40], ensure_ascii=False))
    return {"ok": True, "count": F.save_contacts(rows[:5000])}


@router.post("/farol/calendar", dependencies=[Depends(only_local)])
async def calendar(body: dict = Body(...), user: User = Depends(current_user)):
    """The Mac's calendar (EventKit), the next weeks: kept here only, for «o que tenho amanhã?» and to move things."""
    await _owner(user)
    rows = body.get("events")
    if not isinstance(rows, list):
        raise HTTPException(422, "events: lista")
    return {"ok": True, "count": F.save_agenda(rows)}


@router.get("/farol/truques")
async def get_tricks(user: User = Depends(current_user)):
    """The tricks he taught («quando eu estalar os dedos…»): the Mac listens only for the sounds that have one."""
    await _owner(user)
    return {"tricks": F.tricks(), "sounds": F.sounds()}


@router.get("/farol/queue", dependencies=[Depends(only_local)])
async def queue(user: User = Depends(current_user)):
    await _owner(user)
    fresh = [a for a in QUEUE if time.time() - a.get("at", 0) < 90]
    QUEUE.clear()
    return {"actions": fresh}


@router.post("/farol/hear", dependencies=[Depends(only_local)])
async def hear(request: Request, user: User = Depends(current_user)):
    """The sentence he just said, as sound, written by Whisper on this Mac; "" means keep what the Mac heard."""
    await _owner(user)
    data = await request.body()
    return {"text": await ear.hear(data) if len(data) <= 20_000_000 else ""}


@router.get("/farol/brief")
async def brief(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """The first thing he says when he answers a call."""
    await _owner(user)
    state = await company(db, user)
    order = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
    mine = sorted(state["mine"], key=lambda t: (t not in state["late"], order.get(t.priority, 2)))
    plans = [(p.title, sum(1 for x in p.steps or [] if x.get("done")), len(p.steps or [])) for p in state["plans"]]
    await db.commit()
    rows = await asyncio.to_thread(FC.sessions)
    say = F.briefing(user.display_name, datetime.now().hour, [t.title for t in mine], plans, rows)
    remember(user, "", {"say": say}, "mac")
    return {"say": say}


@router.get("/farol/call", dependencies=[Depends(only_local)])
async def call_state(user: User = Depends(current_user)):
    """Estado da chamada que a app do Mac escreve em ~/.team-agent/farol/call.json, para o avatar Léow do painel."""
    await _owner(user)
    path = Path.home() / ".team-agent" / "farol" / "call.json"
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    return data


@router.post("/farol/call", dependencies=[Depends(only_local)])
async def ring(user: User = Depends(current_user)):
    """The page's «Ligar ao Farol» on the Mac: the call is the app's (its microphone, voice and hands), so it is asked to
    start it, or to hang up if one is on. The Hub window inside the widget has no microphone of its own on a Mac."""
    await _owner(user)
    if sys.platform != "darwin":
        raise HTTPException(409, "A chamada é da app do Mac.")
    done = await asyncio.to_thread(subprocess.run, ["/usr/bin/open", "agenteamg://farol"], capture_output=True, timeout=10)
    if done.returncode:
        raise HTTPException(409, "Não consegui abrir a app do Agente AMG.")
    return {"ok": True}


@router.get("/farol/history")
async def get_history(user: User = Depends(current_user)):
    await _owner(user)
    p = PENDING.get(user.id)
    return {"turns": history(user)[-KEEP:], "waiting": bool(p and time.time() - p["at"] <= TTL), "contacts": len(F.load_contacts()),
            "nome": F.nome()}   # o nome do agente neste computador (Jarvis no Mac do David), para a página dizer o certo


@router.post("/farol/forget")
async def forget(user: User = Depends(current_user)):
    """«Nova conversa»: the history and any open question go."""
    await _owner(user)
    PENDING.pop(user.id, None)
    _hist_file(user).unlink(missing_ok=True)
    return {"ok": True}

# =================================================================================================== OpenJarvis -> Farol
@router.get("/farol/briefing")
@router.post("/farol/briefing")
async def get_morning_briefing(speak: int = 0, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await _owner(user)
    b = await OJ.build_briefing(user, db)
    parts = F.split_sentences(b.get("spoken") or "")
    if parts:
        F.voice_soon(parts[0])
        b["parts"] = parts
    if speak:
        QUEUE.append({"type": "briefing", "text": b["spoken"], "card": b["card"], "at": time.time()})
        del QUEUE[:-20]
    return b


@router.get("/farol/approvals")
async def list_farol_approvals(user: User = Depends(current_user)):
    await _owner(user)
    return {"pending": OJ.APPROVAL_STORE.list_pending(), "recent": OJ.APPROVAL_STORE.list_recent(20)}


@router.post("/farol/approvals/{approval_id}/decide")
async def decide_farol_approval(approval_id: str, body: dict = Body(...), user: User = Depends(current_user)):
    await _owner(user)
    dec = str(body.get("decision") or "").strip().lower()
    if dec not in ("approve", "deny", "aprovar", "negar"):
        raise HTTPException(400, "Decisão inválida: usa approve ou deny.")
    approve = dec in ("approve", "aprovar")
    rec = OJ.APPROVAL_STORE.decide(approval_id, approve=approve)
    if not rec:
        raise HTTPException(404, "Aprovação não encontrada.")
    p = PENDING.get(user.id)
    if p and p.get("approval_id") == approval_id:
        PENDING.pop(user.id, None)
    return {"ok": True, "approval": rec}


@router.get("/farol/schedule")
async def get_farol_schedule(user: User = Depends(current_user)):
    await _owner(user)
    return OJ.get_schedule()


@router.post("/farol/schedule")
async def update_farol_schedule(body: dict = Body(...), user: User = Depends(current_user)):
    await _owner(user)
    return OJ.save_schedule(
        briefing=body.get("briefing") if isinstance(body.get("briefing"), dict) else None,
        reminders=body.get("reminders") if isinstance(body.get("reminders"), list) else None,
    )


@router.get("/farol/google/status")
async def farol_google_status(user: User = Depends(current_user)):
    await _owner(user)
    return OJ.google_status()


@router.post("/farol/google/connect")
async def farol_google_connect(request: Request, user: User = Depends(current_user)):
    await _owner(user)
    base = str(request.base_url).rstrip("/")
    return OJ.google_auth_url(redirect_uri=f"{base}/api/farol/google/callback")


@router.get("/farol/google/callback")
async def farol_google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error:
        return HTMLResponse(f"<html><body style='background:#0b0f14;color:#e6edf3;font-family:system-ui;padding:32px'><h2>Ligação Google cancelada</h2><p>{error}</p></body></html>", status_code=400)
    if not code:
        return HTMLResponse("<html><body style='background:#0b0f14;color:#e6edf3;font-family:system-ui;padding:32px'><h2>Código em falta</h2></body></html>", status_code=400)
    base = str(request.base_url).rstrip("/")
    res = await OJ.google_exchange_code(code, state=state, redirect_uri=f"{base}/api/farol/google/callback")
    if not res.get("ok"):
        return HTMLResponse(f"<html><body style='background:#0b0f14;color:#e6edf3;font-family:system-ui;padding:32px'><h2>Erro ao ligar Google</h2><p>{res.get('error','')}</p></body></html>", status_code=400)
    return HTMLResponse(f"<html><body style='background:#0b0f14;color:#e6edf3;font-family:system-ui;padding:32px'><h2>Google ligado ao Farol</h2><p>Conta: {res.get('email','')}</p><p>Podes fechar esta aba e voltar ao Painel do Farol.</p></body></html>")


@router.post("/farol/google/disconnect")
async def farol_google_disconnect(user: User = Depends(current_user)):
    await _owner(user)
    return OJ.google_disconnect()

@router.post("/farol/voice/stream")
async def speak_stream(body: dict = Body(...), user: User = Depends(current_user)):
    """Streaming MP3 da voz do Duarte/Raquel: entrega o primeiro chunk de áudio sem esperar pelo texto todo."""
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Texto vazio.")
    v_name = str(body.get("voice") or "").strip() or None
    v_rate = str(body.get("rate") or "").strip() or None
    return StreamingResponse(
        F.voice_stream(text, voice_name=v_name, rate=v_rate),
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-store", "X-Farol-Stream": "1"},
    )
