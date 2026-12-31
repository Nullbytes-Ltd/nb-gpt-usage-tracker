"""Windows system tray and macOS menu bar companion."""

import json, os, sys, threading
import sqlite3
import backups
from backup_dialog import BackupCenter
from cost_panel import CostPanel
from pathlib import Path
from tempfile import NamedTemporaryFile
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import (
    QDesktopServices,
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
from summary import origin, summary, merge_events
from embedded import Local, data_dir
from login_item import login_item
from update_menu import UpdateMenu, acknowledge
from updates import VERSION
from sources import Sources, read_options, SharingSetup


from widget import Meter, icon


class Tracker:
    def __init__(self):
        self.local = None
        self.cost_window = None
        self.preference = data_dir() / "codex.enabled"
        self.source_file = data_dir() / "sources.json"
        if os.getenv("TRACKER_URL"):
            self.base = origin(os.environ["TRACKER_URL"])
            self.key = os.getenv("TRACKER_TOKEN", "")
        else:
            self.local = Local(
                data_dir(), self.read_preference(), read_options(self.source_file)
            )
            self.base, self.key = self.local.base, self.local.key
        QApplication.instance().aboutToQuit.connect(self.stop)
        self.demo = False
        self.reply = None
        self.cursor = None
        self.events = {}
        self.previous = set()
        self.last_notice = ""
        self.net = QNetworkAccessManager()
        self.tray = QSystemTrayIcon()
        self.menu = QMenu()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activate)
        self.status = self.label()
        self.menu.addSeparator()
        self.metrics = [self.label() for _ in range(6)]
        self.menu.addSeparator()
        self.notices = [self.label() for _ in range(10)]
        self.menu.addSeparator()
        self.widget = Meter(self.dashboard, self.manual_refresh, self.configure)
        self.follow = QTimer()
        self.follow.setSingleShot(True)
        self.follow.timeout.connect(self.refresh)
        self.visibility = self.menu.addAction("Show Token Cat", self.toggle_widget)
        self.pin_action = self.menu.addAction(
            "Keep above other windows", self.widget.toggle_pin
        )
        self.pin_action.setCheckable(True)
        self.login_action = self.menu.addAction("Start at login")
        self.login_action.setCheckable(True)
        self.login_action.setVisible(bool(getattr(sys, "frozen", False)))
        self.login_action.triggered.connect(self.change_login)
        self.menu.aboutToShow.connect(self.sync_menu)
        self.menu.addAction("Open dashboard", self.dashboard)
        self.backup_action = self.menu.addAction(
            "Backup && restore…", self.backup_center
        )
        self.backup_timer = QTimer()
        self.backup_timer.timeout.connect(self.auto_backup)
        self.backup_timer.start(3600000)
        self.backup_worker = None
        self.backup_error = False
        QTimer.singleShot(1000, self.auto_backup)
        self.refresh_action = self.menu.addAction("Refresh now", self.manual_refresh)
        self.menu.addAction("Connection…", self.configure)
        self.share_action = self.menu.addAction(
            "Sharing && sync…", lambda: self.choose_sharing(False)
        )
        self.cost_action = self.menu.addAction(
            "AWS Cost Control Panel…", self.cost_panel
        )
        self.source_action = self.menu.addAction(
            "Codex account && sources…", self.sources
        )
        if getattr(sys, "frozen", False) and "--smoke" not in sys.argv:
            self.updates = UpdateMenu(self.menu, data_dir())
        quit_action = self.menu.addAction("Quit Token Cat", QApplication.quit)
        quit_action.setMenuRole(QAction.NoRole)
        self.dialog = QDialog(self.widget if sys.platform == "darwin" else None)
        self.dialog.setWindowTitle("Token Cat · Connection")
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
        self.builtin = QCheckBox("Use built-in tracker on this computer")
        self.codex = QCheckBox("Read local Codex session logs every 5 seconds")
        layout.addWidget(self.builtin)
        layout.addWidget(self.codex)
        hint = QLabel(
            "Stores usage and limits locally. No prompts or replies are saved. Turning this off keeps past usage."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(QLabel("External tracker address"))
        self.url = QLineEdit()
        layout.addWidget(self.url)
        layout.addWidget(QLabel("Tracker token · kept in memory until quit"))
        self.token = QLineEdit()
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
        self.builtin.toggled.connect(self.url.setDisabled)
        self.builtin.toggled.connect(self.token.setDisabled)
        self.builtin.toggled.connect(self.codex.setEnabled)
        self.reset_options()
        self.offline("Connecting…")
        self.tray.show()
        self.timer = QTimer()
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)
        if "--smoke" not in sys.argv:
            self.widget.show()
        self.first = True
        self.submitted = False
        self.refresh()
        if (
            self.local
            and not self.preference.exists()
            and not os.getenv("NB_CODEX_SESSIONS")
            and "--smoke" not in sys.argv
        ):
            if not self.source_file.exists():
                QTimer.singleShot(0, lambda: self.choose_sharing(True))
            else:
                self.configure()

    def read_preference(self):
        if self.preference.exists():
            return self.preference.read_bytes() == b"yes"
        return bool(os.getenv("NB_CODEX_SESSIONS"))

    def stop(self):
        self.close_cost_panel()
        if self.local:
            self.local.close()
            self.local = None

    def dashboard(self):
        url = self.local.launch_url(self.demo) if self.local else self.base
        QDesktopServices.openUrl(QUrl(url))

    def change_login(self, enabled):
        try:
            self.login_action.setChecked(login_item(enabled))
        except OSError as exc:
            self.login_action.setChecked(not enabled)
            QMessageBox.warning(None, "Token Cat", str(exc))

    def auto_backup(self):
        if (
            not self.local
            or self.demo
            or (self.backup_worker and self.backup_worker.is_alive())
        ):
            return
        root = data_dir()
        keep = backups.policy(root)
        if not keep:
            self.backup_error = False
            return

        def run():
            try:
                backups.daily(root, keep)
                self.backup_error = False
            except (OSError, ValueError, RuntimeError, sqlite3.Error):
                self.backup_error = True

        self.backup_worker = threading.Thread(target=run, daemon=True)
        self.backup_worker.start()

    def cost_panel(self):
        if not self.local or self.demo:
            return
        # A modal dialog disables the whole tray widget, including dragging.
        if self.cost_window is None:
            self.cost_window = CostPanel(
                self.local, self.widget if sys.platform == "darwin" else None
            )
            self.cost_window.finished.connect(self.cost_panel_finished)
        panel = self.cost_window
        if panel.isMinimized():
            panel.showNormal()
        else:
            panel.show()
        panel.raise_()
        panel.activateWindow()

    def cost_panel_finished(self, _result):
        panel, self.cost_window = self.cost_window, None
        if panel is not None:
            panel.deleteLater()

    def close_cost_panel(self):
        if self.cost_window is not None:
            self.cost_window.retire()

    def backup_center(self):
        if self.local and not self.demo:
            try:
                BackupCenter(self, data_dir()).exec()
            except (OSError, ValueError, RuntimeError, sqlite3.Error):
                QMessageBox.warning(
                    None, "Token Cat", "Failed to check the local database."
                )

    def maintain(self, operation):
        # Hold the single-instance lock through snapshot and atomic replacement.
        self.close_cost_panel()
        previous = self.local
        self.timer.stop()
        self.follow.stop()
        if self.reply:
            reply, self.reply = self.reply, None
            reply.abort()
        try:
            previous.close(unlock=False)
            self.local = None
            try:
                operation()
            finally:
                previous.lock.unlock()
                self.reset_options()
                self.codex.setChecked(previous.codex)
                self.builtin.setChecked(True)
                self.connect()
                if not self.local:
                    raise RuntimeError("Could not reopen the ledger")
        finally:
            self.timer.start()

    def sync_menu(self):
        self.backup_action.setEnabled(self.local is not None and not self.demo)
        self.backup_action.setText(
            "Backup && restore…" + (" · Backup failed" if self.backup_error else "")
        )
        self.source_action.setEnabled(self.local is not None)
        self.share_action.setEnabled(self.local is not None)
        self.cost_action.setEnabled(self.local is not None and not self.demo)
        if getattr(sys, "frozen", False):
            try:
                self.login_action.setChecked(login_item())
            except OSError:
                self.login_action.setChecked(False)
        self.visibility.setText(
            "Hide Token Cat" if self.widget.isVisible() else "Show Token Cat"
        )
        self.pin_action.setChecked(self.widget.pinned)

    def toggle_widget(self):
        if self.widget.isVisible():
            self.widget.hide()
        else:
            self.widget.show()
            self.widget.raise_()

    def label(self):
        item = self.menu.addAction("…")
        item.setEnabled(False)
        return item

    def activate(self, reason):
        if sys.platform == "win32" and reason == QSystemTrayIcon.Trigger:
            self.toggle_widget()

    def sources(self):
        if not self.local:
            return
        dialog = Sources(self.local.options)
        if not dialog.exec() or dialog.options == self.local.options:
            return
        self.apply_options(dialog.options)

    def choose_sharing(self, first):
        if not self.local:
            return
        dialog = SharingSetup(
            self.local.options, first, self.widget if sys.platform == "darwin" else None
        )
        if not dialog.exec():
            if first:
                self.configure()
            return
        if (
            self.apply_options(
                dialog.options, dialog.logs.isChecked() if first else None
            )
            and dialog.options["sharing_mode"] == "sync"
        ):
            QDesktopServices.openUrl(
                QUrl(self.local.launch_url(False).replace("/#", "/?global=1#"))
            )

    def apply_options(self, options, logs=None):
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.source_file.parent, delete=False
            ) as temp:
                json.dump(options, temp)
            try:
                os.replace(temp.name, self.source_file)
            finally:
                Path(temp.name).unlink(missing_ok=True)
        except OSError:
            QMessageBox.warning(None, "Token Cat", "Cannot save source preferences.")
            return
        self.reset_options()
        if logs is not None:
            self.codex.setChecked(logs)
        self.connect()
        return bool(self.local and self.local.options == options)

    def configure(self):
        if sys.platform == "darwin" and not self.widget.isVisible():
            self.widget.show()
        self.reset_options()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def reset_options(self):
        self.builtin.setChecked(bool(self.local))
        self.codex.setEnabled(bool(self.local))
        self.codex.setChecked(
            self.local.codex if self.local else self.read_preference()
        )
        self.url.setText("" if self.local else self.base)
        self.token.setText("" if self.local else self.key)
        self.demoBox.setChecked(self.demo)

    def connect(self):
        try:
            if self.builtin.isChecked():
                enabled = self.codex.isChecked()
                options = read_options(self.source_file)
                if self.local and (
                    self.local.codex != enabled or self.local.options != options
                ):
                    self.stop()
                if not self.local:
                    self.local = Local(data_dir(), enabled, options)
                base, key = self.local.base, self.local.key
                self.preference.write_bytes(b"yes" if enabled else b"no")
            else:
                base = origin(self.url.text().strip())
                key = self.token.text().strip()
                if any(ord(c) < 33 or ord(c) > 126 for c in key):
                    raise ValueError("Check your tracker token.")
                self.stop()
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        except Exception:
            self.message.setText(
                "Check the data folder permissions and close any other Token Cat instance."
            )
            return
        if self.reply is not None:
            old, self.reply = self.reply, None
            old.abort()
        self.follow.stop()
        self.busy(False)
        if self.demoBox.isChecked():
            self.close_cost_panel()
        self.base, self.key, self.demo = base, key, self.demoBox.isChecked()
        self.cursor = None
        self.events = {}
        self.previous.clear()
        self.last_notice = ""
        self.submitted = True
        self.offline("Connecting…")
        self.refresh()

    def offline(self, text):
        self.widget.render_data(None, text)
        self.status.setText("Token Cat · " + text)
        self.message.setText(text)
        self.tray.setToolTip("Token Cat · " + text)
        self.tray.setIcon(icon("#677389"))
        self.last_color = None
        for item in self.metrics + self.notices:
            item.setVisible(False)

    def busy(self, active):
        self.refresh_action.setEnabled(not active)
        self.refresh_action.setText("Refreshing…" if active else "Refresh now")
        self.widget.set_refreshing(active)

    def manual_refresh(self):
        if not self.refresh_action.isEnabled():
            return
        self.busy(True)
        if self.reply is not None:
            old, self.reply = self.reply, None
            old.abort()
        self.refresh(manual=not self.demo)

    def refresh(self, manual=False):
        if self.reply is not None:
            return
        req = QNetworkRequest(
            QUrl(
                self.base + "/api/refresh"
                if manual
                else self.base
                + "/api/dashboard?widget=true"
                + ("&compact=true" if self.local else "")
                + (
                    "&demo_mode=true"
                    if self.demo
                    else "&since=" + self.cursor
                    if self.cursor
                    else ""
                )
            )
        )
        req.setAttribute(
            QNetworkRequest.RedirectPolicyAttribute,
            QNetworkRequest.ManualRedirectPolicy,
        )
        req.setTransferTimeout(10000)
        if self.key:
            req.setRawHeader(b"Authorization", ("Bearer " + self.key).encode())
        if manual:
            req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        reply = self.net.post(req, b"{}") if manual else self.net.get(req)
        self.reply = reply
        reply.finished.connect(lambda: self.finish(reply, manual))

    def finish(self, reply, manual=False):
        reply.deleteLater()
        if self.reply is not reply:
            return
        self.reply = None
        code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        try:
            if manual and (code == 202 or (not self.local and code in (404, 405))):
                # Older standalone servers only support the dashboard read.
                self.refresh()
                return
            if code != 200 or manual:
                raise ValueError()
            response = json.loads(bytes(reply.readAll()))
            self.events = merge_events(self.events, response)
            response["events"] = self.events.values()
            data = summary(response)
            self.cursor = response.get("cursor")
            if data["demo"] is not self.demo:
                raise ValueError()
            self.display(data)
            self.busy(data["refreshing"])
            if data["refreshing"]:
                self.follow.start(750)
            if self.submitted:
                self.dialog.hide()
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            self.busy(False)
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
        self.widget.render_data(data)
        alerts = data["alerts"]
        prefix = "DEMO · " if self.demo else ""
        title = prefix + "Today · " + data["stamp"]
        self.status.setText(
            title + (" · Check " + ", ".join(data["issues"]) if data["issues"] else "")
        )
        self.message.setText(
            "Built-in tracker ready · Choose your data source and click Connect."
            if self.local
            else "Connected · " + self.base
        )
        color = "#d97706" if alerts else "#6954ed"
        if self.last_color != color:
            self.tray.setIcon(icon(color))
            self.last_color = color
        self.tray.setToolTip(
            prefix
            + "Token Cat · "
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
        if not self.demo:
            notices += [
                "Codex · " + data["collector"],
                "Account · " + (data["account"] or "Off"),
                "API billing · " + data["billing"],
            ]
        for group, texts in [(self.metrics, lines), (self.notices, notices)]:
            for j, item in enumerate(group):
                item.setVisible(j < len(texts))
                if j < len(texts):
                    item.setText(" ".join(texts[j].split()).replace("&", "&&"))
        current = set(alerts)
        watch = data.get("watch")
        notify = bool(current - self.previous)
        if watch and not self.demo:
            notify = False
            if watch["history"]:
                newest = watch["history"][0]["at"]
                # Changing live amounts never count as a new threshold crossing.
                if newest > self.last_notice:
                    notify = any(n == watch["history"][0]["name"] for n, _ in current)
                    self.last_notice = newest
                    if self.local:
                        flag = data_dir() / "last-notice.txt"
                        try:
                            previous = flag.read_text("utf-8") if flag.exists() else ""
                            notify = notify and newest > previous
                            if newest > previous:
                                flag.write_text(newest, encoding="utf-8")
                        except OSError:
                            pass
            notify = notify and watch["rules"]["notifications"]
        if notify and current and not self.demo and self.tray.supportsMessages():
            self.tray.showMessage(
                "Token Cat · Budget alert",
                (watch["history"][0]["name"] + " · " + watch["history"][0]["detail"])
                if watch and watch["history"]
                else f"{len(current)} active alerts. Open the dashboard for details.",
            )
        self.previous = current


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("Token Cat")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icon("#6954ed"))
    if "--smoke" in sys.argv:
        if len(sys.argv) > 2 and sys.argv[-1] != "v" + VERSION:
            sys.exit(2)
        from tempfile import TemporaryDirectory
        import httpx, time

        with TemporaryDirectory() as folder:
            if getattr(sys, "frozen", False) and sys.platform == "darwin":
                assert isinstance(login_item(), bool)
            for name in ("TRACKER_URL", "NB_OPENAI_ADMIN_KEY", "NB_CODEX_SESSIONS"):
                os.environ.pop(name, None)
            os.environ["NB_DATA_DIR"] = folder
            tracker = Tracker()
            try:
                tracker.timer.stop()
                panel = CostPanel(tracker.local)
                assert panel.tabs.isHidden() and panel.control is None
                panel.close()
                tracker.widget.show()
                deadline = time.monotonic() + 12
                while tracker.reply is not None and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.01)
                assert (
                    tracker.widget.data is not None
                    and not tracker.widget.grab().isNull()
                )
                assert backups.inspect(Path(folder) / "usage.db").get("event", 0) == 0
                with httpx.Client(base_url=tracker.base, trust_env=False) as client:
                    assert 'id="root"' in client.get("/").raise_for_status().text
                    assert client.get("/api/dashboard").status_code == 401
                    ticket = tracker.local.launch_url().split("=")[1]
                    headers = {"X-Desktop-Ticket": ticket}
                    assert (
                        client.post("/api/desktop/session", headers=headers).json()[
                            "key"
                        ]
                        == tracker.key
                    )
                    assert (
                        client.post("/api/desktop/session", headers=headers).status_code
                        == 401
                    )
            finally:
                tracker.widget.hide()
                tracker.tray.hide()
                tracker.stop()
        sys.exit(0)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None, "Token Cat", "System tray unavailable.")
        sys.exit(1)
    try:
        tracker = Tracker()
        acknowledge()
    except ValueError:
        QMessageBox.warning(
            None, "Token Cat", "Invalid TRACKER_URL. Use HTTPS or localhost."
        )
        sys.exit(1)
    except Exception:
        QMessageBox.warning(
            None,
            "Token Cat",
            "Cannot open the local ledger. Close any other Token Cat instance and check your data folder permissions.",
        )
        sys.exit(1)
    sys.exit(app.exec())
