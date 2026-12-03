"""The mini window: the cave of Empresa AMG in a small window of its own, over everything else on the screen, like YouTube's
mini player (Marco, 9 Oct: «uma janelinha do tamanho de uma janela de terminal, para estar sempre atualizado, sem ter o
Hub enorme aberto»).

The Hub page asks for it (the cave's «Mini janela», crew.js openMini → amg.openMini over QWebChannel) with the address of
the page in its mini mode (?mini=1): only the cave and a line of who is working on what. It is an ordinary window, so it
can be moved, resized and snapped like a terminal, and it stays on top. Its place and size are kept for next time.
Closing it unloads the page, so the cave stops drawing.
"""
from pathlib import Path

from PySide6.QtCore import QRect, QSettings, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QRegion
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

ICON = Path(__file__).resolve().parents[1] / "assets" / "app.ico"
SIZE = (560, 400)   # the first time: the size of a small terminal, in the bottom right corner


class _SphereGrip(QWidget):
    """Native drag target over the sphere; no event filter on other apps."""
    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner
        self._offset = None
        self._moved = False
        self.setCursor(Qt.OpenHandCursor)
        self.setFocusPolicy(Qt.NoFocus)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self._owner.close()
            event.accept()
            return
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        self._offset = event.globalPosition().toPoint() - self._owner.frameGeometry().topLeft()
        self._moved = False
        self.setCursor(Qt.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event):
        if self._offset is None or not (event.buttons() & Qt.LeftButton):
            return super().mouseMoveEvent(event)
        point = event.globalPosition().toPoint() - self._offset
        if point != self._owner.pos():
            self._moved = True
            self._owner.move(point)
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._moved:
            self._owner._remember_sphere_position()
        self._moved = False
        self._offset = None
        self.setCursor(Qt.OpenHandCursor)
        event.accept()


class MiniWindow(QWidget):
    """`key` keeps each small window's own place and size: «mini» is the cave, «mensagens» the Messages app (3 Nov)."""

    def __init__(self, key="mini", title="Empresa AMG · ao vivo", size=SIZE, minimum=(320, 220), *, top_right=False, floating_sphere=False):
        flags = Qt.Window | Qt.WindowStaysOnTopHint
        if floating_sphere:
            flags |= Qt.FramelessWindowHint
        super().__init__(None, flags)
        self._floating_sphere = floating_sphere
        self._sphere_grip = None
        if floating_sphere:
            self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._key = key
        self.setWindowTitle(title)
        if ICON.exists():
            self.setWindowIcon(QIcon(str(ICON)))
        self.setMinimumSize(*minimum)
        if not floating_sphere:
            self.setStyleSheet("background:#030407;")
        self.view = QWebEngineView(self)
        self.view.page().setBackgroundColor(QColor(0,0,0,0) if floating_sphere else QColor("#030407"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        self._settings = QSettings("AgenteAMG", "widget")
        if floating_sphere:
            self._sphere_grip = _SphereGrip(self)
        saved = self._settings.value(f"{key}/geometry")
        if saved is None or not self.restoreGeometry(saved):
            screen = QGuiApplication.primaryScreen().availableGeometry()
            y = screen.top() + 16 if top_right else screen.bottom() - size[1] - 24
            self.setGeometry(screen.right() - size[0] - 24, y, *size)

    def open(self, url: str):
        self.view.load(QUrl(url))
        self.show()
        self.raise_()
        if not self._floating_sphere:
            self.activateWindow()
        elif not self._settings.value(f"{self._key}/manual", False, type=bool):
            QTimer.singleShot(90, self._position_sphere_in_corner)

    def _position_sphere_in_corner(self):
        if not self.isVisible() or self._settings.value(f"{self._key}/manual", False, type=bool):
            return
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        work = screen.availableGeometry()
        self.move(work.right() - self.width() - 24, work.top() + 16)

    def _remember_sphere_position(self):
        self._settings.setValue(f"{self._key}/manual", True)
        self._settings.setValue(f"{self._key}/geometry", self.saveGeometry())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        grip = self._sphere_grip
        if grip is not None:
            diameter = max(30, round(min(self.width() / 216, self.height() / 174) * 63))
            grip.setGeometry(round(self.width() * .5 - diameter / 2),
                             round(self.height() * 85 / 174 - diameter / 2), diameter, diameter)
            grip.setMask(QRegion(QRect(0, 0, diameter, diameter), QRegion.Ellipse))
            grip.raise_()

    def closeEvent(self, e):
        self._settings.setValue(f"{self._key}/geometry", self.saveGeometry())
        self.view.setUrl(QUrl("about:blank"))   # nothing drawing while it is closed
        super().closeEvent(e)
