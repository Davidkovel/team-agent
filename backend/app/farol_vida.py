"""O que o Farol sabe da vida da pessoa e do Mac (19 dez, Marco: «quero que fique idêntico ao do reel»).

- Memória em grafo: a pessoa ao centro, ligada a rotina, trabalho, pessoas, lugares, gostos e metas. O cérebro lê-a em
  cada pedido (curta, ~1 KB) e junta o que ouve («lembra-te que...»). A página #/farol desenha-a à volta do orbe.
- Hábitos (feito hoje / dias seguidos) e rotinas («bom dia» = uma lista de passos que o Farol faz um a um).
- Copiados: o histórico do que se copia, que o Mac guarda (mac/farol_notch.swift) e o cérebro lê quando se fala nisso.
- O Mac: memória, CPU, disco, o que mais pesa e quanto há em caches e no lixo; limpar só depois do «sim».

Tudo num ficheiro por computador (~/.team-agent/farol/vida.json): cada um tem a sua vida, nada vai para o git.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path

HOME = Path.home() / ".team-agent" / "farol"
FILE = HOME / "vida.json"
CLIP = HOME / "copiados.json"
SKIP = re.compile(r"^(com\.apple\.|CloudKit|FamilyCircle|GeoServices)")
# o que nunca se limpa: o sistema, e caches que são ferramentas (o Codex do KID, o Claude, o Playwright, o próprio AMG)
KEEP = re.compile(r"^(com\.apple\.|CloudKit|FamilyCircle|GeoServices|Codex|com\.openai|claude|ms-playwright|pt\.amg|com\.anthropic)", re.I)
CATS = ("rotina", "trabalho", "pessoas", "lugares", "gostos", "metas", "outras")
CLIP_WORDS = re.compile(r"\b(copiei|copiado|copiados|copiaste|clipboard|area de transferencia|o que copiei)\b")


def load() -> dict:
    try:
        v = json.loads(FILE.read_text())
    except (OSError, ValueError):
        v = {}
    v.setdefault("nos", [])
    v.setdefault("habitos", {})
    v.setdefault("rotinas", {})
    v.setdefault("timers", [])
    v.setdefault("lembretes", [])
    v.setdefault("cfg", {})
    return v


def save(v: dict):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(v, ensure_ascii=False, indent=1))
    tmp.replace(FILE)


def _fold(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


# ------------------------------------------------------------------------------------------------- memória
GUESS = (("pessoas", r"\b(chama|namorad|amig|mae|pai|irma|irmao|socio|primo|tio|tia|barbeiro|colega|filho|filha|e o|e a)\b"),
         ("lugares", r"\b(mora|vive|casa|rua|cidade|ginasio|escola|faculdade|loja|stand|em leiria|morada)\b"),
         ("rotina", r"\b(todos os dias|sempre|de manha|a noite|acordo|deito|treino|segunda|terca|quarta|quinta|sexta|sabado|domingo)\b"),
         ("gostos", r"\b(gosto|adoro|odeio|prefiro|favorit|musica|comida|carro|filme|serie)\b"),
         ("metas", r"\b(quero|objetivo|meta|sonho|plano|vou conseguir|ate ao fim)\b"),
         ("trabalho", r"\b(empresa|cliente|negocio|projeto|trabalho|vend|loja|agencia|lead|site)\b"))


def guess(text: str) -> str:
    f = _fold(text)
    for cat, rx in GUESS:
        if re.search(rx, f):
            return cat
    return "outras"


def remember(cat: str, text: str) -> str:
    cat = cat if cat in CATS else guess(text)
    text = " ".join(str(text).split())[:200]
    if not text:
        return ""
    v = load()
    key = _fold(text)
    v["nos"] = [n for n in v["nos"] if _fold(n["text"]) != key]
    v["nos"].append({"cat": cat, "text": text, "at": round(time.time())})
    v["nos"] = v["nos"][-120:]
    save(v)
    return text


def forget(text: str) -> int:
    v = load()
    words = [w for w in _fold(text).split() if len(w) > 2]
    keep = [n for n in v["nos"] if not (words and all(w in _fold(n["text"]) for w in words))]
    gone = len(v["nos"]) - len(keep)
    v["nos"] = keep
    save(v)
    return gone


# ------------------------------------------------------------------------------------------------- hábitos
def _streak(days: list[str]) -> int:
    have, d, n = set(days), date.today(), 0
    if d.isoformat() not in have:
        d -= timedelta(days=1)
    while d.isoformat() in have:
        n += 1
        d -= timedelta(days=1)
    return n


def habit(name: str, done: bool = True) -> tuple[str, int]:
    name = " ".join(str(name).split())[:40].lower()
    v = load()
    days = v["habitos"].setdefault(name, [])
    today = date.today().isoformat()
    if done and today not in days:
        days.append(today)
    if not done and today in days:
        days.remove(today)
    v["habitos"][name] = days[-400:]
    save(v)
    return name, _streak(days)


def habits_now() -> list[dict]:
    today = date.today().isoformat()
    return [{"name": k, "today": today in d, "streak": _streak(d)} for k, d in load()["habitos"].items()]


# ------------------------------------------------------------------------------------------------- rotinas
def routine_save(name: str, steps: list) -> str:
    name = " ".join(str(name).split())[:40].lower()
    steps = [" ".join(str(s).split())[:200] for s in steps if str(s).strip()][:12]
    v = load()
    if steps:
        v["rotinas"][name] = steps
    else:
        v["rotinas"].pop(name, None)
    save(v)
    return name


def routine(name: str) -> tuple[str, list[str]] | None:
    rs = load()["rotinas"]
    f = _fold(name)
    for k, steps in rs.items():
        if _fold(k) == f or _fold(k) in f:
            return k, steps
    return None


# ------------------------------------------------------------------------------------------------- timers e lembretes
def timer_add(seconds: float, label: str = "") -> dict:
    v = load()
    t = {"id": f"t{int(time.time() * 1000)}", "label": " ".join(str(label).split())[:60], "end": time.time() + float(seconds),
         "secs": round(float(seconds))}
    v["timers"] = [x for x in v["timers"] if x["end"] > time.time() - 3600][-20:] + [t]
    save(v)
    return t


def timer_stop(tid: str):
    v = load()
    v["timers"] = [x for x in v["timers"] if x["id"] != tid]
    save(v)


def reminder_add(text: str, due: float | None) -> dict:
    v = load()
    r = {"id": f"r{int(time.time() * 1000)}", "text": " ".join(str(text).split())[:200], "due": due, "done": False,
         "at": round(time.time())}
    v["lembretes"] = v["lembretes"][-80:] + [r]
    save(v)
    return r


def reminder_done(rid: str, drop: bool = False):
    v = load()
    if drop:
        v["lembretes"] = [x for x in v["lembretes"] if x["id"] != rid]
    for x in v["lembretes"]:
        if x["id"] == rid:
            x["done"] = True
    save(v)


def due_now() -> list[str]:
    """O que acabou agora (timers e lembretes com hora): sai da lista de pendentes e volta como frase para o Farol dizer."""
    v, now, said = load(), time.time(), []
    for t in v["timers"]:
        if not t.get("rang") and t["end"] <= now:
            t["rang"] = True
            said.append(f"{t['label']}: o tempo acabou." if t["label"] else "O tempo acabou.")
    for r in v["lembretes"]:
        if not r["done"] and not r.get("rang") and r.get("due") and r["due"] <= now:
            r["rang"] = True
            said.append(f"Lembrete: {r['text']}")
    if said:
        save(v)
    return said


def cfg(key: str, default=None):
    return load()["cfg"].get(key, default)


def cfg_set(key: str, value):
    v = load()
    v["cfg"][key] = value
    save(v)


# ------------------------------------------------------------------------------------------------- copiados
def clip_drop(text: str):
    try:
        rows = json.loads(CLIP.read_text())
    except (OSError, ValueError):
        return
    CLIP.write_text(json.dumps([r for r in rows if r.get("text") != text], ensure_ascii=False))


def clips(n: int = 8) -> list[dict]:
    try:
        rows = json.loads(CLIP.read_text())
    except (OSError, ValueError):
        return []
    return rows[-n:][::-1]


# ------------------------------------------------------------------------------------------------- para o cérebro
def for_brain(text: str) -> str:
    v = load()
    parts = []
    if v["nos"]:
        by = {}
        for n in v["nos"]:
            by.setdefault(n["cat"], []).append(n["text"])
        lines = [f"- {c}: " + "; ".join(by[c][-8:]) for c in CATS if c in by]
        parts.append("O QUE SABES DELE (a tua memória dele; usa com naturalidade, não a recites):\n" + "\n".join(lines))
    hs = habits_now()
    if hs:
        parts.append("HÁBITOS: " + "; ".join(f"{h['name']} ({'feito hoje' if h['today'] else 'por fazer hoje'}, "
                                              f"{h['streak']} dias seguidos)" for h in hs))
    if v["rotinas"]:
        parts.append("ROTINAS GUARDADAS: " + "; ".join(f"«{k}» ({len(s)} passos)" for k, s in v["rotinas"].items()))
    if CLIP_WORDS.search(_fold(text)):
        cs = clips()
        if cs:
            parts.append("COPIADOS (do mais recente):\n" + "\n".join(f"- {c['text'][:160]}" for c in cs))
    return "\n\n".join(parts)


def graph() -> dict:
    v = load()
    now = time.time()
    return {"cats": list(CATS), "nos": v["nos"][-80:], "habitos": habits_now(),
            "rotinas": [{"name": k, "steps": s} for k, s in v["rotinas"].items()], "copiados": clips(30),
            "timers": [t for t in v["timers"] if t["end"] > now - 60],
            "lembretes": sorted([r for r in v["lembretes"] if not r["done"]], key=lambda r: r.get("due") or 9e12)
            + [r for r in v["lembretes"] if r["done"]][-5:],
            "cfg": v["cfg"]}


# ------------------------------------------------------------------------------------------------- o Mac
def _sh(*args: str, timeout: float = 3) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _size(p: Path) -> int:
    """Bytes de uma pasta, sem entrar nas do sistema (com.apple.*): nada que faça o macOS pedir autorização."""
    total = 0
    for root, dirs, files in os.walk(p, onerror=lambda e: None):
        dirs[:] = [d for d in dirs if not SKIP.match(d)]
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def _gb(b: float) -> str:
    return f"{b / 1e9:.1f} GB" if b >= 1e9 else f"{round(b / 1e6)} MB"


def pc() -> dict:
    from .farol_hud import machine
    m = machine()
    rows = []
    for line in _sh("ps", "-axco", "pid=,rss=,pcpu=,comm=").splitlines():
        p = line.split(None, 3)
        if len(p) == 4:
            rows.append((int(p[0]), int(p[1]) * 1024, float(p[2]), p[3]))
    by: dict[str, list] = {}
    for pid, rss, cpu, name in rows:
        a = by.setdefault(name, [0, 0.0, []])
        a[0] += rss
        a[1] += cpu
        a[2].append(pid)
    heavy = sorted(by.items(), key=lambda kv: -kv[1][0])[:7]
    cdir = Path.home() / "Library" / "Caches"
    try:
        caches = sum(_size(d) for d in cdir.iterdir() if not KEEP.match(d.name))
    except OSError:
        caches = 0
    trash = 0   # o Lixo é protegido pelo macOS (pede autorização): fica de fora
    boot = re.search(r"sec = (\d+)", _sh("sysctl", "-n", "kern.boottime"))
    up_h = round((time.time() - int(boot[1])) / 3600) if boot else None
    agents = sorted(x.stem for x in (Path.home() / "Library" / "LaunchAgents").glob("*.plist")) \
        if (Path.home() / "Library" / "LaunchAgents").is_dir() else []
    score = 100 - max(0, m.get("mem", 0) - 60) // 2 - max(0, m.get("cpu", 0) - 50) // 2 - max(0, m.get("disk", 0) - 70) \
        - min(10, caches // int(1e9) * 2)
    return {**m, "heavy": [{"name": k, "mem": _gb(v[0]), "bytes": v[0], "cpu": round(v[1]), "pids": v[2][:40]} for k, v in heavy],
            "caches": caches, "trash": trash, "caches_h": _gb(caches), "trash_h": _gb(trash), "up_h": up_h,
            "agents": agents[:30], "score": max(20, min(100, score))}


MINE = re.compile(r"^(Agente AMG|Python|python3?|uvicorn|claude|node|WindowServer|kernel_task|launchd|loginwindow)", re.I)


def kill(name: str, pids: list[int]) -> bool:
    """Fecha uma app pelo nome (como o «Sair» dela) ou, se não sair, os processos; nunca o próprio AMG nem o sistema."""
    if MINE.match(name) or not pids:
        return False
    import signal
    ok = False
    for pid in pids:
        try:
            os.kill(int(pid), signal.SIGTERM)
            ok = True
        except (OSError, ValueError):
            pass
    return ok


def pc_say(p: dict) -> str:
    bits = []
    if "mem" in p:
        bits.append(f"Memória a {p['mem']}%")
    if "cpu" in p:
        bits.append(f"processador a {p['cpu']}%")
    bits.append(f"disco com {p.get('disk_free_gb', '?')} GB livres")
    say = ", ".join(bits) + "."
    if p["heavy"]:
        say += f" O que mais pesa é {p['heavy'][0]['name']} ({p['heavy'][0]['mem']})."
    if p["caches"] + p["trash"] > 3e8:
        say += f" Posso limpar {_gb(p['caches'] + p['trash'])} de caches. Limpo?"
    else:
        say += " Não há lixo que valha a pena limpar."
    return say


def pc_clean() -> int:
    """Caches das apps (não as do sistema). As apps refazem as caches quando precisam."""
    freed = 0
    for root in (Path.home() / "Library" / "Caches",):
        try:
            items = list(root.iterdir())
        except OSError:
            continue
        before = _size(root)
        for it in items:
            if KEEP.match(it.name):
                continue
            try:
                shutil.rmtree(it, ignore_errors=True) if it.is_dir() and not it.is_symlink() else it.unlink()
            except OSError:
                pass
        freed += max(0, before - _size(root))
    return freed
