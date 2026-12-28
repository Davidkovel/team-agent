"""As sessões do Claude Code deste Mac, para o Farol: o que cada uma faz, abrir uma nova, levar-lhe um recado, avisar.

Sem hooks (o Marco desligou-os a 7 dez: roubavam-lhe o teclado) e sem janelas: tudo vem do próprio Claude Code.
`claude agents --json` diz que sessões há, `~/.claude/jobs/<id>/state.json` diz o que cada sessão de fundo está a
fazer, a conversa (`~/.claude/projects/.../<id>.jsonl`) diz o que foi dito por último. Uma sessão nova abre em fundo
(`claude --bg`), o recado a uma sessão viva vai pela ferramenta SendMessage do próprio Claude.

Regras: só abre em pastas em que ele já confiou (o Farol nunca aceita esse aviso por ele), nunca responde a um pedido
de permissão, e só diz que fez depois de ver que aconteceu.
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

CLAUDE_HOME = Path.home() / ".claude"
FAROL_HOME = Path.home() / ".team-agent" / "farol"
SKIP = (".team-agent/farol", ".team-agent/radar")   # the Farol's own brain and the Radar's headless workers
RELAY_MODEL = "haiku"
RULES = ("\n\nRegras deste pedido (vem do Farol, o assistente de voz): antes de enviar mensagens ou e-mails, apagar, publicar, "
         "gastar dinheiro ou fazer git push, pára e pergunta. No fim diz em uma ou duas frases, em português e sem código, "
         "o que ficou feito e verificado, ou o que falhou e o que propões.")
# words that need his «sim» before the Farol passes the order on
RISKY = re.compile(r"(?:\b(rm\s+-rf|reset\s+--hard|force\s+push|push\s+--force|push\s+para\s+main|drop\s+table|apag\w*\s+(?:ficheiro|pasta|base de dados|tudo)|elimin\w*\s+(?:ficheiro|pasta|tudo)|pag[au]\w*\s+(?:dinheiro|fatura|conta)|compr[ae]\w*\s+(?:agora|online)|gast\w*\s+dinheiro|public\w*\s+(?:no\s+instagram|em\s+produ[cç][aã]o)|(?:envi\w*|mand[ae]\w*)\s+(?:um\s+)?(?:e-?mail|whatsapp|sms|mensagem)\s+(?:a|ao|à|para)\s+(?:o\s+|a\s+)?(?:cliente|lead|equipa|pessoa))\b)", re.I)
ALIASES = {"team-agent-rebrand": r"widget|hub|farol|jarvis|agente amg|escrit[oó]rio|c[eé]rebro|team.?agent|radar|ten ?fold|crm", "baredesk-theme": r"baredesk|shopify|clean desk", "auto-toma": r"auto.?toma|stand|carros|leiria"}
STATE_PT = {"working": "a trabalhar", "question": "à espera de uma resposta tua", "permission": "à espera que autorizes",
            "done": "acabou", "failed": "falhou", "idle": "parada, livre"}


def risky(said: str) -> bool:
    """Would what HE said send, delete, publish, spend or push? «sem apagar nada», «não faças push» don't count."""
    return bool(RISKY.search(re.sub(r"\b(sem|n[aã]o|nunca)\b[^,.;!?]*", " ", said or "", flags=re.I)))


def cli() -> str:
    for c in (shutil.which("claude"), str(Path.home() / ".local/bin/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude"):
        if c and os.access(c, os.X_OK):
            return c
    return ""


def _run(args: list[str], cwd: str | None = None, timeout: float = 40) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDECODE", "CLAUDE_CODE_"))}
    return subprocess.run([cli(), *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout,
                          stdin=subprocess.DEVNULL)


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def clean(text: str, limit: int = 260) -> str:
    """What can be said aloud: no code, no markdown, no long paths, cut at a sentence."""
    t = re.sub(r"```.*?(```|$)", " ", str(text or ""), flags=re.S)
    t = re.sub(r":?\s*(?:https?:/{1,2}|\blocalhost:)\S*[\w/]", "", t)   # an address read aloud is noise
    t = re.sub(r"(?:[\w.\-]*/){2,}([\w.\-]*)", lambda m: m.group(1) or m.group(0).rstrip("/").rsplit("/", 1)[-1], t)
    t = " ".join(re.sub(r"[`*#>|]+", "", t).split())
    if len(t) <= limit:
        return t
    cut = t[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "))
    return cut[:end + 1] if end > limit // 3 else cut.rsplit(" ", 1)[0] + "…"


def _transcript(sid: str) -> Path | None:
    return next(iter((CLAUDE_HOME / "projects").glob(f"*/{sid}.jsonl")), None)


def last_words(sid: str) -> tuple[str, str]:
    """(the last thing Claude wrote, the question it is waiting on) from the end of the conversation."""
    path = _transcript(sid)
    if not path:
        return "", ""
    try:
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 200_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return "", ""
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("type") != "assistant" or row.get("isSidechain"):
            continue
        for part in reversed((row.get("message") or {}).get("content") or []):
            if part.get("type") == "tool_use" and part.get("name") == "AskUserQuestion":
                qs = (part.get("input") or {}).get("questions") or []
                ask = " ".join(f"{q.get('question', '')} ({', '.join(o.get('label', '') for o in q.get('options') or [])})" for q in qs)
                return "", clean(ask)
            if part.get("type") == "text" and part.get("text", "").strip():
                return clean(part["text"]), ""
    return "", ""


def _state_of(a: dict, job: dict) -> str:
    waiting = str(a.get("waitingFor") or "").lower()
    if a.get("status") == "waiting":
        return "permission" if "permission" in waiting else "question"
    if a.get("kind") == "background":
        state = a.get("state") or job.get("state")
        if state in ("failed", "error"):
            return "failed"
        if a.get("status") == "busy":
            return "working"
        if state == "blocked":
            return "question"
        return "done" if state == "done" else "working" if state == "working" else "idle"
    return "working" if a.get("status") == "busy" else "idle"


_cache: list = [0.0, []]


def sessions(fresh: bool = False) -> list[dict]:
    if not fresh and time.time() - _cache[0] < 3:
        return _cache[1]
    if not cli():
        return []
    try:
        rows = json.loads(_run(["agents", "--json", "--all"], timeout=15).stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return _cache[1]
    mine = _json(FAROL_HOME / "claude.json", {})
    out = []
    for a in rows:
        sid, cwd = str(a.get("sessionId") or ""), str(a.get("cwd") or "")
        if not sid or any(s in cwd for s in SKIP):
            continue
        kind = a.get("kind") or "interactive"
        if kind == "interactive" and _json(CLAUDE_HOME / "sessions" / f"{a.get('pid')}.json", {}).get("entrypoint") == "sdk-cli":
            continue
        if kind == "background" and not a.get("pid") and sid not in mine and time.time() - (a.get("startedAt") or 0) / 1000 > 86400:
            continue
        job = _json(CLAUDE_HOME / "jobs" / sid[:8] / "state.json", {}) if kind == "background" else {}
        state = _state_of(a, job)
        said, question = last_words(sid)
        summary = question if state == "question" else ""
        if not summary:
            result = (job.get("output") or {}).get("result") if state == "done" else ""
            summary = clean(result or said or job.get("detail") or "")
        out.append({"id": sid[:8], "sid": sid, "name": a.get("name") or Path(cwd).name or sid[:8], "folder": Path(cwd).name,
                    "cwd": cwd, "kind": kind, "farol": sid in mine, "state": state, "summary": summary})
    _cache[:] = [time.time(), out]
    return out


def find(key: str, rows: list[dict] | None = None) -> list[dict]:
    """The session he means: by id, or by words of its name or folder."""
    rows = sessions() if rows is None else rows
    k = str(key or "").strip().lower().strip("[]")
    if not k:
        return []
    exact = [s for s in rows if k in (s["id"], s["sid"], s["name"].lower())]
    if exact:
        return exact
    words = [w for w in re.split(r"\W+", k) if len(w) > 2]
    return [s for s in rows if words and all(w in f"{s['name']} {s['folder']}".lower() for w in words)]


def trusted() -> list[str]:
    projects = _json(Path.home() / ".claude.json", {}).get("projects") or {}
    return [p for p, v in projects.items() if v.get("hasTrustDialogAccepted") and "scratch-" not in p and Path(p).is_dir()
            and Path(p) != Path.home() and not any(s in p for s in SKIP)]


def resolve(folder: str, text: str = "") -> tuple[str, str]:
    """(the trusted folder, "") or ("", why not): the name he said, else what the request is about."""
    known = trusted()
    want = str(folder or "").strip()
    if want and Path(want).expanduser().is_dir() and str(Path(want).expanduser()) in known:
        return str(Path(want).expanduser()), ""
    for hay in (want, text):
        for p in known:
            name = Path(p).name.lower()
            if hay and (name in hay.lower() or (name in ALIASES and re.search(ALIASES[name], hay, re.I))):
                return p, ""
    names = ", ".join(sorted({Path(p).name for p in known})) or "nenhuma"
    return "", (f"Não posso abrir aí: só abro em pastas em que já confiaste no Claude ({names}). "
                "Abre o claude uma vez nessa pasta e aceita.")


def _remember(sid: str, **info):
    FAROL_HOME.mkdir(parents=True, exist_ok=True)
    mine = _json(FAROL_HOME / "claude.json", {})
    mine[sid] = {**mine.get(sid, {}), **info}
    for old in sorted(mine, key=lambda k: mine[k].get("at", 0))[:-60]:
        del mine[old]
    (FAROL_HOME / "claude.json").write_text(json.dumps(mine, ensure_ascii=False), encoding="utf-8")


def start(folder: str, title: str, brief: str) -> dict:
    """A new session in the background: no window opens, his keyboard stays where it is."""
    if not cli():
        return {"ok": False, "error": "O Claude Code não está instalado neste Mac."}
    path, why = resolve(folder, f"{title} {brief}")
    if not path:
        return {"ok": False, "error": why}
    name = clean(title, 48) or "Pedido do Farol"
    try:
        r = _run(["--bg", "--name", name, brief.strip() + RULES], cwd=path)
    except (subprocess.SubprocessError, OSError) as e:
        return {"ok": False, "error": f"Não arrancou: {clean(str(e), 120)}"}
    m = re.search(r"backgrounded\W+([0-9a-f]{8})", r.stdout)
    if not m:
        return {"ok": False, "error": f"Não arrancou: {clean(r.stderr or r.stdout, 160)}"}
    for _ in range(20):
        row = next((s for s in sessions(fresh=True) if s["id"] == m.group(1)), None)
        if row:
            _remember(row["sid"], title=name, folder=path, at=time.time())
            return {"ok": True, "id": row["id"], "name": row["name"], "folder": Path(path).name}
        time.sleep(0.5)
    return {"ok": False, "error": "Pedi a sessão mas não a vejo arrancar."}


def _alive(sid: str) -> bool:
    try:
        rows = json.loads(_run(["agents", "--json", "--all"], timeout=15).stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return True
    return any(a.get("sessionId") == sid and a.get("pid") for a in rows)


def _wake(s: dict, text: str) -> dict:
    """His own words as the next turn of a session the Farol opened: stop it, wait until it has really stopped (resuming
    a live one starts a copy of it), wake it with them. A copy made by mistake is removed, never left working."""
    try:
        _run(["stop", s["id"]], timeout=20)
        for _ in range(20):
            if not _alive(s["sid"]):
                break
            time.sleep(0.5)
        else:
            return {"ok": False, "name": s["name"], "error": f"«{s['name']}» não parou, por isso não lhe entreguei o recado."}
        r = _run(["--bg", "--resume", s["sid"], text], cwd=s["cwd"])
    except (subprocess.SubprocessError, OSError):
        return {"ok": False, "name": s["name"], "error": f"Não consegui retomar «{s['name']}»."}
    out = r.stdout + r.stderr
    copy = re.search(r"started a copy as ([0-9a-f]{8})", out)
    if copy:
        for verb in ("stop", "rm"):
            _run([verb, copy.group(1)], timeout=20)
    if copy or s["id"] not in r.stdout:
        return {"ok": False, "name": s["name"], "error": f"Não consegui retomar «{s['name']}»; o recado não foi entregue."}
    _cache[0] = 0
    return {"ok": True, "name": s["name"]}


def _relay(name: str, text: str) -> tuple[bool, str]:
    """SendMessage from a throwaway Claude that has that one tool; believed only if the tool itself says success."""
    ask = (f"Chama a ferramenta SendMessage uma única vez, com to={json.dumps(name, ensure_ascii=False)} e message="
           f"{json.dumps(text, ensure_ascii=False)}. Não mudes a mensagem. Depois responde só: ok.")
    try:
        r = _run(["-p", "--model", RELAY_MODEL, "--tools", "SendMessage", "--allowedTools", "SendMessage",
                  "--no-session-persistence", "--output-format", "stream-json", "--verbose", ask], cwd=str(FAROL_HOME), timeout=60)
    except (subprocess.SubprocessError, OSError) as e:
        return False, clean(str(e), 120)
    for line in r.stdout.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        content = (row.get("message") or {}).get("content")
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "tool_result":
                result = json.dumps(part.get("content"), ensure_ascii=False)
                if re.search(r'success\W+true', result):
                    return True, ""
                return False, clean(result, 160)
    return False, "o recado não saiu"


def send(key: str, text: str) -> dict:
    rows = sessions(fresh=True)
    hits = find(key, rows)
    if not hits:
        return {"ok": False, "error": "Não encontro essa sessão do Claude."}
    if len(hits) > 1:
        return {"ok": False, "which": [s["name"] for s in hits[:4]], "error": "Há mais do que uma com esse nome."}
    s = hits[0]
    if s["state"] == "permission" or (s["state"] == "question" and s["kind"] != "background"):
        return {"ok": False, "name": s["name"], "error": f"«{s['name']}» está à espera de ti na própria janela: um recado meu "
                                                          "não responde a isso, e permissões só tu as dás."}
    text = text.strip()
    if s["kind"] == "background" and s["farol"] and s["state"] != "working":
        return _wake(s, text)
    if len([x for x in rows if x["name"] == s["name"]]) > 1:
        return {"ok": False, "name": s["name"], "error": "Há duas sessões com o mesmo nome; muda o nome de uma."}
    ok, why = _relay(s["name"], f"Recado do utilizador, dito por voz ao Farol: {text}")
    return {"ok": True, "name": s["name"]} if ok else {"ok": False, "name": s["name"],
                                                      "error": f"O recado para «{s['name']}» não saiu."}


def for_brain() -> str:
    rows = sorted(sessions(), key=lambda s: ["permission", "question", "failed", "working", "done", "idle"].index(s["state"]))[:14]
    lines = [f"[{s['id']}] «{s['name']}» · pasta {s['folder']} · {STATE_PT[s['state']]}" + (f" · {s['summary']}" if s["summary"] else "")
             for s in rows]
    folders = ", ".join(sorted({Path(p).name for p in trusted()})) or "nenhuma"
    return ("SESSÕES DO CLAUDE CODE NESTE MAC (o estado verdadeiro, agora):\n" + ("\n".join(lines) or "nenhuma")
            + f"\nPastas onde posso abrir uma nova: {folders}.")


# ------------------------------------------------------------------------------------------------ warnings
_seen: dict[str, tuple[str, float]] = {}   # session → (state, since when)


def news(rows: list[dict] | None = None, now: float | None = None) -> list[str]:
    """What changed since the last look, as sentences to say: one finished, failed or needs him."""
    rows = sessions(fresh=True) if rows is None else rows
    now = now or time.time()
    out = []
    for s in rows:
        before = _seen.get(s["sid"])
        if before and before[0] == s["state"]:
            continue
        _seen[s["sid"]] = (s["state"], now)
        if not before:
            continue
        was, since = before
        # aloud it is one sentence: the rest he asks for
        first = re.split(r"(?<=[.!?])\s", clean(s["summary"], 140))[0]
        tail = f" {first}" if first else ""
        if s["state"] == "question":
            out.append(f"«{s['name']}» precisa de uma resposta.{tail}")
        elif s["state"] == "permission":
            out.append(f"«{s['name']}» está à espera que autorizes uma coisa na janela dela.")
        elif s["state"] == "failed":
            out.append(f"«{s['name']}» falhou.{tail}")
        elif was == "working" and s["state"] in ("done", "idle") and (s["farol"] or now - since >= 45):
            out.append(f"«{s['name']}» acabou.{tail}")
    return out
