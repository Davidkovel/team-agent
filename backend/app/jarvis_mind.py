"""O cérebro do Jarvis sempre quente.

16 Dez, David: «quero que seja tudo rápido... como se eu tivesse a ter uma conversa real com um agente profissional,
com respostas rápidas e o pensamento dele rápido também».

Cada `claude -p` novo leva ~1,2 s só a arrancar, antes de pensar. Aqui há sempre um à espera, já arrancado, em
stream-json (não gasta nada: só fala com o Claude quando a pergunta lhe chega). A resposta chega palavra a palavra e
`on_text` recebe-a enquanto se escreve, para a primeira frase do "say" ir logo para a voz. Cada processo responde a UMA
pergunta e sai (a conversa já vai no prompt, nada se acumula); o seguinte arranca logo a seguir, em fundo. Se o quente
falha por alguma razão, quem chama cai no `ask_claude` de sempre.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Callable

from .tradingroom.council import claude_exe

log = logging.getLogger(__name__)

MAX_AGE = 25 * 60   # um processo à espera há mais do que isto é trocado por um novo (atualizações do Claude, sessão)
_READY: dict[tuple, tuple[asyncio.subprocess.Process, float]] = {}
_SPAWNING: set[tuple] = set()


def _args(exe: str, model: str, system: str, tools: str) -> list[str]:
    return [exe, "-p", "--model", model, "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--include-partial-messages", "--setting-sources", "project", "--tools", tools, "--no-session-persistence",
            "--system-prompt", system] + (["--allowedTools", tools] if tools else [])


async def _spawn(model: str, system: str, workdir: Path, tools: str) -> asyncio.subprocess.Process:
    exe = claude_exe()
    if not exe:
        raise RuntimeError("Claude Code não está instalado neste PC")
    workdir.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "CLAUDECODE")}
    flags = 0x08000000 if sys.platform == "win32" else 0
    return await asyncio.create_subprocess_exec(*_args(exe, model, system, tools), stdin=asyncio.subprocess.PIPE,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                cwd=str(workdir), env=env, creationflags=flags, limit=1 << 23)


def _kill(p: asyncio.subprocess.Process):
    if p.returncode is None:
        try:
            p.kill()
        except ProcessLookupError:
            pass


async def _refill(key: tuple):
    """Arranca o próximo, para a pergunta seguinte o encontrar pronto."""
    if key in _SPAWNING or key in _READY:
        return
    _SPAWNING.add(key)
    try:
        p = await _spawn(*key)
        old = _READY.pop(key, None)
        if old:
            _kill(old[0])
        _READY[key] = (p, time.monotonic())
    except Exception as e:
        log.warning("jarvis mind: não arrancou o próximo: %s", e)
    finally:
        _SPAWNING.discard(key)


def warm(model: str, system: str, workdir: Path, tools: str = ""):
    """Deixa um à espera (com a app a abrir, ou depois de cada resposta)."""
    try:
        asyncio.get_running_loop().create_task(_refill((model, system, workdir, tools)))
    except RuntimeError:
        pass


async def _take(key: tuple) -> asyncio.subprocess.Process:
    got = _READY.pop(key, None)
    if got:
        p, born = got
        if p.returncode is None and time.monotonic() - born < MAX_AGE:
            return p
        _kill(p)
    return await _spawn(*key)


async def ask(system: str, prompt: str, model: str, workdir: Path, timeout: float = 60, tools: str = "",
              on_text: Callable[[str], None] | None = None) -> tuple[str, float]:
    """Uma resposta do Claude, como o ask_claude: (texto, custo). `on_text(o que já escreveu)` a cada pedaço."""
    key = (model, system, workdir, tools)
    p = await _take(key)
    warm(model, system, workdir, tools)   # o próximo já vai arrancando enquanto este pensa
    msg = {"type": "user", "message": {"role": "user", "content": prompt}}
    text = ""

    async def run() -> tuple[str, float]:
        nonlocal text
        p.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        await p.stdin.drain()
        while True:
            line = await p.stdout.readline()
            if not line:
                err = (await p.stderr.read()).decode("utf-8", "replace")
                raise RuntimeError(err[-300:] or "o Claude fechou sem responder")
            try:
                e = json.loads(line)
            except ValueError:
                continue
            kind = e.get("type")
            if kind == "stream_event":
                ev = e.get("event") or {}
                d = ev.get("delta") or {}
                if ev.get("type") == "content_block_delta" and d.get("type") == "text_delta":
                    text += d.get("text") or ""
                    if on_text:
                        try:
                            on_text(text)
                        except Exception as x:   # a voz adiantada nunca estraga a resposta
                            log.warning("jarvis mind on_text: %s", x)
                elif ev.get("type") == "message_start":
                    text = ""   # depois de uma ferramenta (Read das imagens) vem uma mensagem nova
            elif kind == "result":
                if e.get("is_error") or e.get("subtype") not in (None, "success"):
                    raise RuntimeError(str(e.get("result") or e.get("subtype") or "erro do Claude")[:300])
                return str(e.get("result") or text).strip(), float(e.get("total_cost_usd") or 0)

    try:
        return await asyncio.wait_for(run(), timeout=timeout)
    except asyncio.TimeoutError:
        raise RuntimeError("o Claude demorou demasiado")
    finally:
        try:
            p.stdin.close()
        except Exception:
            pass
        _kill(p)


# ----------------------------------------------------------------------------- o "say" enquanto se escreve
_SAY = re.compile(r'"say"\s*:\s*"((?:[^"\\]|\\.)*)(")?', re.S)


def say_so_far(raw: str) -> tuple[str, bool]:
    """O "say" do JSON que o cérebro ainda está a escrever: (texto até agora, já fechou as aspas)."""
    m = _SAY.search(raw or "")
    if not m:
        return "", False
    body = m.group(1)
    if body.endswith("\\") and not body.endswith("\\\\"):
        body = body[:-1]   # um escape a meio
    body = re.sub(r"\\u[0-9a-fA-F]{0,3}$", "", body)
    try:
        return json.loads(f'"{body}"'), bool(m.group(2))
    except ValueError:
        return body.replace('\\"', '"').replace("\\n", " "), bool(m.group(2))
