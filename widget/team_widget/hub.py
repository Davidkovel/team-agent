"""Finds and, when needed, starts the Team Hub (the big dashboard site) for the widget.

TEAM_HUB_URL picks the server. If it points at this computer and nothing answers,
the widget starts the backend in dev mode (SQLite, no Redis) so the button always works.
"""
import json
import os
import secrets
import socket
import subprocess
import threading
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode, urlparse

DEFAULT_URL = "http://127.0.0.1:8000"
REPO = Path(__file__).resolve().parents[2]
DATA_DIR = Path.home() / ".team-agent"


def _config() -> dict:
    """~/.team-agent/widget.json: {"hub_url": "http://<host IP>:8000", "key": "<TEAM_KEY>", "user": "Marco"} - set once, no env vars."""
    try:
        return json.loads((DATA_DIR / "widget.json").read_text(encoding="utf-8-sig"))  # utf-8-sig: PowerShell 5.1 writes a BOM
    except (OSError, ValueError):
        return {}


def hub_url() -> str:
    url = _config().get("hub_url") or ""
    if urlparse(url).hostname and urlparse(url).hostname.startswith("26."):
        url = ""  # from when one computer was the host: now every computer runs its own Hub and they sync
    return (os.environ.get("TEAM_HUB_URL") or url or DEFAULT_URL).rstrip("/")


def team_key() -> str:
    return os.environ.get("TEAM_KEY") or _config().get("key") or ""


def configured_user() -> str:
    return _config().get("user") or ""


def get_json(url: str, timeout: int = 5):
    """GET a Hub endpoint as JSON, with the shared team key when there is one."""
    req = urllib.request.Request(url, headers={"X-Team-Key": team_key()})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.load(res)


def get_inbox(url: str, user: str, limit: int = 3) -> dict:
    """{unread, items}: the newest notifications `user` has not read, for the widget's mini history."""
    return get_json(f"{url}/api/local/inbox?" + urlencode({"user": user, "limit": limit}))


def mark_read(url: str, user: str, ids: list[int]):
    """Marks notifications read from the widget (the Hub's bell follows). Quiet when the Hub does not answer."""
    req = urllib.request.Request(url + "/api/local/inbox/read", data=json.dumps({"user": user, "ids": ids}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Team-Widget": "1", "X-Team-Key": team_key()})
    try:
        urllib.request.urlopen(req, timeout=5).close()
    except OSError:
        pass


def set_module(url: str, key: str, on: bool) -> dict | None:
    """Pulls one lever of the Hub's Consola (backend/app/modulos.py); the new state of all of them, None without an answer."""
    req = urllib.request.Request(url + "/api/modulos/widget", data=json.dumps({"id": key, "on": on}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Team-Widget": "1", "X-Team-Key": team_key()})
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.load(res)
    except (OSError, ValueError):
        return None


def delete_notes(url: str, user: str, ids: list[int] | None = None) -> bool:
    """Deletes `user`'s notifications for good (the Hub's bell and the other computers follow); ids None: all of them.
    False when the Hub does not answer."""
    body = {"user": user, "ids": ids or [], "all": ids is None}
    req = urllib.request.Request(url + "/api/local/inbox/delete", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Team-Widget": "1", "X-Team-Key": team_key()})
    try:
        urllib.request.urlopen(req, timeout=5).close()
        return True
    except OSError:
        return False


def get_notices(url: str, user: str, after: int | None) -> dict:
    """{latest, items}: the tasks sent to anyone since notice `after` (None: only where things are now), for `user`'s widget."""
    return get_json(f"{url}/api/local/notices?" + urlencode({"user": user, **({} if after is None else {"after": after})}))


def is_up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/hub/companies", timeout=2):
            return True
    except urllib.error.HTTPError:
        return True  # 401 = the server answered
    except OSError:
        return _busy_here(url)


def _busy_here(url: str) -> bool:
    """This computer's Hub holding the port is alive, only slow: starting another could never take it."""
    if not is_local(url):
        return False
    try:
        with socket.create_connection((urlparse(url).hostname, urlparse(url).port or 8000), timeout=1):
            return True
    except OSError:
        return False


def ping_presence(url: str, user: str):
    """Tells the Hub on this computer that `user` has the widget open: that is what shows them online with no agent running."""
    req = urllib.request.Request(url + "/api/local/presence", data=json.dumps({"user": user}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Team-Widget": "1", "X-Team-Key": team_key()})
    try:
        urllib.request.urlopen(req, timeout=3).close()
    except OSError:
        pass

def set_away(url: str, user: str, away: bool):
    """Shows `user` offline (or online again) for everyone, to try the notifications. Raises OSError when the Hub does not answer."""
    req = urllib.request.Request(url + "/api/local/away", data=json.dumps({"user": user, "away": away}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Team-Widget": "1", "X-Team-Key": team_key()})
    urllib.request.urlopen(req, timeout=5).close()


def session(url: str, user: str) -> str | None:
    """A signed-in Hub session for `user`, asked with the team key: opens the Hub with no password when no agent is running."""
    req = urllib.request.Request(url + "/api/local/session", data=json.dumps({"user": user}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Team-Widget": "1", "X-Team-Key": team_key()})
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.load(res).get("token")
    except (OSError, ValueError):
        return None


def punch(url: str, user: str, stop: bool = False) -> dict:
    """Starts `user`'s clock ("bater o ponto"), or stops it, and returns {user, name, at, running, worked_s, since}.
    Raises OSError when the Hub does not answer."""
    req = urllib.request.Request(url + "/api/local/ponto" + ("/stop" if stop else ""), data=json.dumps({"user": user}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Team-Widget": "1", "X-Team-Key": team_key()})
    with urllib.request.urlopen(req, timeout=5) as res:
        return json.load(res)

def is_local(url: str) -> bool:
    return urlparse(url).hostname in ("127.0.0.1", "localhost", "::1")


_starting = threading.Lock()   # one start at a time in this widget: the poll thread and "open the Hub" can ask in the same second
STARTING_FOR = 40              # seconds a start is given before somebody else may try (the mark another widget process left)


def _wait_up(url: str, seconds: float) -> bool:
    for _ in range(int(seconds * 2)):
        if is_up(url):
            return True
        time.sleep(0.5)
    return is_up(url)


def start_local_server(url: str) -> bool:
    """Starts this computer's Hub, and only ever one. Two started in the same second (6 Oct: the Hub had just restarted
    itself and both the poll and a click asked for it): the second could not take the port, stayed alive and held the
    database, and every page that reads it failed until somebody stopped it by hand."""
    with _starting:
        return _start_local_server(url)


def _start_local_server(url: str) -> bool:
    backend = REPO / "backend"
    python = REPO / ".venv" / "Scripts" / "python.exe"
    if not (backend / "app" / "main.py").exists() or not python.exists():
        return False
    DATA_DIR.mkdir(exist_ok=True)
    if is_up(url):   # somebody started it while this call waited its turn
        return True
    mark = DATA_DIR / "hub.starting"
    try:
        if time.time() - mark.stat().st_mtime < STARTING_FOR:   # another widget process is starting it right now
            return _wait_up(url, STARTING_FOR)
    except OSError:
        pass
    try:
        mark.write_text(str(os.getpid()))
    except OSError:
        pass
    secret_file = DATA_DIR / "hub.secret"
    if not secret_file.exists():
        secret_file.write_text(secrets.token_urlsafe(48))
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{(DATA_DIR / 'hub.db').as_posix()}",
           "REDIS_URL": "", "JWT_SECRET": secret_file.read_text().strip(), "TEAM_KEY": team_key(), "SYNC": "1"}
    port = str(urlparse(url).port or 8000)
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    # Listens on the network (Radmin) so the Hubs of the other computers can trade changes with this one.
    # 27 dez 2026 (Mac do Marco): por omissão só neste Mac (127.0.0.1). O telemóvel e os outros Hubs chegam pelo
    # tailscale serve, que faz proxy para 127.0.0.1:8000. HUB_HOST=0.0.0.0 volta a abrir à rede.
    host = os.environ.get("HUB_HOST", "127.0.0.1" if sys.platform == "darwin" else "0.0.0.0")
    # 27 dez 2026: o Hub passa a deixar registo em ~/.team-agent/logs/hub.log (antes ia para /dev/null).
    try:
        log_dir = DATA_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = open(log_dir / "hub.log", "ab")
    except OSError:
        log_file = subprocess.DEVNULL
    subprocess.Popen([str(python), "-m", "uvicorn", "app.main:app", "--host", host, "--port", port], cwd=backend, env=env,
                     stdout=log_file, stderr=subprocess.STDOUT if log_file is not subprocess.DEVNULL else subprocess.DEVNULL,
                     creationflags=flags)
    for _ in range(30):
        time.sleep(0.5)
        if is_up(url):
            return True
    return False


def ready() -> str | None:
    """Makes sure the Hub answers, starting it here when it lives on this computer.
    Returns an error message for the widget to show, or None when the Hub is up."""
    url = hub_url()
    if not is_up(url):
        if not is_local(url):
            return f"Hub não responde em {url}"
        if not start_local_server(url):
            return "Não consegui arrancar o servidor do Hub"
    return None



_FAROL_TOKEN: dict[str, str] = {}


def _farol_headers(url: str, refresh: bool = False) -> dict[str, str]:
    user = configured_user() or os.environ.get("TEAM_WIDGET_USER") or "marco"
    tok = None if refresh else _FAROL_TOKEN.get(url)
    if not tok:
        tok = session(url, user)
        if not tok and user != "marco":
            tok = session(url, "marco")
        if tok:
            _FAROL_TOKEN[url] = tok
    h = {"X-Team-Widget": "1", "X-Team-Key": team_key()}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def _farol_req(url: str, path: str, method: str = "GET", body: dict | None = None, timeout: int = 6) -> bytes:
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(2):
        headers = _farol_headers(url, refresh=(attempt == 1))
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return res.read()
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 0:
                continue
            raise
    raise OSError("Farol auth failed")


def get_farol_pulse(url: str, timeout: int = 5) -> tuple[dict | None, int | None]:
    """GET /api/farol/empresa with measured round-trip latency in ms."""
    t0 = time.perf_counter()
    try:
        raw = _farol_req(url, "/api/farol/empresa", "GET", None, timeout=timeout)
        ms = int(round((time.perf_counter() - t0) * 1000))
        return json.loads(raw), ms
    except (OSError, ValueError, urllib.error.URLError):
        return None, None


def get_farol_voice(url: str, timeout: int = 5) -> dict | None:
    """GET /api/farol/painel and return voice_info dict."""
    try:
        raw = _farol_req(url, "/api/farol/painel", "GET", None, timeout=timeout)
        data = json.loads(raw)
        return data.get("voice") if isinstance(data, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def set_farol_voice(url: str, voice: str | None = None, rate: str | None = None) -> dict | None:
    """POST /api/farol/painel/voz to update PT-PT voice and/or speaking rate."""
    body = {}
    if voice:
        body["voice"] = voice
    if rate:
        body["rate"] = rate
    try:
        raw = _farol_req(url, "/api/farol/painel/voz", "POST", body, timeout=8)
        return json.loads(raw)
    except (OSError, ValueError, urllib.error.URLError):
        return None


def speak_farol_voice(url: str, text: str, voice: str | None = None, rate: str | None = None) -> bytes | None:
    """POST /api/farol/voice and return MP3 audio bytes for a quick PT-PT voice test."""
    body = {"text": text}
    if voice:
        body["voice"] = voice
    if rate:
        body["rate"] = rate
    try:
        return _farol_req(url, "/api/farol/voice", "POST", body, timeout=15)
    except (OSError, ValueError, urllib.error.URLError):
        return None
