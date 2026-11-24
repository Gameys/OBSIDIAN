"""Generate the app icon (.ico/.png) and the notification chime (.wav).

Run once (build.ps1 does this automatically):  python tools/make_assets.py
"""
from __future__ import annotations

import math
import struct
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "obsidian" / "assets"


def make_icon() -> None:
    from PIL import Image
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841
    size = 512
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    # rounded tile
    tile = QPainterPath()
    tile.addRoundedRect(QRectF(16, 16, size - 32, size - 32), 112, 112)
    bg = QLinearGradient(0, 0, 0, size)
    bg.setColorAt(0, QColor("#1A1D24"))
    bg.setColorAt(1, QColor("#08090B"))
    p.fillPath(tile, bg)
    p.setPen(QPen(QColor("#2C313C"), 6))
    p.drawPath(tile)

    # obsidian shard (matches the "logo" line icon)
    def pt(x, y):
        return QPointF(16 + (x / 24) * (size - 32), 16 + (y / 24) * (size - 32))

    outline = [pt(12, 3.4), pt(18.8, 9.2), pt(15.9, 20.6), pt(8.1, 20.6), pt(5.2, 9.2)]
    shard = QPainterPath(outline[0])
    for q in outline[1:]:
        shard.lineTo(q)
    shard.closeSubpath()
    fill = QLinearGradient(pt(6, 4), pt(18, 21))
    fill.setColorAt(0, QColor("#E7ECF3"))
    fill.setColorAt(0.45, QColor("#9DB0CC"))
    fill.setColorAt(1, QColor("#3E4C63"))
    p.fillPath(shard, fill)
    facet = QPainterPath(pt(12, 3.4))
    facet.lineTo(pt(9.7, 9.6))
    facet.lineTo(pt(12, 20.6))
    facet.lineTo(pt(14.3, 9.6))
    facet.closeSubpath()
    p.fillPath(facet, QColor(255, 255, 255, 60))
    p.setPen(QPen(QColor(10, 12, 16, 150), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawLine(pt(5.2, 9.2), pt(18.8, 9.2))
    p.drawLine(pt(9.7, 9.6), pt(12, 20.6))
    p.drawLine(pt(14.3, 9.6), pt(12, 20.6))
    p.setPen(QPen(QColor(255, 255, 255, 90), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(shard)
    p.end()

    png = ASSETS / "obsidian.png"
    img.save(str(png))
    Image.open(png).save(ASSETS / "obsidian.ico",
                         sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icon written")


def make_chime() -> None:
    rate = 44100
    seconds = 1.4
    frames = bytearray()
    notes = [(0.0, 880.0), (0.16, 1318.5)]  # A5 then E6 — soft, two-tone
    for i in range(int(rate * seconds)):
        t = i / rate
        sample = 0.0
        for start, freq in notes:
            if t >= start:
                dt = t - start
                env = math.exp(-dt * 4.2) * min(1.0, dt * 200)
                sample += env * (math.sin(2 * math.pi * freq * dt) + 0.18 * math.sin(4 * math.pi * freq * dt))
        frames += struct.pack("<h", int(max(-1.0, min(1.0, sample * 0.28)) * 32767))
    with wave.open(str(ASSETS / "chime.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    print("chime written")


if __name__ == "__main__":
    make_icon()
    make_chime()
