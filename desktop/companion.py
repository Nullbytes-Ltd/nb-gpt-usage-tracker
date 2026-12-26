"""Windows system tray and macOS menu bar companion."""

import json, os, sys
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import (
    QIcon,
    QColor,
    QPainter,
    QPen,
    QPixmap,
    QDesktopServices,
    QCursor,
    QAction,
)
from PySide6.QtWidgets import (
    QApplication,
    QSystemTrayIcon,
    QMenu,
    QDialog,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QCheckBox,
    QMessageBox,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from summary import origin, summary


def icon(color):
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(2, 2, 60, 60, 16, 16)
    p.setPen(QPen(QColor("white"), 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    points = [(11, 33), (21, 33), (27, 16), (37, 48), (43, 30), (53, 30)]
    for a, b in zip(points, points[1:]):
        p.drawLine(*a, *b)
    p.end()
    return QIcon(pix)


class Tracker:
    def __init__(self):
        self.base = origin(os.getenv("TRACKER_URL", "http://127.0.0.1:8000"))
        self.key = os.getenv("TRACKER_TOKEN", "")
        self.demo = False
        self.reply = None
        self.previous = set()
        self.net = QNetworkAccessManager()
        self.tray = QSystemTrayIcon()
        self.menu = QMenu()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activate)
        self.status = self.label()
        self.menu.addSeparator()
        self.metrics = [self.label() for _ in range(6)]
        self.menu.addSeparator()
        self.notices = [self.label() for _ in range(7)]
        self.menu.addSeparator()
        self.menu.addAction(
            "Open dashboard", lambda: QDesktopServices.openUrl(QUrl(self.base))
        )
        self.menu.addAction("Refresh now", self.refresh)
        self.menu.addAction("Connection…", self.configure)
        quit_action = self.menu.addAction("Quit nb-gpt", QApplication.quit)
        quit_action.setMenuRole(QAction.NoRole)
        self.dialog = QDialog()
        self.dialog.setWindowTitle("nb-gpt · Connection")
        self.dialog.setMinimumWidth(390)
        layout = QVBoxLayout(self.dialog)
        layout.setContentsMargins(25, 24, 25, 24)
        layout.setSpacing(12)
        title = QLabel("Usage tracker")
        title.setStyleSheet("font-size:22px;font-weight:650")
        layout.addWidget(title)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        layout.addWidget(QLabel("Tracker address"))
        self.url = QLineEdit(self.base)
        layout.addWidget(self.url)
        layout.addWidget(QLabel("Tracker token · kept in memory until quit"))
        self.token = QLineEdit(self.key)
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setPlaceholderText("Leave blank for an open local server")
        layout.addWidget(self.token)
        self.demoBox = QCheckBox("View synthetic demo from this tracker")
        layout.addWidget(self.demoBox)
        buttons = QHBoxLayout()
        for name, action in [
            ("Quit", QApplication.quit),
            ("Close", self.dialog.hide),
            ("Connect", self.connect),
        ]:
            btn = QPushButton(name)
            btn.clicked.connect(action)
            btn.setAutoDefault(False)
            buttons.addWidget(btn)
        btn.setDefault(True)
        btn.setStyleSheet(
            "background:#6954ed;color:white;padding:7px 15px;border-radius:6px"
        )
        layout.addLayout(buttons)
        self.url.textChanged.connect(self.token.clear)
        self.offline("Connecting…")
        self.tray.show()
        self.timer = QTimer()
        self.timer.timeout.connect(self.refresh)
        self.timer.start(60000)
        self.first = True
        self.submitted = False
        self.refresh()

    def label(self):
        item = self.menu.addAction("…")
        item.setEnabled(False)
        return item

    def activate(self, reason):
        if sys.platform == "win32" and reason == QSystemTrayIcon.Trigger:
            self.menu.popup(QCursor.pos())

    def configure(self):
        self.url.setText(self.base)
        self.token.setText(self.key)
        self.demoBox.setChecked(self.demo)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def connect(self):
        try:
            base = origin(self.url.text().strip())
            key = self.token.text().strip()
            if any(ord(c) < 33 or ord(c) > 126 for c in key):
                raise ValueError("Check your tracker token.")
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        if self.reply is not None:
            old, self.reply = self.reply, None
            old.abort()
        self.base, self.key, self.demo = base, key, self.demoBox.isChecked()
        self.previous.clear()
        self.submitted = True
        self.offline("Connecting…")
        self.refresh()

    def offline(self, text):
        self.status.setText("nb-gpt · " + text)
        self.message.setText(text)
        self.tray.setToolTip("nb-gpt · " + text)
        self.tray.setIcon(icon("#677389"))
        for item in self.metrics + self.notices:
            item.setVisible(False)

    def refresh(self):
        if self.reply is not None:
            return
        req = QNetworkRequest(
            QUrl(
                self.base + "/api/dashboard" + ("?demo_mode=true" if self.demo else "")
            )
        )
        req.setAttribute(
            QNetworkRequest.RedirectPolicyAttribute,
            QNetworkRequest.ManualRedirectPolicy,
        )
        req.setTransferTimeout(10000)
        if self.key:
            req.setRawHeader(b"Authorization", ("Bearer " + self.key).encode())
        reply = self.net.get(req)
        self.reply = reply
        reply.finished.connect(lambda: self.finish(reply))

    def finish(self, reply):
        reply.deleteLater()
        if self.reply is not reply:
            return
        self.reply = None
        code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        try:
            if code != 200:
                raise ValueError()
            data = summary(json.loads(bytes(reply.readAll())))
            if data["demo"] is not self.demo:
                raise ValueError()
            self.display(data)
            if self.submitted:
                self.dialog.hide()
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            self.offline(
                "Tracker token required or rejected"
                if code in (401, 403)
                else "Invalid tracker response"
                if code
                else "Offline · start the tracker or check its address"
            )
            if self.first:
                self.configure()
        self.first = False
        self.submitted = False

    def display(self, data):
        alerts = data["alerts"]
        prefix = "DEMO · " if self.demo else ""
        title = prefix + "Today · " + data["stamp"]
        self.status.setText(title)
        self.message.setText("Connected · " + self.base)
        self.tray.setIcon(icon("#d97706" if alerts else "#6954ed"))
        self.tray.setToolTip(
            prefix
            + "nb-gpt · "
            + data["values"][0][1]
            + " measured tokens · "
            + str(len(alerts))
            + " alerts"
        )
        lines = [k + "    " + v for k, v in data["values"]] + [data["coverage"]]
        notices = [f"{len(alerts)} budget alerts"] + [
            f"{agent} · {state}" for agent, state in alerts[:3]
        ]
        notices += data["windows"][:3] or ["No current limit snapshots"]
        for group, texts in [(self.metrics, lines), (self.notices, notices)]:
            for j, item in enumerate(group):
                item.setVisible(j < len(texts))
                if j < len(texts):
                    item.setText(" ".join(texts[j].split()).replace("&", "&&"))
        current = set(alerts)
        if current - self.previous and not self.demo and self.tray.supportsMessages():
            self.tray.showMessage(
                "nb-gpt · Budget alert",
                f"{len(current)} active alerts. Open the dashboard for details.",
            )
        self.previous = current


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("nb-gpt")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icon("#6954ed"))
    if "--smoke" in sys.argv:
        tracker = Tracker()
        tracker.timer.stop()
        tracker.tray.hide()
        sys.exit(0)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None, "nb-gpt", "System tray unavailable.")
        sys.exit(1)
    try:
        tracker = Tracker()
    except ValueError:
        QMessageBox.warning(
            None, "nb-gpt", "Invalid TRACKER_URL. Use HTTPS or localhost."
        )
        sys.exit(1)
    sys.exit(app.exec())
