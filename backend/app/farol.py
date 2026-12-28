"""Farol: the personal agent behind one button (14 Dec, David: «um botão que nós apertamos e falamos com o Farol... uma
inteligência artificial esperta... se houver alguma dúvida ela que fale comigo... que eu possa mandá-lo fazer qualquer
tarefa, responder aos e-mails, fazer um site»).

This module is the part that needs no web server: what is said is cleaned, the quick commands are understood without any
AI (music, volume, the hour, the weather), the WhatsApp contacts are found by name, and the brain's JSON is read. The
router (routers/farol.py) asks the brain (Claude Sonnet) the rest and keeps the conversation; the Mac app
(mac/farol.swift) listens, shows the pill at the top of the screen, speaks and does what is asked; the phone does the
same on the Hub's page #/farol.

The contacts come from WhatsApp on this Mac (the app reads its database and sends the list here). They stay in
~/.team-agent/farol on this computer: never in the database, never in the sync, never sent to an AI.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import time
import unicodedata
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

HOME = Path.home() / ".team-agent" / "farol"
CONTACTS = HOME / "contacts.json"
PHOTOS = HOME / "photos"
CONFIG = HOME / "config.json"
VOICES = HOME / "voz"   # the spoken answers, cached by text (the same «Estou a ouvir» is not fetched twice)

def nome() -> str:
    """O nome do agente neste computador (19 dez, David: «eu quero o meu Jarvis... só os melhoramentos»): config.json
    «nome» (o mesmo que a app do Mac lê em mac/farol.swift, AgentName); sem ele, Farol."""
    try:
        n = str(json.loads(CONFIG.read_text(encoding="utf-8")).get("nome") or "").strip()
    except (OSError, ValueError, AttributeError):
        n = ""
    return n[:20] or "Farol"


def named(text: str) -> str:
    """Um texto escrito para o Farol com o nome deste computador (o robô-farol passa a ser só o assistente)."""
    n = nome()
    return text if n == "Farol" else text.replace("o robô-farol", "o assistente").replace("Farol", n)


# 14 Dec, David: «um homem, voz suave, calma, como um agente profissional, um bom português de Portugal», not the Mac's
# robotic Joana. Duarte is Microsoft's neural pt-PT man (the same edge-tts voices as the carousels' voice-overs,
# library/skills/instagram-carousel/scripts/voice); a little slower and lower than his default reads calm.
# 16 Dec, David found -6%/-3Hz still «muito a NPC», not professional enough; of six samples he picked this deeper one.
# 17 Dec, Marco: the lowered pitch sounded like a robot. Natural now; ~/.team-agent/farol/config.json may name another
# voice ("voice": "en-US-AndrewMultilingualNeural").
VOICE, VOICE_RATE, VOICE_PITCH = "pt-PT-DuarteNeural", "+10%", "+0Hz"
PT_VOICES = [
    {"id": "pt-PT-DuarteNeural", "name": "Duarte", "desc": "Masculina PT-PT · natural e direta"},
    {"id": "pt-PT-RaquelNeural", "name": "Raquel", "desc": "Feminina PT-PT · clara e expressiva"},
]
VOICE_RATES = [
    {"id": "+0%", "label": "Calma"},
    {"id": "+10%", "label": "Natural"},
    {"id": "+15%", "label": "Rápida"},
]


def _valid_voice(name: str | None) -> str:
    n = str(name or "").strip()
    return n if re.fullmatch(r"[a-z]{2}-[A-Z]{2}-\w+Neural", n) else VOICE


def _valid_rate(rate: str | None) -> str:
    r = str(rate or "").strip()
    return r if re.fullmatch(r"[+-](?:[0-9]|1[0-9]|2[0-5])%", r) else VOICE_RATE


def _cfg_val(key: str) -> str:
    for path, nested in ((HOME / "vida.json", "cfg"), (CONFIG, None)):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            if nested:
                d = d.get(nested) or {}
            v = str(d.get(key) or "").strip()
            if v:
                return v
        except (OSError, ValueError, AttributeError):
            pass
    return ""


def chosen_voice() -> str:
    return _valid_voice(_cfg_val("voice"))


def chosen_rate() -> str:
    return _valid_rate(_cfg_val("voice_rate"))


def voice_info() -> dict:
    return {
        "voice": chosen_voice(),
        "rate": chosen_rate(),
        "engine": "elevenlabs" if eleven_key() else "edge-tts",
        "voices": PT_VOICES,
        "rates": VOICE_RATES,
    }


def fold(text: str) -> str:
    """Lower case, no accents, no punctuation: «Próxima música!» and «proxima musica» are the same order."""
    t = unicodedata.normalize("NFKD", (text or "").lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9%:]+", " ", t).split())


WAKE = re.compile(r"^\s*(?:(?:ok|ei|hey|hei|ola|olá)\s*,?\s*)?(?:far[oó]l|farou|farole)\b[\s,.!?:;-]*", re.I)


def clean(text: str) -> str:
    """Modo de voz cru: a transcrição segue exatamente como chegou."""
    return text or ""


def local_command(text: str) -> str:
    """Cópia usada apenas para reconhecer comandos locais rápidos; nunca substitui a transcrição."""
    return WAKE.sub("", text or "", count=1)


# ---------------------------------------------------------------------------------------------- yes, no and «o terceiro»
YES = re.compile(r"^(sim|si|s|manda|mande|envia|envie|pode|podes|claro|ok|okay|esta bem|ta bem|bora|vai|yes|yeah|yep|sure|"
                 r"arranca|arranque|confirmo|confirma|isso|exato|exatamente|certo|faz|faz isso|avanca|go|perfeito|bom)\b")
NO = re.compile(r"^(nao|cancela|cancelar|esquece|deixa|deixa estar|nope|no|nem pensar|para tudo|nada)\b")
ORDINALS = (("primeir", 0), ("1", 0), ("um", 0), ("uma", 0), ("first", 0), ("segund", 1), ("2", 1), ("dois", 1),
            ("duas", 1), ("second", 1), ("terceir", 2), ("3", 2), ("tres", 2), ("third", 2), ("quart", 3), ("4", 3),
            ("quatro", 3), ("quint", 4), ("5", 4), ("cinco", 4), ("sext", 5), ("6", 5), ("seis", 5), ("ultim", -1),
            ("last", -1))


CHANGE = re.compile(r"\b(mas|antes|muda|troca|altera|em vez|corrige|acrescenta|tira)\b")


def is_yes(text: str) -> bool:
    """A short yes. «Faz antes às oito» is a change, not a yes: it goes back to the brain."""
    t = fold(text)
    return len(t.split()) <= 5 and not CHANGE.search(t) and not NO.search(t) and bool(YES.search(t))


def is_no(text: str) -> bool:
    t = fold(text)
    return len(t.split()) <= 4 and not CHANGE.search(t) and bool(NO.search(t))


def ordinal(text: str, n: int) -> int | None:
    """«esse terceiro aí», «o 2», «o último» → its place in a list of n; None if no place was said."""
    for word in fold(text).split():
        for stem, i in ORDINALS:
            if word == stem or (len(stem) > 3 and word.startswith(stem)):
                i = n - 1 if i < 0 else i
                return i if 0 <= i < n else None
    return None


# ------------------------------------------------------------------------------------------------ the quick commands
def _music(cmd: str, say: str = "") -> dict:
    return {"say": say, "actions": [{"type": "music", "cmd": cmd}]}


FAST = (
    (re.compile(r"\b(proxima|seguinte|outra)( musica| faixa| cancao)?$|^(passa|salta|muda)( a| esta| de)?( musica| faixa)?( a frente)?$|"
                r"^next( song| track)?$|^skip( this| song)?$"), lambda m, t: _music("next")),
    (re.compile(r"\b(musica|faixa) anterior$|^anterior$|^(volta|poe) (a )?(musica )?(atras|anterior)$|^previous( song| track)?$"),
     lambda m, t: _music("previous")),
    (re.compile(r"^(pausa|pausa a musica|para a musica|pausar|pause|stop|cala a musica)$"), lambda m, t: _music("pause")),
    (re.compile(r"^(continua|retoma|play|toca|poe musica|resume)( a musica)?$"), lambda m, t: _music("play")),
    (re.compile(r"(que|qual) (musica|cancao) (e esta|e essa|esta a tocar|ta a tocar)|o que (e que )?esta a tocar|what song"),
     lambda m, t: _music("now")),
    (re.compile(r"^(volume|poe o volume|mete o volume)( a| no| para| em)? (\d{1,3})( %| por cento)?$"),
     lambda m, t: {"say": "", "actions": [{"type": "volume", "level": max(0, min(100, int(m.group(3))))}]}),
    (re.compile(r"^(sobe|aumenta|mais alto|levanta)( o)?( volume| som)?( um pouco| mais)?$|^(volume|som) mais alto$"),
     lambda m, t: {"say": "", "actions": [{"type": "volume", "delta": 15}]}),
    (re.compile(r"^(baixa|desce|diminui|mais baixo)( o)?( volume| som)?( um pouco| mais)?$|^(volume|som) mais baixo$"),
     lambda m, t: {"say": "", "actions": [{"type": "volume", "delta": -15}]}),
    (re.compile(r"^(silencio|silencia(r)?( o som)?|mute|sem som|tira o som|desliga o som)$"),
     lambda m, t: {"say": "Som silenciado.", "show": "Ação · Mac", "actions": [{"type": "volume", "level": 0}]}),
    (re.compile(r"^(tira|faz|fazer)( um| uma)? (print|screenshot|captura( de ecra)?)$"),
     lambda m, t: {"say": "Print tirado e copiado.", "show": "Ação · Mac", "actions": [{"type": "shot", "save": True}]}),
    (re.compile(r"^abre( me)?( o)? (painel|painel do farol|painel farol)$"),
     lambda m, t: {"say": "A abrir o Painel Farol.", "show": "Ação · Farol", "actions": [{"type": "panel"}]}),
    (re.compile(r"^abre( me)?( o)? crm( da ten fold| ten fold)?$"),
     lambda m, t: {"say": "A abrir o CRM.", "show": "Ação · Hub", "actions": [{"type": "hub", "page": "crm"}]}),
    (re.compile(r"^abre( me)?( o)? hub( da amg)?$"),
     lambda m, t: {"say": "A abrir o Hub.", "show": "Ação · Hub", "actions": [{"type": "hub", "page": ""}]}),
    (re.compile(r"^(que horas sao|que horas e que sao|horas)$"),
     lambda m, t: {"say": f"São {datetime.now().strftime('%H:%M').replace(':', ' e ')}.", "actions": []}),
    (re.compile(r"^(bloqueia|tranca|fecha)( o)? (mac|computador|ecra|pc)$"), lambda m, t: {"say": "", "actions": [{"type": "lock"}]}),
)
PLAYPAUSE = re.compile(r"^(pausa|pausar|pause|poe em pausa|continua|retoma|play|resume|da play|toca)( o video| no video| isso| isto)?$")
VIDEO_HERE = re.compile(r"youtube|netflix|vimeo|twitch|prime video|disney\+|max\.com", re.I)
WEATHER = re.compile(r"\b(tempo|previsao|chover|chove|chuva|temperatura|graus|calor|frio|sol|weather|meteorologia)\b")
WEATHER_NOT = re.compile(r"\b(perder tempo|quanto tempo|a tempo|ao mesmo tempo|tempo real|tempo livre|(tenho|tens|tem|temos|sem|mais|pouco|muito|o meu|todo o) tempo)\b")


def fast(text: str, here: str = "", last: dict | None = None, pages: dict | None = None,
         screen: list[dict] | None = None) -> dict | None:
    """The orders that need no AI, understood here in a millisecond. None: the brain decides.

    `here` is what the Mac says is in front («app à frente: Google Chrome; página: …»), `last` the scroll still going or
    just done (for «mais», «para»), `pages` the Hub's pages (for «abre as tarefas»), `screen` what can be clicked in
    the front window (sent by the Mac)."""
    t = fold(text)
    out = teach(text) or _fast(t, here, last, pages, screen)
    for a in (out or {}).get("actions", []):   # his own words back, with their accents and capitals
        for key in ("query", "text", "to"):
            if a.get(key) and a["type"] in ("search", "youtube", "type", "click", "call", "message"):
                mine = restore(text, a[key])
                if a["type"] != "type":
                    mine = mine.strip(" ?!.,;:«»\"'")
                out["show"] = (out.get("show") or "").replace(a[key], mine)
                a[key] = mine
        if a["type"] == "open_url" and "search_query=" in a.get("url", ""):
            q = a["url"].split("search_query=", 1)[1].replace("+", " ")
            mine = restore(text, q).strip(" ?!.,;:«»\"'")
            out["show"] = (out.get("show") or "").replace(q, mine)
            a["url"] = "https://www.youtube.com/results?search_query=" + quote_plus(mine)
    return out


def restore(original: str, folded: str) -> str:
    """The words of `original` that fold to `folded`: «preco do bitcoin» → «preço do Bitcoin». Not found: `folded`."""
    toks = (original or "").split()
    keys = [fold(w) for w in toks]
    for i in range(len(toks)):
        for j in range(i + 1, len(toks) + 1):
            got = " ".join(k for k in keys[i:j] if k)
            if got == folded:
                return " ".join(toks[i:j])
            if len(got) > len(folded):
                break
    return folded


def _fast(t: str, here: str, last: dict | None, pages: dict | None, screen: list[dict] | None = None) -> dict | None:
    if not t or len(t) > 140:
        return None
    if last:
        out = _follow_scroll(t, last)
        if out is not None:
            return out
    out = skydive(t, here, screen)
    if out is not None:
        return out
    parts = re.split(r" e (?:depois |a seguir |logo )?(?=(?:abre|vai|entra|pesquisa|procura|poe|desce|sobe|fecha|minimiza|clica|carrega|escreve)\b)", t)
    if len(parts) > 1:   # «abre o Chrome e vai ao YouTube»: every part a quick order, or the brain takes the lot
        done = [_one(p, here, pages, screen) for p in parts]
        if all(done):
            return {"say": "", "show": " · ".join(d.get("show") or "" for d in done).strip(" ·"), "listen": done[-1].get("listen", False),
                    "actions": [a for d in done for a in d["actions"]]}
        return None
    return _one(t, here, pages, screen) if len(t) <= 90 else None


# O Modo Jarvis e o briefing (18 dez, Marco: o Kobi e o OpenJarvis têm o orbe em ecrã inteiro com o bom-dia; o nosso
# diz também a empresa). Sem IA: abre logo e o briefing junta números reais (jarvis_hud.briefing).
HUD = re.compile(r"^(?:(?:abre|abrir|mostra|mostra me|liga|ligar|ativa|ativar|entra|entrar|poe|mete|vai)(?: (?:no|em|o|me|para o))* )?"
                 r"(?:o )?(?:modo (?:farol|jarvis|completo|ecra inteiro|j a r v i s|total)|painel (?:do farol|do jarvis|completo|todo|geral)|hud)$"
                 r"|^mostra(?: me)? tudo$|^ecra (?:do farol|do jarvis|completo)$")
HUD_OFF = re.compile(r"^(?:fecha|fechar|sai|sair|desliga|desligar|tira|esconde)(?: (?:do|o|me|de))* (?:modo (?:farol|jarvis|completo|ecra inteiro|total)|painel|hud)$")
BRIEF = re.compile(r"^(?:(?:bom dia|boa tarde|boa noite)(?: (?:farol|jarvis|chefe|mano))?"
                   r"|(?:(?:faz|faz me|da|da me|quero|diz|diz me|qual e)(?: (?:o|um|me|ai))* )?(?:briefing|resumo do dia|ponto de situacao(?: do dia)?|ponto da situacao)"
                   r"|como (?:esta|vai|e que esta) o (?:dia|meu dia|dia de hoje)|o que (?:ha|tenho) (?:para|pra) hoje)$")


def _one(t: str, here: str, pages: dict | None, screen: list[dict] | None = None) -> dict | None:
    if _scrollable(here) or SCROLL_WORD.search(t):
        out = _scroll(t, scrollable=_scrollable(here))
        if out is not None:
            return out
        if _scrollable(here) and BACK.match(t):   # «volta atrás» in Chrome is the page before, not the song before
            return _hands([{"type": "keys", "combo": "cmd+left"}], "← Página anterior")
    out = call(t) or message(t)
    if out:
        return out
    if SKIP_AD.match(t):
        return _hands([{"type": "skip_ad"}], "⏭ A saltar o anúncio")
    if CALL_HERE.search(here or "") and CALL_WORDS.search(t) and not FULL.match(t):
        # Discord, Zoom, Meet in front: «abre a câmara», «entra na chamada» are its buttons, never the Photo Booth
        want = re.sub(r"^(?:clica|clicar|clique|carrega|carregar|prime)(?: (?:em|no|na|o|a|botao))* ", "", t)
        want = re.sub(r"^(?:abre|abrir|abra|ativa|ativar|poe|mete|acende)\b", "liga", want)   # «abre a câmara»: «Ligar câmara»
        e = on_screen(want, screen)
        return _click_el(e) if e else None   # None: the brain reads the screen and picks by meaning
    m = ORD_ONLY.match(t)
    if m:   # «abre o segundo»: on YouTube the second video; anywhere else the brain reads the screen
        if not VIDEO_HERE.search(here or ""):
            return None
        word = m.group(1) + "o"
        n = ORD[word]
        return _hands([{"type": "click", "what": "video", "nth": n, "web": ""}], "▶ O vídeo" if n == 0 else f"▶ O {ORD_SAY[word]} vídeo")
    if PLAYPAUSE.match(t) and VIDEO_HERE.search(here or ""):   # a video in front: «pausa» is the video, not Spotify
        return _hands([{"type": "media"}], "⏯ Vídeo")
    if HUD_OFF.match(t):
        return {"say": "", "show": "Painel fechado", "actions": [{"type": "hud", "on": False}]}
    if HUD.match(t):
        return {"say": "", "show": "🌀 Painel", "actions": [{"type": "hud", "on": True}]}
    if BRIEF.match(t):
        return {"say": "", "show": "☀️ O teu dia", "actions": [{"type": "briefing"}]}
    for rx, make in FAST:
        m = rx.search(t)
        if m:
            return make(m, t)
    if WEATHER.search(t) and not WEATHER_NOT.search(t) and len(t.split()) <= 12 and not re.search(r"\b(manda|envia|mensagem|email|e mail)\b", t):
        day = 2 if "depois de amanha" in t else 1 if "amanha" in t else 0
        return {"say": "", "actions": [{"type": "weather", "day": day}]}
    return hands(t, pages, screen)


# ------------------------------------------------------------------------------- calls and messages, with no AI
# David, after a reel of an assistant asking «Qual Gabriel?», «o que eu mando?», «posso mandar?»: «disse-lhe "liga ao
# Marco pelo FaceTime" e ele disse que não percebeu... quero que me dês opções e me faças perguntas logo que o Farol
# tiver alguma dúvida... quero poder fazer tudo só por falar com o Farol». A call or a message to someone in the
# contacts is understood here; the Hub then finds the person and asks only what is missing (which Marco, FaceTime or
# the phone, what to say), with the options on the card to tap or to say («o segundo», «FaceTime»).
CALL_VERB = r"(?:liga me|liga|ligar|ligue|ligas|telefona me|telefona|telefonar|telefone|chama|chamar)"
CALL_NOUN = r"(?:chamada|ligacao|videochamada|video chamada|telefonema|facetime)(?: (?:de )?(?:video|voz|audio))?"
CALL = re.compile(rf"^(?:{CALL_VERB}|(?:faz|fazer|faz me|inicia|comeca|quero fazer|quero) (?:uma |um )?{CALL_NOUN}) (?P<rest>.+)$")
CALL_HOW = re.compile(r"\s+(?:(?:pelo|pela|por|no|na|num|numa|via|com|em|de|usando|atraves)(?: (?:o|a|um|uma|do|da))? )?"
                      r"(?:facetime|whatsapp|zap|whats|telefone|telemovel|iphone|video|videochamada|audio|voz|chamada|rede|"
                      r"numero|camara)\b.*$")
NAME_LEAD = re.compile(r"^(?:(?:me|ao|aos|a|as|o|os|pro|pra|para|com|o meu|a minha|meu|minha)\s+)+")
NOT_PEOPLE = {"camara", "camera", "webcam", "microfone", "micro", "mic", "luz", "luzes", "wifi", "wi", "bluetooth", "som",
              "musica", "video", "videos", "tv", "televisao", "ecra", "computador", "mac", "pc", "modo", "alarme", "despertador",
              "temporizador", "internet", "rede", "vpn", "legendas", "partilha", "chamada", "isso", "isto", "aquilo", "la", "ai",
              "volume", "radio", "spotify", "youtube", "playlist", "jogo", "app", "aplicacao", "programa", "site", "pagina",
              "lanterna", "ventoinha", "aquecimento", "ar", "carro", "motor", "elevador", "uber", "taxi", "botao", "segundo",
              "primeiro", "terceiro", "proximo", "proxima", "anuncio", "dados", "gps", "hotspot", "impressora", "luzinha"}
VIAS = (("facetime", "FaceTime vídeo", "video.fill"), ("facetime_audio", "FaceTime áudio", "phone.fill"),
        ("phone", "Chamada pelo iPhone", "iphone"), ("whatsapp", "WhatsApp", "bubble.left.fill"))
VIA_SAY = {"facetime": "pelo FaceTime", "facetime_audio": "pelo FaceTime áudio", "phone": "pelo iPhone",
           "whatsapp": "pelo WhatsApp", "whatsapp_video": "por vídeo no WhatsApp"}


def call_via(text: str) -> str:
    """How he wants to call, from the words he used; "" when he didn't say."""
    w = fold(text)
    audio = re.search(r"\b(audio|voz|so som)\b", w)
    video = re.search(r"\b(video|videochamada|camara)\b", w)
    if re.search(r"\b(whatsapp|zap|whats)\b", w):
        return "whatsapp_video" if video else "whatsapp"
    if re.search(r"\bface ?time\b", w):
        return "facetime_audio" if audio else "facetime"
    if re.search(r"\b(telefone|telemovel|iphone|telefonema|rede|normal|numero|telefona|telefonar|telemovel)\b", w):
        return "phone"
    return "facetime" if video else "facetime_audio" if audio else ""


def _person(rest: str) -> str:
    """«ao Marco pelo FaceTime por favor» → «marco»."""
    rest = TAIL.sub("", rest)
    rest = CALL_HOW.sub("", rest)
    return NAME_LEAD.sub("", rest).strip()


def _someone(name: str) -> bool:
    """A person (a contact or a number), not the camera, the wifi or the lights."""
    words = name.split()
    if not words or len(words) > 4 or words[0] in NOT_PEOPLE or len(name) < 3:
        return False
    return len(re.sub(r"\D", "", name)) >= 9 or bool(find_contacts(name))


def call(t: str) -> dict | None:
    """«liga ao Marco pelo FaceTime», «faz uma videochamada à Ana», «telefona à mãe» → the call; the Hub asks the rest."""
    m = CALL.match(t)
    if not m:
        return None
    name = _person(m.group("rest"))
    if not _someone(name):   # «liga a ventoinha», «liga o vídeo da lista», a name not in the contacts: the brain decides
        return None
    return {"say": "", "actions": [{"type": "call", "to": name, "via": call_via(t)}]}


MSG = re.compile(r"^(?:manda|mandar|mande|manda me|envia|enviar|envie|escreve|escrever|escreva|escreve me)(?: (?:uma|um))? "
                 r"(?P<kind>mensagem|mensagens|msg|sms|whatsapp|zap|imessage|recado|mensagem de texto)"
                 r"(?: (?:no|pelo|por|via|de) (?P<app>whatsapp|zap|imessage|sms|mensagens))?\s+(?P<rest>.+)$")
TELL = re.compile(r"^(?:diz|dizer|diga|pergunta|perguntar|pergunte|avisa|avisar|avise|lembra|lembrar)"
                  r" (?:ao|a|aos|as|o|pro|pra|para o|para a|para) (?P<rest>.+)$")
SAYING = (r"a dizer|a perguntar|a avisar|a pedir|a lembrar|e diz lhe|e diz|e pergunta lhe|e pergunta|e avisa|e pede|"
          r"diz lhe|pergunta lhe|avisa|com|que|se|:")
MSG_REST = re.compile(rf"^(?P<name>.+?)(?:\s+(?:no|pelo|por|via) (?P<app>whatsapp|zap|imessage|sms|mensagens))?"
                      rf"(?:\s+(?P<text>(?:{SAYING})\s+.+))?$")


def message(t: str) -> dict | None:
    """«manda mensagem ao Marco a dizer que chego às oito», «diz à Ana que já saí», «manda um iMessage à mãe»: the
    message, held until his yes (the Hub writes it properly and shows it first)."""
    m = MSG.match(t)
    told = None if m else TELL.match(t)
    if not m and not told:
        return None
    rest = NAME_LEAD.sub("", (m or told).group("rest"))
    r = MSG_REST.match(rest)
    if not r:
        return None
    name, text = r.group("name").strip(), (r.group("text") or "").strip()
    if told:
        if not text:   # «diz ao Marco» alone is not a message to anyone
            return None
        verb = t.split()[0]
        text = ("pergunta lhe " if verb.startswith("pergunt") else "") + text
    app = (m.group("app") if m else "") or r.group("app") or (m.group("kind") if m else "")
    app = "imessage" if app in ("imessage", "sms", "mensagens") else "whatsapp"
    if not _someone(name):
        return None
    return {"say": "", "actions": [{"type": "message", "to": name, "text": text, "app": app, "dictated": True}]}


SKIP_AD = re.compile(r"^(?:salta|saltar|passa|passar|ignora|ignorar|tira|tirar|fecha|fechar|skip|pula|pular|avanca|avancar)"
                     r"(?: (?:o|a|os|as|este|esse|esta|essa|me|me o))? (?:anuncio|anuncios|publicidade|pub|ad|ads|reclame)$|^skip ad$")


# ----------------------------------------------------------------------------------- the hands, with no AI either
# 15 Dec, David, after a video of an assistant driving a PC live (pause the game, open Chrome, YouTube, «scroll down a
# bit... more... keep going until I tell you to stop», open this video): «quando lhe digo para abrir alguma coisa ele diz
# que tem um erro... eu não quero nenhum delay... se eu te mandar fazer alguma tarefa eu quero vê-la tu a fazeres».
# Opening, searching, scrolling, clicking and closing are understood here in a millisecond and the Mac does them on the
# screen, where he sees the mouse go and the page move (mac/farol_hands.swift). Only what these rules don't know goes
# to the brain. `show` is the line the pill shows while it works; nothing is said out loud.
GMAIL = "https://mail.google.com"
SITES = {   # what he says, folded → (the name on the pill, the page)
    "youtube": ("YouTube", "https://www.youtube.com"), "yt": ("YouTube", "https://www.youtube.com"),
    "gmail": ("Gmail", GMAIL), "email": ("Gmail", GMAIL), "e mail": ("Gmail", GMAIL), "emails": ("Gmail", GMAIL),
    "e mails": ("Gmail", GMAIL), "mail": ("Gmail", GMAIL), "mails": ("Gmail", GMAIL), "correio": ("Gmail", GMAIL),
    "caixa de correio": ("Gmail", GMAIL), "caixa de entrada": ("Gmail", GMAIL), "inbox": ("Gmail", GMAIL),
    "google": ("Google", "https://www.google.com"), "instagram": ("Instagram", "https://www.instagram.com"),
    "insta": ("Instagram", "https://www.instagram.com"), "facebook": ("Facebook", "https://www.facebook.com"),
    "tiktok": ("TikTok", "https://www.tiktok.com"), "tik tok": ("TikTok", "https://www.tiktok.com"),
    "twitter": ("X", "https://x.com"), "netflix": ("Netflix", "https://www.netflix.com"),
    "github": ("GitHub", "https://github.com"), "git hub": ("GitHub", "https://github.com"),
    "etsy": ("Etsy", "https://www.etsy.com/your/shops/me/dashboard"), "amazon": ("Amazon", "https://www.amazon.es"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"), "reddit": ("Reddit", "https://www.reddit.com"),
    "twitch": ("Twitch", "https://www.twitch.tv"), "drive": ("Google Drive", "https://drive.google.com"),
    "google drive": ("Google Drive", "https://drive.google.com"), "google docs": ("Google Docs", "https://docs.google.com"),
    "google maps": ("Google Maps", "https://maps.google.com"), "maps": ("Google Maps", "https://maps.google.com"),
    "mapa": ("Google Maps", "https://maps.google.com"), "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "chat gpt": ("ChatGPT", "https://chatgpt.com"), "canva": ("Canva", "https://www.canva.com"),
    "higgsfield": ("Higgsfield", "https://higgsfield.ai"), "vinted": ("Vinted", "https://www.vinted.pt"),
    "olx": ("OLX", "https://www.olx.pt"), "booking": ("Booking", "https://www.booking.com"),
    "outlook": ("Outlook", "https://outlook.live.com"), "hotmail": ("Outlook", "https://outlook.live.com"),
    "pinterest": ("Pinterest", "https://www.pinterest.com"), "printify": ("Printify", "https://printify.com/app/dashboard"),
    "shopify": ("Shopify", "https://admin.shopify.com"), "tradingview": ("TradingView", "https://www.tradingview.com"),
    "trading view": ("TradingView", "https://www.tradingview.com"), "binance": ("Binance", "https://www.binance.com"),
    "noticias": ("Google Notícias", "https://news.google.com"), "tradutor": ("Tradutor", "https://translate.google.com"),
    "google tradutor": ("Tradutor", "https://translate.google.com"), "google calendar": ("Google Calendar", "https://calendar.google.com"),
    "whatsapp web": ("WhatsApp Web", "https://web.whatsapp.com"), "google fotos": ("Google Fotos", "https://photos.google.com"),
    "dexscreener": ("DEX Screener", "https://dexscreener.com"), "spotify web": ("Spotify", "https://open.spotify.com"),
}
APPS = {    # what he says, folded → (the app on the Mac, the page if the app isn't there)
    "chrome": ("Google Chrome", ""), "google chrome": ("Google Chrome", ""), "browser": ("Google Chrome", ""),
    "navegador": ("Google Chrome", ""), "internet": ("Google Chrome", ""), "safari": ("Safari", ""),
    "spotify": ("Spotify", "https://open.spotify.com"), "whatsapp": ("WhatsApp", "https://web.whatsapp.com"),
    "finder": ("Finder", ""), "notas": ("Notes", ""), "bloco de notas": ("Notes", ""), "notes": ("Notes", ""),
    "calendario": ("Calendar", "https://calendar.google.com"), "agenda": ("Calendar", "https://calendar.google.com"),
    "definicoes": ("System Settings", ""), "configuracoes": ("System Settings", ""), "preferencias": ("System Settings", ""),
    "definicoes do sistema": ("System Settings", ""), "terminal": ("Terminal", ""), "steam": ("Steam", ""),
    "discord": ("Discord", "https://discord.com/app"), "telegram": ("Telegram", "https://web.telegram.org"),
    "musica": ("Music", ""), "apple music": ("Music", ""), "fotos": ("Photos", ""), "mensagens": ("Messages", ""),
    "imessage": ("Messages", ""), "facetime": ("FaceTime", ""), "app store": ("App Store", ""),
    "calculadora": ("Calculator", ""), "lembretes": ("Reminders", ""), "relogio": ("Clock", ""), "preview": ("Preview", ""),
    "pre visualizacao": ("Preview", ""), "capcut": ("CapCut", "https://www.capcut.com"), "vs code": ("Visual Studio Code", ""),
    "vscode": ("Visual Studio Code", ""), "visual studio code": ("Visual Studio Code", ""), "cursor": ("Cursor", ""),
    "slack": ("Slack", "https://app.slack.com"), "zoom": ("zoom.us", "https://zoom.us"), "notion": ("Notion", "https://www.notion.so"),
    "obsidian": ("Obsidian", ""), "word": ("Microsoft Word", ""), "excel": ("Microsoft Excel", ""),
    "powerpoint": ("Microsoft PowerPoint", ""), "claude": ("Claude", "https://claude.ai"), "mail app": ("Mail", ""),
    "app do mail": ("Mail", ""), "apple mail": ("Mail", ""), "quicktime": ("QuickTime Player", ""), "imovie": ("iMovie", ""),
    "garageband": ("GarageBand", ""), "final cut": ("Final Cut Pro", ""), "photoshop": ("Photoshop", ""),
    "premiere": ("Premiere Pro", ""), "after effects": ("After Effects", ""), "illustrator": ("Illustrator", ""),
    "lightroom": ("Lightroom", ""), "davinci": ("DaVinci Resolve", ""), "davinci resolve": ("DaVinci Resolve", ""),
    "obs": ("OBS", ""), "minecraft": ("Minecraft", ""), "roblox": ("Roblox", "https://www.roblox.com"),
    "roblox studio": ("RobloxStudio", ""), "epic games": ("Epic Games Launcher", ""), "vlc": ("VLC", ""),
    "metatrader": ("MetaTrader 5", ""), "mt5": ("MetaTrader 5", ""), "textedit": ("TextEdit", ""), "contactos": ("Contacts", ""),
    "monitor de atividade": ("Activity Monitor", ""), "photo booth": ("Photo Booth", ""), "camara": ("Photo Booth", ""),
    "mapas": ("Maps", ""), "livros": ("Books", ""), "podcasts": ("Podcasts", ""), "atalhos": ("Shortcuts", ""),
    "pages": ("Pages", ""), "numbers": ("Numbers", ""), "keynote": ("Keynote", ""), "freeform": ("Freeform", ""),
    "espelhar iphone": ("iPhone Mirroring", ""), "iphone": ("iPhone Mirroring", ""),
}
HUB_WORDS = {"hub", "o hub", "widget", "agente amg", "painel"}
NOT_HUB = {"mensagens", "emails", "etsy", "vinted", "fotos"}   # these are apps and sites first
BROWSERS = {"chrome": "Google Chrome", "google chrome": "Google Chrome", "safari": "Safari", "firefox": "Firefox",
            "arc": "Arc", "brave": "Brave Browser", "edge": "Microsoft Edge"}

FILL = re.compile(r"^(?:no|na|nos|nas|ao|aos|a|as|o|os|do|da|de|para|pro|pra|em|um|uma|me|la|ai|ali|meu|minha|meus|minhas|"
                  r"teu|tua|aquele|aquela|este|esta|esse|essa|isto|isso|site|pagina|app|aplicacao|programa|jogo)\s+")
TAIL = re.compile(r"(?:\s+(?:por favor|se faz favor|faz favor|se fazes favor|pf|agora|ja|rapido|depressa|para mim|pra mim|ai|"
                  r"la|aqui|outra vez|de novo|no mac|no computador|no pc|obrigado))+$")
VIA = re.compile(r"\s+(?:no|na|pelo|com o|com a|em) (chrome|google chrome|safari|firefox|arc|brave|edge)$")
BRAIN_WORDS = re.compile(r"\b(ficheiro|ficheiros|pasta|documento|projeto|tarefa|tarefas da|plano|conta|encomenda|pedido|"
                         r"fatura|contrato|relatorio|pdf|cliente|clientes|proposta|ultimo|ultima|ultimos|novo|nova|sobre|que|"
                         r"com|onde|quando|porque|como|qual)\b")
OPEN = re.compile(r"^(abre|abrir|abra|abre me|abreme|open|lanca|inicia|iniciar|arranca|mostra me|mostra|entra|entrar|vai|ir|"
                  r"leva me|go to|go)\b\s*(.*)$")
GENERIC = {"abre", "abrir", "abra", "abre me", "abreme", "open", "lanca", "inicia", "iniciar"}
SEARCH = re.compile(r"^(?:pesquisa|pesquisar|pesquise|procura|procurar|procure|busca|buscar|googla|search|pesquisa me|"
                    r"procura me)(?: no google| na net| na internet| no browser| no chrome| na web)?(?: (?:por|sobre|pelo|pela|o|a|os|as|um|uma))? (.+)$")
SEARCH_NOT = re.compile(r"\b(email|emails|e mail|e mails|mail|mails|ficheiro|ficheiros|pasta|tarefa|tarefas|memoria|hub|"
                        r"whatsapp|mensagem|mensagens|contacto|contactos|cliente|clientes|leads|computador|mac|disco)\b")
SEARCH_TAIL = re.compile(r"\s+(?:no google|na net|na internet|na web|no browser|no chrome)$")
YT_PLAY = {"poe", "mete", "toca", "reproduz", "play", "da play a", "da play em", "quero ver", "ve", "ver", "mostra", "mostra me"}
YT_SEARCH = {"procura", "procurar", "pesquisa", "pesquisar", "busca", "search", "procura me", "pesquisa me"}
YT_VERB = re.compile(r"^(abre|abrir|abra|abre me|vai|entra|mostra me|mostra|poe|mete|toca|reproduz|play|da play a|da play em|"
                     r"quero ver|ve|ver|procura me|procura|procurar|pesquisa me|pesquisa|pesquisar|busca|search|open|go to|go|leva me)\b\s*")
YT_WHAT = re.compile(r"^(?:(?:um|uma|o|a|os|as|uns|umas)\s+)?(?:(?:video|videos|musica|musicas|cancao|clip|trailer)\s+)?"
                     r"(?:(?:de|do|da|dos|das|sobre|com)\s+)?")
ORD = {"primeiro": 0, "1": 0, "um": 0, "este": 0, "esse": 0, "aquele": 0, "segundo": 1, "2": 1, "dois": 1, "terceiro": 2,
       "3": 2, "tres": 2, "quarto": 3, "4": 3, "quatro": 3, "quinto": 4, "5": 4, "cinco": 4, "sexto": 5, "6": 5, "seis": 5,
       "ultimo": -1}
ORD_SAY = {"segundo": "segundo", "2": "segundo", "dois": "segundo", "terceiro": "terceiro", "3": "terceiro", "tres": "terceiro",
           "quarto": "quarto", "4": "quarto", "quatro": "quarto", "quinto": "quinto", "5": "quinto", "cinco": "quinto",
           "sexto": "sexto", "6": "sexto", "seis": "sexto", "ultimo": "último"}
ORD_ONLY = re.compile(r"^(?:abre|abrir|abra|clica|clicar|clique|carrega|carregar|entra|poe|mete|ve|ver|toca)(?: me)?"
                      r"(?: (?:em|no|na|o|a))* (primeir|segund|terceir|quart|quint|sext|ultim)[oa](?: (?:ai|ali|aqui|de cima))?$")
# 16 Dec, David: «pedi para ele ligar o vídeo que estava na lista e ele ouviu um nome e foi pesquisar... disse para abrir o
# segundo vídeo e ele pesquisou "abre o segundo video"». A video on the screen is clicked, never searched for.
VIDEO = re.compile(r"^(?P<verb>abre|abrir|abra|clica|clicar|clique|carrega|carregar|entra|poe|mete|ve|ver|da play|play|toca|liga|"
                   r"reproduz|quero ver|mostra|seleciona|escolhe)(?: me)?"
                   r"(?: (?:em|no|na|nesse|neste|nessa|nesta|esse|este|essa|esta|aquele|aquela|o|a|um|uma))*"
                   r"(?: (?P<nth>primeiro|segundo|terceiro|quarto|quinto|sexto|ultimo|1|2|3|4|5|6))?(?: (?:o|a))?"
                   r" ?(?:video|short|resultado)(?: (?:numero |n )?(?P<num>1|2|3|4|5|6|um|dois|tres|quatro|cinco|seis))?"
                   r"(?P<tail>(?: (?:do|no|ao|em) youtube| ai| ali| aqui| de cima| em cima| da lista| na lista| desta lista|"
                   r" da pagina| do ecra| no ecra| que (?:esta|ta|aparece|tens|tenho)(?: (?:ai|ali|aqui|na lista|no ecra|em cima|primeiro))?)*)$")
# the words of «abre-me o segundo vídeo que está aí na lista», in any order: nothing in it to search for
VIDEO_WORDS = {"abre", "abrir", "abra", "clica", "clicar", "clique", "carrega", "carregar", "entra", "poe", "mete", "ve", "ver",
               "da", "play", "toca", "liga", "reproduz", "quero", "mostra", "seleciona", "escolhe", "me", "em", "no", "na", "nesse",
               "neste", "nessa", "nesta", "esse", "este", "essa", "esta", "aquele", "aquela", "o", "a", "um", "uma", "do", "ao",
               "de", "desta", "video", "videos", "short", "resultado", "youtube", "lista", "pagina", "ecra", "ai", "ali", "aqui",
               "cima", "que", "ta", "aparece", "tens", "tenho", "numero", "n", "agora", "por", "favor", "farol", "pa", "mano"}
VIDEO_PLACE = re.compile(r"\b(lista|ai|ali|aqui|cima|ecra|pagina|primeiro|segundo|terceiro|quarto|quinto|sexto|ultimo|dois|tres|"
                         r"quatro|cinco|seis|[1-6])\b")


def video_only(t: str) -> int | None:
    """«o segundo vídeo da lista», «liga o vídeo que está aí»: the place of a video on the screen (0 the first, -1 the
    last), or None when the words also say which video (a name to search) or it's «liga o vídeo» (play this one)."""
    words = t.split()
    if not re.search(r"\b(video|videos|short|resultado)\b", t) or not all(w in VIDEO_WORDS or w in ORD for w in words):
        return None
    if words[0] in ("liga", "toca", "play", "da") and not VIDEO_PLACE.search(t):
        return None   # «liga o vídeo», «dá play ao vídeo»: the one already open, not the first of a list
    return next((ORD[w] for w in words if w in ORD and w not in ("um", "este", "esse", "aquele")), 0)


def _video(n: int, web: str = "https://www.youtube.com") -> dict:
    word = next((k for k, v in ORD.items() if v == n and k in ORD_SAY), "")
    return _hands([{"type": "click", "what": "video", "nth": n, "web": web}], "▶ O vídeo" if n == 0 else f"▶ O {ORD_SAY.get(word, word)} vídeo")


# ------------------------------------------------------------------------------- the screen: clicking what he means
# 16 Dec, David: «estava a dizer para ele entrar na chamada no Discord e ele disse que já tinha feito mas não entrou... tive
# literalmente de dizer a frase "clica no botão, entrar na chamada"». The Mac now sends what can be clicked in the front
# window (`screen`: [{"i": 3, "r": "botão", "t": "Entrar na chamada de voz"}, …]). A near-literal match is clicked here
# in a millisecond; anything looser goes to the brain, which reads the same list and picks by meaning.
CALL_HERE = re.compile(r"discord|zoom|facetime|microsoft teams|\bteams\b|slack|google meet|\bmeet\b|webex|skype", re.I)
CALL_WORDS = re.compile(r"\b(camara|camera|webcam|microfone|micro|mic|mute|muta|desmuta|silencia|silenciar|chamada|chamadas|call|"
                        r"partilha|partilhar|canal de voz|voz|desconecta|desligar a chamada)\b|^(?:entra|entrar|junta|juntar|junta te)\b")
CLICK_STOP = {"o", "a", "os", "as", "no", "na", "nos", "nas", "em", "de", "do", "da", "dos", "das", "um", "uma", "ao", "aos",
              "botao", "link", "opcao", "icone", "aquele", "aquela", "esse", "essa", "este", "esta", "ai", "ali", "aqui", "la",
              "que", "diz", "onde", "sobre", "me", "isso", "isto", "pra", "pro", "por", "favor"}


def _tokens(s: str) -> list[str]:
    return [w for w in fold(s).split() if w not in CLICK_STOP]


def _same(a: str, b: str) -> bool:
    """«entra» and «entrar», «chamada» and «chamadas»; never «liga» and «desliga»."""
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)) and abs(len(a) - len(b)) <= 2)


def on_screen(want: str, screen: list[dict] | None) -> dict | None:
    """The element of the screen he named, when it is clear which: the same words (or the button's words inside what he
    said). Two different matches, or none: None, and the brain looks at the screen."""
    wt, wk = fold(want), _tokens(want)
    videos = bool({"video", "videos"} & set(wk))   # «o vídeo do MrBeast»: a video link whose title or channel says MrBeast
    if videos:
        wk = [w for w in wk if w not in ("video", "videos")]
        if not wk:
            return None
    best, top = [], 0
    for e in screen or []:
        et, ek = fold(e.get("t", "")), _tokens(e.get("t", ""))
        if not et or (videos and e.get("r") != "vídeo"):
            continue
        if et == wt:
            s = 100
        elif wk and all(any(_same(w, x) for x in ek) for w in wk):
            s = 70 - min(len(ek) - len(wk), 20)          # every word he said is on it; the shorter label wins
        elif len(ek) >= 2 and all(any(_same(x, w) for w in wk) for x in ek):
            s = 40                                         # «entrar na chamada de voz» said, «Entrar na chamada» there
        else:
            continue
        if s > top:
            best, top = [e], s
        elif s == top:
            best.append(e)
    if not best or (not videos and len({fold(e.get("t", "")) for e in best}) > 1):
        return None
    return best[0]   # the same label twice (a button and its copy), or several videos of his: the first, top left


def _click_el(e: dict) -> dict:
    a = {"type": "click", "el": e["i"], "text": e.get("t", "")}
    if e.get("r") == "vídeo":
        a["video"] = True
        return _hands([a], f"▶ {e.get('t', '')[:40]}")
    return _hands([a], f"A clicar em «{e.get('t', '')[:40]}»")
KEYNAMES = {"enter": "return", "return": "return", "escape": "esc", "esc": "esc", "espaco": "space", "barra de espaco": "space",
            "tab": "tab", "tabulador": "tab", "delete": "delete", "apagar": "delete", "backspace": "delete",
            "seta para baixo": "down", "seta para cima": "up", "seta para a direita": "right", "seta para a esquerda": "left"}
KEY = re.compile(r"^(?:faz|da|carrega no|carrega na|carrega em|carrega|prime|primir|tecla)? ?(enter|return|escape|esc|espaco|"
                 r"barra de espaco|tab|tabulador|delete|backspace|seta para baixo|seta para cima|seta para a direita|seta para a esquerda)$")
CLICK = re.compile(r"^(?:clica|clicar|clique|carrega|carregar|prime|seleciona|selecionar)(?: (?:em|no|na|nos|nas|sobre|o|a|os|as|"
                   r"botao|link|opcao))* (.+)$")
TYPE = re.compile(r"^(?:escreve|escrever|escreva|digita|digitar|type)(?: (?:ai|aqui|la|isto))?:? (.+)$")
TYPE_NOT = re.compile(r"^(?:uma |um |a |o )?(?:mensagem|email|e mail|mail|carta|post|legenda|artigo|resposta|texto|"
                      r"ao |a |para |pro |pra )")
CLOSE = re.compile(r"^(?:fecha|fechar|feche|fecha me|sai|sair|encerra|encerrar|quit|close|mata|termina)(?: (?:do|da|de|o|a|os|"
                   r"as|me|esse|essa|este|esta|isso|isto|ai))*\s*(.*)$")
HIDE = re.compile(r"^(?:minimiza|minimizar|minimize|esconde|esconder|hide|oculta)(?: (?:o|a|me|isto|isso|esta|este|essa|esse|"
                  r"da frente|daqui))*\s*(.*)$")
FRONT_WORDS = {"", "jogo", "app", "aplicacao", "programa", "aplicativo", "janela", "isto", "isso", "tudo isto"}
TABS = re.compile(r"\b(separador|separadores|aba|abas|tab|tabs)\b")
BACK = re.compile(r"^(?:volta|voltar|vai|recua|recuar)(?: (?:para|pra))? (?:atras|tras)$|^pagina anterior$|^go back$|^back$")
FORWARD = re.compile(r"^(?:avanca|avancar|pagina seguinte|go forward|forward)$")
RELOAD = re.compile(r"^(?:recarrega|recarregar|atualiza a pagina|atualiza isto|refresh|reload|faz refresh)(?: a pagina| isto)?$")
FULL = re.compile(r"^(?:poe|mete|faz|abre)?(?: (?:o video|isto|a janela))? ?(?:em )?(?:ecra inteiro|ecra cheio|full screen|"
                  r"fullscreen|tela cheia|ecra completo)(?: o video)?$|^(?:sai do|tira o) (?:ecra inteiro|ecra cheio|full screen)$")
PAUSE_GAME = re.compile(r"^(?:pausa|para|poe em pausa|pausar)(?: o)? jogo$")
VIDEO_TOGGLE = re.compile(r"^(?:pausa|para|poe em pausa|pausar|continua|retoma|play|da play|tira a pausa|despausa)"
                          r"(?: (?:ao|o|no|a))? video$")

SCROLL_WORD = re.compile(r"\b(scroll|scrolla|scrol|rola|rolar|pagina para|para baixo|pra baixo|para cima|pra cima)\b")
S_DOWN = re.compile(r"\b(desce|descer|desca|descendo|baixo|abaixo|down|fundo|fim)\b")
S_UP = re.compile(r"\b(sobe|subir|suba|subindo|cima|acima|up|topo|inicio|principio|comeco)\b")
S_START = re.compile(r"^(?:desce|descer|desca|descendo|sobe|subir|suba|subindo|rola|rolar|scroll|scrolla|faz scroll|faz um scroll|faz um "
                     r"bocado de scroll|vai|volta|anda|continua|mais|um pouco|um bocado|um bocadinho|para|pra|ate|leva me|"
                     r"go|keep|puxa|scroll down|scroll up)\b")
S_NOT = re.compile(r"\b(volume|som|musica|preco|precos|temperatura|bitcoin|acoes|mercado|graus|nivel|brilho|luz)\b")
S_KEEP = re.compile(r"\b(continua|continuar|descendo|subindo|sem parar|ate eu|ate te|ate que|keep|devagar|devagarinho|lentamente|automatico)\b")
S_SMALL = re.compile(r"\b(pouco|pouquinho|bocado|bocadinho|ligeiramente|little|bit)\b")
S_BIG = re.compile(r"\b(muito|bastante|lot|tanto)\b")
S_TOP = re.compile(r"\b(topo|inicio|principio|comeco|cima de tudo|ate cima|ate acima|tudo para cima|all the way)\b")
S_END = re.compile(r"\b(fundo|fim|final|ate baixo|ate abaixo|tudo para baixo)\b")
STOP_SCROLL = re.compile(r"^(?:para|pare|parar|chega|stop|basta)(?: (?:de|com|o|a|esse|este|isso|isto))* (?:descer|subir|rolar|"
                         r"scroll|scrollar|scrolar|andar|mexer|deslizar)(?: (?:a|na) pagina)?$")
STOP = re.compile(r"\b(para|pare|parar|pára|chega|stop|basta|pronto|ja esta|esta bom|ok)\b")
MORE = re.compile(r"^(?:mais|more|outra vez|again|de novo|mais um (?:pouco|bocado|bocadinho)|um bocado mais|um pouco mais|"
                  r"mais (?:um )?(?:pouco|bocado|bocadinho)|ainda mais|continua|continua a (?:descer|subir)|keep going|"
                  r"mais (?:para|pra) (?:baixo|cima)|mais abaixo|mais acima)(?: (?:mais|more))*$")
FASTER = re.compile(r"\b(mais rapido|mais depressa|acelera|faster)\b")
SLOWER = re.compile(r"\b(mais devagar|mais lento|abranda|slower)\b")
SCROLL_SHOW = {("down", "small"): "↓ Um bocado para baixo", ("down", "page"): "↓ A descer", ("down", "big"): "↓ A descer",
               ("down", "end"): "↓ Até ao fim", ("down", "keep"): "↓ A descer… diz «para»", ("up", "small"): "↑ Um bocado para cima",
               ("up", "page"): "↑ A subir", ("up", "big"): "↑ A subir", ("up", "top"): "↑ Para o topo",
               ("up", "keep"): "↑ A subir… diz «para»"}


def _hands(actions: list[dict], show: str, listen: bool = False) -> dict:
    return {"say": "", "show": show, "listen": listen, "actions": actions}


def _scrollable(here: str) -> bool:
    """The Mac is in front of something that scrolls: an app is in front and it isn't the music."""
    return "app à frente:" in (here or "") and not re.search(r"app à frente: (Spotify|Music|Música)\b", here)


def _scroll(t: str, scrollable: bool) -> dict | None:
    """«desce um bocado», «vai para o topo», «continua a descer até eu dizer para parar»."""
    if STOP_SCROLL.match(t):
        return _hands([{"type": "scroll", "amount": "stop"}], "Parei")
    if S_NOT.search(t) or len(t.split()) > 12 or not S_START.match(t):
        return None
    down, up = S_DOWN.search(t), S_UP.search(t)
    if bool(down) == bool(up):
        return None
    if not scrollable and t in ("desce", "sobe", "desce um pouco", "sobe um pouco"):   # with the music in front: the volume
        return None
    d = "up" if up else "down"
    if up and S_TOP.search(t):
        amount = "top"
    elif down and S_END.search(t):
        amount = "end"
    elif S_KEEP.search(t):
        amount = "keep"
    elif S_SMALL.search(t):
        amount = "small"
    elif S_BIG.search(t):
        amount = "big"
    else:
        amount = "page"
    # after a scroll he usually says «mais» or «para»: the pill stays listening for it
    return _hands([{"type": "scroll", "dir": d, "amount": amount}], SCROLL_SHOW.get((d, amount), "↓ A descer"), listen=True)


def _follow_scroll(t: str, last: dict) -> dict | None:
    """Right after a scroll: «mais», «mais um bocado», «para», «mais rápido»."""
    d, amount = last.get("dir", "down"), last.get("amount", "page")
    if amount == "keep" and len(t.split()) <= 6:
        if FASTER.search(t):
            return _hands([{"type": "scroll", "speed": 1}], "Mais rápido", listen=True)
        if SLOWER.search(t):
            return _hands([{"type": "scroll", "speed": -1}], "Mais devagar", listen=True)
        if STOP.search(t):
            return _hands([{"type": "scroll", "amount": "stop"}], "Parei")
    if MORE.match(t):
        again = "keep" if S_KEEP.search(t) else "small" if S_SMALL.search(t) else "page" if amount in ("keep", "top", "end") else amount
        if "cima" in t:
            d = "up"
        elif "baixo" in t or "abaixo" in t:
            d = "down"
        return _hands([{"type": "scroll", "dir": d, "amount": again}], SCROLL_SHOW.get((d, again), "↓ A descer"), listen=True)
    if STOP.search(t) and len(t.split()) <= 3:   # nothing is moving: not the music's pause either
        return _hands([], "Ok")
    return None


def _strip(name: str) -> str:
    name = TAIL.sub("", name).strip()
    while True:
        cut = FILL.sub("", name, count=1)
        if cut == name:
            return name
        name = cut


def _target(name: str, pages: dict | None) -> dict | None:
    """«o YouTube», «o meu e-mail», «o Spotify», «as tarefas»: a page, an app or the Hub."""
    if name in SITES:
        label, url = SITES[name]
        return {"type": "open_url", "url": url, "label": label}
    if name in APPS:
        app, web = APPS[name]
        return {"type": "open_app", "name": app, "web": web, "label": app}
    if name in HUB_WORDS or name.replace(" do hub", "").replace(" no hub", "") in HUB_WORDS:
        return {"type": "hub", "page": "home", "label": "Hub"}
    bare = re.sub(r"\s+(?:do|no) hub$", "", name)
    for slug, label in (pages or {}).items():
        if (bare == slug or bare == fold(label)) and (bare != name or bare not in NOT_HUB):
            return {"type": "hub", "page": slug, "label": label}
    return None


def _open(verb: str, rest: str, pages: dict | None) -> dict | None:
    browser = ""
    m = VIA.search(rest)
    if m:
        browser, rest = BROWSERS[m.group(1)], rest[:m.start()]
    name = _strip(rest)
    if re.fullmatch(r"(primeir|segund|terceir|quart|quint|sext|ultim)[oa]s?|esse|este|essa|esta|isso|isto|aquilo", name):
        return None   # «abre o segundo» away from YouTube: the brain reads the screen, there is no app called «Segundo»
    if not name:
        return None
    target = _target(name, pages)
    if target is None and browser and name in BROWSERS:
        target = {"type": "open_app", "name": BROWSERS[name], "web": "", "label": BROWSERS[name]}
    if target is None:
        words = name.split()
        if (verb not in GENERIC or not 1 <= len(words) <= 3 or BRAIN_WORDS.search(name) or re.search(r"\d{3,}", name)
                or re.search(r"\b(do|da|dos|das|de|ao|aos|para|pro|pra|e)\b", name)):
            return None
        label = " ".join(w if len(w) <= 3 and w.isupper() else w.capitalize() for w in words)
        target = {"type": "open", "name": label, "label": label}   # the Mac looks for the app, then for the site
    if browser and target["type"] == "open_url":
        target["app"] = browser
    label = target.pop("label")
    return _hands([target], f"A abrir {label}")


def _youtube(t: str) -> dict | None:
    """«põe o último do MrBeast no YouTube», «pesquisa receitas no YouTube», «vai ao YouTube»."""
    rest = " ".join(re.sub(r"\b(?:no|do|ao|em|pelo|para o|pro|pra|o|a|na) youtube\b|\byoutube\b", " ", t).split())
    m = YT_VERB.match(rest)
    verb = m.group(1) if m else ""
    rest = _strip(rest[m.end():] if m else rest)
    video = bool(re.match(r"^(?:(?:um|uma|o|a|os|as)\s+)?(?:video|videos|musica|clip|trailer)\b", rest))
    rest = _strip(YT_WHAT.sub("", rest, count=1))
    if not rest or rest in ("video", "videos"):
        return _hands([{"type": "open_url", "url": "https://www.youtube.com"}], "A abrir YouTube")
    q = rest[:120]
    if verb in YT_SEARCH or (not video and verb not in YT_PLAY):
        url = "https://www.youtube.com/results?search_query=" + re.sub(r"\s+", "+", q)
        return _hands([{"type": "open_url", "url": url}], f"YouTube: «{q}»")
    return _hands([{"type": "youtube", "query": q}], f"YouTube: «{q}»")


def hands(t: str, pages: dict | None = None, screen: list[dict] | None = None) -> dict | None:
    """Open, search, YouTube, click, type, close, minimize, tabs: the orders the Mac's hands do with no AI."""
    if TABS.search(t) and len(t.split()) <= 8 and "tabela" not in t:
        if re.search(r"\b(novo|nova|new|abre|abrir)\b", t):
            return _hands([{"type": "keys", "combo": "cmd+t"}], "Separador novo")
        if re.search(r"\b(fecha|fechar|close)\b", t):
            return _hands([{"type": "keys", "combo": "cmd+w"}], "Fechei o separador")
        if re.search(r"\b(anterior|atras|previous|esquerda)\b", t):
            return _hands([{"type": "keys", "combo": "ctrl+shift+tab"}], "← Separador anterior")
        n = next((ORD[w] for w in t.split() if w in ORD and w not in ("um", "este", "esse", "aquele")), None)
        if n is not None:
            return _hands([{"type": "keys", "combo": "cmd+9" if n < 0 else f"cmd+{min(n + 1, 8)}"}], "Separador")
        if re.search(r"\b(proximo|seguinte|next|muda|troca|direita|outro|outra|passa)\b", t):
            return _hands([{"type": "keys", "combo": "ctrl+tab"}], "Separador seguinte →")
        return None
    if FORWARD.match(t):
        return _hands([{"type": "keys", "combo": "cmd+right"}], "Página seguinte →")
    if RELOAD.match(t):
        return _hands([{"type": "keys", "combo": "cmd+r"}], "A recarregar")
    if FULL.match(t):
        return _hands([{"type": "fullscreen"}], "Ecrã inteiro")
    if PAUSE_GAME.match(t):
        return _hands([{"type": "keys", "combo": "esc"}], "Pausa")
    if VIDEO_TOGGLE.match(t):
        return _hands([{"type": "media"}], "⏯ Vídeo")
    m = KEY.match(t)
    if m:
        return _hands([{"type": "keys", "combo": KEYNAMES[m.group(1)]}], m.group(1).capitalize())
    m = VIDEO.match(t)
    if m and not (m.group("verb") == "liga" and not (m.group("nth") or m.group("num") or m.group("tail").strip())):
        return _video(ORD.get(m.group("nth") or m.group("num") or "primeiro", 0))
    n = video_only(t)
    if n is not None:
        return _video(n)
    if screen and re.search(r"\b(video|videos|short)\b", t):   # «abre o vídeo do MrBeast»: the one on the screen that says so
        e = on_screen(re.sub(r"^(?:abre|abrir|abra|clica|clicar|clique|carrega|poe|mete|ve|ver|toca|liga|reproduz|quero ver|mostra)"
                             r"(?: me)?\b", "", t).strip(), screen)
        if e and e.get("r") == "vídeo":
            return _click_el(e)
    if "youtube" in t and len(t.split()) <= 16:
        out = _youtube(t)
        if out is not None:
            return out
    m = SEARCH.match(t)
    if m and not SEARCH_NOT.search(m.group(1)) and re.search(r"\b(no chrome|no browser|no safari|no navegador|abre no google)\b", t):
        q = SEARCH_TAIL.sub("", TAIL.sub("", m.group(1))).strip()
        q = re.sub(r"\b(?:no chrome|no browser|no safari|no navegador|abre no google)\b", "", q).strip()
        if q:
            return _hands([{"type": "search", "query": q}], f"Google: «{q}»")
    m = HIDE.match(t)
    if m:
        name = _strip(m.group(1))
        if name in FRONT_WORDS:
            return _hands([{"type": "hide"}], "Minimizei")
        if name in APPS and len(name.split()) <= 3:
            return _hands([{"type": "hide", "name": APPS[name][0]}], f"Escondi {APPS[name][0]}")
        return None
    m = CLOSE.match(t)
    if m and not t.startswith(("sai ", "sair ")) or (m and re.match(r"^(?:sai|sair) (?:do|da|de)\b", t)):
        name = _strip(m.group(1))
        if name in ("", "janela", "isto", "isso", "pagina", "esta pagina") or name in SITES:
            return _hands([{"type": "keys", "combo": "cmd+w"}], "Fechei")
        if name in FRONT_WORDS:
            return _hands([{"type": "quit_app"}], "A fechar")
        if name in APPS:
            return _hands([{"type": "quit_app", "name": APPS[name][0]}], f"A fechar {APPS[name][0]}")
        if 1 <= len(name.split()) <= 3 and not BRAIN_WORDS.search(name) and name not in ("tudo", "todas", "todas as apps"):
            label = " ".join(w.capitalize() for w in name.split())
            return _hands([{"type": "quit_app", "name": label}], f"A fechar {label}")
        return None
    m = TYPE.match(t)
    if m and not TYPE_NOT.match(m.group(1)):
        return _hands([{"type": "type", "text": m.group(1)}], "A escrever…")   # the router puts back his own words
    m = CLICK.match(t)
    if m and m.group(1) not in KEYNAMES:
        what = _strip(m.group(1))
        if what and screen:   # the Mac said what is there: the button he means, or the brain looks
            e = on_screen(what, screen)
            return _click_el(e) if e else None
        if what and len(what.split()) <= 6:
            return _hands([{"type": "click", "text": what}], f"A clicar em «{what}»")
    m = OPEN.match(t)
    if m:
        return _open(m.group(1), m.group(2), pages)
    return None



# ------------------------------------------------------------------------------------------------------- the weather
WMO = {0: "céu limpo", 1: "quase limpo", 2: "algumas nuvens", 3: "nublado", 45: "nevoeiro", 48: "nevoeiro com geada",
       51: "chuvisco fraco", 53: "chuvisco", 55: "chuvisco forte", 56: "chuvisco gelado", 57: "chuvisco gelado",
       61: "chuva fraca", 63: "chuva", 65: "chuva forte", 66: "chuva gelada", 67: "chuva gelada forte", 71: "neve fraca",
       73: "neve", 75: "neve forte", 77: "granizo miúdo", 80: "aguaceiros fracos", 81: "aguaceiros", 82: "aguaceiros fortes",
       85: "aguaceiros de neve", 86: "aguaceiros de neve fortes", 95: "trovoada", 96: "trovoada com granizo",
       99: "trovoada forte com granizo"}
DAYS = ("Hoje", "Amanhã", "Depois de amanhã")


def weather_say(f: dict, day: int, place: str) -> tuple[str, dict]:
    """Open-Meteo's forecast (daily + current) said in one or two sentences, and the card the pill shows."""
    d = f.get("daily") or {}
    i = max(0, min(day, len(d.get("time") or [1]) - 1))
    tmax, tmin = round(d["temperature_2m_max"][i]), round(d["temperature_2m_min"][i])
    rain = int(d.get("precipitation_probability_max", [0] * 3)[i] or 0)
    sky = WMO.get(int(d["weather_code"][i]), "tempo variável")
    where = f" em {place}" if place else ""
    if day == 0 and f.get("current"):
        now = round(f["current"]["temperature_2m"])
        say = f"Agora estão {now} graus{where}, {sky}. Máxima de {tmax}, mínima de {tmin}"
    else:
        now = None
        say = f"{DAYS[i]}{where}: {sky}, entre {tmin} e {tmax} graus"
    say += f", {rain}% de probabilidade de chuva." if rain >= 20 else ", sem chuva à vista."
    card = {"kind": "weather", "title": f"{DAYS[i]}{' · ' + place if place else ''}", "now": now, "max": tmax, "min": tmin,
            "rain": rain, "sky": sky, "code": int(d["weather_code"][i])}
    return say, card


# ------------------------------------------------------------------------------------------------ WhatsApp contacts
SKIP_WORDS = {"o", "a", "ao", "a", "do", "da", "de", "dos", "das", "para", "pro", "pra", "meu", "minha", "mano", "senhor",
              "senhora", "sr", "sra", "no", "na", "whatsapp", "zap"}


def load_contacts() -> list[dict]:
    try:
        return json.loads(CONTACTS.read_text(encoding="utf-8")).get("contacts", [])
    except (OSError, ValueError):
        return []


def save_contacts(rows: list[dict]) -> int:
    """The list the Mac app read from WhatsApp, kept only on this computer (owner-only file)."""
    keep = []
    for r in rows:
        name = " ".join(str(r.get("name") or "").split())[:80]
        phone = re.sub(r"\D", "", str(r.get("phone") or ""))[:16]
        if name and len(phone) >= 8:
            keep.append({"name": name, "phone": phone, "last": float(r.get("last") or 0),
                         "photo": re.sub(r"[^0-9A-Za-z._-]", "", str(r.get("photo") or ""))[:60]})
    HOME.mkdir(parents=True, exist_ok=True)
    CONTACTS.write_text(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "contacts": keep}, ensure_ascii=False),
                        encoding="utf-8")
    CONTACTS.chmod(0o600)
    return len(keep)


def find_contacts(name: str, contacts: list[dict] | None = None, limit: int = 6) -> list[dict]:
    """The contacts that answer to this name, best first: the whole name said wins alone; otherwise every word said must
    start a word of the name, and among those the one talked to most recently comes first («Qual Gabriel?»)."""
    contacts = load_contacts() if contacts is None else contacts
    said = [w for w in fold(name).split() if w not in SKIP_WORDS]
    if not said:
        return []
    whole = " ".join(said)
    scored = []
    for c in contacts:
        words = fold(c["name"]).split()
        if not words:
            continue
        if " ".join(words) == whole:
            score = 100
        elif all(any(w.startswith(s) for w in words) for s in said):
            score = 60 + (10 if words[0].startswith(said[0]) else 0) + (5 if len(said) > 1 else 0)
        else:
            continue
        scored.append((score, float(c.get("last") or 0), c))
    if not scored:
        return []
    scored.sort(key=lambda x: (-x[0], -x[1]))
    top = scored[0][0]
    if top == 100:
        return [scored[0][2]]
    best = [c for s, _, c in scored if s == top]
    return best[:limit]


def photo_uri(c: dict) -> str:
    """The contact's WhatsApp photo as a data: URI (a few KB), for the pill and the phone; "" when there is none."""
    name = c.get("photo") or ""
    p = PHOTOS / name
    try:
        if name and p.is_file() and p.stat().st_size < 120_000:
            return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()
    except OSError:
        pass
    return ""


def masked(phone: str) -> str:
    """+351 91• ••• 123: enough to tell two contacts apart, not the whole number on the screen."""
    d = re.sub(r"\D", "", phone or "")
    if len(d) < 7:
        return ""
    cc = "351" if d.startswith("351") else d[:len(d) - 9] if len(d) > 9 else ""
    rest = d[len(cc):]
    return f"+{cc} {rest[:2]}• ••• {rest[-3:]}".replace("+ ", "")


def card_contact(c: dict) -> dict:
    return {"name": c["name"], "sub": masked(c["phone"]), "photo": photo_uri(c)}


def first_name(c: dict) -> str:
    return (c.get("name") or "").split()[0] if c.get("name") else ""


# ------------------------------------------------------------------------------------------------- the brain's answer
ACTIONS = {"music", "play", "volume", "open_url", "open_app", "search", "timer", "reminder", "hub", "whatsapp", "task", "tell", "note",
           "weather", "lock", "open", "youtube", "quit_app", "hide", "scroll", "keys", "click", "type", "media", "fullscreen",
           "call", "message", "skip_ad", "look", "trick", "event", "move_event", "delete_event", "shot", "mail", "point", "speed",
           "crm_add", "lembrar", "esquecer", "habito", "rotina", "rotina_corre", "pc"}


MEDIA_URL = re.compile(r"youtube\.com/(?:watch|shorts)|youtu\.be/|music\.youtube|open\.spotify|netflix\.com|twitch\.tv")


def stay(text: str, out: dict, here: str = "") -> bool:
    """After this answer, does the Farol keep listening for the next order (16 Dec, David: «só pare de me ouvir quando
    eu disser... às vezes tenho tarefas seguidas»)? Yes, unless what it just did makes sound the microphone would take
    for him: a video, music, a call he just joined."""
    if out.get("listen"):
        return True
    t = fold(text)
    for a in out.get("actions", []):
        kind = a.get("type")
        if kind in ("play", "youtube", "media", "lock", "call"):
            return False
        if kind == "music" and a.get("cmd") in ("play", "next", "previous"):
            return False
        if kind == "open_url" and MEDIA_URL.search(a.get("url") or ""):
            return False
        if kind == "click" and (a.get("what") == "video" or a.get("video") or (CALL_HERE.search(here or "") and CALL_WORDS.search(t))):
            return False
    return True


def parse(raw: str) -> dict:
    """The brain answers one JSON object; anything else it says is taken as the answer to speak."""
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", (raw or "").strip(), flags=re.I)
    m = re.search(r"\{.*\}", cleaned, re.S)
    out = None
    if m:
        blob = m.group(0)
        for attempt in (
            lambda b: json.loads(b, strict=False),
            lambda b: json.JSONDecoder(strict=False).raw_decode(b)[0],
        ):
            try:
                cand = attempt(blob)
                if isinstance(cand, dict):
                    out = cand
                    break
            except ValueError:
                pass
    if not isinstance(out, dict):
        return {"say": " ".join((raw or "").split())[:600] or "Não percebi. Podes repetir?", "listen": False, "actions": []}
    acts = [a for a in (out.get("actions") or []) if isinstance(a, dict) and a.get("type") in ACTIONS]
    say = str(out.get("say") or "").strip()[:600]
    opts = [" ".join(str(o).split())[:48] for o in (out.get("options") or []) if isinstance(o, (str, int, float)) and str(o).strip()]
    # a question waits for the answer, even when the brain forgets to say so
    return {"say": say, "listen": bool(out.get("listen")) or say.endswith("?") or len(opts) >= 2, "actions": acts[:6],
            "show": str(out.get("show") or "").strip()[:80], "options": opts[:4] if len(opts) >= 2 else [],
            "goal": " ".join(str(out.get("goal") or "").split())[:300]}


def option_of(text: str, options: list[str]) -> int | None:
    """Which of the options he said: «a segunda», «o FaceTime», «amanhã de manhã» → its place; None if none."""
    said = set(_tokens(fold(text)))
    best, top = None, 0.0
    for n, o in enumerate(options):
        words = set(_tokens(fold(o)))
        hit = len(said & words) / len(words) if words else 0
        if hit > top:
            best, top = n, hit
    if top >= 0.6:   # his words first: «uma reunião amanhã» is that option, not «a primeira»
        return best
    words = fold(text).split()
    if len(words) > 2:   # «uma coisa diferente» is not «a primeira»
        words = [w for w in words if w not in ("um", "uma")]
    i = ordinal(" ".join(words), len(options))
    return i if i is not None else best if top >= 0.5 else None


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")


def spoken(text: str) -> str:
    """What the voice reads: no markdown, URLs, long IDs, quotes or emoji, one crisp spoken line."""
    text = str(text or "")
    text = re.sub(r"\[([^\]]+)\]\((?:https?://|/)[^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"#\d{5,}", "", text)
    text = EMOJI.sub("", text)
    text = re.sub(r'[*_`#«»"~|\[\]✓✔⛔⚡]', "", text)
    text = re.sub(r"\s*(?:->|→|—|–|•|·)\s*", ", ", text)
    text = re.sub(r"\s+([:;,.!?])", r"\1", text)
    text = re.sub(r"([:;,.!?])(?:\s*,)+", r"\1", " ".join(text.split()))
    return text.strip(" ,")


# 18 Dez, Marco: «aquela voz do Farol... irritante... tens que melhorar essa merda». A voz boa é a ElevenLabs: com a
# chave no Porta-chaves deste Mac (serviço «amg-elevenlabs»; ou ELEVENLABS_API_KEY), o Farol fala com ela; sem chave,
# ou se ela falhar (créditos no fim, sem rede), fica a do Edge. config.json pode mudar a voz («eleven_voice», o ID) e o
# modelo («eleven_model»). Por omissão: o George (calmo, grave, de mordomo, das vozes que qualquer conta tem) no Flash
# v2.5, o modelo mais rápido (~0,1 s), a falar português.
ELEVEN_VOICE, ELEVEN_MODEL = "JBFqnCBsd6RMkjVDRZzb", "eleven_flash_v2_5"
_eleven_key: tuple[float, str] = (0.0, "")


def eleven_key() -> str:
    """A chave da ElevenLabs deste Mac (vista de 5 em 5 min, nunca escrita em ficheiros do repo)."""
    global _eleven_key
    import os
    import subprocess
    if os.environ.get("ELEVENLABS_API_KEY"):
        return os.environ["ELEVENLABS_API_KEY"].strip()
    if time.monotonic() - _eleven_key[0] < 300:
        return _eleven_key[1]
    key = ""
    try:
        key = subprocess.run(["security", "find-generic-password", "-s", "amg-elevenlabs", "-w"],
                             capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    _eleven_key = (time.monotonic(), key)
    return key


def eleven_choice() -> tuple[str, str]:
    try:
        c = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    v = str(c.get("eleven_voice") or ELEVEN_VOICE)
    m = str(c.get("eleven_model") or ELEVEN_MODEL)
    return (v if re.fullmatch(r"[A-Za-z0-9]{10,40}", v) else ELEVEN_VOICE), (m if re.fullmatch(r"eleven_[a-z0-9_]+", m) else ELEVEN_MODEL)


async def _eleven(text: str, key: str) -> bytes:
    import httpx
    voice_id, model = eleven_choice()
    body = {"text": text, "model_id": model,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True}}
    if "flash" in model or "turbo" in model:
        body["language_code"] = "pt"
    async with httpx.AsyncClient(timeout=12) as c:
        r = await c.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}", params={"output_format": "mp3_44100_128"},
                         headers={"xi-api-key": key, "accept": "audio/mpeg"}, json=body)
    if r.status_code != 200 or not r.content:
        raise RuntimeError(f"elevenlabs {r.status_code}: {r.text[:120]}")
    return r.content


_MEM_VOICE: OrderedDict[str, bytes] = OrderedDict()


def _mem_put(key: str, data: bytes):
    _MEM_VOICE[key] = data
    _MEM_VOICE.move_to_end(key)
    while len(_MEM_VOICE) > 64:
        _MEM_VOICE.popitem(last=False)


async def voice(text: str, voice_name: str | None = None, rate: str | None = None) -> bytes | None:
    """The answer in Duarte/Raquel voice (MP3), with fast in-memory LRU + disk cache."""
    text = spoken(text)[:1500]
    if not text:
        return None
    v_name = _valid_voice(voice_name) if voice_name else chosen_voice()
    v_rate = _valid_rate(rate) if rate else chosen_rate()
    use_eleven = bool(eleven_key()) and not voice_name and not rate
    who = "eleven:" + ":".join(eleven_choice()) if use_eleven else f"{v_name}|{v_rate}|{VOICE_PITCH}"
    key = hashlib.sha1(f"{who}|{text}".encode()).hexdigest()[:24]
    if key in _MEM_VOICE:
        _MEM_VOICE.move_to_end(key)
        return _MEM_VOICE[key]
    cached = VOICES / f"{key}.mp3"
    if cached.exists():
        data = cached.read_bytes()
        if data:
            _mem_put(key, data)
            return data
    job = _MAKING.get(key)
    if job is None:
        job = asyncio.ensure_future(_make(text, cached, v_name, v_rate, use_eleven, key))
        _MAKING[key] = job
        job.add_done_callback(lambda _j: _MAKING.pop(key, None))
    return await asyncio.shield(job)


_MAKING: dict[str, asyncio.Future] = {}
_LINES: list[tuple] = []   # (session, websocket, opened at): a line to the voice service already open


def voice_soon(text: str):
    """Start making the voice now, while the brain still writes: when the Mac asks for it, it is ready (or nearly)."""
    try:
        asyncio.get_running_loop().create_task(voice(text))
    except RuntimeError:
        pass


def voice_warm():
    """Opens the line to the voice service ahead (~0,5 s), while the brain thinks: the first words come out faster."""
    if _LINES and time.monotonic() - _LINES[-1][2] < 40:
        return
    try:
        asyncio.get_running_loop().create_task(_open_line(keep=True))
    except RuntimeError:
        pass


async def _open_line(keep: bool = False):
    import aiohttp
    from edge_tts.constants import SEC_MS_GEC_VERSION, WSS_HEADERS, WSS_URL
    from edge_tts.drm import DRM
    from edge_tts.network import SSL_CTX
    from edge_tts.protocol import connect_id
    s = aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=None, connect=5, sock_read=10))
    try:
        ws = await s.ws_connect(f"{WSS_URL}&ConnectionId={connect_id()}&Sec-MS-GEC={DRM.generate_sec_ms_gec()}"
                                f"&Sec-MS-GEC-Version={SEC_MS_GEC_VERSION}", compress=15,
                                headers=DRM.headers_with_muid(WSS_HEADERS), ssl=SSL_CTX)
    except Exception:
        await s.close()
        if keep:
            return None
        raise
    line = (s, ws, time.monotonic())
    if keep:
        _LINES.append(line)
        while len(_LINES) > 2:
            old = _LINES.pop(0)
            asyncio.get_running_loop().create_task(_close_line(old))
    return line


async def _close_line(line):
    try:
        await line[1].close()
    finally:
        await line[0].close()


async def _speak_line(text: str, v_name: str, v_rate: str) -> bytes:
    """One answer through a line (a ready one if there is, else a new one): the MP3 bytes."""
    from xml.sax.saxutils import escape
    from edge_tts.config import TTSConfig
    from edge_tts.protocol import connect_id, date_to_string, mkssml, ssml_headers_plus_data
    from edge_tts.text import remove_incompatible_characters
    line = None
    while _LINES:
        cand = _LINES.pop()
        if time.monotonic() - cand[2] < 50 and not cand[1].closed:
            line = cand
            break
        asyncio.get_running_loop().create_task(_close_line(cand))
    line = line or await _open_line()
    ws = line[1]
    try:
        await ws.send_str(f"X-Timestamp:{date_to_string()}\r\nContent-Type:application/json; charset=utf-8\r\n"
                          "Path:speech.config\r\n\r\n"
                          '{"context":{"synthesis":{"audio":{"metadataoptions":{"sentenceBoundaryEnabled":"false",'
                          '"wordBoundaryEnabled":"false"},"outputFormat":"audio-24khz-48kbitrate-mono-mp3"}}}}\r\n')
        cfg = TTSConfig(v_name, v_rate, "+0%", VOICE_PITCH, "SentenceBoundary")
        await ws.send_str(ssml_headers_plus_data(connect_id(), date_to_string(),
                                                 mkssml(cfg, escape(remove_incompatible_characters(text)))))
        audio = bytearray()
        while True:
            msg = await asyncio.wait_for(ws.receive(), 10)
            if msg.type == 1:   # TEXT
                if "Path:turn.end" in msg.data:
                    break
            elif msg.type == 2:   # BINARY: 2 bytes with the header's length, the header, the audio
                h = int.from_bytes(msg.data[:2], "big")
                head = msg.data[2:h + 2]
                if b"Path:audio" in head and b"Content-Type:audio/mpeg" in head:
                    audio.extend(msg.data[h + 2:])
            else:
                raise RuntimeError(f"a voz fechou ({msg.type})")
        return bytes(audio)
    finally:
        asyncio.get_running_loop().create_task(_close_line(line))


async def _make(text: str, cached: Path, v_name: str, v_rate: str, use_eleven: bool, key: str) -> bytes | None:
    if use_eleven:
        k = eleven_key()
        if k:
            try:
                audio = await _eleven(text, k)
                VOICES.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(audio)
                _mem_put(key, audio)
                return audio
            except Exception as e:
                logging.getLogger(__name__).warning("farol voz elevenlabs: %s", e)
    try:
        import edge_tts
    except ImportError:
        return None
    buf = bytearray()

    async def fetch():
        async for chunk in edge_tts.Communicate(text, v_name, rate=v_rate, pitch=VOICE_PITCH).stream():
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
    try:
        await asyncio.wait_for(fetch(), 10)
    except Exception:
        try:
            audio = await asyncio.wait_for(_speak_line(text, v_name, v_rate), 3)
            if audio:
                buf.extend(audio)
        except Exception:
            return None
    audio = bytes(buf)
    if not audio:
        return None
    VOICES.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(audio)
    _mem_put(key, audio)
    old = sorted(VOICES.glob("*.mp3"), key=lambda f: f.stat().st_mtime)[:-200]
    for f in old:
        f.unlink(missing_ok=True)
    return audio

def parts(text: str) -> list[str]:
    """The answer cut for the voice: the first sentence alone (it is ready first and starts playing), then the rest
    together (made while the first plays). The Mac asks for each part; the Hub has them made ahead."""
    t = spoken(text)
    m = re.match(r"(.+?[.!?…])\s+(?=\S)", t)
    if not m or len(t) - m.end() < 2:
        return [t] if t else []
    return [m.group(1), t[m.end():]]


# ----------------------------------------------------------- Skydive: eyes, tricks, the calendar, the mail, the hands' pace
# 16 Dec, David, after the reel of OpenAI's Skydive (an agent that sees the screen and a sheet of paper held to the camera,
# learns «when I snap my fingers, send», moves a meeting, says which e-mails come first, mails a screenshot, shows where a
# thing is, works step by step watching the screen and stops at Esc): «quero fazer as funcionalidades todas iguais ou
# melhores». Here the part with no AI: the words that ask for them, the tricks he taught and the calendar the Mac sends
# (kept in ~/.team-agent/farol on this computer, never in the database or the sync).
EYES = HOME / "brain" / "olhos"   # inside the brain's folder: Claude opens the pictures with its own Read tool
TRICKS = HOME / "truques.json"
AGENDA = HOME / "agenda.json"
SOUNDS = {"snap": "estalares os dedos", "clap": "bateres palmas", "whistle": "assobiares", "knock": "bateres na mesa"}
SOUND_WORDS = (("snap", re.compile(r"\bestal\w*(?: (?:os|dos|com os))? dedos\b|\bestalo\b|\bestalido\b|\bsnap\b")),
               ("clap", re.compile(r"\bbat\w*(?: (?:as|duas|umas?))? palmas?\b|\bpalmas\b|\bclap\b")),
               ("whistle", re.compile(r"\bassobi\w*|\bwhistle\b")),
               ("knock", re.compile(r"\bbat\w* (?:na|em) (?:mesa|porta|secretaria|madeira)\b|\btoc toc\b|\bknock\b")))
DO_VERBS = ("carrega clica manda envia abre pausa poe toca fecha para passa liga desliga sobe desce faz mostra diz tira "
            "bloqueia minimiza muda vai pesquisa procura escreve le olha salta da mete baixa aumenta responde guarda apaga "
            "continua volta entra sai").split()
YOU_DO = {"carregas": "carrega", "clicas": "clica", "mandas": "manda", "envias": "envia", "abres": "abre", "pausas": "pausa",
          "poes": "poe", "tocas": "toca", "fechas": "fecha", "passas": "passa", "ligas": "liga", "desligas": "desliga",
          "mostras": "mostra", "dizes": "diz", "tiras": "tira", "bloqueias": "bloqueia", "abras": "abre", "carregues": "carrega",
          "cliques": "clica", "mandes": "manda", "envies": "envia", "ponhas": "poe", "toques": "toca", "feches": "fecha"}
TEACH = re.compile(r"^(?:a partir de agora |de agora em diante |daqui para a frente |sempre )?(?:quando|sempre que|cada vez que|se) "
                   r"(?:eu )?(?P<when>.+?)(?: entao| tu| podes| quero que)? (?P<do>(?:" + "|".join(DO_VERBS + list(YOU_DO)) + r")\b.*)$")
SAY_TRIGGER = re.compile(r"^(?:disser|digo|diga|dizer|falar)(?: (?:a palavra|a frase|as palavras))?\s+(.+)$")
TRICKS_LIST = re.compile(r"\b(?:que|quais (?:sao )?(?:os )?)(?:truques|atalhos)\b|\b(?:truques|atalhos) (?:que )?(?:sabes|tens|aprendeste|conheces)\b|"
                         r"^(?:os )?(?:meus )?truques$")
FORGET_TRICK = re.compile(r"^(?:esquece|apaga|tira|remove|anula|cancela|desliga)(?: (?:o|os|esse|todos os|a|esses))? (?:truques?|atalhos?)\b\s*(.*)$")


def tricks() -> list[dict]:
    try:
        rows = json.loads(TRICKS.read_text(encoding="utf-8"))
        return [r for r in rows if isinstance(r, dict) and r.get("do")] if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def _save_tricks(rows: list[dict]):
    HOME.mkdir(parents=True, exist_ok=True)
    TRICKS.write_text(json.dumps(rows[-30:], ensure_ascii=False, indent=1), encoding="utf-8")


def sounds() -> list[str]:
    """The sounds the Mac listens for: only those that have a trick."""
    return sorted({r["when"] for r in tricks() if r.get("when") in SOUNDS})


def trick_said(r: dict) -> str:
    return f"disseres «{r.get('phrase', '')}»" if r.get("when") == "say" else SOUNDS.get(r.get("when", ""), "")


def learn(when: str, do: str, phrase: str = "") -> dict:
    """Keeps a trick (one per sound or phrase: a new one replaces the old) and says it back."""
    do = " ".join(str(do or "").split()).strip(" ,.")
    phrase = fold(phrase)
    if when not in SOUNDS and not (when == "say" and phrase):
        return {"say": "Esse sinal ainda não sei ouvir. Sei estalos dos dedos, palmas, assobios, bater na mesa ou uma frase.", "actions": []}
    rows = [r for r in tricks() if not (r.get("when") == when and r.get("phrase", "") == phrase)]
    if not do:
        _save_tricks(rows)
        return {"say": "Esquecido.", "actions": [{"type": "tricks", "sounds": sounds()}]}
    row = {"when": when, "do": do, "at": round(datetime.now().timestamp())}
    if phrase:
        row["phrase"] = phrase
    _save_tricks(rows + [row])
    return {"say": f"Combinado. Sempre que {trick_said(row)}, faço: {do}.", "show": "✨ Truque novo",
            "actions": [{"type": "tricks", "sounds": sounds()}]}


def teach(text: str) -> dict | None:
    """«Quando eu estalar os dedos, carrega em enviar», «sempre que eu disser bom dia, abre o Gmail e a agenda»,
    «que truques sabes?», «esquece o truque das palmas». None: not about tricks."""
    t = fold(text)
    if TRICKS_LIST.search(t) and len(t.split()) <= 8:
        rows = tricks()
        if not rows:
            return {"say": "Ainda não me ensinaste truques. Diz, por exemplo: quando eu estalar os dedos, carrega em enviar.", "actions": []}
        said = "; ".join(f"quando {trick_said(r)}, {r['do']}" for r in rows[-6:])
        return {"say": f"Sei {len(rows)}: {said}.", "actions": []}
    m = FORGET_TRICK.match(t)
    if m:
        rest = m.group(1)
        if not rest or re.search(r"\btodos\b|\btudo\b", t) or t.split()[1:2] == ["os"]:
            _save_tricks([])
            return {"say": "Esqueci os truques todos.", "actions": [{"type": "tricks", "sounds": []}]}
        for key, rx in SOUND_WORDS:
            if rx.search(rest):
                return learn(key, "")
        for key, word in (("snap", r"dedos?"), ("clap", r"palmas?"), ("whistle", r"assobios?"), ("knock", r"mesa|toque")):
            if re.search(rf"\b(?:{word})\b", rest):   # «esquece o truque dos dedos»
                return learn(key, "")
        for r in tricks():
            if r.get("phrase") and r["phrase"] in rest:
                return learn("say", "", r["phrase"])
        return {"say": "Não tenho esse truque. Pergunta-me que truques sei.", "actions": []}
    m = TEACH.match(t)
    if not m or len(t.split()) > 30:
        return None
    when, do = m.group("when").strip(), m.group("do")
    first, _, rest = do.partition(" ")
    do = restore(text, do)
    if first in YOU_DO:   # «carregas em enviar» is the order «carrega em enviar»
        do = (YOU_DO[first] + " " + do.partition(" ")[2]).strip()
    s = SAY_TRIGGER.match(when)
    if s:
        return learn("say", do, s.group(1))
    for key, rx in SOUND_WORDS:
        if rx.search(when):
            return learn(key, do)
    return None   # «quando chegar a casa, lembra-me...» is a reminder: the brain


def trick_for(text: str = "", sound: str = "") -> str:
    """The order a trick stands for: the sound the Mac heard, or the phrase he said (the whole of what he said)."""
    t = fold(text)
    for r in reversed(tricks()):
        if (sound and r.get("when") == sound) or (t and r.get("when") == "say" and r.get("phrase") == t):
            return r["do"]
    return ""


# the calendar: the Mac reads it (EventKit) and sends it here every few minutes; the Hub answers «o que tenho amanhã?»
# by itself (on the phone too) and gives it to the brain to move, create or cancel things
WEEK = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
WEEK_SAY = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
CAL_WORDS = re.compile(r"\b(agenda|calendario|reunio\w*|reuniao|evento\w*|compromisso\w*|marca\w*|desmarca\w*|consulta\w*|adia\w*|"
                       r"livre|ocupad\w*|disponive\w*|horario\w*|amanha|hoje|semana|segunda|terca|quarta|quinta|sexta|sabado|domingo|"
                       r"as \d{1,2}|meeting|call)\b")
AGENDA_Q = re.compile(r"^(?:e )?(?:o )?(?:que|o que|quais|quantas?|tenho|ha|como|mostra|le|diz|ve)\b")
AGENDA_EDIT = re.compile(r"\b(marca|marcar|muda|mudar|mexe|passa|passar|adia|adiar|cancela|cancelar|desmarca|desmarcar|apaga|cria|"
                         r"criar|poe|mete|adiciona|move|mover|manda|envia|lembra)\b")


def save_agenda(rows: list) -> int:
    out = []
    for r in rows[:400]:
        if isinstance(r, dict) and r.get("id") and r.get("start"):
            out.append({"id": str(r["id"])[:200], "title": " ".join(str(r.get("title") or "(sem título)").split())[:120],
                        "start": str(r["start"])[:16], "end": str(r.get("end") or r["start"])[:16], "all_day": bool(r.get("all_day")),
                        "cal": str(r.get("cal") or "")[:40], "place": " ".join(str(r.get("place") or "").split())[:80]})
    HOME.mkdir(parents=True, exist_ok=True)
    AGENDA.write_text(json.dumps({"at": round(datetime.now().timestamp()), "events": out}, ensure_ascii=False), encoding="utf-8")
    return len(out)


def agenda(days: int = 14, start: datetime | None = None) -> list[dict] | None:
    """The events from now (or `start`) for `days` days, in order; None when the Mac never sent the calendar."""
    try:
        rows = json.loads(AGENDA.read_text(encoding="utf-8")).get("events", [])
    except (OSError, ValueError, AttributeError):
        return None
    now = start or datetime.now()
    first = now.strftime("%Y-%m-%dT%H:%M") if start is None else now.strftime("%Y-%m-%dT00:00")
    last = datetime.fromordinal(now.toordinal() + days).strftime("%Y-%m-%dT00:00")
    return sorted((r for r in rows if r["end"] >= first and r["start"] < last), key=lambda r: r["start"])


def _hour(stamp: str) -> str:
    h, m = int(stamp[11:13]), int(stamp[14:16])
    return f"{h}" if not m else f"{h} e {m:02d}"


def agenda_for_brain() -> str:
    rows = agenda(14)
    if rows is None:
        return "(o Mac ainda não mandou o calendário: o Agente AMG precisa de acesso ao Calendário)"
    lines = []
    for n, r in enumerate(rows[:60], 1):
        d = datetime.fromisoformat(r["start"])
        when = "o dia todo" if r["all_day"] else f"{r['start'][11:16]}-{r['end'][11:16]}"
        lines.append(f"[E{n}] {WEEK_SAY[d.weekday()][:3]} {d:%d/%m} {when} {r['title']}" + (f" @ {r['place']}" if r["place"] else "")
                     + (f" ({r['cal']})" if r["cal"] else ""))
    return "\n".join(lines) or "(nada marcado nos próximos 14 dias)"


def event_ref(n) -> dict | None:
    """[E3] of the brain's list → that event (the same list, in the same order)."""
    rows = agenda(14) or []
    return rows[n - 1] if isinstance(n, int) and 1 <= n <= min(len(rows), 60) else None


def agenda_ask(t: str) -> dict | None:
    """«O que tenho amanhã?», «tenho reuniões hoje?», «o que é que tenho na sexta?», «a minha agenda da semana»."""
    if not CAL_WORDS.search(t) or AGENDA_EDIT.search(t) or len(t.split()) > 12 or WEATHER.search(t):
        return None
    if not (AGENDA_Q.match(t) or re.search(r"\b(agenda|calendario)\b", t)):
        return None
    if not re.search(r"\b(agenda|calendario|reunio\w*|reuniao|compromisso\w*|evento\w*|marcad\w*|tenho|ocupad\w*|livre)\b", t):
        return None
    today = datetime.now()
    day, days, label = 0, 1, "Hoje"
    if "depois de amanha" in t:
        day, label = 2, "Depois de amanhã"
    elif "amanha" in t:
        day, label = 1, "Amanhã"
    elif "semana" in t:
        days, label = 7, "Esta semana"
    else:
        for i, w in enumerate(WEEK):
            if re.search(rf"\b{w}\b", t):
                day = (i - today.weekday()) % 7 or 7
                label = f"Na {WEEK_SAY[i]}" if i < 5 else f"No {WEEK_SAY[i]}"
                break
    start = datetime.fromordinal(today.toordinal() + day)
    rows = agenda(days, start)
    if rows is None:
        return {"say": "Ainda não vejo o teu calendário. No Mac, dá ao Agente AMG acesso ao Calendário e pergunta outra vez.", "actions": []}
    if day == 0 and days == 1:
        rows = [r for r in rows if r["end"] >= today.strftime("%Y-%m-%dT%H:%M")]
    if not rows:
        return {"say": f"{label} não tens nada marcado.", "show": f"📅 {label} · livre", "actions": []}
    parts = []
    for r in rows[:6]:
        d = datetime.fromisoformat(r["start"])
        lead = f"{WEEK_SAY[d.weekday()]}, " if days > 1 else ""
        parts.append(f"{lead}{'o dia todo' if r['all_day'] else 'às ' + _hour(r['start'])}, {r['title']}")
    n = len(rows)
    count = {1: "uma coisa", 2: "duas coisas", 3: "três coisas"}.get(n, f"{n} coisas")
    more = f"; e mais {n - 6}" if n > 6 else ""
    return {"say": f"{label} tens {count}: " + "; ".join(parts) + more + ".", "show": f"📅 {label} · {n}", "actions": []}


# the eyes: the camera (a sheet of paper, a thing in his hand) or the screen as a picture; the Mac takes it and asks again
LOOK = re.compile(r"^(?:(?:olha|olhar|ve|ver|repara|le|ler|analisa|explica|resume|resumir|traduz|traduzir|corrige|verifica|confere|descreve|"
                  r"identifica|avalia)(?: me| la| bem)?\b|o que (?:e que )?(?:ves|estas a ver|e isto|e isso|esta (?:aqui|no ecra|escrito)|"
                  r"diz (?:aqui|isto|esta|este)|achas (?:disto|desta|deste|disso)|tenho (?:na mao|aqui))|que (?:e|achas d\w*) (?:isto|isso))")
LOOK_THING = re.compile(r"\b(isto|isso|aqui|ecra|pagina|janela|site|folha|papel|caderno|livro|foto|imagem|desenho|grafico|codigo|erro|"
                        r"texto|documento|artigo|mao|camara|ves|ver|escrito|disto|disso|desta|deste)\b")
CAM = re.compile(r"\b(folha|papel|caderno|livro|post it|bilhete|desenho|mao|maos|camara|webcam|estou a mostrar|tenho aqui|que tenho)\b")
MAIL_WORD = re.compile(r"\b(e ?mails?|mails?|correio|caixa de entrada|inbox|gmail)\b")
MAIL_Q = re.compile(r"\b(priori\w*|importante\w*|urgente\w*|primeiro|responder|novos?|novidades|resume|resumo|chegou|tenho|ha|ve|ver|olha|le)\b")
MAIL_NOT = re.compile(r"\b(manda|envia|escreve|responde a|responde ao|responde aos|reencaminha|apaga|arquiva|abre o gmail|abre o mail)\b")
SPEED = re.compile(r"^(?:(?:mexe te|mexe|move te|trabalha|faz as coisas|faz tudo|vai|anda|age|clica|fica|poe te|mete te|passa a|modo)\s+)?"
                   r"(?:(?:mais|um pouco mais|um bocado mais)\s+)?(devagar|devagarinho|lento|com calma|deliberado|normal|equilibrado|"
                   r"rapido|depressa|veloz)$")
SHOT = re.compile(r"^(?:tira|faz|captura|tira me)(?: um| uma)? (?:print|printscreen|screenshot|captura(?: de ecra)?|foto(?:grafia)? (?:ao|do) ecra)"
                  r"(?: (?:a|ao|da|do|desta|deste|disto|disso|dessa|desse|de))?\s*(?P<what>janela|ecra|pagina|tudo|ecra todo|ecra inteiro|isto)?$")
WHERE = re.compile(r"^(?:mostra me |diz me |aponta |aponta me |indica me |indica )?onde (?:e que )?(?:esta|fica|e|estao|ficam|carrego|clico|tenho)"
                   r"(?: (?:o|a|os|as|para|pra|em|no|na|botao|link|opcao|de|do|da))* (.+)$")


def look(t: str, here: str = "") -> dict | None:
    """«Olha para isto», «lê o que está nesta folha», «o que achas deste gráfico?», «resume esta página»."""
    if len(t.split()) > 16 or not LOOK.match(t) or not LOOK_THING.search(t):
        return None
    if re.search(r"\b(tempo|previsao|mensage\w*|whatsapp|notificac\w*|agenda)\b", t):
        return None
    src = "camera" if CAM.search(t) else "screen"
    return {"say": "", "show": "📷 A olhar pela câmara" if src == "camera" else "👀 A olhar para o ecrã", "listen": False,
            "actions": [{"type": "look", "src": src}]}


def mail_triage(t: str, here: str = "") -> dict | None:
    """«O que devo priorizar no e-mail?», «tenho e-mails importantes?»: o Gmail à frente, um olhar, e o cérebro diz."""
    if not MAIL_WORD.search(t) or not MAIL_Q.search(t) or MAIL_NOT.search(t) or len(t.split()) > 16:
        return None
    ask = ("Olha para a caixa de entrada do Gmail na imagem e diz-me, por ordem, os e-mails que devo tratar primeiro (no "
           "máximo três) e porquê, com o que sabes da empresa e dos clientes. Se vires spam ou promoções, ignora-os.")
    acts = [] if re.search(r"gmail|mail\.google|inbox|caixa de entrada", here or "", re.I) else \
        [{"type": "open_url", "url": "https://mail.google.com/mail/u/0/#inbox"}]
    acts.append({"type": "look", "src": "screen", "wait": 4.0 if acts else 0.3, "ask": ask})
    return {"say": "", "show": "📬 A ver o teu e-mail", "listen": False, "actions": acts}


def speed(t: str) -> dict | None:
    """«Mexe-te mais devagar», «modo rápido», «faz as coisas com calma»: o ritmo das mãos (o rato, os passos)."""
    m = SPEED.match(t)
    if not m or (len(t.split()) == 1 and t not in ("devagar", "devagarinho", "deliberado")):
        return None
    w = m.group(1)
    pace = "slow" if w in ("devagar", "devagarinho", "lento", "com calma", "deliberado") else "normal" if w in ("normal", "equilibrado") else "fast"
    say = {"slow": "Ok, devagar: vês cada passo.", "normal": "Ok, ritmo normal.", "fast": "Ok, rápido."}[pace]
    return {"say": say, "show": {"slow": "🐢 Devagar", "normal": "Ritmo normal", "fast": "⚡ Rápido"}[pace], "actions": [{"type": "speed", "pace": pace}]}


def shot(t: str) -> dict | None:
    m = SHOT.match(t)
    if not m:
        return None
    what = "screen" if m.group("what") in ("ecra", "tudo", "ecra todo", "ecra inteiro") else "window"
    return {"say": "", "show": "📸 Print", "actions": [{"type": "shot", "what": what}]}


def point(t: str, screen: list[dict] | None) -> dict | None:
    """«Onde é que está o botão de enviar?», «mostra-me onde fica a pesquisa»: um círculo à volta dele no ecrã."""
    m = WHERE.match(t)
    if not m:
        return None
    e = on_screen(m.group(1), screen)
    if not e:
        return None   # the brain reads the screen and points by meaning, or says it isn't there
    return {"say": "", "show": f"👉 {e.get('t', '')[:40]}", "actions": [{"type": "point", "el": e["i"], "text": e.get("t", "")}]}


def skydive(t: str, here: str, screen: list[dict] | None) -> dict | None:
    return agenda_ask(t) or mail_triage(t, here) or look(t, here) or speed(t) or shot(t) or point(t, screen)


def keep_eyes(data: bytes, ext: str = "jpg") -> Path:
    """A picture from the phone (or the Mac), where the brain can open it; only the last 40 stay."""
    EYES.mkdir(parents=True, exist_ok=True)
    f = EYES / f"{datetime.now():%Y%m%d-%H%M%S}-{hashlib.sha1(data).hexdigest()[:6]}.{ext}"
    f.write_bytes(data)
    for old in sorted(EYES.glob("*.*"), key=lambda p: p.stat().st_mtime)[:-40]:
        old.unlink(missing_ok=True)
    return f


def eyes(paths, data_url: str = "") -> list[Path]:
    """The pictures of this turn: files the Mac took in olhos/ (nothing outside it), or the phone's photo."""
    out = []
    for p in paths if isinstance(paths, list) else []:
        try:
            f = Path(str(p)).expanduser().resolve()
        except (OSError, RuntimeError):
            continue
        if f.is_file() and EYES.resolve() in f.parents and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic"):
            out.append(f)
    m = re.match(r"^data:image/(jpeg|jpg|png);base64,(.+)$", data_url or "", re.S)
    if m:
        try:
            raw = base64.b64decode(m.group(2), validate=False)
        except ValueError:
            raw = b""
        if 1000 < len(raw) < 12_000_000:
            out.append(keep_eyes(raw, "png" if m.group(1) == "png" else "jpg"))
    return out[:4]


def briefing(name: str, hour: int, tasks: list[str], plans: list[tuple], sessions: list[dict]) -> str:
    """What he hears when the call is answered: where things stand, in four short sentences at most, without the brain
    (it has to be there at once). `tasks` are his open titles, the first one first; `plans` are (title, done, total)."""
    hello = "Bom dia" if 5 <= hour < 12 else "Boa tarde" if 12 <= hour < 20 else "Boa noite"
    out = [f"{hello}, {name}."]
    short = lambda t: t if len(t) <= 60 else t[:60].rsplit(" ", 1)[0]
    waiting = [s for s in sessions if s["state"] in ("question", "permission")]
    working = [s for s in sessions if s["state"] == "working"]
    if waiting:
        more = f", e mais {len(waiting) - 1}" if len(waiting) > 1 else ""
        out.append(f"O Claude está à tua espera em «{short(waiting[0]['name'])}»{more}.")
    elif working:
        out.append("O Claude está a trabalhar " + (f"em «{short(working[0]['name'])}»." if len(working) == 1 else f"em {len(working)} coisas."))
    if tasks:
        n = "uma tarefa aberta" if len(tasks) == 1 else f"{len(tasks)} tarefas abertas"
        out.append(f"Tens {n}; a primeira é «{short(tasks[0])}».")
    elif plans:
        title, done, total = plans[0]
        out.append(f"O plano «{short(title)}» vai em {done} de {total}.")
    else:
        out.append("Não tens tarefas abertas.")
    out.append("Em que pegamos?")
    return " ".join(out)

def split_sentences(text: str) -> list[str]:
    """Parte a resposta em frases curtas para o Duarte começar a falar logo na primeira frase."""
    clean = spoken(text)[:1500]
    if not clean:
        return []
    raw = [p.strip() for p in re.split(r"(?<=[.!?])\s+", clean) if p.strip()]
    out: list[str] = []
    for p in raw:
        if out and len(out[-1]) < 42 and len(out[-1]) + len(p) < 150:
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    return out or [clean]


async def voice_stream(text: str, voice_name: str | None = None, rate: str | None = None):
    """Gera chunks MP3 em streaming assim que o primeiro frame chega do Duarte (baixa latência)."""
    text = spoken(text)[:1500]
    if not text:
        return
    v_name = _valid_voice(voice_name) if voice_name else chosen_voice()
    v_rate = _valid_rate(rate) if rate else chosen_rate()
    use_eleven = bool(eleven_key()) and not voice_name and not rate
    who = "eleven:" + ":".join(eleven_choice()) if use_eleven else f"{v_name}|{v_rate}|{VOICE_PITCH}"
    key = hashlib.sha1(f"{who}|{text}".encode()).hexdigest()[:24]
    if key in _MEM_VOICE:
        _MEM_VOICE.move_to_end(key)
        yield _MEM_VOICE[key]
        return
    cached = VOICES / f"{key}.mp3"
    if cached.exists():
        data = cached.read_bytes()
        if data:
            _mem_put(key, data)
            yield data
            return
    if use_eleven:
        data = await voice(text, voice_name=voice_name, rate=rate)
        if data:
            yield data
        return
    import edge_tts
    buf = bytearray()
    async for chunk in edge_tts.Communicate(text, v_name, rate=v_rate, pitch=VOICE_PITCH).stream():
        if chunk["type"] == "audio" and chunk.get("data"):
            d = chunk["data"]
            buf.extend(d)
            yield d
    if buf:
        data = bytes(buf)
        VOICES.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(data)
        _mem_put(key, data)
