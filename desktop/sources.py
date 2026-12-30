"""Per-user desktop sources. Only explicitly selected extra roots are monitored."""

import json
import secrets
from pathlib import Path
import re
import sys
from PySide6.QtWidgets import (
    QCheckBox,
    QRadioButton,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)


def read_options(path):
    if not path.exists():
        return {}
    try:
        options = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return options if isinstance(options, dict) else {}


def wsl_names():
    import winreg

    names = []
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Lxss"
        ) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                with winreg.OpenKey(root, winreg.EnumKey(root, i)) as distro:
                    name = winreg.QueryValueEx(distro, "DistributionName")[0]
                    if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._ -]*", name):
                        names.append(name)
    except OSError:
        pass
    return sorted(names)


def folder_path(name):
    value = Path(name)
    if not value.is_absolute() or value.name.lower() != "sessions":
        raise ValueError("Choose the sessions folder inside a Codex home.")
    if str(value).replace(chr(92), "/").startswith("//") and not str(value).replace(
        chr(92), "/"
    ).lower().startswith(("//wsl.localhost/", "//wsl$/")):
        raise ValueError("Only local and WSL folders are supported.")
    return str(value)


class Sources(QDialog):
    def __init__(self, options):
        super().__init__()
        self.original = options
        self.setWindowTitle("Token Cat · Codex sources")
        self.setMinimumWidth(490)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        def note(text):
            label = QLabel(text)
            label.setWordWrap(True)
            layout.addWidget(label)

        def row():
            group = QHBoxLayout()
            layout.addLayout(group)
            return group

        def button(group, title, callback):
            control = QPushButton(title)
            control.setAutoDefault(False)
            control.clicked.connect(callback)
            group.addWidget(control)

        note("<h2>Codex account</h2>")
        self.account = QCheckBox("Read account usage and limits every five minutes")
        self.account.setChecked(options.get("account", False))
        layout.addWidget(self.account)
        self.profile = QLineEdit(options.get("profile", ""))
        self.profile.setMaxLength(32)
        self.profile.setPlaceholderText(
            "Optional account label for new allowance readings"
        )
        layout.addWidget(self.profile)
        from zoneinfo import available_timezones

        self.zone = QComboBox()
        self.zone.addItem("Device time for usage · UTC for budgets", "")
        for zone in sorted(available_timezones()):
            self.zone.addItem(zone, zone)
        self.zone.setCurrentIndex(
            max(0, self.zone.findData(options.get("timezone", "")))
        )
        zone_row = row()
        zone_row.addWidget(QLabel("Reporting timezone"))
        zone_row.addWidget(self.zone)
        note(
            "Uses the signed-in Codex CLI. Token Cat keeps the plan and account totals in memory. It never requests your password or token."
        )
        group = row()
        self.cli = QLineEdit(options.get("cli", ""))
        self.cli.setPlaceholderText(
            "Auto-detect Codex · choose only a trusted executable"
        )
        group.addWidget(self.cli)
        button(group, "Browse…", self.choose_cli)
        note("<b>VS Code and additional profiles</b>")
        note(
            "Local VS Code, desktop and CLI sessions share the default folder when configured alike. Enable local logs in Connection. Additional folders below are monitored independently, including while the default folder is off."
        )
        self.folders = QListWidget()
        self.folders.setMaximumHeight(100)
        self.folders.addItems(options.get("folders", []))
        layout.addWidget(self.folders)
        group = row()
        button(group, "Add sessions folder…", lambda: self.choose(str(Path.home())))
        if sys.platform == "win32":
            button(group, "Add WSL…", self.wsl)
        button(
            group, "Remove", lambda: self.folders.takeItem(self.folders.currentRow())
        )
        note(
            "Choose only your own Codex sessions folders. Logs can contain private text. Removing a folder stops collection and keeps earlier events. Saving restarts the local tracker. Reopen the dashboard from the cat menu."
        )
        note(
            "To change how devices share usage, choose Sharing & sync from the cat menu."
        )
        actions = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        actions.accepted.connect(self.save)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)

    def choose_cli(self):
        value, _ = QFileDialog.getOpenFileName(
            self, "Select the trusted Codex executable"
        )
        if value:
            self.cli.setText(value)

    def choose(self, path):
        value = QFileDialog.getExistingDirectory(
            self,
            "Select a Codex sessions folder",
            path,
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks,
        )
        if value:
            try:
                value = folder_path(value)
                if Path(value) not in [Path(x) for x in self.paths()]:
                    self.folders.addItem(value)
            except ValueError as exc:
                QMessageBox.warning(self, "Codex sources", str(exc))

    def paths(self):
        return [self.folders.item(i).text() for i in range(self.folders.count())]

    def wsl(self):
        names = wsl_names()
        if not names:
            QMessageBox.information(
                self, "WSL", "No registered WSL distributions found."
            )
            return
        name, ok = QInputDialog.getItem(
            self,
            "WSL sessions",
            "Opening a distribution can start WSL. Choose your home folder, then .codex → sessions.",
            names,
            0,
            False,
        )
        if ok:
            self.choose(f"//wsl.localhost/{name}/home")

    def save(self):
        cli = self.cli.text().strip()
        if cli and (
            not Path(cli).is_absolute()
            or Path(cli).name.lower() not in ("codex", "codex.exe")
            or not Path(cli).is_file()
        ):
            QMessageBox.warning(
                self,
                "Codex sources",
                "Choose the native codex or codex.exe file, or leave the field blank.",
            )
            return
        self.options = {
            **self.original,
            "cli": cli,
            "timezone": self.zone.currentData(),
            "profile": self.profile.text().strip(),
            "account": self.account.isChecked(),
            "folders": self.paths(),
        }
        self.accept()


class SharingSetup(QDialog):
    def __init__(self, options, first=False, parent=None):
        super().__init__(parent)
        from sharing import sharing_mode

        self.options = dict(options)
        self.sharing = options.get("sharing")
        self.setWindowTitle(
            "Welcome to Token Cat" if first else "Token Cat · Sharing & sync"
        )
        self.setFixedWidth(494)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 21, 25, 22)
        layout.setSpacing(11)

        def note(text):
            label = QLabel(text)
            label.setWordWrap(True)
            layout.addWidget(label)

        note("<h2>How would you like to share usage?</h2>")
        note(
            "Your cat shows this computer’s usage. Open Global usage to compare sessions across devices."
        )
        self.choices = {}
        self.setStyleSheet("""
            QDialog { background: #f7f8fc; }
            QLabel, QRadioButton, QCheckBox { color:#1b2140; font-size:13px; }
            QRadioButton { font-size:14px; color:#4f37bc; }
            QRadioButton::indicator { width:15px; height:15px; border-radius:8px; background:white; border:1px solid #929ab7; }
            QRadioButton::indicator:checked { background:#6954ed; border:2px solid #dbd3ff; }
            """)
        for value, title, hint in [
            (
                "folder",
                "Google Drive · Recommended",
                "Free with available Drive storage. Use a private shared folder and a pairing code. Requires Google Drive for desktop or another synced folder.",
            ),
            (
                "sync",
                "Token Cat Sync",
                "Send encrypted reports through a hosted relay. Join with an invitation or set up your own relay. Hosting charges may apply.",
            ),
            (
                "local",
                "Just this computer",
                "Keep collecting locally without sending or receiving reports.",
            ),
        ]:
            button = QRadioButton(title)
            button.setStyleSheet("font-weight:600; padding-top:5px")
            self.choices[value] = button
            layout.addWidget(button)
            note(hint)
            if value == "sync":
                self.backup = QCheckBox("Also keep an encrypted Google Drive backup")
                self.backup.setChecked(options.get("drive_backup") is True)
                layout.addWidget(self.backup)
                self.backup_note = QLabel(
                    "Shares full Codex history continuously, even without a relay link. Set up the same private folder on both computers."
                )
                self.backup_note.setWordWrap(True)
                layout.addWidget(self.backup_note)
        self.choices.get(
            "folder" if first else sharing_mode(options), self.choices["local"]
        ).setChecked(True)
        self.logs = QCheckBox("Read local Codex usage every 5 seconds")
        if first:
            layout.addWidget(self.logs)
            note(
                "No prompts or replies are saved. Sharing starts only after setup. Change this later in the Sharing & sync menu."
            )
        else:
            note(
                "Unselected methods pause. Old reports and settings remain. Disconnect links to revoke relay access. Resuming can share activity collected while paused."
            )
        buttons = QHBoxLayout()
        cancel = QPushButton("Skip for now" if first else "Cancel")
        cancel.clicked.connect(self.reject)
        self.next = QPushButton()
        self.next.setDefault(True)
        self.next.setStyleSheet(
            "background:#6954ed;color:white;border:0;border-radius:7px;padding:9px 16px"
        )
        self.next.clicked.connect(self.save)
        self.backup.toggled.connect(self.title)
        for option in self.choices.values():
            option.toggled.connect(self.title)
        self.title()
        buttons.addWidget(cancel)
        buttons.addStretch()
        buttons.addWidget(self.next)
        layout.addLayout(buttons)

    def title(self):
        sync = self.choices["sync"].isChecked()
        self.backup.setVisible(sync)
        self.backup_note.setVisible(sync and self.backup.isChecked())
        self.next.setText(
            "Set up backup folder…"
            if sync and self.backup.isChecked()
            else "Set up folder…"
            if self.choices["folder"].isChecked()
            else "Open Global usage"
            if self.choices["sync"].isChecked()
            else "Use local only"
        )

    def save(self):
        mode = next(k for k, b in self.choices.items() if b.isChecked())
        backup = mode == "sync" and self.backup.isChecked()
        if mode == "folder" or backup:
            if not self.configure_sharing():
                return
            self.options["sharing"] = self.sharing
            if not self.sharing and mode == "folder":
                mode = "local"
        self.options["drive_backup"] = backup and bool(self.sharing)
        self.options["sharing_mode"] = mode
        self.accept()

    def configure_sharing(self):
        existing = self.sharing or {}
        dialog = QDialog(self)
        dialog.setWindowTitle("Token Cat · Google Drive or synced folder")
        dialog.setStyleSheet(
            "QDialog {background: #f7f8fc;} QLabel, QCheckBox {color:#1b2140;} QLineEdit {color:#1b2140;background:white; border:1px solid #ccd3e8;border-radius:6px;padding:7px} "
        )
        dialog.setFixedWidth(500)
        layout = QVBoxLayout(dialog)
        notice = QLabel(
            "Install Google Drive for desktop on both computers. Create a private folder and share it with the other person as Editor. Select that same folder on each computer. Generate one code and send it privately to the other person. Other synced folders also work. Anyone with the folder and pairing code can read or publish reports. All recorded Codex sessions, including earlier activity, share timestamps, pseudonymous IDs, token counts and estimated costs. No messages or sign-in credentials are shared. The pairing code stays in local preferences. Turning sharing off leaves previous reports in the folder."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)
        enabled = QCheckBox(
            "Share all history independently of relay links"
            if self.choices["sync"].isChecked()
            else "Share this profile’s session usage"
        )
        enabled.setChecked(True)
        layout.addWidget(enabled)
        name = QLineEdit(existing.get("name", ""))
        name.setPlaceholderText("Device or profile label, e.g. Sam’s Mac")
        name.setMaxLength(36)
        layout.addWidget(name)
        folder = QLineEdit(existing.get("folder", ""))
        folder.setReadOnly(True)
        layout.addWidget(folder)
        browse = QPushButton("Select private synced folder…")

        def select_folder():
            path = QFileDialog.getExistingDirectory(dialog, "Private synced folder")
            if path:
                folder.setText(path)

        browse.clicked.connect(select_folder)
        layout.addWidget(browse)
        code = QLineEdit(existing.get("code", ""))
        code.setPlaceholderText("Paste pairing code from the first device")
        code.setEchoMode(QLineEdit.Password)
        layout.addWidget(code)
        reveal = QCheckBox("Show pairing code")
        reveal.toggled.connect(
            lambda visible: code.setEchoMode(
                QLineEdit.Normal if visible else QLineEdit.Password
            )
        )
        layout.addWidget(reveal)
        generate = QPushButton("Generate code on first device")
        generate.clicked.connect(lambda: code.setText(secrets.token_hex(32)))
        generate.setEnabled(not bool(existing))
        layout.addWidget(generate)
        actions = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        actions.rejected.connect(dialog.reject)

        def accept():
            if enabled.isChecked():
                path = Path(folder.text())
                if (
                    not name.text().strip()
                    or not name.text().strip().isprintable()
                    or not re.fullmatch("[a-f0-9]{64}", code.text().strip())
                    or not path.is_absolute()
                    or not path.is_dir()
                    or path.name.lower() in ("sessions", ".codex")
                    or path == Path.home()
                ):
                    QMessageBox.warning(
                        dialog,
                        "Shared sessions",
                        "Choose a dedicated folder, a label and a valid pairing code.",
                    )
                    return
                self.sharing = dict(
                    folder=str(path),
                    name=name.text().strip(),
                    code=code.text().strip(),
                    device=existing.get("device") or secrets.token_hex(16),
                )
            else:
                self.sharing = None
            dialog.accept()

        actions.accepted.connect(accept)
        layout.addWidget(actions)
        return bool(dialog.exec())
