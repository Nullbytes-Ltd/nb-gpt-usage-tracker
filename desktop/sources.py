"""Per-user desktop sources. Only explicitly selected extra roots are monitored."""

import json
from pathlib import Path
import re
import sys
from PySide6.QtWidgets import (
    QCheckBox,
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
            "cli": cli,
            "account": self.account.isChecked(),
            "folders": self.paths(),
        }
        self.accept()
