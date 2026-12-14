"""Jarvis: the personal agent behind one button (14 Dec, David: «um botão que nós apertamos e falamos com o Jarvis... uma
inteligência artificial esperta... se houver alguma dúvida ela que fale comigo... que eu possa mandá-lo fazer qualquer
tarefa, responder aos e-mails, fazer um site»).

This module is the part that needs no web server: what is said is cleaned, the quick commands are understood without any
AI (music, volume, the hour, the weather), the WhatsApp contacts are found by name, and the brain's JSON is read. The
router (routers/jarvis.py) asks the brain (Claude Sonnet) the rest and keeps the conversation; the Mac app
(mac/jarvis.swift) listens, shows the pill at the top of the screen, speaks and does what is asked; the phone does the
same on the Hub's page #/jarvis.

The contacts come from WhatsApp on this Mac (the app reads its database and sends the list here). They stay in
~/.team-agent/jarvis on this computer: never in the database, never in the sync, never sent to an AI.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

HOME = Path.home() / ".team-agent" / "jarvis"
CONTACTS = HOME / "contacts.json"
PHOTOS = HOME / "photos"
CONFIG = HOME / "config.json"
VOICES = HOME / "voz"   # the spoken answers, cached by text (the same «Estou a ouvir» is not fetched twice)

# 14 Dec, David: «um homem, voz suave, calma, como um agente profissional, um bom português de Portugal», not the Mac's
# robotic Joana. Duarte is Microsoft's neural pt-PT man (the same edge-tts voices as the carousels' voice-overs,
# library/skills/instagram-carousel/scripts/voice); a little slower and lower than his default reads calm.
VOICE, VOICE_RATE, VOICE_PITCH = "pt-PT-DuarteNeural", "-6%", "-3Hz"


def fold(text: str) -> str:
    """Lower case, no accents, no punctuation: «Próxima música!» and «proxima musica» are the same order."""
    t = unicodedata.normalize("NFKD", (text or "").lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9%:]+", " ", t).split())


WAKE = re.compile(r"^\s*(?:(?:ok|ei|hey|hei|ola|olá)\s*,?\s*)?(?:jarvis|j[aá]rvis|jarvas|jervis|travis)\b[\s,.!?:;-]*", re.I)


def clean(text: str) -> str:
    """What was heard, without the wake word in front and the spaces doubled."""
    return " ".join(WAKE.sub("", (text or "").strip()).split())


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
    (re.compile(r"^(silencio|mute|sem som|tira o som)$"), lambda m, t: {"say": "", "actions": [{"type": "volume", "level": 0}]}),
    (re.compile(r"^(que horas sao|que horas e que sao|horas)$"),
     lambda m, t: {"say": f"São {datetime.now().strftime('%H:%M').replace(':', ' e ')}.", "actions": []}),
    (re.compile(r"^(bloqueia|tranca|fecha)( o)? (mac|computador|ecra|pc)$"), lambda m, t: {"say": "", "actions": [{"type": "lock"}]}),
)
WEATHER = re.compile(r"\b(tempo|previsao|chover|chove|chuva|temperatura|graus|calor|frio|sol|weather|meteorologia)\b")
WEATHER_NOT = re.compile(r"\b(perder tempo|quanto tempo|a tempo|ao mesmo tempo|tempo real|tempo livre|(tenho|tens|tem|temos|sem|mais|pouco|muito|o meu|todo o) tempo)\b")


def fast(text: str) -> dict | None:
    """The orders that need no AI, understood here in a millisecond. None: the brain decides."""
    t = fold(text)
    if not t or len(t) > 90:
        return None
    for rx, make in FAST:
        m = rx.search(t)
        if m:
            return make(m, t)
    if WEATHER.search(t) and not WEATHER_NOT.search(t) and len(t.split()) <= 12 and not re.search(r"\b(manda|envia|mensagem|email|e mail)\b", t):
        day = 2 if "depois de amanha" in t else 1 if "amanha" in t else 0
        return {"say": "", "actions": [{"type": "weather", "day": day}]}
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
ACTIONS = {"music", "play", "volume", "open_url", "open_app", "search", "timer", "reminder", "hub", "whatsapp", "task", "note",
           "weather", "lock"}


def parse(raw: str) -> dict:
    """The brain answers one JSON object; anything else it says is taken as the answer to speak."""
    m = re.search(r"\{.*\}", raw or "", re.S)
    out = None
    if m:
        try:
            out = json.loads(m.group(0))
        except ValueError:
            out = None
    if not isinstance(out, dict):
        return {"say": " ".join((raw or "").split())[:600] or "Não percebi. Podes repetir?", "listen": False, "actions": []}
    acts = [a for a in (out.get("actions") or []) if isinstance(a, dict) and a.get("type") in ACTIONS]
    return {"say": str(out.get("say") or "").strip()[:600], "listen": bool(out.get("listen")), "actions": acts[:4]}


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")


def spoken(text: str) -> str:
    """What the voice reads: no markdown, quotes or emoji, one line."""
    text = EMOJI.sub("", text or "")
    text = re.sub(r"[*_`#«»\"]", "", text)
    text = re.sub(r"\s*[—–•]\s*", ", ", text)   # a dash or a bullet is a pause
    text = re.sub(r"([:;,.!?])(?:\s*,)+", r"\1", " ".join(text.split()))   # never «olá: ,» or «Feito , mandei»
    return text.strip(" ,")


async def voice(text: str) -> bytes | None:
    """The answer in Duarte's voice (MP3), or None (no edge-tts, no internet): then the Mac speaks with its own voice."""
    text = spoken(text)[:1500]
    if not text:
        return None
    key = hashlib.sha1(f"{VOICE}|{VOICE_RATE}|{VOICE_PITCH}|{text}".encode()).hexdigest()[:24]
    cached = VOICES / f"{key}.mp3"
    if cached.exists():
        return cached.read_bytes()
    try:
        import edge_tts
    except ImportError:
        return None
    audio = bytearray()

    async def fetch():
        async for chunk in edge_tts.Communicate(text, VOICE, rate=VOICE_RATE, pitch=VOICE_PITCH).stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
    try:
        await asyncio.wait_for(fetch(), 12)
    except Exception:
        return None
    if not audio:
        return None
    VOICES.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(bytes(audio))
    old = sorted(VOICES.glob("*.mp3"), key=lambda f: f.stat().st_mtime)[:-200]
    for f in old:
        f.unlink(missing_ok=True)
    return bytes(audio)
