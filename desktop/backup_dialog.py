"""Native-only controls. File contents and passwords never cross the dashboard API."""

import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

import backups
from cryptography.exceptions import InvalidTag
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)


def totals(counts):
    return (
        f"{counts.get('event', 0):,} usage events · {counts.get('charge', 0):,} API charges\n"
        f"{counts.get('history', 0):,} allowance readings · {counts.get('activity', 0):,} activity markers\n"
        f"{counts.get('archived', 0):,} archived details"
    )


class BackupCenter(QDialog):
    def __init__(self, tracker, root):
        super().__init__()
        self.tracker, self.root = tracker, root
        self.setWindowTitle("Token Cat · Backup & restore")
        self.setMinimumWidth(475)
        box = QVBoxLayout(self)
        box.setSpacing(12)

        def note(text):
            label = QLabel(text)
            label.setWordWrap(True)
            box.addWidget(label)

        def action(name, fn):
            btn = QPushButton(name)
            btn.clicked.connect(lambda: self.run(fn))
            box.addWidget(btn)

        note(
            "<b>Local ledger</b> · Usage, budgets and history only. Your connection, account and sharing settings stay on this computer."
        )
        action("Check database integrity", self.check)
        note(
            "Local snapshots are unencrypted. Protect the backups folder. Automatic copies run once per UTC day while the built-in tracker is running."
        )
        row = QHBoxLayout()
        row.addWidget(QLabel("Daily snapshots to keep"))
        self.keep = QSpinBox()
        self.keep.setRange(0, 90)
        self.keep.setSpecialValueText("Off")
        self.keep.setValue(backups.policy(root))
        row.addWidget(self.keep)
        btn = QPushButton("Save schedule")
        btn.clicked.connect(lambda: self.run(self.schedule))
        row.addWidget(btn)
        box.addLayout(row)
        action("Create local snapshot", self.local)
        action("Export password-encrypted backup…", self.portable)
        action("Preview and restore a backup…", self.restore)
        note(
            "<b>Archive details</b> · Move older timing and allowance records out of the active view. All usage events and totals stay available. This creates a safety copy and restarts the tracker."
        )
        self.days = QComboBox()
        for d in (90, 30, 365, 0):
            self.days.addItem(
                f"Keep {d} days active" if d else "Bring all archived details back", d
            )
        box.addWidget(self.days)
        action("Apply archive selection…", self.archive)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        done = QPushButton("Close")
        done.clicked.connect(self.accept)
        box.addWidget(done)
        self.check()

    def run(self, fn):
        try:
            fn()
        except (
            InvalidTag,
            OSError,
            sqlite3.Error,
            ValueError,
            RuntimeError,
            TypeError,
        ):
            QMessageBox.warning(
                self,
                "Token Cat",
                "Operation failed. Check the password, file format, permissions and available space. Use only a trusted Token Cat backup.",
            )

    def check(self):
        self.status.setText(
            "Integrity check passed · "
            + totals(backups.inspect(self.root / "usage.db"))
        )

    def schedule(self):
        (self.root / "backup-policy.json").write_text(
            json.dumps({"keep": self.keep.value()}), "utf-8"
        )
        self.tracker.auto_backup()
        self.status.setText(
            "Schedule saved. Rotation applies only to automatic snapshots."
        )

    def local(self):
        dest = backups.snapshot(self.root)
        self.status.setText("Verified snapshot saved in " + str(dest))

    def password(self, label):
        value, ok = QInputDialog.getText(self, "Token Cat", label, QLineEdit.Password)
        return value if ok else None

    def portable(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "New encrypted backup", "Token Cat.tcat", "Token Cat (*.tcat)"
        )
        if not name:
            return
        pw = self.password("New password · 12 characters minimum. Store it separately.")
        if pw is None:
            return
        if pw != self.password("Repeat password"):
            self.status.setText("Passwords did not match. No backup created.")
            return
        dest = Path(name)
        if not dest.suffix:
            dest = dest.with_suffix(".tcat")
        if dest.exists():
            self.status.setText(
                "Choose a new filename to preserve the existing backup."
            )
            return
        backups.export(self.root, dest, pw)
        self.status.setText(
            "Encrypted backup saved. To migrate, open this file in Backup & restore on the other computer."
        )

    def archive(self):
        if (
            QMessageBox.question(
                self,
                "Archive history",
                "Apply this change and restart the local tracker?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        ):
            self.tracker.maintain(
                lambda: backups.archive(self.root, self.days.currentData())
            )
            self.check()

    def restore(self):
        name, _ = QFileDialog.getOpenFileName(
            self,
            "Trusted Token Cat backup",
            str(self.root / "backups"),
            "Token Cat (*.tcat *.db)",
        )
        if not name:
            return
        src = Path(name)
        encrypted = src.suffix.lower() == ".tcat"
        if not encrypted and src.resolve().parent != (self.root / "backups").resolve():
            self.status.setText(
                "Use .tcat for migration. Only local snapshots can be opened as .db."
            )
            return
        pw = self.password("Backup password") if encrypted else None
        if encrypted and pw is None:
            return
        with TemporaryDirectory(dir=self.root) as tmp:
            candidate = Path(tmp) / "candidate.db"
            preview = backups.prepare(src, candidate, pw)
            message = (
                "Replace local history with this verified backup?\n\n"
                + totals(preview)
                + "\n\nThis replaces rather than merges records. A safety snapshot is kept. Existing collection and sharing will resume, including eligible restored history. Reopen the dashboard after restore."
            )
            if (
                QMessageBox.question(
                    self,
                    "Restore preview",
                    message,
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Yes
            ):
                return
            self.tracker.maintain(lambda: backups.install(self.root, candidate))
            self.check()
