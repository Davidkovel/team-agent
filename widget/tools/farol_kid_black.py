"""Make the black (AMG «night») sheets of the KID's Farol, once: assets/farol-kid/<sheet>-black.webp.

7 Dec, Marco: the Farol the AMG KID drew (ChatGPT, «Experimentar o Farol.html») moves far better, so the widget uses his
sprite sheets (256 px tiles, 8 a row). They come in silver chrome; this turns them into the black chrome Marco chose on
17 Nov with the same curve as tools/farol_black.py. Blue (the irises, the eyes' light) keeps its colour. The portal strips
(back, front) are light, not chrome: they are used as they are.

    python widget/tools/farol_kid_black.py
"""
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage

KID = Path(__file__).resolve().parent.parent / "team_widget" / "assets" / "farol-kid"


def _array(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(img.height(), img.bytesPerLine() // 4, 4)
    return a[:, :img.width()].astype(np.float32) / 255.0


def blacken(sheet: str):
    src = _array(QImage(str(KID / f"{sheet}.webp")))
    h, w = src.shape[:2]
    rgb, alpha = src[..., :3], src[..., 3:]
    L = (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2])[..., None]
    t = np.clip((L - 0.70) / 0.30, 0, 1)
    v = 0.030 + 0.42 * L ** 2.4 + 0.62 * t * t * (3 - 2 * t)
    black = np.clip(v * np.array([0.93, 0.97, 1.06]), 0, 1)
    mx, mn = rgb.max(-1), rgb.min(-1)
    blue = ((mx - mn) / (mx + 1e-4) > 0.30) & (rgb[..., 2] - rgb[..., 0] > 0.08)
    out = np.where(blue[..., None], rgb, black)
    px = (np.concatenate([out, alpha], axis=2) * 255 + 0.5).astype(np.uint8)
    QImage(px.tobytes(), w, h, w * 4, QImage.Format_RGBA8888).copy().save(str(KID / f"{sheet}-black.webp"), "webp", 92)


if __name__ == "__main__":
    for sheet in ("look", "right", "left", "work"):
        blacken(sheet)
        print("ok", sheet)
