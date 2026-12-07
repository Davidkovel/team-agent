"""The Farol, the widget's pet, programmer version (17 Nov, Marco).

The robot Marco drew (assets/farol-*.png) in black AMG chrome (farol-*-black.png, made by tools/farol_black.py: the star
and the AMG plate stay silver). Marco: «não é para fazer pixel art... tons preto, MG... um ganda patrão, impor respeito,
um petzinho cérebro super funcional». Drawn over the picture, in code:
  * the eyes: a boss look (a black chrome lid slanting to the nose), they blink, follow the mouse, smile «^ ^», sleep;
  * a hologram between his claws, what the Claude of this computer is doing: code while editing, a terminal «>_» for
    commands, a magnifier while reading, a green tick when done;
  * thinking: the hand-on-chin picture and a bubble of dots; «?» waiting for you;
  * something for you (a task, a message): the hologram shows it with its count, a red glow, and every few seconds he
    jumps and wiggles to call you until the mouse goes over him (the card says what it is) or you click.
Free, he stays where you left him, calm like the first Farol: he breathes, blinks, follows the mouse and now and then looks
around (Marco did not like the cloud, the rolling about or the tricks). He comes and goes through the blue portal of
or hops for joy; asleep after 5 minutes. He comes and goes through the portal; poses cross-fade with a little squash. Each frame is built once and cached; he only
repaints when the picture changes.
7 Dec: the robot itself is now the AMG KID's sprite sheets (assets/farol-kid, in black chrome): real wheels rolling with
where he is, nine ways to look that follow the mouse, a 24-frame wrench loop and the KID's portal strips."""
import ctypes
import math
import os
import random
import sys
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QRadialGradient, QBrush)
from PySide6.QtWidgets import QApplication, QWidget

from . import prefs
from .claude_windows import working_windows

ASSETS = Path(__file__).resolve().parent.parent / "assets"

W, H = 32, 36                            # the canvas, in units (10 pixels of the Farol pictures)
CELLS = (1.8, 2.2, 2.6, 3.0, 3.5)        # «Tamanho» in the central: logical pixels per unit
HEADROOM = 2                             # units above the canvas for a hop
BW = 214                                 # the card
GAP = 2
NAME = "FAROL"


TEXT, MUTED = QColor("#f2f3f5"), QColor("#9a9fa7")
QRED = QColor("#ff3b30")
UI = "Helvetica Neue" if sys.platform == "darwin" else "Segoe UI"

STATE = {"think": "a pensar", "edit": "a programar", "run": "a correr um comando", "read": "a ler",
         "idle": "contigo", "sleep": "a descansar", "alert": "para ti", "wait": "à tua espera", "done": "pronto",
         "walk": "a passear"}


_QUARTZ = []


def _idle_seconds() -> float:
    """How long since the last key or mouse movement (0 when unknown)."""
    try:
        if sys.platform == "darwin":
            if not _QUARTZ:
                q = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
                q.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
                _QUARTZ.append(q)
            return _QUARTZ[0].CGEventSourceSecondsSinceLastEventType(1, ctypes.c_uint32(0xFFFFFFFF))
        if sys.platform == "win32":
            class LII(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
            lii = LII()
            lii.cbSize = ctypes.sizeof(LII)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                return (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) / 1000.0
    except (OSError, AttributeError, ValueError):
        pass
    return 0.0


def _click_through(widget, on: bool):
    """Clicks go through him to what is behind (Marco: «não pode afetar o rato... tenho de poder tocar nas coisas que estão
    atrás dele»); he only takes the mouse when you rest it on him for a moment."""
    try:
        if sys.platform == "darwin" and QApplication.platformName() == "cocoa":
            objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
            objc.sel_registerName.restype = ctypes.c_void_p
            objc.sel_registerName.argtypes = [ctypes.c_char_p]
            send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
            get = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(send)
            put = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool)(send)
            win = get(int(widget.winId()), objc.sel_registerName(b"window"))
            if win:
                put(win, objc.sel_registerName(b"setIgnoresMouseEvents:"), bool(on))
        elif sys.platform == "win32" and QApplication.platformName() == "windows":
            u = ctypes.windll.user32
            hwnd, GWL_EXSTYLE, TRANSPARENT = int(widget.winId()), -20, 0x20
            style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, (style | TRANSPARENT) if on else (style & ~TRANSPARENT))
    except (OSError, AttributeError, ValueError, TypeError):
        pass


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _spring(u: float) -> float:
    if u >= 1:
        return 1.0
    return 1 - math.exp(-6.5 * u) * math.cos(8.5 * u)


def kind_of(action: str) -> str:
    """What the screen shows for a Claude step (office.describe's words)."""
    a = (action or "").lower()
    if not a or a.startswith(("a pensar", "a resumir", "aberto")):
        return "think"
    if a.startswith("a correr"):
        return "run"
    if a.startswith(("a ler", "a procurar", "a pesquisar", "a usar o chrome")):
        return "read"
    return "edit"


# ---------------------------------------------------------------------------------------------- the sprite
# The canvas, in pixels of the old Farol pictures (293 x 320), with room on top for the bubbles. One «unit» is 10 of them.
CW, CH, TOP, OX = 320, 360, 40, 10         # OX: room on the sides for the hologram
# 7 Dec, Marco: the Farol the AMG KID made moves far better («até agarrar nele está tudo bué melhor»), so the robot is
# now his sprite sheets (assets/farol-kid, 256 px tiles, 8 a row), in the black chrome of 17 Nov (tools/farol_kid_black.py):
#   look  9 tiles, (dy+1)*3 + dx+1: where he looks          right/left 12 tiles: the wheels, by where he is on the screen
#   work  24 tiles at 12.5 a second: the wrench              back/front 39 strips (244 x 68): the portal, under and over him
KID = ASSETS / "farol-kid"
TS = 1.285                                 # a tile pixel on the canvas: the KID's robot as big as the old one
TX, TY = -16.3, 35.0                       # where a tile goes on the canvas (after OX): feet on the floor, in the middle
FOOT = (128, 251)                          # the point under his tracks, in tile pixels
SINK = (268, 268, 268, 268, 268, 268, 268, 266, 262, 254, 243, 230, 216, 199, 182, 163, 144, 125, 106, 87, 70, 53, 38,
        25, 15, 6, 0, -3, -4, -4, -3, -2, -1, 0, 0, 0, 0, 0, 0)   # how far down he is, frame by frame of the portal
_SHEETS, _TILES = {}, {}


def tile(sheet: str, n: int, w=256, h=256) -> QImage:
    """Tile n of a sheet of the KID's (8 a row)."""
    key = (sheet, n)
    if key not in _TILES:
        if sheet not in _SHEETS:
            name = sheet                                   # 7 Dec: the KID's own silver, like in ChatGPT (Marco: «parece igual»)
            _SHEETS[sheet] = QImage(str(KID / f"{name}.webp")).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        _TILES[key] = _SHEETS[sheet].copy((n % 8) * w, (n // 8) * h, w, h)
    return _TILES[key]


def body(pose: str, eyes, frame) -> QImage:
    """The robot himself: which tile of which sheet."""
    if pose in ("right", "left"):
        return tile(pose, frame % 12)
    if pose == "work":
        return tile("work", (frame or 0) % 24)
    if pose == "think":                    # thinking at home: eyes up, to the side
        return tile("look", 2)
    dx, dy, _, mood = eyes or (0, 0, 0, "open")
    if mood == "sleep":
        return tile("look", 7)
    return tile("look", (max(-1, min(1, round(dy))) + 1) * 3 + max(-1, min(1, round(dx))) + 1)


def build(spec: tuple) -> QImage:
    """One frame of the Farol, from a hashable description (equal frames come from the cache).
    spec = (pose, eyes, holo, fx, frame)
      pose  = idle (front) | think (eyes up) | work (the wrench) | right | left (rolling that way)
      frame = the tile of the work loop (0..23) or of the wheels (0..11)
      eyes  = (dx, dy, lid, mood) on the idle pose (dx, dy in -1..1, mood open|happy|sleep)
      holo  = None | ("code", n) | ("term", n, cursor, seed) | ("read", k) | ("done",) | ("note", what, n)
      fx    = None | ("dots", k) | ("glyph", "?"|"!") | ("z", k) | ("sparks", k)"""
    pose, eyes, holo, fx, frame = spec
    img = QImage(CW, CH, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.translate(OX, 0)
    p.save()
    p.drawImage(QRectF(TX, TY, 256 * TS, 256 * TS), body(pose, eyes, frame))
    if holo:
        _holo(p, holo, WORK_HOLO if pose == "work" else None)
    p.restore()
    if fx:
        _fx(p, fx)
    p.end()
    return img


HOLO = QRectF(68, 238, 164, 66)                    # between the claws, in front of the plate
WORK_HOLO = QRectF(-6, 62, 104, 62)                # working with the wrench: a small one floating by his head


def _holo(p: QPainter, holo: tuple, at=None):
    """The programmer's screen: a hologram he holds between his claws."""
    r = at or HOLO
    kind = holo[0]
    if kind in ("done", "note"):
        r = QRectF(112, 246, 76, 50)
    g = QLinearGradient(0, r.top(), 0, r.bottom())
    g.setColorAt(0, QColor(70, 190, 255, 92))
    g.setColorAt(1, QColor(40, 140, 230, 40))
    p.setBrush(g)
    p.setPen(QPen(QColor(150, 225, 255, 215), 1.6))
    p.drawRoundedRect(r, 7, 7)
    p.setPen(QPen(QColor(220, 245, 255, 200), 1.2))       # the top edge catches the light
    p.drawLine(QPointF(r.left() + 8, r.top() + 1.5), QPointF(r.right() - 8, r.top() + 1.5))
    p.setPen(Qt.NoPen)
    x0, y0 = r.left() + 10, r.top() + 9
    if kind == "think":                            # thinking: three dots, one bright in turn
        k = holo[1]
        for i in range(3):
            on = i == k
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(240, 250, 255, 250) if on else QColor(120, 200, 255, 230))
            p.drawEllipse(QPointF(r.center().x() + (i - 1) * 30, r.center().y() - (4 if on else 0)), 9 if on else 7,
                          9 if on else 7)
        return
    if kind == "code":
        n = holo[1]
        cols = (QColor("#9be3ff"), QColor("#8ff0b4"), QColor("#ff8f86"), QColor("#e6edf5"), QColor("#d3b6ff"))
        for row in range(5):
            rr = random.Random((n + row) * 7919)
            x = x0 + rr.choice((0, 0, 8, 16, 24))
            for _ in range(rr.choice((1, 2, 2, 3))):
                w = rr.randint(10, 34)
                if x + w > r.right() - 10:
                    break
                c = rr.choice(cols)
                c.setAlpha(230)
                p.setBrush(c)
                p.drawRoundedRect(QRectF(x, y0 + row * 10.5, w, 5), 2.5, 2.5)
                x += w + 6
        if n % 2:
            p.setBrush(QColor(255, 255, 255, 240))
            p.drawRect(QRectF(x0 + 8 + (n % 7) * 12, y0 + 4 * 10.5 - 1, 3, 8))
    elif kind == "term":
        n, cursor, seed = holo[1:]
        p.setPen(QPen(QColor("#5cf08f"), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(x0, y0), QPointF(x0 + 7, y0 + 5), QPointF(x0, y0 + 10)])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(225, 240, 250, 220))
        for j in range(min(n, 3)):
            rr = random.Random(j * 31 + seed)
            p.drawRoundedRect(QRectF(x0 + (16 if j == 0 else 0), y0 + 2 + j * 12 + (0 if j == 0 else 4),
                                     rr.randint(40, 110), 5), 2.5, 2.5)
        if cursor:
            p.setBrush(QColor("#5cf08f"))
            p.drawRect(QRectF(x0, r.bottom() - 13, 10, 4))
    elif kind == "read":
        k = holo[1]
        p.setBrush(QColor(225, 240, 250, 150))
        for row in range(5):
            w = (120, 96, 132, 80, 110)[row]
            p.drawRoundedRect(QRectF(x0, y0 + row * 10.5, w, 4.5), 2, 2)
        band = y0 + (k % 5) * 10.5 - 2.5
        p.setBrush(QColor(120, 220, 255, 110))
        p.drawRoundedRect(QRectF(x0 - 4, band, r.width() - 12, 9.5), 3, 3)
        mx = x0 + 20 + (k * 23) % 110
        p.setPen(QPen(QColor(255, 255, 255, 235), 2.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(mx, band + 4.5), 7, 7)
        p.drawLine(QPointF(mx + 5, band + 9.5), QPointF(mx + 10, band + 14.5))
        p.setPen(Qt.NoPen)
    elif kind == "note":                           # a message (an envelope) or a task (a list), and how many
        what, n = holo[1], holo[2]
        cx, cy = r.center().x() - 4, r.center().y() + 1
        p.setPen(QPen(QColor(235, 248, 255, 240), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if what == "msg":
            p.drawRoundedRect(QRectF(cx - 17, cy - 11, 34, 23), 3, 3)
            p.drawPolyline([QPointF(cx - 16, cy - 9), QPointF(cx, cy + 3), QPointF(cx + 16, cy - 9)])
        else:
            for j in range(3):
                p.drawLine(QPointF(cx - 7, cy - 9 + j * 9), QPointF(cx + 15, cy - 9 + j * 9))
                p.drawPoint(QPointF(cx - 14, cy - 9 + j * 9))
        p.setPen(QPen(QColor(0, 0, 0, 160), 1.5))
        p.setBrush(QColor("#ff3b30"))
        p.drawEllipse(QPointF(r.right() - 6, r.top() + 4), 11, 11)
        f = QFont(UI)
        f.setPixelSize(15)
        f.setWeight(QFont.Black)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(QRectF(r.right() - 17, r.top() - 7, 22, 22), Qt.AlignCenter, str(min(n, 9)))
        p.setPen(Qt.NoPen)
    elif kind == "done":
        p.setPen(QPen(QColor("#5cf08f"), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(r.center().x() - 15, r.center().y()), QPointF(r.center().x() - 4, r.center().y() + 11),
                        QPointF(r.center().x() + 17, r.center().y() - 11)])
        p.setPen(Qt.NoPen)


BOLT = (103.0, 236.0)                               # where the wrench meets the bolt (work picture, canvas)


def _fx(p: QPainter, fx: tuple):
    kind = fx[0]
    if kind == "sparks":                           # the wrench turns: sparks fly off the bolt
        k = fx[1]
        rr = random.Random(k * 977)
        bx, by = BOLT
        glow = QRadialGradient(QPointF(bx, by), 16)
        glow.setColorAt(0, QColor(255, 210, 120, 200 if k % 2 else 120))
        glow.setColorAt(1, QColor(255, 160, 60, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(bx, by), 16, 16)
        for _ in range(5 + k % 3):
            a = rr.uniform(-2.9, -0.2)
            d0, d1 = rr.uniform(4, 9), rr.uniform(14, 30)
            col = QColor(255, 236, 170) if rr.random() < 0.5 else QColor(255, 170, 70)
            p.setPen(QPen(col, rr.uniform(1.4, 2.4), Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(bx + d0 * math.cos(a), by + d0 * math.sin(a)),
                       QPointF(bx + d1 * math.cos(a), by + d1 * math.sin(a)))
        p.setPen(Qt.NoPen)
        return
    if kind == "dots":                             # a thought bubble with three dots that run
        k = fx[1]
        p.setPen(QPen(QColor(0, 0, 0, 120), 1.5))
        p.setBrush(QColor(242, 245, 248, 245))
        p.drawEllipse(QPointF(236, 58), 5, 5)
        p.drawEllipse(QPointF(250, 42), 7.5, 7.5)
        p.drawRoundedRect(QRectF(214, 0, 82, 34), 17, 17)
        p.setPen(Qt.NoPen)
        for i in range(3):
            p.setBrush(QColor("#1d1e22") if i == k else QColor("#9aa0a8"))
            p.drawEllipse(QPointF(236 + i * 19, 17 - (3 if i == k else 0)), 6, 6)
    elif kind == "glyph":                          # «?» waiting for you, «!» something for you
        ch = fx[1]
        col = QColor("#ff3b30") if ch == "!" else QColor("#ffb340")
        p.setPen(QPen(QColor(0, 0, 0, 140), 2))
        p.setBrush(col)
        p.drawEllipse(QPointF(262, 30), 26, 26)
        p.setPen(QColor("white"))
        f = QFont(UI)
        f.setPixelSize(36)
        f.setWeight(QFont.Black)
        p.setFont(f)
        p.drawText(QRectF(236, 4, 52, 52), Qt.AlignCenter, ch)
    elif kind == "z":
        k = fx[1]
        f = QFont(UI)
        f.setWeight(QFont.Black)
        for i in range(3):
            u = ((k + i * 4) % 12) / 12.0
            f.setPixelSize(round(16 + 14 * u))
            p.setFont(f)
            p.setPen(QColor(200, 228, 255, round(230 * (1 - u))))
            p.drawText(QPointF(232 + 26 * u, 64 - 56 * u), "z")


# ---------------------------------------------------------------------------------------------- the window
class _Mark(QWidget):
    """A Claude window working: the Farol's beam on its frame, never over its middle (7 Dec, Marco: «quando estás a
    trabalhar não mexas no bot, cria alguma coisa que fique bonita… na ponta… ocupar as bordas primeiro»). Four corner
    brackets in black chrome and a short blue light running round the edge, like a lighthouse sweeping; the Mercedes
    star sits in the top right bracket. Only the frame is repainted; clicks go through it."""
    PAD, ARM, LEN, LAP = 3, 22, 150.0, 4.2      # px outside the window, bracket arm, beam length, seconds per lap
    _pix = {}

    def __init__(self):
        kind = Qt.Window | Qt.WindowDoesNotAcceptFocus if sys.platform == "darwin" else Qt.Tool
        super().__init__(None, kind | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint
                         | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._t0 = time.monotonic() - random.uniform(0, self.LAP)
        self._beam = QRectF()
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._step)

    def place(self, win):
        _, x, y, w, h = win
        d = self.PAD
        r = QRect(x - d, y - d, w + 2 * d, h + 2 * d)
        if self.geometry() != r:
            self.setGeometry(r)
            self._beam = QRectF()
            self.update()
        if not self.isVisible():
            self.show()
            self._tick.start(40)
        self.raise_()                               # over the central too, when it is open

    def hideEvent(self, e):
        self._tick.stop()
        super().hideEvent(e)

    def _path(self):
        d = self.PAD + 0.5
        path = QPainterPath()
        path.addRoundedRect(QRectF(d, d, self.width() - 2 * d, self.height() - 2 * d), 11, 11)
        return path

    def _step(self):
        """Repaint only where the beam was and where it goes: the window may be the size of the screen."""
        path = self._path()
        L = path.length()
        if L < 4 * self.LEN:
            return
        u = ((time.monotonic() - self._t0) / self.LAP) % 1.0
        pts = [path.pointAtPercent(((u * L - k * self.LEN / 6) % L) / L) for k in range(7)]
        box = QRectF(pts[0], pts[0])
        for q in pts:
            box = box.united(QRectF(q, q))
        box = box.adjusted(-6, -6, 6, 6)
        self.update(self._beam.united(box).toAlignedRect() if not self._beam.isNull() else box.toAlignedRect())
        self._beam = box

    def _star(self, dpr: float, n: int):
        key = (dpr, n)
        if key not in self._pix:
            from PySide6.QtSvg import QSvgRenderer
            m = round(n * dpr)
            img = QImage(m, m, QImage.Format_ARGB32_Premultiplied)
            img.fill(0)
            q = QPainter(img)
            q.setRenderHint(QPainter.Antialiasing)
            QSvgRenderer(str(ASSETS / "mercedes-star.svg")).render(q, QRectF(0, 0, m, m))
            q.end()
            img.setDevicePixelRatio(dpr)
            self._pix[key] = img
        return self._pix[key]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = self._path()
        L = path.length()
        # the beam: a bright head and a tail that fades, running round the frame
        if L >= 4 * self.LEN:
            u = ((time.monotonic() - self._t0) / self.LAP) % 1.0
            n = 36
            for k in range(n):
                a0 = (u * L - (k + 1) * self.LEN / n) % L
                a1 = (u * L - k * self.LEN / n) % L
                if a1 < a0:
                    continue
                seg = QPainterPath(path.pointAtPercent(a0 / L))
                seg.lineTo(path.pointAtPercent(((a0 + a1) / 2) / L))
                seg.lineTo(path.pointAtPercent(a1 / L))
                f = 1 - k / n
                p.setPen(QPen(QColor(70, 185, 255, round(40 * f)), 6, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
                p.drawPath(seg)
                p.setPen(QPen(QColor(160, 228, 255, round(255 * f ** 1.6)), 2.2, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
                p.drawPath(seg)
            head = path.pointAtPercent(u)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(235, 250, 255, 240))
            p.drawEllipse(head, 2.0, 2.0)
        # the four corners in black chrome, with a thin blue line inside
        w, h, d, a = self.width(), self.height(), self.PAD + 0.5, self.ARM
        rad = 11
        for sx, sy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            x0 = d if not sx else w - d
            y0 = d if not sy else h - d
            ix, iy = (1, 1) if (sx, sy) == (0, 0) else (-1, 1) if sy == 0 else (1, -1) if sx == 0 else (-1, -1)
            c = QPainterPath(QPointF(x0, y0 + iy * a))
            c.lineTo(x0, y0 + iy * rad)
            c.quadTo(x0, y0, x0 + ix * rad, y0)
            c.lineTo(x0 + ix * a, y0)
            p.setPen(QPen(QColor(0, 0, 0, 150), 5.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(c)
            g = QLinearGradient(QPointF(x0, y0), QPointF(x0 + ix * a, y0 + iy * a))
            g.setColorAt(0, QColor(196, 202, 210))
            g.setColorAt(0.45, QColor(70, 74, 82))
            g.setColorAt(1, QColor(28, 30, 34))
            p.setPen(QPen(QBrush(g), 3.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(c)
            p.setPen(QPen(QColor(120, 210, 255, 170), 1.0, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(c.translated(ix * 2.2, iy * 2.2))
        s = 14                                          # the star, in the top right corner
        cx, cy = w - d - a - s - 4, d - s / 2
        if cy < 0:
            cy = d + 3
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(12, 13, 15, 230))
        p.drawEllipse(QPointF(cx + s / 2, cy + s / 2), s / 2 + 3, s / 2 + 3)
        p.drawImage(QPointF(cx, cy), self._star(self.devicePixelRatioF(), s))
        p.end()


class Pet(QWidget):
    def __init__(self, on_click, open_page=None):
        # On the Mac a plain window, like the star: a tool window (NSPanel) does not go over apps in full screen.
        kind = Qt.Window | Qt.WindowDoesNotAcceptFocus if sys.platform == "darwin" else Qt.Tool
        super().__init__(None, kind | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.on_click, self.open_page = on_click, open_page
        saved = prefs.load()
        self._step = max(0, min(len(CELLS) - 1, int(saved.get("bit_size", 1))))
        self._on = saved.get("farol_on", True)
        self._fit()
        g = QApplication.primaryScreen().availableGeometry()
        at = saved.get("bit_at")
        self._at = QPoint(*at) if at else QPoint(g.right() - self.AW - 24, g.bottom() - self.AH - 8)
        self._home = QPoint(self._at)
        self.mode, self.kind, self.topic, self.action, self.live = "idle", "think", "", "", {}
        now = time.monotonic()
        self._t0 = self._last = now
        self._mode_at = self._kind_at = now
        self._done_until = 0.0
        self._alerts = []
        self._card, self._card_at, self._card_left = None, 0.0, False
        self._hover, self._hover_at = False, 0.0
        self._enter = (now, +1)
        self._hop_at, self._press_down = -9.0, False
        self._call_at, self._seen, self._quiet_until = -9.0, 0, 0.0   # calling you: last call, alerts seen, hover pause
        self._badge_at = 0.0
        self._blink_at, self._next_blink = -9.0, now + random.uniform(2, 4)
        self._glance, self._next_glance = (0, 0), now + random.uniform(2.5, 5)
        self._mouse = None
        self._walk, self._next_walk, self._face = None, now + random.uniform(20, 40), 1
        self._pose_now, self._pose_at, self._prev_spec, self._shown_spec = "idle", -9.0, None, None
        # rolling about the screen: where to (x), where he is (float x), when the next trip is, clicks going through
        self._roll, self._rx, self._next_roam, self._through = None, 0.0, now + random.uniform(30, 60), False
        self._tp = None                         # a mini teleport through the portal: (to x, when it started)
        self._spots, self._marks, self._at_work, self._stay = [], [], False, False
        self._grab, self._dwell, self._passing = False, None, False   # out on your windows: clicks go through him
        self._busy = 0.0
        self._last_check, self._away = now, False
        self._press, self._moved, self._press_at = None, False, QPoint()
        self._robot_x = self._robot_y = 0
        self._x_rect = self._card_rect = QRectF()
        self._cache = {}
        self._painted = None
        self._f_head = QFont(UI)
        self._f_head.setPixelSize(9)
        self._f_head.setBold(True)
        self._f_head.setLetterSpacing(QFont.AbsoluteSpacing, 1.4)
        self._f_state = QFont(UI)
        self._f_state.setPixelSize(9)
        self._f_text = QFont(UI)
        self._f_text.setPixelSize(11)
        self._check_t = QTimer(self)
        self._check_t.timeout.connect(self._check)
        self._check_t.start(4000)
        self._claude_t = QTimer(self)
        self._claude_t.timeout.connect(self._look_for_claude)
        self._claude_t.start(2000)
        self._mouse_t = QTimer(self)
        self._mouse_t.timeout.connect(self._watch_mouse)
        self._mouse_t.start(120)
        self._tick = QTimer(self)
        self._tick.setSingleShot(True)
        self._tick.timeout.connect(self._frame)
        if hasattr(os, "nice"):
            try:
                os.nice(10)
            except OSError:
                pass
        self._layout()

    # ------------------------------------------------------------ size and on/off (the central's line)
    def _fit(self):
        self.CELL = CELLS[self._step]
        self.AW = round(W * self.CELL)
        self.AH = round((H + HEADROOM) * self.CELL)

    def set_size(self, step: int):
        self._step = max(0, min(len(CELLS) - 1, step))
        prefs.save(bit_size=self._step)
        bottom, cx = self._at.y() + self.AH, self._at.x() + self.AW / 2
        self._fit()
        self._at = QPoint(round(cx - self.AW / 2), bottom - self.AH)     # grows from his feet
        self._home = QPoint(self._at)
        self._hop_at = time.monotonic()
        self._layout()
        self._wake()

    def size_step(self) -> int:
        return self._step

    def set_on(self, on: bool):
        self._on = bool(on)
        prefs.save(farol_on=self._on)
        if self._on:
            self.arrive()
        else:
            self.leave()

    def is_on(self) -> bool:
        return self._on

    # ------------------------------------------------------------ from the widget
    @staticmethod
    def _my_action(live: dict) -> str:
        for w in live.get("windows") or ():
            if w.get("state") == "working":
                return w.get("action") or ""
        return ""

    def set_state(self, live: dict, person: dict):
        live = live or {}
        first = not self.live
        self.live = live
        topic = (live.get("topic") or "").strip()
        now = time.monotonic()
        if live.get("working"):
            mode = "work"
        elif live.get("waiting") and live.get("wait") in ("permission", "answer"):
            mode = "wait"
        else:
            mode = "idle"
        action = self._my_action(live) if mode == "work" else ""
        kind = kind_of(action)
        if kind != self.kind:
            self.kind, self._kind_at = kind, now
        self.action = action
        if first:
            self.topic = topic
            self._say(NAME, self._briefing(first=True), None, 8, "info")
        if mode != self.mode:
            before, self.mode, self._mode_at = self.mode, mode, now
            self._walk = None
            if mode == "wait":
                what = "Pede autorização" if live.get("wait") == "permission" else "Espera pela tua resposta"
                self._say("O CLAUDE", what + (f": {topic}" if topic else "."), None, None, "wait")
                self._hop_at = now
            elif before == "work" and mode == "idle" and not first:
                self._say("PRONTO", topic or "O Claude acabou o que estava a fazer.", None, 9, "done")
                self._hop_at, self._done_until = now, now + 3.0
            if before == "wait" and self._card and self._card[4] == "wait":
                self._card = None
                self._layout()
        self.topic = topic or self.topic
        self._wake()

    def alert(self, items):
        """Tasks or messages arrived (the corner cards' list); only the ones sent to this person count."""
        mine = [i for i in items or () if i.get("directed")]
        if not mine:
            return
        if not self._alerts:
            self._seen = 0
        self._alerts.extend(mine)
        last = mine[-1]
        kind = "MENSAGEM" if (last.get("href") or "").startswith("#/mensagens") else "TAREFA NOVA"
        head = kind if len(self._alerts) == 1 else f"{len(self._alerts)} COISAS PARA TI"
        text = (last.get("title") or "").strip()
        body = (last.get("body") or "").strip()
        if body and body != text:
            text = f"{text} — {body}" if text else body
        self._badge_at = self._hop_at = time.monotonic()
        self._walk = None
        self._say(head, text or "Tens uma coisa nova no Hub.", last.get("href"), None, "alert")

    def leave(self):
        """The central opens (or he is switched off): the screen powers off and he dissolves."""
        if not self.isVisible() or (self._enter and self._enter[1] < 0):
            return
        self._alerts, self._card, self._hover, self._walk = [], None, False, None
        self._enter = (time.monotonic(), -1)
        self._layout()
        self._wake()

    def arrive(self):
        """The central closed: he comes up out of the portal, at his place."""
        if not self._on:
            return
        self._roll = self._tp = None
        self._at = QPoint(self._home)
        self._enter = (time.monotonic(), +1)
        self._mode_at = time.monotonic()
        self._layout()
        self.show()
        self._wake()

    def hideEvent(self, e):
        super().hideEvent(e)
        QTimer.singleShot(0, self._look_for_claude)   # he is away: the stars take over at once
        self._through = False

    def showEvent(self, e):
        super().showEvent(e)
        self._grab, self._dwell, self._passing = False, None, False
        QTimer.singleShot(0, lambda: _click_through(self, False))
        if not self._on:
            QTimer.singleShot(0, self.hide)
            return
        self._wake()

    # ------------------------------------------------------------ what he says
    def _briefing(self, first=False) -> str:
        m, t = self.live.get("messages") or 0, self.live.get("tasks") or 0
        lead = "Olá, sou o Farol." if first else "Bem-vindo de volta."
        bits = []
        if m:
            bits.append(_plural(m, "mensagem por ler", "mensagens por ler"))
        if t:
            bits.append(_plural(t, "tarefa aberta", "tarefas abertas"))
        out = lead + (" Tens " + " e ".join(bits) + "." if bits else "")
        if self.live.get("working"):
            out += " O Claude está a trabalhar" + (f" em «{self.topic}»." if self.topic else ".")
        elif not bits:
            out += " Está tudo em dia." if first else " Tudo calmo enquanto estiveste fora."
        return out

    def _status(self) -> str:
        m, t = self.live.get("messages") or 0, self.live.get("tasks") or 0
        if self.mode == "work":
            claude = self.action or "a trabalhar"
            if self.topic:
                claude += f" · {self.topic}"
        else:
            claude = "à tua espera" if self.mode == "wait" else "parado"
        return f"Claude {claude}\n{_plural(m, 'mensagem', 'mensagens')} · {_plural(t, 'tarefa', 'tarefas')}"

    def _say(self, head, text, href, seconds, kind):
        self._card = (head, text, href, (time.monotonic() + seconds) if seconds else None, kind)
        self._card_at = time.monotonic()
        self._walk = None
        self._layout()
        self._wake()

    # ------------------------------------------------------------ the window: the robot, and the card beside it
    def _card_lines(self) -> list:
        if not self._card and not self._hover:
            return []
        text = self._card[1] if self._card else self._status()
        fm = QFontMetricsF(self._f_text)
        room = BW - 28
        out = []
        for para in text.split("\n"):
            line = ""
            for w in para.split():
                trial = f"{line} {w}".strip()
                if fm.horizontalAdvance(trial) <= room or not line:
                    line = trial
                else:
                    out.append(line)
                    line = w
            out.append(fm.elidedText(line, Qt.ElideRight, room))
        if len(out) > 3:
            out = out[:3]
            out[-1] = fm.elidedText(out[-1] + " …", Qt.ElideRight, room)
        return out

    def _layout(self):
        lines = [] if (self._enter and self._enter[1] < 0) else self._card_lines()
        screen = QApplication.screenAt(self._at + QPoint(self.AW // 2, self.AH // 2)) or QApplication.primaryScreen()
        g = screen.availableGeometry()
        if lines:
            ch = 30 + 14 * len(lines) + 7
            left = self._at.x() + self.AW / 2 > g.center().x()
            w, h = self.AW + GAP + BW, max(self.AH, ch + 4)
            self._robot_x = BW + GAP if left else 0
            self._robot_y = h - self.AH
            top = max(2.0, min(h - ch - 2, self._robot_y + self.AH * 0.22))
            self._card_rect = QRectF(1 if left else self.AW + GAP, top, BW - 1, ch)
            self._card_left = left
            self.setFixedSize(round(w), round(h))
            self.move(self._at.x() - round(self._robot_x), self._at.y() - round(self._robot_y))
        else:
            self._robot_x = self._robot_y = 0
            self._card_rect = QRectF()
            self.setFixedSize(self.AW, self.AH)
            self.move(self._at)
        self.update()

    # ------------------------------------------------------------ the clock
    def _check(self):
        """Every 4 s: how busy the computer is, cards that ran out, and whether the person just came back."""
        now = time.monotonic()
        try:
            self._busy = os.getloadavg()[0] / max(1, os.cpu_count() or 1)
        except (OSError, AttributeError):
            self._busy = 0.0
        slept = now - self._last_check > 60
        self._last_check = now
        idle = _idle_seconds()
        if idle > 600 or slept:
            self._away = True
        elif self._away and idle < 5:
            self._away = False
            self._mode_at = now
            if self.isVisible() and not (self._card and self._card[3] is None):
                self._say(NAME, self._briefing(), None, 10, "info")
                self._hop_at = now
        if self._card and self._card[3] and now > self._card[3]:
            self._card = None
            self._layout()
        self._wake()

    def _watch_mouse(self):
        """Four times a second: is the mouse near? Then the eyes follow it. And the clicks: they go through him, unless
        the mouse rests on him a moment (0.15 s); then he can be dragged or clicked, until the mouse leaves."""
        if not self.isVisible() or self._enter:
            return
        now = time.monotonic()
        # at home he takes a click at once (clicking him opens the central); out on your windows the clicks go through
        # him, and he is taken only when the mouse rests on him for a moment
        want = self._through and not self._grab and self._press is None
        if want != self._passing:
            self._passing = want
            _click_through(self, want)
        over = self.frameGeometry().contains(QCursor.pos())
        if over:
            self._dwell = self._dwell or now
            if self._through and not self._grab and now - self._dwell >= 0.15:
                self._grab = True
                self._passing = False
                _click_through(self, False)
                self.enterEvent(None)
                self.update()
        elif self._press is None:
            self._dwell = None
            if self._grab:
                self._grab = False
                self.leaveEvent(None)
                self.update()
        # the eyes follow the mouse like the KID's: 9 ways, measured from his face, at his size
        k = TS * self.CELL / 10
        face = self.mapToGlobal(QPoint(round(self._robot_x + self.AW / 2),
                                       round(self._robot_y + self.AH - 0.25 * self.CELL - 165 * k)))
        d = QCursor.pos() - face
        near = None
        if math.hypot(d.x(), d.y()) < 420:
            near = (max(-1, min(1, round(d.x() / (120 * k)))), max(-1, min(1, round(d.y() / (100 * k)))))
        self._mouse_t.setInterval(40 if near or over else 120)   # quick while the mouse is near him
        if near != self._mouse:
            self._mouse = near
            self._wake()

    def _look(self, now: float) -> str:
        if self._tp:
            return "tp"
        if self._roll is not None:
            return "roll"
        if self._alerts:
            return "alert"
        if self.mode == "work":
            return self.kind
        if self.mode == "wait":
            return "wait"
        if now < self._done_until:
            return "done"
        if self._walk:
            return "play"
        if now - self._mode_at > 300 and not self._card and not self._hover:
            return "sleep"
        return "idle"

    def _wake(self):
        if not self._tick.isActive() or self._tick.remainingTime() > 34:
            self._tick.start(0)

    # ------------------------------------------------------------ his life, where you left him (never runs off)
    PLAYS = {"look": (3.2, 1)}                 # 17 Nov, Marco: no rolling about, no pose tricks; calm, like the first Farol

    def _start_walk(self, now: float):
        names = [n for n, (_, w) in self.PLAYS.items() for _ in range(w)]
        name = random.choice(names)
        self._walk = (name, now, self.PLAYS[name][0])
        if name == "happy":
            self._hop_at = now
        self._next_walk = now + random.uniform(22, 55)

    def _play(self, now: float):
        """(name, 0..1) of the trick he is doing, or (None, 0)."""
        if not self._walk:
            return None, 0.0
        name, t0, dur = self._walk
        return name, min(1.0, (now - t0) / dur)

    def _portal(self, now: float):
        """The KID's portal: the frame (0..38) of his strips while the Farol comes up out of it or sinks into it, else None."""
        def up(u):                                  # u: 0..1 of coming up
            return max(0, min(38, round(u * 38)))
        if self._enter:
            u = now - self._enter[0]
            return up(min(1.0, u / 1.0)) if self._enter[1] > 0 else up(max(0.0, 1 - u / 0.9))
        if self._tp:
            u = now - self._tp[1]
            if u < 0.9:
                return up(1 - u / 0.9)
            if u < 1.2:
                return 0
            return up(min(1.0, (u - 1.2) / 1.0))
        name, k = self._play(now)
        if name == "portal":
            u = k * self.PLAYS["portal"][0]
            if u < 0.9:
                return up(1 - u / 0.9)
            if u < 1.3:
                return 0
            return up(min(1.0, (u - 1.3) / 1.0))
        return None

    def _motion(self, look: str, now: float):
        """What moves the whole picture: (dx, dy, tilt) in units and degrees. Painted, never built."""
        t = now - self._t0
        dx = dy = tilt = 0.0
        name, k = self._play(now)
        if look == "roll":                          # leaning into the ride, a little bump on the way
            tilt = 1.5 * self._face
            dy = 0.15 if int(t * 8) % 2 else 0.0
        elif name == "shuffle":                     # rolls forward and back on his tracks
            env = math.sin(math.pi * k)
            dx = 0.9 * math.sin(2 * math.pi * 2 * k) * env
            tilt = -2.5 * math.cos(2 * math.pi * 2 * k) * env
        if look in ("idle", "play", "alert", "wait") and self._busy < 0.85 and (t % 3.0) > 1.9:
            dy = 0.25                               # a breath
        d = now - self._pose_at
        if 0 <= d < 0.26:                           # a new pose: he dips a little and comes up in it (no photo swap)
            dy += 0.7 * math.sin(math.pi * d / 0.26)
        c = now - self._call_at
        if look in ("alert", "wait") and 0 <= c < 0.9:                       # the call: a jump and a wiggle
            tilt = 7 * math.sin(c * 22) * (1 - c / 0.9)
        return round(dx, 2), dy, round(tilt, 1)

    def _go(self, x: float):
        """A short ride on his line (sideways, the wheels turning), never off the screen nor across its middle."""
        scr = QApplication.screenAt(self._home + QPoint(self.AW // 2, self.AH // 2)) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        x = max(g.left() + 4, min(g.right() - self.AW - 4, x))
        mid = g.center().x()
        if self._home.x() + self.AW / 2 > mid:
            x = max(x, mid + 20)
        else:
            x = min(x, mid - self.AW - 20)
        if abs(x - self._at.x()) > 6:
            self._roll, self._rx = float(x), float(self._at.x())
            self._face = 1 if x > self._at.x() else -1

    def _travel(self, to: QPoint):
        """Go to a point: rolling when it is near on the same line, else a mini teleport through the blue portal."""
        if abs(to.y() - self._at.y()) < 4 and abs(to.x() - self._at.x()) <= 170:
            if abs(to.x() - self._at.x()) > 6:
                self._roll, self._rx = float(to.x()), float(self._at.x())
                self._face = 1 if to.x() > self._at.x() else -1
        elif (to - self._at).manhattanLength() > 6:
            self._tp = (QPoint(to), time.monotonic())

    def _spot_on(self, win) -> QPoint:
        """Where he works on a Claude window: standing on its top edge at the right, or inside its bottom right corner
        when there is no room above it."""
        _, x, y, w, h = win
        scr = QApplication.screenAt(QPoint(x + w // 2, y + h // 2)) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        sx = max(g.left() + 2, min(g.right() - self.AW - 2, x + w - self.AW - 40))
        sy = y - self.AH + round(0.8 * self.CELL)
        if sy < g.top() + 2:
            sy = y + h - self.AH - 6
        return QPoint(sx, sy)

    def _toward_work(self):
        """Where his eyes go while he works on a Claude window: towards the middle of it (-1..1, -1..1), else (None, None)."""
        if not self._at_work or not self._spots:
            return None, None
        _, x, y, w, h = self._spots[0]
        cx, cy = self._at.x() + self.AW / 2, self._at.y() + self.AH * 0.45
        dx, dy = x + w / 2 - cx, y + h / 2 - cy
        return round(max(-1.0, min(1.0, dx / 160)), 1), round(max(-0.6, min(1.0, dy / 160)), 1)

    def _look_for_claude(self):
        """Every 2 s: the Claude windows working on this computer. He goes to the front one; the others get the star. With
        the central open he is away, so every window working gets the star (Marco: «tem de estar sempre a identificar
        onde é que o Claude está a mexer»)."""
        if not self._on:
            for m in self._marks:
                m.hide()
            return
        wins = working_windows()
        self._spots = wins
        there = self.isVisible() and not self._enter and self._at_work
        mine = wins[0] if wins and there else None
        used = 0
        for w in wins:
            if w is mine:                               # the robot is there (or on his way): no star on it
                continue
            if used == len(self._marks):
                self._marks.append(_Mark())
            self._marks[used].place(w)
            used += 1
        for m in self._marks[used:]:
            m.hide()

    def _roam(self, now: float, dt: float):
        """Where he goes: to the Claude window that is working (and works there), back home through the portal when it
        is done or something is for you; free, a short ride sideways now and then (the wheels!)."""
        home = self._home
        if self._tp:
            to, t0 = self._tp
            if now - t0 >= 0.9 and self._at != to:     # down in the portal: come up over there
                self.repaint()                           # nothing left of him here before the window jumps
                self._at = QPoint(to)
                self.move(self._at.x() - round(self._robot_x), self._at.y() - round(self._robot_y))
            if now - t0 >= 2.2:
                self._tp = None
                self._next_roam = now + random.uniform(3, 7)
        elif self._roll is None and not self._press and not self._enter and not self._hover:
            back = self._alerts or self.mode == "wait" or now < self._done_until or now - self._mode_at > 300
            target = None
            if self.mode != "work":
                self._stay = False                      # a new piece of work: he may go to its window again
            # 7 Dec, Marco: «quando estás a trabalhar não mexas no bot»: he works at home, the window gets the beam
            self._at_work = target is not None
            if target is not None:
                if (target - self._at).manhattanLength() > 30:
                    self._travel(target)
            elif self._stay and self.mode == "work":
                pass                                    # you put him there while he works: he stays
            elif back or self._busy >= 0.85 or self.mode == "work" or abs(self._at.y() - home.y()) > 3:
                if (self._at - home).manhattanLength() > 3:
                    self._travel(home)
            elif now >= self._next_roam and self._busy < 0.7 and not (self._card and self._card[3] is None):
                if abs(self._at.x() - home.x()) > 3:
                    self._go(home.x())
                else:
                    self._go(home.x() + random.choice((-1, 1)) * random.uniform(50, 150))
                if self._roll is None:
                    self._next_roam = now + 5
        if self._roll is not None:
            if self._press:
                self._roll = None
            else:
                self._rx += 70.0 * dt * self._face
                if (self._face > 0 and self._rx >= self._roll) or (self._face < 0 and self._rx <= self._roll):
                    self._rx, self._roll = self._roll, None
                    self._glance = (0, 0)
                    away = abs(self._rx - home.x()) > 3
                    self._next_roam = now + (random.uniform(3, 7) if away else random.uniform(40, 90))
                self._at = QPoint(round(self._rx), self._at.y())
                self.move(self._at.x() - round(self._robot_x), self._at.y() - round(self._robot_y))
        home = home.x()
        through = abs(self._at.x() - home) > 3 or abs(self._at.y() - self._home.y()) > 3
        if through != self._through:            # away from home (on a Claude window) the clicks go through him
            self._through = through


    def _frame(self):
        now = time.monotonic()
        dt = min(0.2, max(0.0, now - self._last))
        self._last = now
        if self._enter and now - self._enter[0] > (1.05 if self._enter[1] > 0 else 0.95):
            gone = self._enter[1] < 0
            self._enter = None
            if gone:
                self.hide()
                return
        if not self.isVisible():
            return
        look = self._look(now)
        if now >= self._next_blink:
            self._blink_at = now
            self._next_blink = now + (0.3 if random.random() < 0.18 else random.uniform(2.6, 5.5))
        if now >= self._next_glance:
            self._glance = random.choice(((0, 0), (0, 0), (-1, 0), (1, 0), (1, -1), (-1, 1), (0, 1)))
            self._next_glance = now + random.uniform(1.6, 4.0)
        self._roam(now, dt)
        look = self._look(now)
        # a trick now and then, when he is free and nobody is looking at him
        if (look == "idle" and not self._card and not self._hover and not self._press and not self._enter
                and self._busy < 0.7 and now >= self._next_walk):
            self._start_walk(now)
            look = self._look(now)
        if self._walk:
            name, t0, dur = self._walk
            if look != "play" or now - t0 >= dur:
                self._walk = None
                look = self._look(now)
            elif name == "happy" and now - t0 > 0.55 and self._hop_at < t0 + 0.5:
                self._hop_at = now                  # the second little jump
        # something for you that you have not seen yet: he calls you, a jump and a wiggle every few seconds, until the
        # mouse goes over him (the card says what it is) or you click
        if look in ("alert", "wait") and not self._enter and not self._press:
            want = len(self._alerts) > self._seen if look == "alert" else now > self._quiet_until
            if want and now - self._call_at > (3.2 if look == "alert" else 8.0):
                self._call_at = self._hop_at = now
        calling = now - self._call_at < 1.2
        hop = now - self._hop_at
        spec = self._spec(look, now)
        if spec[0] != self._pose_now:               # a new pose: a quick cross-fade with a little squash
            self._prev_spec, self._pose_now, self._pose_at = self._shown_spec, spec[0], now
        fading = now - self._pose_at < 0.26
        name, _ = self._play(now)
        moving = name in ("shuffle", "portal") or self._enter is not None or look in ("roll", "tp")
        # paint only when the picture changes (a paint costs ~2 ms of the window server on the Mac)
        sig = (spec, self._motion(look, now), self._alerts and len(self._alerts))
        if sig != self._painted or moving or fading or hop < 0.7 or calling or self._press_down \
                or now - self._card_at < 0.3 or now - self._badge_at < 0.5:
            self._painted = sig
            self.update()
        # the next frame: as late as it can be
        if moving or fading or hop < 0.7 or calling or now - self._card_at < 0.3 or self._press_down \
                or now - self._badge_at < 0.5:
            ms = 33
        elif spec[0] == "work":
            ms = 80 if self._busy < 0.85 else 400   # the KID's wrench loop, 12.5 a second (slow when the Mac is busy)
        elif look in ("think", "read", "alert", "wait", "done", "play"):
            ms = 280 if self._busy < 0.85 else 600
        elif look == "sleep":
            ms = 700
        elif self._hover and now - self._hover_at < 1.6:
            ms = 160
        else:                                   # idle: wake for the next blink, glance, breath or trick
            nxt = min(self._next_blink, self._next_glance, self._next_walk)
            if now - self._blink_at < 0.16:
                nxt = self._blink_at + 0.16
            t = (now - self._t0) % 3.0
            nxt = min(nxt, now + ((1.9 - t) if t < 1.9 else (3.0 - t)) + 0.01)
            ms = max(120, min(1200, round((nxt - now) * 1000)))
        self._tick.start(ms)

    # ------------------------------------------------------------ the frame description
    def _spec(self, look: str, now: float):
        t = now - self._t0
        blink = 0 <= now - self._blink_at < 0.15
        gx, gy = self._glance
        if self._mouse and look in ("idle", "wait", "done", "alert"):
            gx, gy = self._mouse
        lid = 1.0 if blink else 0.3              # a patrão: eyes a little lowered, sure of himself
        pose, eyes, holo, fx, roll = "idle", (gx, gy, lid, "open"), None, None, None
        work = int(t * 12.5) % 24                # the KID's wrench loop
        if look == "roll":                       # on his way, from the side: the wheels turn with where he is (KID)
            pose, eyes = ("right" if self._face > 0 else "left"), None
            roll = int(self._rx / (2.05 * TS * self.CELL / 10)) % 12
        elif look == "tp":                       # going through the portal: plain, eyes on you
            pass
        elif look == "idle":
            if self._hover and now - self._hover_at < 2.5:
                eyes = (gx, gy, 0.0, "happy")
        elif look == "play":
            name, k = self._play(now)
            if name == "shuffle":
                eyes = (1 if math.cos(2 * math.pi * 2 * k) > 0 else -1, 0, lid, "open")
            elif name == "look":
                eyes = ((-1, 0), (-1, -1), (1, -1), (1, 0), (0, 0))[min(4, int(k * 5))] + (lid, "open")
            elif name == "ponder":
                pose, eyes, fx = "think", None, ("dots", int(t * 3.5) % 3)
            elif name == "tune":
                pose, eyes, fx, roll = "work", None, ("sparks", int(t * 4) % 6), work
            elif name == "happy":
                eyes = (0, 0, 0.0, "happy")
        elif look == "sleep":
            eyes = (0, 0, 1.0, "sleep")
            fx = ("z", int(t * 4) % 12)
        elif look == "think":                    # eyes on the work, three dots pulsing on his hologram (no cloud)
            wx, wy = self._toward_work()
            if wx is None:
                pose, eyes = "think", None       # at home: the hand-on-chin picture
            else:
                eyes, holo = (wx, wy, max(lid, 0.35), "open"), ("think", int(t * 3.5) % 3)
        elif look in ("edit", "run"):            # the boss at work: the wrench, sparks, the code floating by
            f = int(t * 4) % 60
            if look == "edit":
                h = ("code", (f % 48) // 3)
            else:
                h = ("term", (f // 3) % 5, (f // 3) % 2, f // 15)
            wx, wy = self._toward_work()
            if wx is not None and wx > 0:        # the work is on his right: facing it, the code on his chest
                eyes, holo = (wx, wy, max(lid, 0.4), "open"), h
            else:                                # the wrench picture looks left and down: at the work
                pose, eyes, holo, fx, roll = "work", None, h, ("sparks", f % 6), work
        elif look == "read":
            k = int(t * 2.5) % 10
            wx, wy = self._toward_work()
            sweep = (-0.6, -0.2, 0.2, 0.6, 0.2, -0.2)[int(t * 2) % 6]
            eyes = ((sweep if wx is None else max(-1, min(1, wx + sweep * 0.5))), 0.9 if wy is None else wy, lid, "open")
            holo = ("read", k)
        elif look == "wait":
            fx = ("glyph", "?") if int(t / 0.8) % 2 else None
            eyes = (gx, gy, 0.0 if not blink else 1.0, "open")
        elif look == "alert":                    # something for you: he shows it on his hologram and calls you
            last = self._alerts[-1]
            what = "msg" if (last.get("href") or "").startswith("#/mensagens") else "task"
            holo = ("note", what, len(self._alerts))
            fx = ("glyph", "!") if int(t / 0.6) % 2 else None
            eyes = (gx, gy, 0.0 if not blink else 1.0, "happy" if self._hover else "open")   # wide: he calls you
        else:                                                                 # done
            eyes = (0, 0, 0.0, "happy")
            holo = ("done",)
        if look in ("alert", "wait") and 0 <= now - self._call_at < 0.9:
            fx = ("glyph", "!" if look == "alert" else "?")
        if self._press and self._moved:                                       # picked up: eyes wide, looking up
            pose, eyes, holo, fx, roll = "idle", (0, -1, 0.0, "open"), None, None, None
        return (pose, eyes, holo, fx, roll)

    def _image(self, spec) -> QImage:
        dpr = self.devicePixelRatioF()
        key = (spec, self._step, dpr)
        img = self._cache.get(key)
        if img is None:
            if len(self._cache) > 160:
                self._cache.clear()
            w, h = round(W * self.CELL * dpr), round(H * self.CELL * dpr)
            img = build(spec).scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            img.setDevicePixelRatio(dpr)
            self._cache[key] = img
        return img

    # ------------------------------------------------------------ painting
    def paintEvent(self, _):
        now = time.monotonic()
        look = self._look(now)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self._card_rect.isNull():
            self._paint_card(p, look, now)
        p.translate(self._robot_x, self._robot_y)
        c = self.CELL
        hop = 0.0
        h = now - self._hop_at
        if 0 <= h < 0.42 and not self._enter:
            hop = 3.2 * c * math.sin(math.pi * h / 0.42)
        if self._press and self._moved:
            hop = 1.5 * c
        spec = self._spec(look, now)
        self._shown_spec = spec
        img = self._image(spec)
        if now - self._pose_at < 0.13 and self._prev_spec:   # still the old pose until the bottom of the dip
            img = self._image(self._prev_spec)
        mdx, mdy, tilt = self._motion(look, now)
        x0 = mdx * c
        y0 = self.AH - H * c - hop + mdy * c
        cx, fy = self.AW / 2, self.AH - 1.0 * c
        portal = self._portal(now)
        # the shadow on the floor, smaller in the air (none while he is in the portal)
        p.setPen(Qt.NoPen)
        if portal is None:
            k = max(0.4, 1 - max(0.0, hop) / (5 * c))
            sh = QRadialGradient(QPointF(cx + x0, fy), 11 * c)
            sh.setColorAt(0, QColor(0, 0, 0, round(80 * k)))
            sh.setColorAt(1, QColor(0, 0, 0, 0))
            p.setBrush(sh)
            p.drawEllipse(QPointF(cx + x0, fy), 11 * c * k, 1.3 * c)
        unseen = (self._alerts and len(self._alerts) > self._seen) or (self.mode == "wait" and now > self._quiet_until)
        if unseen and not self._enter:
            col = QColor("#ff3b30") if self._alerts else QColor("#ffb340")
            glow = QRadialGradient(QPointF(self.AW / 2, self.AH - 9 * c), 14 * c)
            col.setAlpha(70)
            glow.setColorAt(0, col)
            col.setAlpha(0)
            glow.setColorAt(1, col)
            p.setBrush(glow)
            p.drawEllipse(QPointF(self.AW / 2, self.AH - 9 * c), 14 * c, 12 * c)
            u = now - self._call_at
            if 0 <= u < 1.2:                         # a ring that runs out on the floor
                col.setAlpha(round(220 * (1 - u / 1.2)))
                p.setPen(QPen(col, 2.2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(self.AW / 2, fy), (5 + 11 * u) * c, (1 + 2.6 * u) * c)
                p.setPen(Qt.NoPen)
        if look == "roll":                          # a little dust behind the tracks
            t = now - self._t0
            for i in range(3):
                u = ((t * 2.2) + i / 3) % 1.0
                bx = cx + x0 - self._face * (9 + 5 * u) * c
                p.setBrush(QColor(150, 155, 165, round(90 * (1 - u))))
                p.drawEllipse(QPointF(bx, fy - (0.6 + 1.6 * u) * c), (0.6 + 1.2 * u) * c, (0.5 + 0.9 * u) * c)
        if self._grab and portal is None:               # ready to be taken: a blue light under him
            g = QRadialGradient(QPointF(cx + x0, fy), 12 * c)
            g.setColorAt(0, QColor(80, 200, 255, 110))
            g.setColorAt(1, QColor(80, 200, 255, 0))
            p.setBrush(g)
            p.drawEllipse(QPointF(cx + x0, fy), 12 * c, 2.4 * c)
        if portal is not None:                      # the KID's portal: back strip, him sinking (clipped), front strip
            i = portal
            k = TS * c / 10                         # a tile pixel, on the screen
            lift = 2.6 * c * min(1.0, (38 - i) / 8)  # the strips need room under him: he stands on the ring, then lands
            fx_ = x0 + (OX + TX + FOOT[0] * TS) * c / 10
            fy_ = y0 + (TY + FOOT[1] * TS) * c / 10 - lift
            p.drawImage(QRectF(fx_ - 122 * k, fy_ - 33 * k, 244 * k, 68 * k), tile("back", i, 244, 68))
            p.save()
            p.setClipRect(QRectF(fx_ - 140 * k, fy_ - 270 * k, 280 * k, 274 * k))
            p.drawImage(QPointF(x0, y0 - lift + SINK[i] * k), img)
            p.restore()
            p.drawImage(QRectF(fx_ - 122 * k, fy_ - 33 * k, 244 * k, 68 * k), tile("front", i, 244, 68))
            if self._alerts and not self._enter:
                self._paint_badge(p, x0 + 26 * c, y0 + 6 * c, now)
            p.end()
            return
        p.save()
        if tilt:                                    # leans around the middle of his tracks
            p.translate(cx + x0, self.AH)
            p.rotate(tilt)
            p.translate(-(cx + x0), -self.AH)
        p.drawImage(QPointF(x0, y0), img)
        p.restore()
        p.setOpacity(1.0)
        if self._alerts and not self._enter:
            self._paint_badge(p, x0 + 26 * c, y0 + 6 * c, now)
        p.end()

    def _paint_badge(self, p: QPainter, x: float, y: float, now: float):
        n = len(self._alerts)
        s = _spring(min(1.0, (now - self._badge_at) / 0.5))
        r = 7.0 * s
        if r <= 0.5:
            return
        p.setPen(QPen(QColor(10, 10, 12, 220), 1.5))
        p.setBrush(QRED)
        p.drawEllipse(QPointF(x, y), r, r)
        f = QFont(UI)
        f.setPixelSize(max(6, round(9 * s)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(QRectF(x - r, y - r, 2 * r, 2 * r), Qt.AlignCenter, str(n) if n < 10 else "9+")

    def _paint_card(self, p: QPainter, look: str, now: float):
        """The card in the widget's black glass, opening with a little spring from his side."""
        r = QRectF(self._card_rect)
        lines = self._card_lines()
        if not lines:
            return
        u = min(1.0, (now - self._card_at) / 0.28)
        s = 0.94 + 0.06 * _spring(u)
        p.save()
        p.setOpacity(min(1.0, u * 2.2))
        ox = r.right() if self._card_left else r.left()
        p.translate(ox, r.center().y())
        p.scale(s, s)
        p.translate(-ox, -r.center().y())
        p.setPen(Qt.NoPen)
        for i, a in ((3, 18), (1.5, 30)):
            p.setBrush(QColor(0, 0, 0, a))
            p.drawRoundedRect(r.translated(0, i), 13, 13)
        p.setBrush(QColor(14, 15, 18, 244))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawRoundedRect(r, 13, 13)
        x = r.left() + 13
        head = self._card[0] if self._card else NAME
        alert = bool(self._card) and self._card[4] == "alert"
        p.setPen(Qt.NoPen)
        p.setBrush(QRED if alert else QColor(127, 212, 255))
        p.drawEllipse(QPointF(x + 2.5, r.top() + 15.5), 2.5, 2.5)
        p.setFont(self._f_head)
        p.setPen(TEXT)
        p.drawText(QRectF(x + 10, r.top() + 9, BW - 120, 13), Qt.AlignLeft | Qt.AlignVCenter, head)
        p.setFont(self._f_state)
        p.setPen(MUTED)
        p.drawText(QRectF(r.right() - 110, r.top() + 9, 110 - (28 if self._card else 13), 13),
                   Qt.AlignRight | Qt.AlignVCenter, STATE.get(look, ""))
        p.setFont(self._f_text)
        p.setPen(TEXT)
        for i, line in enumerate(lines):
            p.drawText(QRectF(x, r.top() + 27 + 14 * i, BW - 26, 14), Qt.AlignLeft | Qt.AlignVCenter, line)
        if self._card:
            self._x_rect = QRectF(r.right() - 23, r.top() + 7, 15, 15)
            p.setPen(QPen(MUTED, 1.3, Qt.SolidLine, Qt.RoundCap))
            c = self._x_rect.center()
            p.drawLine(c + QPointF(-3, -3), c + QPointF(3, 3))
            p.drawLine(c + QPointF(-3, 3), c + QPointF(3, -3))
        else:
            self._x_rect = QRectF()
        p.restore()

    # ------------------------------------------------------------ mouse
    def enterEvent(self, e):
        self._seen = len(self._alerts)                 # seen: he stops calling (the «!» stays until you click)
        self._quiet_until = time.monotonic() + 30
        if not self._card and not self._enter:
            self._hover = True
            self._hover_at = self._card_at = time.monotonic()
            self._walk = None
            self._layout()
        self._wake()

    def leaveEvent(self, e):
        if self._hover:
            self._hover = False
            self._layout()
        self._wake()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press, self._moved, self._press_at = e.globalPosition().toPoint(), False, QPoint(self._at)
            self._press_down = True
            self._walk = None
            self._wake()

    def mouseMoveEvent(self, e):
        if self._press is not None:
            d = e.globalPosition().toPoint() - self._press
            if d.manhattanLength() > 3 or self._moved:
                self._moved = True
                self._at = self._press_at + d
                self.move(self._at.x() - round(self._robot_x), self._at.y() - round(self._robot_y))
                self._wake()

    def mouseReleaseEvent(self, e):
        self._press_down = False
        if self._press is None:
            return
        self._press = None
        if self._moved:
            self._moved = False
            self._roll = self._tp = None
            self._home = QPoint(self._at)
            self._stay = self.mode == "work"
            prefs.save(bit_at=[self._at.x(), self._at.y()])
            self._layout()
            self._hop_at = time.monotonic()
            self._wake()
            return
        pos = e.position()
        self._mode_at = time.monotonic()
        if self._card and self._x_rect.contains(pos):
            if self._card[4] == "alert":
                self._alerts = []
            self._card = None
            self._layout()
            return
        href = self._card[2] if self._card else None
        if self._alerts:
            href = href or self._alerts[-1].get("href")
            self._alerts = []
        self._card, self._hover = None, False
        self._layout()
        if href and self.open_page:
            self.open_page(href)
        elif self.on_click:
            self.on_click()


class FarolControl(QWidget):
    """The central's «Farol» line: − five dots + to size him, and a switch to show or hide him. Per computer."""

    def __init__(self, pet: "Pet"):
        super().__init__()
        self.pet = pet
        self.setFixedHeight(30)
        self.setCursor(Qt.PointingHandCursor)
        self._minus = self._plus = self._switch = QRectF()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        f = QFont(UI)
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(MUTED)
        p.drawText(QRectF(2, 0, 70, h), Qt.AlignLeft | Qt.AlignVCenter, "Tamanho")
        x = 72
        self._minus = QRectF(x, h / 2 - 11, 22, 22)
        n = len(CELLS)
        self._plus = QRectF(x + 26 + n * 12 + 4, h / 2 - 11, 22, 22)
        for r, glyph in ((self._minus, "−"), (self._plus, "+")):
            p.setPen(QPen(QColor(255, 255, 255, 34), 1))
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawEllipse(r)
            p.setPen(TEXT)
            p.drawText(r, Qt.AlignCenter, glyph)
        step = self.pet.size_step()
        for i in range(n):
            c = QPointF(x + 26 + 6 + i * 12, h / 2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(127, 212, 255) if i == step else (QColor(255, 255, 255, 120) if i < step else QColor(255, 255, 255, 40)))
            p.drawEllipse(c, 3.2 if i == step else 2.4, 3.2 if i == step else 2.4)
        on = self.pet.is_on()
        self._switch = QRectF(self.width() - 40, h / 2 - 9, 36, 18)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(52, 199, 89) if on else QColor(255, 255, 255, 40))
        p.drawRoundedRect(self._switch, 9, 9)
        p.setBrush(QColor("white"))
        p.drawEllipse(QPointF(self._switch.right() - 9 if on else self._switch.left() + 9, self._switch.center().y()), 7, 7)
        p.setPen(MUTED)
        p.drawText(QRectF(self._switch.left() - 70, 0, 64, h), Qt.AlignRight | Qt.AlignVCenter, "Ligado" if on else "Desligado")

    def mousePressEvent(self, e):
        pos = e.position()
        if self._minus.adjusted(-4, -4, 4, 4).contains(pos):
            self.pet.set_size(self.pet.size_step() - 1)
        elif self._plus.adjusted(-4, -4, 4, 4).contains(pos):
            self.pet.set_size(self.pet.size_step() + 1)
        elif self._switch.adjusted(-70, -6, 4, 6).contains(pos):
            self.pet.set_on(not self.pet.is_on())
        self.update()
