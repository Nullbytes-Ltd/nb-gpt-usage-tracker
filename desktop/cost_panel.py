"""Native-only AWS cost controls. No IAM credentials or operations on the HTTP surface."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from threading import Thread

from aws_costs import Control, ControlError, Policy, Target, active_folder, usd
from cost_explorer import Explorer, Report, money
from cost_tags import audit
from PySide6.QtCore import QObject, QSettings, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


class Operation(QObject):
    # The worker may finish after a connection change or an app update.
    # It owns no widgets and Qt disconnects a destroyed receiver.
    finished = Signal(object, str)

    def run(self, fn):
        try:
            result = fn()
        except ControlError as error:
            self.finished.emit(None, str(error))
        except Exception:
            self.finished.emit(
                None,
                "Could not verify the AWS response. Check your profile and CLI version, then refresh.",
            )
        else:
            self.finished.emit(result, "")


def label(text="", style=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    if style:
        widget.setObjectName(style)
    return widget


def button(text, action, primary=False):
    btn = QPushButton(text)
    btn.setAutoDefault(False)
    if primary:
        btn.setObjectName("primary")
    btn.clicked.connect(action)
    return btn


def field(grid, row, col, title, value="", placeholder=""):
    item = QLineEdit(value)
    item.setAccessibleName(title)
    item.setPlaceholderText(placeholder)
    grid.addWidget(label(title, "caption"), row, col)
    grid.addWidget(item, row + 1, col)
    return item


class CostPanel(QDialog):
    def __init__(self, local, parent=None, *, factory=Control, settings=None):
        super().__init__(parent)
        self.local = local
        self.factory = factory
        self.settings = (
            settings
            if settings is not None
            else QSettings("Nullbytes", "TokenCatCostAdmin")
        )
        self.control = None
        self.view = None
        self.busy = False
        self.callback = None
        self.setWindowTitle("Token Cat · AWS Cost Control Panel")
        self.resize(760, 660)
        self.setMinimumWidth(570)
        self.setStyleSheet("""
            QDialog, QScrollArea, QWidget#page {background:#f5f6fc}
            QLabel, QCheckBox, QPushButton, QLineEdit, QComboBox, QTabBar {font-size:13px;color:#202345}
            QLabel#title {font-size:23px;font-weight:700}
            QLabel#caption {font-size:12px;color:#515972;font-weight:600}
            QLabel#value {font-weight:700;font-size:19px;color:#4934b6}
            QLabel#status {background:#e8e5ff;color:#3f3286;border-radius:8px;padding:10px}
            QFrame#card {background:white;border:1px solid #dfe1ee;border-radius:10px}
            QLineEdit, QComboBox, QPushButton {border:1px solid #c9cce0;background:white;padding:7px;border-radius:6px}
            QPushButton:hover {border-color:#6454cf}
            QPushButton#primary {background:#5940c9;color:white;border:1px solid #5940c9;font-weight:600}
            QPushButton:disabled, QPushButton#primary:disabled {background:#ebeaf2;color:#76758a;border-color:#dadce9}
            QTabWidget::pane {border:0}
            QTabBar::tab {padding:9px 14px;background:#ededf8;color:#494d6a}
            QTabBar::tab:selected {background:white;color:#5139be;font-weight:600}
            QProgressBar {border:none;background:#eceef7;border-radius:3px;max-height:7px}
            QProgressBar::chunk {background:#6c53de;border-radius:3px}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(21, 19, 21, 19)
        root.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(label("AWS Cost Control Panel", "title"), 1)
        self.refresh_btn = button("Refresh", self.refresh)
        self.disconnect = button("Disconnect", self.lock)
        top.addWidget(self.refresh_btn)
        top.addWidget(self.disconnect)
        root.addLayout(top)
        self.status = label("", "status")
        root.addWidget(self.status)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        page = QWidget()
        page.setObjectName("page")
        scroll.setWidget(page)
        root.addWidget(scroll)
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        self.login = QWidget()
        form = QVBoxLayout(self.login)
        form.setSpacing(13)
        form.addWidget(
            label(
                "Connect with a signed-in AWS CLI v2 profile. Your assumed role must match CostAdminRoleName on the relay stack. No access keys or passwords are entered here."
            )
        )
        grid = QGridLayout()
        form.addLayout(grid)
        self.inputs = {}
        for i, (key, title, default, hint) in enumerate(
            [
                ("profile", "AWS CLI profile", "", "e.g. relay-admin"),
                ("account", "Expected AWS account ID", "", "12 digits"),
                ("region", "Stack region", "us-east-1", ""),
                ("stack", "CloudFormation stack", "token-cat-sync", ""),
                (
                    "account_budget",
                    "Account budget name · optional",
                    "",
                    "Exact existing name",
                ),
                (
                    "dynamo_budget",
                    "DynamoDB budget name · optional",
                    "",
                    "Exact service budget name",
                ),
            ]
        ):
            self.inputs[key] = field(
                grid,
                2 * (i // 2),
                i % 2,
                title,
                self.settings.value(key, default),
                hint,
            )
            self.inputs[key].setMaxLength(128)
        self.remember = QCheckBox(
            "Remember connection details and cache cost reports on this computer"
        )
        self.remember.setChecked(self.settings.contains("profile"))
        form.addWidget(self.remember)
        form.addWidget(button("Verify role and load costs", self.connect_aws, True))
        form.addWidget(
            label(
                "Leave optional budget names blank to read only the relay budget. Refresh runs on demand. Standard AWS request charges may apply.",
                "caption",
            )
        )
        form.addStretch()
        body.addWidget(self.login)
        self.tabs = QTabWidget()
        body.addWidget(self.tabs)
        self.build_overview()
        self.build_controls()
        self.build_explorer()
        self.tabs.currentChanged.connect(self.reopen_report)
        self.lock()

    def tab(self, title):
        page = QWidget()
        self.tabs.addTab(page, title)
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        return layout

    def build_overview(self):
        layout = self.tab("Overview")
        self.identity = label("", "caption")
        layout.addWidget(self.identity)
        self.cards = QHBoxLayout()
        layout.addLayout(self.cards)
        self.facts = {}
        grid = QGridLayout()
        grid.setVerticalSpacing(10)
        for i, (key, title) in enumerate(
            [
                ("Probe", "Relay probe"),
                ("API errors", "API errors alarm"),
                ("Reads", "DynamoDB read units"),
                ("Writes", "DynamoDB write units"),
                ("Gate", "Monthly pause"),
                ("Folder", "Google Drive / synced folder"),
            ]
        ):
            row, col = divmod(i, 2)
            grid.addWidget(label(title, "caption"), 2 * row, col)
            self.facts[key] = label()
            grid.addWidget(self.facts[key], 2 * row + 1, col)
            grid.setColumnStretch(col, 1)
        layout.addLayout(grid)
        layout.addWidget(
            label(
                "This UTC month · The mailbox table reports consumed capacity units. The optional DynamoDB budget covers the whole service. AWS costs may lag and these scopes can overlap. A folder check cannot confirm delivery.",
                "caption",
            )
        )
        layout.addStretch()

    def build_controls(self):
        layout = self.tab("Budget settings")
        layout.addWidget(label("Choose a monthly USD budget", "caption"))
        self.scope = QComboBox()
        self.scope.setAccessibleName("Budget")
        self.scope.currentIndexChanged.connect(self.changed)
        layout.addWidget(self.scope)
        self.current = label()
        layout.addWidget(self.current)
        grid = QGridLayout()
        self.amount = field(grid, 0, 0, "Monthly limit · USD")
        self.pause = QCheckBox("Pause Sync when reported costs reach the limit")
        grid.addWidget(self.pause, 1, 1)
        layout.addLayout(grid)
        self.recovery = QComboBox()
        self.recovery.setAccessibleName("Automatic recovery")
        for minutes in (0, 15, 30, 60):
            self.recovery.addItem(
                f"Resume on day 1 at {minutes // 60:02d}:{minutes % 60:02d} UTC",
                minutes,
            )
        self.pause.toggled.connect(self.recovery.setEnabled)
        self.recovery.setEnabled(False)
        layout.addWidget(self.recovery)
        self.policy_note = label("", "caption")
        layout.addWidget(self.policy_note)
        self.save_btn = button("Review budget changes", self.save, True)
        layout.addWidget(self.save_btn)
        layout.addStretch()
        layout = self.tab("Email warnings")
        layout.addWidget(label("Existing AWS Budgets notifications", "caption"))
        self.warnings = QComboBox()
        self.warnings.setAccessibleName("Warning")
        self.warnings.currentIndexChanged.connect(self.warning_changed)
        layout.addWidget(self.warnings)
        self.recipients = label()
        layout.addWidget(self.recipients)
        grid = QGridLayout()
        self.threshold = field(grid, 0, 0, "New warning threshold")
        self.unit = label()
        grid.addWidget(self.unit, 1, 1)
        layout.addLayout(grid)
        layout.addWidget(
            label(
                "Changing a warning preserves its recipients and comparison. It does not change the monthly limit, pause behavior or CloudWatch alarms. Manage new addresses and their verification in AWS Budgets.",
                "caption",
            )
        )
        self.warn_btn = button("Review warning changes", self.save_alert, True)
        layout.addWidget(self.warn_btn)
        layout.addStretch()

    def build_explorer(self):
        layout = self.tab("Cost Explorer")
        row = QGridLayout()
        self.auditor = field(
            row,
            0,
            0,
            "Auditor profile",
            self.settings.value("auditor", "token-cat-auditor"),
        )
        self.auditor.setMaxLength(128)
        self.billing_view = field(
            row,
            0,
            1,
            "Billing view ARN · optional",
            self.settings.value("billing_view", ""),
            "Primary view if blank",
        )
        self.billing_view.setMaxLength(256)
        row.setColumnStretch(1, 2)
        layout.addLayout(row)
        actions = QHBoxLayout()
        self.month = QComboBox()
        self.month.setAccessibleName("Reporting period in UTC")
        self.month.addItems(["This month · UTC", "Last month · UTC"])
        self.explore_btn = button("Refresh AWS Costs", self.fetch_costs, True)
        self.audit_btn = button("Check tags", self.check_tags)
        self.forget_btn = button("Clear cache", self.forget_costs)
        for w in (self.month, self.explore_btn, self.audit_btn, self.forget_btn):
            actions.addWidget(w)
        layout.addLayout(actions)
        self.explorer_note = label(
            "Manual only · $0.01 per source per report. Use Check tags for a separate metadata check.",
            "caption",
        )
        layout.addWidget(self.explorer_note)
        self.report_card = QFrame()
        self.report_card.setObjectName("card")
        col = QVBoxLayout(self.report_card)
        self.report_title = label("", "caption")
        self.report_total = label("", "value")
        self.report_time = label("", "caption")
        self.services = QGridLayout()
        self.services.setColumnStretch(0, 2)
        self.services.setColumnStretch(1, 1)
        col.addWidget(self.report_title)
        col.addWidget(self.report_total)
        col.addWidget(self.report_time)
        col.addLayout(self.services)
        layout.addWidget(self.report_card)
        self.report_notes = label("", "caption")
        self.tag_status = label("", "status")
        layout.addWidget(self.report_notes)
        layout.addWidget(self.tag_status)
        layout.addStretch()
        self.session_reports = {}
        self.month.currentIndexChanged.connect(self.load_costs)
        self.auditor.textChanged.connect(self.reset_explorer)
        self.billing_view.textChanged.connect(self.reset_explorer)

    def explorer(self):
        return Explorer(
            self.control,
            self.view,
            self.auditor.text().strip(),
            self.billing_view.text().strip(),
        )

    def reset_explorer(self):
        self.tag_status.setText(
            "Tag checks are independent of charges. Matching tags do not establish full coverage."
        )
        self.load_costs()

    def reopen_report(self, index):
        if self.tabs.tabText(index) == "Cost Explorer":
            self.load_costs()

    def load_costs(self):
        self.report_card.hide()
        self.report_notes.clear()
        if self.view is None:
            return
        try:
            client = self.explorer()
        except ControlError as exc:
            self.report_notes.setText(str(exc))
            return
        previous = self.month.currentIndex() == 1
        key = client.cache_key(previous)
        raw = self.session_reports.get(key)
        if raw is None and self.remember.isChecked():
            raw = self.settings.value(key, "")
        report = Report.decode(raw, datetime.now(UTC), previous)
        if report is None:
            self.report_notes.setText(
                "No recent report for this period. Choose Refresh AWS Costs to query tagged services."
            )
        else:
            self.display_report(report, True)

    def forget_costs(self):
        self.session_reports.clear()
        self.settings.remove("explorer")
        self.load_costs()

    def display_report(self, report, cached=False):
        self.report_card.show()
        end = report.end - timedelta(days=1)
        status = "AWS estimate" if report.estimated else "AWS reported"
        if report.total is None:
            status = "No tagged data"
        self.report_title.setText(
            f"{status} · Unblended USD · {report.start:%d %b} – {end:%d %b %Y}"
        )
        self.report_total.setText(money(report.total))
        last = report.last.isoformat() if report.last else "none"
        self.report_time.setText(
            f"{'Cached' if cached else 'Fetched'} {report.fetched:%d %b %H:%M UTC}  ·  Last tagged day {last}"
        )
        while self.services.count():
            self.services.takeAt(0).widget().deleteLater()
        values = sorted(report.services.items(), key=lambda item: -abs(item[1]))
        if report.dynamo is None:
            values.append(("Amazon DynamoDB", None))
        scale = max((abs(x) for x in report.services.values()), default=0)
        for i, (name, value) in enumerate(values):
            self.services.addWidget(label(name), i, 0)
            if value is not None and scale:
                bar = QProgressBar()
                bar.setTextVisible(False)
                bar.setRange(0, 1000)
                bar.setValue(int(abs(value) * 1000 / scale))
                bar.setAccessibleName(name + " · relative cost magnitude")
                self.services.addWidget(bar, i, 1)
            self.services.addWidget(label(money(value)), i, 2, Qt.AlignRight)
        hints = report.notes(self.view, datetime.now(UTC))
        hints.append(
            "Only tagged charges are shown. AWS may revise these amounts. AWS does not provide a billing refresh time here."
        )
        self.report_notes.setText(" ".join(hints))

    def remember_auditor(self, client):
        if self.remember.isChecked():
            self.settings.setValue("auditor", client.target.profile)
            self.settings.setValue("billing_view", client.billing_view)

    def fetch_costs(self):
        if self.busy or not self.view:
            return
        try:
            client = self.explorer()
        except ControlError as exc:
            self.status.setText(str(exc))
            return
        previous = self.month.currentIndex() == 1
        scope = "custom view" if client.billing_view else "primary view"
        if not self.confirm(
            f"Read tagged costs for {self.month.currentText().lower()} using the {scope}?\n\nAWS charges $0.01 per source for this single request. No retries or additional pages. This report cannot change your budget or pause Sync.",
            "Refresh AWS Costs",
        ):
            return

        def ready(report):
            self.remember_auditor(client)
            key = client.cache_key(previous)
            self.session_reports[key] = report.encode()
            if self.remember.isChecked():
                self.settings.setValue(key, report.encode())
            self.display_report(report)
            self.status.setText(
                f"Cost Explorer · {client.target.stack} · account ending {client.target.account[-4:]} · manual report"
            )

        self.run(
            "Checking the auditor role and fetching tagged costs…",
            partial(client.refresh, previous),
            ready,
            optional=True,
        )

    def check_tags(self):
        if self.busy or not self.view:
            return
        try:
            client = self.explorer()
        except ControlError as exc:
            self.status.setText(str(exc))
            return

        def ready(result):
            state, checks = result
            self.remember_auditor(client)
            issues = [k + " · " + v for k, v in checks.items() if v != "Matches"]
            tags = f"Billing key · {state}   |   {len(checks) - len(issues)}/{len(checks)} tags match   |   DynamoDB · {checks['Mailboxes']}"
            self.tag_status.setText(
                tags
                + "\n"
                + (
                    "   ·   ".join(issues)
                    if issues
                    else "Tag checks cannot verify charge attribution."
                )
            )
            self.status.setText(
                f"Tag check · {client.target.stack} · {datetime.now(UTC):%H:%M UTC}"
            )

        self.tag_status.setText("Checking the billing key and resource tags…")
        self.run(
            "Reading tags with the auditor role…",
            partial(audit, client),
            ready,
            optional=True,
        )

    def reject(self):
        if not self.busy:
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)

    def lock(self, message=None):
        self.control = self.view = None
        self.session_reports.clear()
        self.reset_explorer()
        self.login.show()
        self.tabs.hide()
        self.refresh_btn.hide()
        self.disconnect.hide()
        self.status.setText(
            message or "Relay administrator access · AWS permissions required"
        )

    def run(self, message, fn, done, *, optional=False):
        if self.busy:
            return
        self.busy = True
        for widget in (self.tabs, self.login, self.refresh_btn, self.disconnect):
            widget.setEnabled(False)
        self.status.setText(message)
        self.optional = optional
        self.callback = done
        self.worker = Operation()
        self.worker.finished.connect(self.finish, Qt.QueuedConnection)
        Thread(target=self.worker.run, args=(fn,), daemon=True).start()

    @Slot(object, str)
    def finish(self, result, error):
        done, self.callback = self.callback, None
        if done is None:
            return
        self.busy = False
        for widget in (self.tabs, self.login, self.refresh_btn, self.disconnect):
            widget.setEnabled(True)
        if error and self.optional:
            self.status.setText(error)
            self.reset_explorer()
        elif error:
            self.lock(error)
        else:
            done(result)

    def retire(self):
        # A retired tracker must never open an AWS confirmation or expose
        # results in demo mode when a previous request completes.
        self.callback = None
        self.done(QDialog.Rejected)

    def connect_aws(self):
        try:
            target = Target(
                **{k: item.text().strip() for k, item in self.inputs.items()}
            )
            self.control = self.factory(target)
        except ControlError as e:
            self.lock(str(e))
            return
        self.tabs.setCurrentIndex(0)
        self.refresh()

    def refresh(self, message=""):
        self.run(
            "Checking the AWS role, budgets and relay health…",
            self.control.refresh,
            lambda view: self.render(view, message if isinstance(message, str) else ""),
        )

    def render(self, view, message=""):
        self.view = view
        t = self.control.target
        for key in self.inputs:
            if self.remember.isChecked():
                self.settings.setValue(key, getattr(t, key))
            else:
                self.settings.remove(key)
        if not self.remember.isChecked():
            for field in ("auditor", "billing_view", "explorer"):
                self.settings.remove(field)
        self.reset_explorer()
        self.login.hide()
        self.tabs.show()
        self.refresh_btn.show()
        self.disconnect.show()
        self.status.setText(
            (message + " " if message else "")
            + f"{t.stack}  ·  {t.region}  ·  account ending {t.account[-4:]}  ·  {view.checked:%H:%M UTC}"
        )
        self.identity.setText(f"Verified role · {view.role}")
        while self.cards.count():
            self.cards.takeAt(0).widget().deleteLater()
        self.scope.blockSignals(True)
        self.warnings.blockSignals(True)
        self.scope.clear()
        self.warnings.clear()
        for kind, name in view.names.items():
            card = QFrame()
            card.setObjectName("card")
            col = QVBoxLayout(card)
            col.addWidget(label(kind + " · USD", "caption"))
            record = view.budgets.get(kind)
            if record:
                cost = record["actual"]
                limit = record["limit"]
                col.addWidget(
                    label(
                        "Unavailable"
                        if cost is None
                        else (
                            "<$0.01" if 0 < cost < Decimal(".01") else f"${cost:,.2f}"
                        ),
                        "value",
                    )
                )
                bar = QProgressBar()
                bar.setTextVisible(False)
                bar.setRange(0, 1000)
                if cost is not None:
                    bar.setValue(int(min(1000, max(0, cost * 1000 / Decimal(limit)))))
                else:
                    bar.hide()
                col.addWidget(bar)
                col.addWidget(label(f"of ${limit} monthly"))
                self.scope.addItem(f"{kind} · {name}", kind)
                for i, (alert, emails) in enumerate(record["alerts"] or []):
                    unit = "%" if alert["ThresholdType"] == "PERCENTAGE" else " USD"
                    text = f"{kind} · {alert['NotificationType'].title()} {alert['ComparisonOperator'].lower().replace('_', ' ')} {alert['Threshold']}{unit}"
                    self.warnings.addItem(text, (kind, i))
                if record["alerts"] is None:
                    col.addWidget(label("Warnings unavailable", "caption"))
            else:
                col.addWidget(label(view.status.get(kind, "Unavailable")))
            self.cards.addWidget(card, 1)
        self.scope.blockSignals(False)
        self.warnings.blockSignals(False)
        self.changed()
        self.warning_changed()
        for name, val in self.facts.items():
            value = view.status.get(name)
            if name == "Folder":
                value = active_folder(self.local)
            if isinstance(value, (int, float)):
                value = f"{value:,.2f}"
            val.setText(value or "Unavailable")

    def changed(self):
        kind = self.scope.currentData()
        if not kind or not self.view:
            return
        limit = self.view.budgets[kind]["limit"]
        self.current.setText(f"Current limit · ${limit} USD")
        self.amount.setText(limit)
        self.pause.setVisible(kind == "Relay")
        self.recovery.setVisible(kind == "Relay")
        self.pause.setChecked(self.view.policy.enabled)
        self.recovery.setCurrentIndex(self.recovery.findData(self.view.policy.delay))
        self.policy_note.setText(
            "Review creates a CloudFormation change set. A separate confirmation applies it. Recovery time changes affect future pauses. Already paused clients keep the saved retry time. Bills can exceed the limit."
            if kind == "Relay"
            else "This changes the existing AWS budget only. A fixed-dollar email threshold is independent. A percentage warning follows the new limit. Only the relay budget can pause Sync."
        )

    def warning_changed(self):
        choice = self.warnings.currentData()
        self.warn_btn.setEnabled(bool(choice))
        self.threshold.setEnabled(bool(choice))
        if not choice:
            self.recipients.setText(
                "No editable email warnings. Check the Overview or create one in AWS Budgets."
            )
            self.threshold.clear()
            self.unit.clear()
            return
        kind, index = choice
        alert, emails = self.view.budgets[kind]["alerts"][index]
        self.recipients.setText(self.view.names[kind] + " · " + ", ".join(emails))
        self.threshold.setText(str(alert["Threshold"]))
        self.unit.setText(
            "% of budget" if alert["ThresholdType"] == "PERCENTAGE" else "USD"
        )

    def confirm(self, text, title="Confirm AWS change"):
        t = self.control.target
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setWindowModality(Qt.WindowModal)
        box.setTextFormat(Qt.PlainText)
        box.setText(f"{t.account} · {t.region} · {t.stack}\n\n{text}")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        return box.exec() == QMessageBox.Yes

    def save(self):
        try:
            amount = usd(self.amount.text().strip())
        except ControlError as e:
            self.status.setText(str(e))
            return
        kind = self.scope.currentData()
        v = self.view
        old = v.budgets[kind]["limit"]
        detail = f"{v.names[kind]}\nMonthly USD limit from {old} to {amount}."
        if kind != "Relay":
            if amount == old:
                self.status.setText("No changes to save.")
            elif self.confirm(detail + "\nUpdate this budget now?"):
                self.run(
                    "Updating the selected budget…",
                    partial(self.control.update_limit, v, kind, amount),
                    lambda _: self.refresh("Budget saved."),
                )
            return
        policy = Policy(
            amount,
            self.pause.isChecked(),
            self.recovery.currentData() if self.pause.isChecked() else v.policy.delay,
        )
        if policy == v.policy:
            self.status.setText("No changes to save.")
            return

        def describe(p):
            return (
                "Warning only"
                if not p.enabled
                else f"Auto-pause · recover on day 1 at {p.delay // 60:02d}:{p.delay % 60:02d} UTC"
            )

        detail += f"\nBefore · {describe(v.policy)}\nAfter · {describe(policy)}"

        def ready(plan):
            self.status.setText("Change set ready for review.")
            if self.confirm(
                detail
                + "\n\nIn-place changes · "
                + ", ".join(plan[1])
                + "\n"
                + plan[0].split("/")[-2]
                + "\n\nApply this change set? Cancel leaves it unexecuted in AWS."
            ):
                self.run(
                    "Updating CloudFormation and checking the saved settings…",
                    partial(self.control.execute, v, policy, plan),
                    lambda _: self.refresh("Relay settings verified."),
                )
            else:
                self.status.setText(
                    "No changes applied. The unexecuted change set remains in CloudFormation."
                )

        if self.confirm(
            detail
            + "\n\nCreate a change set to review? This step does not apply the settings."
        ):
            self.run(
                "Preparing a change set against the current relay template…",
                partial(self.control.review, v, policy),
                ready,
            )

    def save_alert(self):
        try:
            value = usd(self.threshold.text().strip())
        except ControlError as e:
            self.status.setText(str(e))
            return
        kind, index = self.warnings.currentData()
        v = self.view
        alert, emails = v.budgets[kind]["alerts"][index]
        if Decimal(value) == Decimal(str(alert["Threshold"])):
            self.status.setText("No changes to save.")
            return
        if self.confirm(
            f"{v.names[kind]}\n{self.warnings.currentText()}\nNew threshold · {value} {self.unit.text()}\nRecipients · {', '.join(emails)}\n\nUpdate this warning?"
        ):
            self.run(
                "Updating the selected email warning…",
                partial(self.control.update_alert, v, kind, index, value),
                lambda _: self.refresh("Email threshold saved."),
            )
