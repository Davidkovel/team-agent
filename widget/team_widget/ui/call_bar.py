"""The call with the Farol, on top of the central (17 Dec, Marco: «com o widget aberto, quero que apareça em cima uma
coisa de chamada, como uma chamada a sério»). Mac only: the call itself belongs to the Agente AMG app (mic, voice, brain).
The app writes what is going on to ~/.team-agent/farol/call.json; this bar reads it while it is on screen and its
buttons ask the app (agenteamg://farol and agenteamg://farol-mudo)."""
import json
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QFontMetrics, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

STATE = Path.home() / ".team-agent" / "farol" / "call.json"
ROBOT = Path(__file__).resolve().parents[1] / "assets" / "farol-idle-black.png"
DOING = {"listening": "A ouvir", "thinking": "A pensar", "answer": "A falar"}

CSS = """
#farolCall { border-radius: 18px; border: 1px solid rgba(255,255,255,34); background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1b1e23, stop:1 #0b0c0e); }
QLabel { background: transparent; color: #f2f4f7; }
QLabel#title { font-size: 14px; font-weight: 700; }
QLabel#line { font-size: 11px; color: #9aa1ab; }
QPushButton { border-radius: 17px; min-height: 34px; font-size: 12px; font-weight: 700; padding: 0 14px; border: 1px solid rgba(255,255,255,38); background: #22262c; color: #e8ebef; }
QPushButton:hover { border-color: rgba(255,255,255,90); }
QPushButton#call { border: none; color: #0a0b0d; background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ffffff, stop:1 #a9b1bc); }
QPushButton#end, QPushButton#mute { padding: 0; min-width: 34px; max-width: 34px; }
QPushButton#end { border: none; background: #e5443f; }
QPushButton#mute:checked { background: #e8ebef; }
"""


def orb(size: int, dpr: float) -> QPixmap:
    """O orbe azul do Farol: esfera com luz em cima à esquerda e um aro ténue."""
    from PySide6.QtGui import QColor, QRadialGradient
    from PySide6.QtCore import QPointF
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.fill(Qt.transparent)
    pix.setDevicePixelRatio(dpr)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    r = size / 2
    g = QRadialGradient(QPointF(r * 0.7, r * 0.6), r * 1.1)
    for at, c in ((0, "#d6e6ff"), (0.28, "#6fa8ff"), (0.62, "#1d3a6e"), (1, "#0a0f1a")):
        g.setColorAt(at, QColor(c))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(r, r), r - 3, r - 3)
    p.setBrush(Qt.NoBrush)
    p.setPen(QColor(111, 168, 255, 70))
    p.drawEllipse(QPointF(r, r), r - 1, r - 1)
    p.end()
    return pix


def read_state(path: Path = STATE) -> dict:
    """The call as the app last wrote it; no call when there is no file, or the app stopped writing (it was closed)."""
    try:
        s = json.loads(path.read_text(encoding="utf-8"))
        if s.get("inCall") and time.time() - float(s.get("at", 0)) < 10:
            return s
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {}


MIC = '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>'
MIC_OFF = MIC + '<path d="M4 3.5 20 20.5"/>'
HANG = '<path d="M3 14.5c5-5 13-5 18 0l-2.3 2.6-3.6-1.6v-2.8a11 11 0 0 0-6.2 0v2.8l-3.6 1.6z"/>'


def _icon(paths: str, color: str) -> QIcon:
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{paths}</svg>'
    pix = QPixmap(48, 48)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(pix)


def _open(url: str):
    try:
        subprocess.Popen(["/usr/bin/open", "-g", url])
    except OSError:
        pass


class CallBar(QFrame):
    def __init__(self, on_call=None, name="Farol"):
        """on_call: fora do Mac (20 dez, David: «o Marco tem o telefone no widget») o «Ligar» abre a chamada no #/farol do Hub,
        que ouve pelo microfone da janela; sem a app do Mac não há call.json, por isso a barra fica sempre em «Ligar»."""
        super().__init__()
        self.on_call, self.name = on_call, name
        self.setObjectName("farolCall")
        self.setStyleSheet(CSS)
        self.setFixedHeight(66)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(10)
        face = QLabel()
        dpr = self.devicePixelRatioF()
        face.setPixmap(orb(40, dpr))   # 19 dez, Marco: o robô antigo saiu; o Farol é o orbe (o mesmo da cápsula e do #/farol)
        row.addWidget(face)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.title, self.line = QLabel(), QLabel()
        self.title.setObjectName("title")
        self.line.setObjectName("line")
        self.line.setMinimumWidth(1)   # a long sentence is cut, it never widens the central
        words.addStretch(1)
        words.addWidget(self.title)
        words.addWidget(self.line)
        words.addStretch(1)
        row.addLayout(words, 1)
        self.call, self.mute, self.end = QPushButton("Ligar"), QPushButton(), QPushButton()
        self.end.setIcon(_icon(HANG, "#ffffff"))
        self.end.setAccessibleName("Desligar a chamada")
        self.mute.setAccessibleName("Desligar o microfone")
        for button in (self.mute, self.end):
            button.setIconSize(QSize(19, 19))
        for button, name, url in ((self.call, "call", "agenteamg://farol"), (self.mute, "mute", "agenteamg://farol-mudo"),
                                  (self.end, "end", "agenteamg://farol")):
            button.setObjectName(name)
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.NoFocus)   # never takes the keyboard from the window he writes in
            button.clicked.connect(lambda _=False, u=url: self.on_call() if self.on_call else _open(u))
            row.addWidget(button)
        self.mute.setCheckable(True)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.refresh()

    def showEvent(self, e):
        self.refresh()
        if not self.on_call:   # só a app do Mac escreve o call.json
            self.timer.start(500)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def refresh(self):
        s = read_state()
        on = bool(s)
        self.call.setVisible(not on)
        self.mute.setVisible(on)
        self.end.setVisible(on)
        if not on:
            self.title.setText(self.name)
            self.line.setText("Liga e fala à vontade")
            return
        secs = max(0, int(time.time() - float(s.get("since") or time.time())))
        muted = bool(s.get("muted"))
        self.mute.setChecked(muted)
        self.mute.setIcon(_icon(MIC_OFF, "#0a0b0d") if muted else _icon(MIC, "#e8ebef"))
        doing = "Micro desligado" if muted else DOING.get(s.get("phase"), "Em chamada")
        self.title.setText(f"{doing}  ·  {secs // 60:02d}:{secs % 60:02d}")
        said = " ".join(str((s.get("heard") if s.get("phase") == "listening" else s.get("say")) or "").split())
        # the end of what he is saying, the start of what the Farol answers
        side = Qt.ElideLeft if s.get("phase") == "listening" else Qt.ElideRight
        self.line.setText(QFontMetrics(self.line.font()).elidedText(said, side, max(60, self.line.width() - 4)))
