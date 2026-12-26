"""Tray actions and background work for packaged desktop updates."""

import os
from pathlib import Path
import sys
import threading
import time
from PySide6.QtCore import QObject, QSettings, QTimer, Signal, Slot, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox
from updates import VERSION, REPO, check, prepare


def acknowledge():
    stage = os.environ.pop("TOKEN_CAT_UPDATE_RESULT", None)
    if stage:
        folder = (
            Path(sys.executable).resolve().parents[3 if sys.platform == "darwin" else 0]
        )
        if Path(stage).parent == folder and Path(stage).name.startswith(
            ".token-cat-update-"
        ):
            (Path(stage) / "started").touch()
    if os.environ.pop("TOKEN_CAT_UPDATE_FAILED", None):
        QTimer.singleShot(
            500,
            lambda: QMessageBox.warning(
                None,
                "Token Cat",
                "The update failed. Your previous version has been restored.",
            ),
        )


class UpdateMenu(QObject):
    finished = Signal(object, object)

    def __init__(self, menu, data):
        super().__init__(menu)
        self.data = data
        self.settings = QSettings("Nullbytes", "Token Cat")
        self.action = menu.addAction("Check for updates…", lambda: self.start(True))
        self.auto = menu.addAction("Automatically check for updates")
        self.auto.setCheckable(True)
        self.auto.setChecked(self.settings.value("automatic", True, type=bool))
        self.auto.triggered.connect(self.toggle)
        self.finished.connect(self.done)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.scheduled)
        self.timer.start(3600000)
        QTimer.singleShot(20000, self.scheduled)

    def toggle(self, value):
        self.settings.setValue("automatic", value)
        if value:
            self.scheduled()

    def scheduled(self):
        if (
            self.auto.isChecked()
            and time.time() - self.settings.value("lastCheck", 0.0, type=float) >= 86400
        ):
            self.start(False)

    def start(self, manual, release=None):
        if not self.action.isEnabled():
            return
        self.manual = manual
        self.installing = release is not None
        self.action.setEnabled(False)
        self.action.setText("Preparing update…" if release else "Checking GitHub…")

        def run():
            try:
                result = prepare(release, self.data) if release else check()
            except Exception as exc:
                self.finished.emit(None, type(exc).__name__)
            else:
                self.finished.emit(result, None)

        threading.Thread(target=run, daemon=True).start()

    @Slot(object, object)
    def done(self, result, error):
        self.action.setEnabled(True)
        self.action.setText("Check for updates…")
        if self.installing and not error:
            try:
                (result / "go").touch()
            except OSError:
                error = "Cannot start installer"
            else:
                QApplication.quit()
                return
        if error:
            if self.installing:
                QMessageBox.warning(
                    None,
                    "Token Cat",
                    "Could not prepare the update. Check your connection, available space and installation folder permissions. You can also download the release manually. ("
                    + error
                    + ")",
                )
                QDesktopServices.openUrl(
                    QUrl(f"https://github.com/{REPO}/releases/latest")
                )
            elif self.manual:
                QMessageBox.warning(
                    None,
                    "Token Cat",
                    "Could not check for a verified release on GitHub. Try again later.",
                )
            return
        self.settings.setValue("lastCheck", time.time())
        if not self.manual and not self.auto.isChecked():
            return
        if not result:
            if self.manual:
                QMessageBox.information(
                    None, "Token Cat", f"Token Cat v{VERSION} is up to date."
                )
            return
        question = QMessageBox()
        question.setWindowTitle("Token Cat update")
        question.setText(f"Update Token Cat from v{VERSION} to {result[0]}?")
        question.setInformativeText(
            f"Download {result[2] / 1000000:.1f} MB from GitHub, back up your local usage database and restart Token Cat. Temporary remote connection settings will be cleared."
        )
        install = question.addButton("Update and restart", QMessageBox.AcceptRole)
        notes = question.addButton("Release notes", QMessageBox.ActionRole)
        later = question.addButton("Later", QMessageBox.RejectRole)
        question.setDefaultButton(later)
        question.exec()
        if question.clickedButton() == install:
            self.start(True, result)
        elif question.clickedButton() == notes:
            QDesktopServices.openUrl(
                QUrl(f"https://github.com/{REPO}/releases/tag/{result[0]}")
            )
