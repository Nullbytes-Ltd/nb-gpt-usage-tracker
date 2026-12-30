"""A lightweight, native floating usage meter. All artwork is drawn with Qt."""

from datetime import datetime
import sys
import math
from summary import countdown
from PySide6.QtCore import Qt, QPoint, QRectF, QPointF, QSettings, QTimer
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QLinearGradient,
    QFont,
    QPen,
    QIcon,
    QPixmap,
    QPolygonF,
    QGuiApplication,
)
from PySide6.QtWidgets import QWidget, QPushButton, QToolTip

ink = "#201832"
cream = "#fff0ce"
gold = "#ffb555"
mint = "#67efd2"
white = "#fcf8ff"
muted = "#b5b4d7"


def pill(p, x, y, w, h, r, c):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(c) if isinstance(c, str) else c)
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def dot(p, x, y, r, c):
    pill(p, x - r, y - r, 2 * r, 2 * r, r, c)


def line(p, a, b, width, c):
    p.setPen(QPen(QColor(c), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawLine(QPointF(*a), QPointF(*b))


def shape(p, points, color):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))


def spark(p, x, y, r, c):
    shape(
        p,
        [
            (x, y - r),
            (x + 0.25 * r, y - 0.25 * r),
            (x + r, y),
            (x + 0.25 * r, y + 0.25 * r),
            (x, y + r),
            (x - 0.25 * r, y + 0.25 * r),
            (x - r, y),
            (x - 0.25 * r, y - 0.25 * r),
        ],
        c,
    )


def cat(p, blink=False, small=False):
    # A tabby with a little brass token and a graduated measuring tape.
    p.save()
    if not small:
        pill(p, 19, 58, 62, 43, 20, "#ed8042")
        pill(p, 30, 61, 40, 37, 17, cream)
    for flip in range(2):
        p.save()
        if flip:
            p.translate(100, 0)
            p.scale(-1, 1)
        shape(p, [(9, 39), (10, 6), (13, 3), (40, 19)], gold)
        shape(p, [(15, 30), (15, 12), (30, 22)], "#f5776a")
        p.restore()
    pill(p, 6, 15, 88, 61, 29, gold)
    for x, h in [(40, 8), (48, 12), (56, 8)]:
        pill(p, x, 15, 5, h, 2.5, "#e47838")
    pill(p, 9, 47, 82, 29, 15, cream)
    dot(p, 50, 54, 13, cream)
    for x in (29, 71):
        if blink:
            line(p, (x - 6, 43), (x + 6, 43), 3, ink)
        else:
            pill(p, x - 6, 33, 12, 17, 6, ink)
            dot(p, x - 1.6, 37, 2.3, "white")
        if not small:
            pill(p, x - 6, 52, 12, 5, 2.5, "#ff9b83")
    shape(p, [(45, 49), (55, 49), (50, 55)], ink)
    for s in (-1, 1):
        a = QPainterPath(QPointF(50, 54))
        a.cubicTo(50 + s * 2, 60, 50 + s * 8, 60, 50 + s * 10, 55)
        p.setPen(QPen(QColor(ink), 2.3, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawPath(a)
        if not small:
            for j in (0, 1):
                line(
                    p, (50 + s * 35, 52 + j * 6), (50 + s * 48, 50 + j * 10), 1.7, cream
                )
    if small:
        pill(p, 14, 68, 72, 12, 5, mint)
        for x in range(24, 80, 13):
            line(p, (x, 68), (x, 73), 3, ink)
    else:
        pill(p, 4, 81, 92, 17, 4, "#289795")
        pill(p, 4, 79, 92, 16, 4, mint)
        for x in range(9, 94, 5):
            line(p, (x, 80), (x, 87 if x % 10 == 9 else 84), 1.2, "#20425a")
        for x in (19, 81):
            pill(p, x - 9, 72, 18, 14, 7, cream)
            for i in (-3, 3):
                line(p, (x + i, 82), (x + i, 85), 1.2, "#ec9046")
        dot(p, 50, 81, 15, "#af5a31")
        dot(p, 50, 79, 14, "#ffe68b")
        dot(p, 50, 79, 11, "#ffad32")
        spark(p, 50, 79, 8, "#fff6b8")
    p.restore()


def cat_image(color, size):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.scale(size / 128, size / 128)
    p.setRenderHint(QPainter.Antialiasing)
    pill(p, 0, 0, 128, 128, 34, color)
    p.translate(-1, 8)
    p.scale(1.3, 1.35)
    cat(p, small=True)
    p.end()
    return pix


def icon(color):
    result = QIcon()
    for size in (16, 18, 22, 32, 36, 44, 64, 128, 256):
        result.addPixmap(cat_image(color, size))
    return result


def text(p, x, y, width, s, size=12, color=white, bold=False, right=False):
    f = QFont("Segoe UI" if sys.platform == "win32" else "Helvetica Neue")
    f.setPixelSize(size)
    f.setWeight(QFont.Bold if bold else QFont.Medium)
    p.setFont(f)
    p.setPen(QColor(color))
    align = Qt.AlignRight if right else Qt.AlignLeft
    p.drawText(
        QRectF(x, y, width, size + 9),
        align | Qt.AlignVCenter,
        p.fontMetrics().elidedText(s, Qt.ElideRight, width),
    )


def short(n):
    if n is None:
        return "—"
    for k, letter in [(1e9, "B"), (1e6, "M"), (1e3, "K")]:
        if n >= k:
            return f"{n / k:.2f}" + letter
    return str(n)


def usd(n):
    if n is None:
        return "—"
    if 0 < n < 1000000:
        return "<$0.001"
    return f"${n / 1e9:,.3f}" if n < 1e9 else f"${n / 1e9:,.2f}"


class RefreshButton(QPushButton):
    angle = 0

    def paintEvent(self, event):
        if self.isEnabled():
            return super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(mint), 2.4, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(8, 8, 16, 16), -self.angle * 16, 250 * 16)
        p.end()


class Meter(QWidget):
    def __init__(self, open_dashboard, refresh, configure):
        # A normal Mac window follows ordinary stacking when unpinned.
        kind = Qt.Window if sys.platform == "darwin" else Qt.Tool
        super().__init__(None, kind | Qt.FramelessWindowHint)
        if sys.platform == "darwin":
            self.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowTitle("Token Cat")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setFixedSize(364, 418)
        self.settings = QSettings("Nullbytes", "TokenCat")
        self.data = None
        self.reason = "Connecting"
        self.tick = 0
        self.delta = None
        self.drag = None
        self.pin = self.button(
            "◇", 276, 10, 32, self.toggle_pin, "Keep above other windows"
        )
        self.button(
            "×", 309, 10, 32, self.hide, "Hide widget · reopen from the cat icon"
        )
        self.button("Dashboard  ↗", 21, 369, 121, open_dashboard, "Open tracker")
        self.refresh_button = self.button("↻", 274, 369, 32, refresh, "Refresh now")
        self.button("•••", 310, 369, 32, configure, "Connection and demo settings")
        self.set_pin(self.settings.value("pinned", False, type=bool))
        screen = QGuiApplication.primaryScreen().availableGeometry()
        pos = self.settings.value("position", screen.topRight() - QPoint(385, -35))
        if not any(
            s.availableGeometry().contains(pos)
            and s.availableGeometry().contains(pos + self.rect().bottomRight())
            for s in QGuiApplication.screens()
        ):
            pos = screen.center() - self.rect().center()
        self.move(pos)
        self.animation = QTimer(self)
        self.animation.timeout.connect(self.animate)
        self.animation.start(160)

    def button(self, name, x, y, w, action, hint):
        btn = (RefreshButton if name == "↻" else QPushButton)(name, self)
        btn.setGeometry(x, y, w, 32)
        btn.setToolTip(hint)
        btn.setAccessibleName(hint)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(
            "QPushButton {border:none;border-radius:10px;background:rgba(167,152,255,28);color:#e4dcff;font-size:"
            + ("13px" if w > 40 else "17px")
            + ";font-weight:600} QPushButton:hover {background:#6850ce;color:white}"
        )
        btn.clicked.connect(action)
        return btn

    def set_refreshing(self, active):
        self.refresh_button.setEnabled(not active)
        detail = "Refreshing…" if active else "Refresh now"
        if self.data and not active:
            if self.data.get("issues"):
                detail += " · Check " + ", ".join(self.data["issues"])
            if self.data.get("last_success"):
                last = datetime.fromisoformat(self.data["last_success"]).astimezone()
                detail += last.strftime(" · Last successful refresh %d %b %H:%M:%S")
        self.refresh_button.setToolTip(detail)
        self.update()

    def toggle_pin(self):
        self.set_pin(not self.pinned)
        self.settings.setValue("pinned", self.pinned)
        self.show()
        self.raise_()

    def set_pin(self, value):
        self.pinned = value
        self.setWindowFlag(Qt.WindowStaysOnTopHint, value)
        self.pin.setText("◆" if value else "◇")
        self.pin.setToolTip("Unpin" if value else "Keep above other windows")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.move(event.globalPosition().toPoint() - self.drag)
            return
        if not self.data:
            return
        x, y = event.position().toTuple()
        msg = ""
        if 160 <= y < 234 and 23 <= x < 341:
            i = min(29, int((x - 23) / 10.6))
            n = self.data["bars"][i]
            msg = (
                f"{29 - i} min ago · {n:,} measured tokens"
                if n
                else "No tokens recorded this minute"
            )
        elif 241 <= y < 302:
            msg = f"Estimated from {self.data['priced']} of {self.data['records']} records. Usage resets at {self.data.get('zone', 'local')} midnight. Reported charges use UTC days."
        elif 302 <= y < 366 and self.data["allowance"]:
            a = self.data["allowance"]
            msg = (
                f"{a['used_percent']:g}% used · Observed "
                + datetime.fromisoformat(a["observed"])
                .astimezone()
                .strftime("%d %b %H:%M")
                + " · Resets "
                + datetime.fromisoformat(a["reset"])
                .astimezone()
                .strftime("%d %b %H:%M")
                + " local"
            )
            f = self.data.get("forecast")
            if f and f["reset"] == a["reset"]:
                if f["daily_target"] is not None:
                    msg += f" · Target {f['daily_target']:.1f} pts/day"
                if f["exhaustion"]:
                    msg += " · Projected to run out " + datetime.fromisoformat(
                        f["exhaustion"]
                    ).astimezone().strftime("%d %b %H:%M")
                msg += " · " + f["confidence"] + " confidence"
        elif y < 155 and self.data["tokens"] is not None:
            msg = f"{self.data['tokens']:,} measured tokens since {self.data.get('zone', 'local')} midnight"
        if msg:
            QToolTip.showText(event.globalPosition().toPoint(), msg, self)
        else:
            QToolTip.hideText()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.settings.setValue("position", self.pos())

    def animate(self):
        if self.isVisible():
            self.tick += 1
            if not self.refresh_button.isEnabled():
                self.refresh_button.angle = self.tick * 48
                self.refresh_button.update()
            if self.delta and self.tick >= self.delta[1]:
                self.delta = None
            self.update(0, 40, 364, 118)
            if self.tick % 6 == 0:
                self.update(16, 302, 332, 64)

    def render_data(self, data, reason=""):
        if (
            data
            and self.data
            and data["demo"] == self.data["demo"]
            and data["day"] == self.data["day"]
        ):
            diff = (data["tokens"] or 0) - (self.data["tokens"] or 0)
            if diff > 0:
                self.delta = (diff, self.tick + 25)
        else:
            self.delta = None
        self.data = data
        self.reason = reason
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        sky = QLinearGradient(0, 0, 80, 280)
        sky.setColorAt(0, QColor("#382766"))
        sky.setColorAt(0.62, QColor("#201d41"))
        sky.setColorAt(1, QColor("#131629"))
        pill(p, 1, 1, 362, 416, 24, "#675790")
        pill(p, 2, 2, 360, 414, 23, sky)
        d = self.data
        live = bool(d)
        demo = live and d["demo"]
        warning = live and (d["alerts"] or d["collector"].startswith("Retry"))
        color = gold if demo or warning else mint if live else muted
        dot(p, 26, 26, 6, "#54497d")
        dot(p, 26, 26, 3.5, color)
        text(
            p,
            39,
            14,
            221,
            "TOKEN CAT   /   "
            + (
                "DEMO"
                if demo
                else "CHECK"
                if warning
                else "LIVE"
                if live
                else "OFFLINE"
            ),
            12,
            color,
            True,
        )
        text(
            p,
            23,
            53,
            190,
            "Today · this device" if d and d["device"] else "Measured today · local",
            13,
            muted,
        )
        text(p, 21, 72, 195, short(d["tokens"]) if d else "—", 39, white, True)
        text(
            p,
            24,
            124,
            187,
            ("+" + short(self.delta[0]) + " tokens")
            if self.delta
            else (
                f"{d['runs']} {'run' if d['runs'] == 1 else 'runs'}  ·  {short(d['cached'])} cached"
                if d
                else self.reason
            ),
            12,
            mint if self.delta else muted,
        )
        for i, (x, y, r) in enumerate(
            [
                (212, 68, 5),
                (248, 47, 3),
                (329, 85, 5),
                (314, 49, 6),
                (216, 120, 3),
                (195, 96, 2),
                (337, 126, 3),
                (233, 94, 2),
            ]
        ):
            spark(
                p,
                x,
                y,
                r * (0.82 + 0.2 * math.sin(self.tick * 0.4 + i)),
                gold if i % 2 else "#cdbaff",
            )
        p.save()
        p.translate(222, 47 + 1.6 * math.sin(self.tick * 0.23))
        p.scale(1.05, 1.05)
        cat(p, blink=self.tick % 30 == 20)
        p.restore()
        pill(p, 16, 155, 332, 83, 15, "#17182f")
        text(p, 27, 161, 182, "Last 30 minutes", 12, muted)
        bars = d["bars"] if d else [0] * 30
        peak = max(bars) or 1
        text(
            p,
            207,
            161,
            128,
            short(sum(bars)) + " tokens" if sum(bars) else "No samples",
            12,
            mint,
            True,
            True,
        )
        for j, n in enumerate(bars):
            h = max(4, 40 * n / peak) if n else 3
            pill(
                p,
                24 + j * 10.6,
                226 - h,
                7.2,
                h,
                3.3,
                (mint if j >= 25 else "#a58aff") if n else "#393954",
            )
        for i, (name, key) in enumerate(
            [("API equivalent · est.", "cost"), ("API cost · UTC day", "actual")]
        ):
            x = 23 + i * 171
            text(p, x, 244, 154, name, 12, muted)
            text(p, x, 263, 154, usd(d[key]) if d else "—", 21, white, True)
        line(p, (178, 251), (178, 286), 1, "#34334b")
        line(p, (23, 300), (340, 300), 1, "#34334b")
        a = d["allowance"] if d else None
        text(
            p,
            23,
            307,
            211,
            "Account · " + a["window"] if a else "Codex allowance",
            13,
            white,
            True,
        )
        text(
            p,
            231,
            307,
            109,
            f"{d['remaining']:g}% left" if a else "Unavailable",
            12,
            mint if a else muted,
            True,
            True,
        )
        if a:
            left = countdown(a["reset"])
            text(
                p,
                23,
                346,
                317,
                ("Resets in " + left if left != "Awaiting refresh" else left)
                if not demo
                else "Demo allowance",
                11,
                muted,
            )
        pill(p, 23, 334, 317, 8, 4, "#30304c")
        if a and d["remaining"] > 0:
            pill(
                p,
                23,
                334,
                317 * d["remaining"] / 100,
                8,
                4,
                mint if a["used_percent"] < 80 else gold,
            )
        text(
            p,
            150,
            374,
            119,
            "Refreshing…"
            if not self.refresh_button.isEnabled()
            else "Check sources"
            if live and d.get("issues")
            else d.get("read_time", d["stamp"].split("·")[-1].strip())
            if live
            else "Offline",
            12,
            gold if live and d.get("issues") else muted,
            False,
            True,
        )
        p.end()
