"""Arranca o widget do Agente AMG (team-agent/widget) no Mac sem mexer no widget/ do repositório.

A única diferença para o Windows: a app fica sem ícone no Dock e sem o nome "Python" na barra de cima
(política "accessory" do macOS); o widget aparece no canto e a estrela da barra de menus abre-o.
Corre de ~/.team-agent/mac (cópia própria do repositório e venv), fora de Documentos: o macOS pede uma
autorização à app da barra para ler Documentos, e o widget ficava parado à espera dela.
Uso: ~/.team-agent/mac/venv/bin/python ~/.team-agent/mac/widget_mac.py  (o build.sh copia este ficheiro para lá)
"""
import ctypes
import ctypes.util
import os
import sys
from pathlib import Path

def _repo() -> Path:
    """A pasta do team-agent que este Mac corre; ~/.team-agent/mac/repo.txt aponta para outra (um ramo por aprovar)."""
    base = Path.home() / ".team-agent" / "mac"
    try:
        chosen = Path((base / "repo.txt").read_text().strip())
        if (chosen / "widget").is_dir():
            return chosen
    except OSError:
        pass
    return base / "team-agent"


REPO = _repo()


def pull():
    """Traz a versão mais recente do widget a cada arranque, como o iniciar.ps1 no Windows."""
    import subprocess
    try:
        subprocess.run(["/usr/bin/git", "-C", str(REPO), "pull", "--ff-only", "-q"], timeout=20,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


pull()
sys.path.insert(0, str(REPO / "widget"))
os.environ.setdefault("USERNAME", os.environ.get("USER", "david"))  # o nome do socket do widget usa-o

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import team_widget.__main__ as entry  # noqa: E402


def own_hub():
    """Como nos PCs, o Mac corre o seu próprio Hub (127.0.0.1:8000) e troca as mudanças com os outros: antes abria o Hub
    do PC pelo Tailscale e, com o PC desligado, o widget não abria nada. O hub.py só sabe arrancá-lo no Windows
    (.venv\\Scripts\\python.exe); aqui arranca com este venv. Entra como a pessoa deste Mac (o «user» do widget.json,
    não o «mark» de 127.0.0.1) e os Hubs com quem troca vêm do «sync_peers» do widget.json (pelo Tailscale, não Radmin)."""
    from team_widget import hub

    config = hub._config()
    login = (config.get("user") or os.environ.get("USER", "david")).lower()
    # O telemóvel entra pelo `tailscale serve` deste Mac e o Hub vê o endereço do telemóvel na tailnet (100.x e fd7a:…),
    # não o 127.0.0.1: sem estar aqui, dava a página da palavra-passe. Vêm do «phone_ips» do widget.json.
    phones = "".join(f",{ip}={login}" for ip in config.get("phone_ips", []))
    os.environ.setdefault("IP_USERS", f"127.0.0.1={login},::1={login}{phones}")
    os.environ.setdefault("SYNC_NODE", "3")  # o número de um computador que não está no Radmin
    if config.get("sync_peers"):
        os.environ.setdefault("SYNC_PEERS", config["sync_peers"])
    # O relay (SYNC_RELAYS, por omissão o próprio Mac pelo Funnel) é para os PCs do Marco e do Kovel chegarem aqui: o Mac
    # não fala consigo mesmo.
    os.environ.setdefault("SYNC_RELAYS", "")
    hub.hub_url = lambda: hub.DEFAULT_URL
    # O hub.py arranca o Hub com .venv/Scripts/python.exe: aqui é um script que passa para este venv (.venv não vai para o git).
    python = REPO / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    python.chmod(0o755)


MAC_LETTERS = 1.2
os.environ.setdefault("TEAM_WIDGET_NEED", "790")


def compact_panel():
    """No Mac o Qt conta 72 pontos por polegada e o Windows 96: as letras saíam 25% mais pequenas dentro das mesmas
    caixas, e o painel era grande com tudo miúdo. Aqui as letras ficam do tamanho do Windows, e o painel perde o que o
    Mac já mostra (a hora e a data, na barra de cima) e o botão de teste «Ficar offline»: fica mais baixo e lê-se logo.
    12 nov (Marco, MacBook Air: «tá tudo carregado»): a 96/72 as letras do Mac, mais largas que as Segoe, batiam nas bordas
    das caixas («Mensagens», «FundedNext») e o «Claude 5 h» colava-se aos minutos. Ficam a 1,2; e como a central do Mac
    mede ~750 px (era 905 antes da central nova), o team_widget.fit encolhe tudo por igual quando o ecrã é mais baixo que isso (TEAM_WIDGET_NEED)."""
    from team_widget.ui import window

    original_font = window.font
    window.font = lambda size, *a, **k: original_font(size * MAC_LETTERS, *a, **k)
    original_build = window.WidgetWindow._build

    def build(self, col):
        original_build(self, col)
        self.hero.hide()
        self.btn_away.hide()

    window.WidgetWindow._build = build


def claude_usage_from_keychain():
    """A usage do Claude (Sessão 5 h, Semana) vem da sessão do Claude Code. No Windows está em ~/.claude/.credentials.json;
    no Mac o Claude Code guarda-a no Porta-chaves, e o widget mostrava «sem dados». Só se lê, nunca se escreve."""
    import subprocess
    from team_widget import limits

    class Keychain:
        def read_text(self, encoding=None):
            try:
                return subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
                                      capture_output=True, text=True, timeout=10, check=True).stdout
            except subprocess.SubprocessError as e:  # o limits.py só apanha OSError: sem sessão fica «sem dados», não rebenta
                raise OSError(str(e)) from e

    limits.CREDENTIALS = Keychain()


def no_dock_icon():
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.sel_registerName.restype = ctypes.c_void_p
    msg = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
    send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(msg)
    send_long = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(msg)
    app = send(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
    send_long(app, objc.sel_registerName(b"setActivationPolicy:"), 1)  # NSApplicationActivationPolicyAccessory


def _objc():
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    objc.sel_registerName.restype = ctypes.c_void_p
    msg = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
    return objc, msg


def ns_window_of(widget):
    objc, msg = _objc()
    send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(msg)
    return send(int(widget.winId()), objc.sel_registerName(b"window"))


def on_every_desktop(widget, everywhere=True):
    """No Mac uma janela fica na secretária (Space) onde abriu. Com «canJoinAllSpaces» aparece em todas, e com
    «fullScreenAuxiliary» também por cima das apps em ecrã inteiro. Sem ele, fica na secretária onde está agora."""
    objc, msg = _objc()
    get_ulong = ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)(msg)
    set_ulong = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)(msg)
    ns_window = ns_window_of(widget)
    if not ns_window:
        return
    can_join_all_spaces, move_to_active_space, full_screen_auxiliary = 1 << 0, 1 << 1, 1 << 8
    behavior = get_ulong(ns_window, objc.sel_registerName(b"collectionBehavior")) & ~move_to_active_space
    if everywhere:
        behavior |= can_join_all_spaces | full_screen_auxiliary
    else:
        behavior &= ~(can_join_all_spaces | full_screen_auxiliary)
    set_ulong(ns_window, objc.sel_registerName(b"setCollectionBehavior:"), behavior)


def on_this_desktop(widget) -> bool:
    objc, msg = _objc()
    get_bool = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(msg)
    ns_window = ns_window_of(widget)
    return bool(ns_window) and get_bool(ns_window, objc.sel_registerName(b"isOnActiveSpace"))


def seen(widget) -> bool:
    """Na secretária onde estás e não tapada por outras janelas (occlusionState, bit «visible»)."""
    objc, msg = _objc()
    get_ulong = ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)(msg)
    ns_window = ns_window_of(widget)
    return on_this_desktop(widget) and bool(get_ulong(ns_window, objc.sel_registerName(b"occlusionState")) & (1 << 1))


UNSEEN_S = 120   # só congela depois de 2 min sem se ver


def rest_when_unseen(widget, frozen: dict):
    """O David (10 nov): a central ficou aberta noutra secretária e gastou 117% do CPU durante 4 dias. Para o Qt ela
    continuava visível e a página desenhava sem parar (50 a 80% aberta). Tapada ou noutra secretária, a página fica
    escondida e congelada (0%, como minimizada); quando volta a ver-se, fica como estava.

    O Marco (13 nov): «o scroll no Mac fica parado de funcionar». Cada vez que a página era escondida e voltava (bastava
    uma janela por cima um instante), o Chromium do Qt podia deixar de receber o touchpad (um problema conhecido do
    QtWebEngine com páginas escondidas e mostradas outra vez). Agora só congela depois de 2 min sem se ver, e ao voltar
    a vista é escondida e mostrada de novo, o que volta a ligar o rato e o touchpad à página."""
    import time
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWebEngineWidgets import QWebEngineView

    unseen = not seen(widget)
    now = time.monotonic()
    for view in widget.findChildren(QWebEngineView):
        page = view.page()
        if unseen and page not in frozen and view.isVisible():
            since = frozen.setdefault(("since", page), now)
            if now - since < UNSEEN_S:
                continue
            frozen.pop(("since", page), None)
            frozen[page] = page.lifecycleState()
            page.setVisible(False)
            page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)
        elif not unseen:
            frozen.pop(("since", page), None)
            if page in frozen:
                page.setLifecycleState(frozen.pop(page))
                page.setVisible(view.isVisible())
                if view.isVisible():   # volta a ligar o input nativo à página (sem isto o scroll podia ficar morto)
                    view.hide()
                    view.show()
                    view.setFocus()


def goes_everywhere(widget) -> bool:
    """O David (16 out): só a estrela do canto (horas e Mercedes) vai para todas as secretárias. O painel e o Hub abrem
    na secretária onde ele está e ficam lá; ir atrás dele de secretária em secretária ficava tudo encavalitado."""
    from team_widget.ui.window import WidgetWindow

    if isinstance(widget, WidgetWindow):
        return widget.mode == "orb"
    return type(widget).__name__ not in ("HubExpander", "MiniWindow", "Ghost")


class MacApp(QApplication):
    def __init__(self, argv):
        super().__init__(argv)
        QTimer.singleShot(0, no_dock_icon)
        # Revê-se de meio em meio segundo porque o Qt cria uma janela nova do macOS quando muda «sempre por cima»,
        # e porque a mesma janela é a estrela (todas as secretárias) e o painel (só uma).
        self._set = {}
        self._frozen = {}  # página -> estado que tinha antes de congelar por não se ver
        self._spaces = QTimer(self)
        self._spaces.timeout.connect(self._follow_desktops)
        self._spaces.start(500)

    def _follow_desktops(self):
        from team_widget.ui.window import WidgetWindow

        for w in self.topLevelWidgets():
            if not w.isVisible() or not w.testAttribute(Qt.WA_WState_Created):
                continue
            try:
                wid, everywhere = int(w.winId()), goes_everywhere(w)
                if self._set.get(wid) != everywhere:
                    on_every_desktop(w, everywhere)
                    self._set[wid] = everywhere
                # Painel aberto noutra secretária: volta a ser estrela, que aparece logo na secretária onde estás.
                elif isinstance(w, WidgetWindow) and w.mode == "panel" and not on_this_desktop(w):
                    w.collapse()
                elif type(w).__name__ in ("HubExpander", "MiniWindow") and not getattr(w, "_busy", False):
                    rest_when_unseen(w, self._frozen)
            except Exception:  # noqa: BLE001 — nunca deixar isto partir o widget
                pass


def no_maximize_to_hub():
    """No Windows, Win+Cima maximiza o widget e ele vira o Hub (WidgetWindow.changeEvent). No Mac o Qt diz que uma
    janela sem moldura e de tamanho fixo está «maximizada» logo ao aparecer, e o Hub abria sozinho em vez da estrela."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QWidget
    from team_widget.ui.window import WidgetWindow

    def change_event(self, e):
        if e.type() == QEvent.WindowStateChange and self.isMaximized():
            return QWidget.changeEvent(self, e)
        return original(self, e)

    original = WidgetWindow.changeEvent
    WidgetWindow.changeEvent = change_event


def no_wallpaper_look():
    """A estrela olha para o fundo do ecrã de 20 em 20 s para escolher letras brancas ou escuras (Orb._sample).
    No Mac isso é gravar o ecrã: pedia a permissão de Gravação do ecrã e, sem ela, rebentava. Fica sempre branco."""
    from team_widget.ui.window import Orb
    Orb._sample = lambda self: None


def menu_bar_star_toggles():
    """A estrela da barra de menus (Agente AMG.app) manda «show» pelo socket do widget. No Windows isso só traz o
    widget para a frente; aqui abre logo a aba pequena no canto e, se ela já estiver aberta, volta à estrela."""
    from PySide6.QtNetwork import QLocalServer

    def listen(name, window):
        server = QLocalServer()
        QLocalServer.removeServer(name)
        server.listen(name)

        def come_forward():
            page = ""
            while (peer := server.nextPendingConnection()) is not None:
                peer.disconnected.connect(peer.deleteLater)
                if not peer.bytesAvailable():
                    peer.waitForReadyRead(300)
                said = bytes(peer.readAll()).decode("utf-8", "replace")
                if said.startswith("open "):
                    page = said[5:].strip()
            if page == "aovivo":   # 18 nov: o Ao vivo das memecoins na sua própria janela, por cima de tudo
                window._open_aovivo()
                return
            if page:
                entry.open_page(window, page)
                return
            expander = getattr(window, "_expander", None)
            if expander is not None and expander.isVisible():
                expander.showNormal()
                expander.raise_()
                expander.activateWindow()
            elif window.isVisible() and window.mode == "panel":
                window.collapse()
            else:
                window.show_panel(fade=False)
                if window.mode == "orb":
                    window.expand()
        server.newConnection.connect(come_forward)
        return server

    entry.listen_for_second_copy = listen


own_hub()
compact_panel()
claude_usage_from_keychain()
no_maximize_to_hub()
no_wallpaper_look()
menu_bar_star_toggles()
entry.QApplication = MacApp
entry.main()
