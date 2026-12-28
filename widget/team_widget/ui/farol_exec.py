"""Executive Command Center UI components for the minimized Farol widget (macOS native dark-glass style).

Zero emojis, crisp vector glyphs, tabular-nums typography, native segmented controls.
"""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

UI = ["SF Pro Text", "Helvetica Neue", "Segoe UI", "Arial"]
MONO = ["SF Mono", "Menlo", "Consolas", "monospace"]
TEXT = "#f2f3f5"
MUTED = "#8d9198"
FAINT = "#555961"
ONLINE = "#34c759"
WARN = "#e3bd6b"
OFFLINE = "#e5534b"


def _font(size: float, weight=QFont.Normal, families=UI, tabular=False) -> QFont:
    f = QFont()
    f.setFamilies(families)
    f.setPointSizeF(size)
    f.setWeight(weight)
    if tabular:
        f.setStyleHint(QFont.Monospace)
    return f


class HubStatusPill(QWidget):
    """Compact live Hub status pill in the title bar: green dot + 'Online · 24 ms' or 'Offline'."""

    def __init__(self):
        super().__init__()
        self._online = False
        self._latency_ms: int | None = None
        self.setFixedHeight(22)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._update_width()

    def set_status(self, online: bool, latency_ms: int | None = None):
        if self._online == online and self._latency_ms == latency_ms:
            return
        self._online = online
        self._latency_ms = latency_ms
        self._update_width()
        self.update()

    def _text(self) -> str:
        if not self._online:
            return "Offline"
        if self._latency_ms is not None:
            return f"Online · {self._latency_ms}ms"
        return "Online"

    def _update_width(self):
        fm = QFontMetricsF(_font(7.6, QFont.Medium, MONO))
        w = int(round(fm.horizontalAdvance(self._text()) + 24))
        self.setFixedWidth(max(76, w))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        dot_col = QColor(ONLINE if self._online else OFFLINE)

        p.setPen(QPen(QColor(255, 255, 255, 24), 1))
        p.setBrush(QColor(255, 255, 255, 11))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)

        cx, cy = 11.0, r.center().y()
        halo = QColor(dot_col)
        halo.setAlpha(48)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), 5.0, 5.0)
        p.setBrush(dot_col)
        p.drawEllipse(QPointF(cx, cy), 2.8, 2.8)

        p.setFont(_font(7.6, QFont.Medium, MONO))
        p.setPen(QColor(TEXT if self._online else MUTED))
        p.drawText(QRectF(20, 0, self.width() - 26, self.height()), Qt.AlignLeft | Qt.AlignVCenter, self._text())


class ExecActionTile(QAbstractButton):
    """Crisp 1-click executive action tile with monochrome vector glyph, title, and sublabel."""

    def __init__(self, glyph: str, title: str, sub: str, tip: str = ""):
        super().__init__()
        self._glyph = glyph
        self._title = title
        self._sub = sub
        self._hover = False
        self._busy = False
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tip or f"{title} — {sub}")
        self.setFixedHeight(48)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_sub(self, sub: str, busy: bool = False):
        self._sub = sub
        self._busy = busy
        self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def _draw_glyph(self, p: QPainter, r: QRectF):
        p.save()
        col = QColor(ONLINE if self._busy else ("#ffffff" if self._hover else "#d5d8de"))
        p.setPen(QPen(col, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        cx, cy = r.center().x(), r.center().y()
        if self._glyph == "panel":
            box = QRectF(cx - 6.5, cy - 5.5, 13, 11)
            p.drawRoundedRect(box, 2.2, 2.2)
            p.drawLine(QPointF(cx - 2.0, box.top()), QPointF(cx - 2.0, box.bottom()))
        elif self._glyph == "cmd":
            p.drawLine(QPointF(cx - 5.5, cy - 3.5), QPointF(cx - 1.5, cy))
            p.drawLine(QPointF(cx - 1.5, cy), QPointF(cx - 5.5, cy + 3.5))
            p.drawLine(QPointF(cx + 0.5, cy + 3.5), QPointF(cx + 5.5, cy + 3.5))
        elif self._glyph == "crm":
            p.drawRoundedRect(QRectF(cx - 6, cy - 1, 3, 6), 1, 1)
            p.drawRoundedRect(QRectF(cx - 1.5, cy - 4, 3, 9), 1, 1)
            p.drawRoundedRect(QRectF(cx + 3, cy - 6, 3, 11), 1, 1)
        elif self._glyph == "voice":
            p.drawLine(QPointF(cx - 5, cy - 2), QPointF(cx - 5, cy + 2))
            p.drawLine(QPointF(cx - 1.7, cy - 5), QPointF(cx - 1.7, cy + 5))
            p.drawLine(QPointF(cx + 1.7, cy - 3.5), QPointF(cx + 1.7, cy + 3.5))
            p.drawLine(QPointF(cx + 5, cy - 1.5), QPointF(cx + 5, cy + 1.5))
        p.restore()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)

        grad = QLinearGradient(r.topLeft(), r.bottomLeft())
        if self.isDown():
            grad.setColorAt(0, QColor(255, 255, 255, 28))
            grad.setColorAt(1, QColor(255, 255, 255, 16))
        elif self._hover:
            grad.setColorAt(0, QColor(255, 255, 255, 22))
            grad.setColorAt(1, QColor(255, 255, 255, 12))
        else:
            grad.setColorAt(0, QColor(255, 255, 255, 13))
            grad.setColorAt(1, QColor(255, 255, 255, 7))

        border_a = 52 if self._hover else 24
        if self._busy:
            p.setPen(QPen(QColor(52, 199, 89, 120), 1))
        else:
            p.setPen(QPen(QColor(255, 255, 255, border_a), 1))
        p.setBrush(grad)
        p.drawRoundedRect(r, 11, 11)

        well = QRectF(9, (self.height() - 26) / 2, 26, 26)
        p.setPen(QPen(QColor(255, 255, 255, 20), 1))
        p.setBrush(QColor(255, 255, 255, 14 if self._hover else 9))
        p.drawRoundedRect(well, 7, 7)
        self._draw_glyph(p, well)

        tx = 42
        tw = self.width() - tx - 8
        p.setFont(_font(9.2, QFont.DemiBold, UI))
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(tx, 7, tw, 17), Qt.AlignLeft | Qt.AlignVCenter, self._title)

        p.setFont(_font(7.8, QFont.Normal, UI))
        p.setPen(QColor(ONLINE if self._busy else MUTED))
        p.drawText(QRectF(tx, 24, tw, 16), Qt.AlignLeft | Qt.AlignVCenter, self._sub)


class SegmentedControl(QWidget):
    """Native macOS dark-glass segmented control."""
    changed = Signal(object)

    def __init__(self, options: list[tuple[str, object]], value=None):
        super().__init__()
        self._options = options
        self._value = value if value is not None else options[0][1]
        self._hover_idx = -1
        self.setFixedHeight(26)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def value(self):
        return self._value

    def set_value(self, val, emit: bool = False):
        if self._value == val:
            return
        self._value = val
        self.update()
        if emit:
            self.changed.emit(val)

    def _index_at(self, x: float) -> int:
        n = len(self._options)
        if not n or self.width() <= 0:
            return -1
        idx = int(x / (self.width() / n))
        return max(0, min(n - 1, idx))

    def mouseMoveEvent(self, e):
        idx = self._index_at(e.position().x())
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.update()

    def leaveEvent(self, e):
        self._hover_idx = -1
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        idx = self._index_at(e.position().x())
        if 0 <= idx < len(self._options):
            val = self._options[idx][1]
            if val != self._value:
                self._value = val
                self.update()
                self.changed.emit(val)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)

        p.setPen(QPen(QColor(255, 255, 255, 20), 1))
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(r, 8, 8)

        n = len(self._options)
        if not n:
            return
        seg_w = (self.width() - 4) / n
        for i, (label_text, val) in enumerate(self._options):
            sr = QRectF(2 + i * seg_w, 2, seg_w, self.height() - 4)
            selected = val == self._value
            if selected:
                g = QLinearGradient(sr.topLeft(), sr.bottomLeft())
                g.setColorAt(0, QColor(255, 255, 255, 42))
                g.setColorAt(1, QColor(255, 255, 255, 24))
                p.setPen(QPen(QColor(255, 255, 255, 54), 1))
                p.setBrush(g)
                p.drawRoundedRect(sr, 6, 6)
            elif i == self._hover_idx:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 12))
                p.drawRoundedRect(sr, 6, 6)

            p.setFont(_font(8.3, QFont.DemiBold if selected else QFont.Normal, UI))
            p.setPen(QColor("#ffffff" if selected else MUTED))
            p.drawText(sr, Qt.AlignCenter, label_text)


class PillToggle(QAbstractButton):
    """Compact macOS on/off switch for showing/hiding the Farol desktop pet."""

    def __init__(self, on: bool = True):
        super().__init__()
        self._on = bool(on)
        self.setFixedSize(36, 20)
        self.setCursor(Qt.PointingHandCursor)

    def set_on(self, on: bool):
        self._on = bool(on)
        self.update()

    def is_on(self) -> bool:
        return self._on

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ONLINE) if self._on else QColor(255, 255, 255, 38))
        p.drawRoundedRect(r, 9, 9)
        knob_x = r.right() - 9 if self._on else r.left() + 9
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(knob_x, r.center().y()), 7.2, 7.2)


class FarolControlDeck(QWidget):
    """Essential Farol controls: robot size (Compacto/Normal/Grande) + visibility + PT-PT voice & rate."""
    voice_changed = Signal(str, str)

    SIZE_MAP = [("Compacto", 0), ("Normal", 2), ("Grande", 4)]
    VOICES = [("Duarte", "pt-PT-DuarteNeural"), ("Raquel", "pt-PT-RaquelNeural")]
    RATES = [("Calma", "+0%"), ("Natural", "+10%"), ("Rápida", "+15%")]

    def __init__(self, pet):
        super().__init__()
        self.pet = pet
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(8)

        r1 = QHBoxLayout()
        r1.setSpacing(8)
        lbl_r = QLabel("Robô")
        lbl_r.setFont(_font(8.5, QFont.Medium, UI))
        lbl_r.setStyleSheet(f"color: {MUTED}; background: transparent;")
        lbl_r.setFixedWidth(44)
        r1.addWidget(lbl_r)

        cur_step = self._nearest_step(pet.size_step())
        self.seg_size = SegmentedControl(self.SIZE_MAP, cur_step)
        self.seg_size.changed.connect(self._on_size)
        r1.addWidget(self.seg_size, 1)

        self.sw_pet = PillToggle(pet.is_on())
        self.sw_pet.setToolTip("Mostrar ou ocultar o robô Farol no ecrã")
        self.sw_pet.clicked.connect(self._on_toggle_pet)
        r1.addWidget(self.sw_pet)
        lay.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(8)
        lbl_v = QLabel("Voz")
        lbl_v.setFont(_font(8.5, QFont.Medium, UI))
        lbl_v.setStyleSheet(f"color: {MUTED}; background: transparent;")
        lbl_v.setFixedWidth(44)
        r2.addWidget(lbl_v)

        self.seg_voice = SegmentedControl(self.VOICES, "pt-PT-DuarteNeural")
        self.seg_voice.changed.connect(self._on_voice)
        r2.addWidget(self.seg_voice, 1)
        lay.addLayout(r2)

        r3 = QHBoxLayout()
        r3.setSpacing(8)
        lbl_t = QLabel("Ritmo")
        lbl_t.setFont(_font(8.5, QFont.Medium, UI))
        lbl_t.setStyleSheet(f"color: {MUTED}; background: transparent;")
        lbl_t.setFixedWidth(44)
        r3.addWidget(lbl_t)

        self.seg_rate = SegmentedControl(self.RATES, "+10%")
        self.seg_rate.changed.connect(self._on_rate)
        r3.addWidget(self.seg_rate, 1)
        lay.addLayout(r3)

        self.status_lbl = QLabel("Duarte · Natural (+10%)")
        self.status_lbl.setFont(_font(7.8, QFont.Normal, MONO))
        self.status_lbl.setStyleSheet(f"color: {FAINT}; background: transparent;")
        lay.addWidget(self.status_lbl)

    @staticmethod
    def _nearest_step(step: int) -> int:
        if step <= 1:
            return 0
        if step <= 3:
            return 2
        return 4

    def _on_size(self, step: int):
        self.pet.set_size(int(step))

    def _on_toggle_pet(self):
        nxt = not self.pet.is_on()
        self.pet.set_on(nxt)
        self.sw_pet.set_on(nxt)

    def _on_voice(self, voice_id: str):
        self._refresh_status(voice_id, self.seg_rate.value())
        self.voice_changed.emit(str(voice_id), str(self.seg_rate.value()))

    def _on_rate(self, rate_id: str):
        self._refresh_status(self.seg_voice.value(), rate_id)
        self.voice_changed.emit(str(self.seg_voice.value()), str(rate_id))

    def sync_voice(self, info: dict | None):
        if not info:
            return
        v = info.get("voice")
        r = info.get("rate")
        if v in ("pt-PT-DuarteNeural", "pt-PT-RaquelNeural"):
            self.seg_voice.set_value(v, emit=False)
        if r in ("+0%", "+10%", "+15%"):
            self.seg_rate.set_value(r, emit=False)
        self._refresh_status(self.seg_voice.value(), self.seg_rate.value(), info.get("engine"))

    def _refresh_status(self, voice_id: str, rate_id: str, engine: str | None = None):
        v_name = "Raquel" if "Raquel" in str(voice_id) else "Duarte"
        r_name = {"+0%": "Calma", "+10%": "Natural", "+15%": "Rápida"}.get(str(rate_id), str(rate_id))
        eng = f" · {engine}" if engine else ""
        self.status_lbl.setText(f"{v_name} · {r_name} ({rate_id}){eng}")
