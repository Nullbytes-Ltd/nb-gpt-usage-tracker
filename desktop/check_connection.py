"""Exercise Qt networking with a temporary authenticated tracker instance."""

import os
import sys
from PySide6.QtCore import Qt
import socket

import threading
import time

import uvicorn
from tracker.api import create
from companion import Tracker, QApplication


def wait():
    deadline = time.monotonic() + 12
    while widget.reply is not None:
        app.processEvents()
        if time.monotonic() > deadline:
            raise TimeoutError
        time.sleep(0.01)


def check_modeless_panel(app, tracker, root, until):
    from PySide6.QtCore import QEvent, QPoint, QSettings
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest
    from unittest.mock import Mock, patch

    tracker.cost_action.trigger()
    panel = tracker.cost_window
    assert panel.isVisible() and not panel.isModal()
    tracker.cost_action.trigger()
    assert tracker.cost_window is panel
    started, release = threading.Event(), threading.Event()

    def wait_for_aws():
        started.set()
        release.wait(10)

    finished = Mock()
    widget = tracker.widget
    pos = widget.pos()
    try:
        panel.run("Checking test data", wait_for_aws, finished)
        until(started.is_set)
        assert panel.busy and app.activeModalWidget() is None
        # Use a private preferences file so the drag cannot move the user's widget.
        store = QSettings(str(root / "widget-test.ini"), QSettings.IniFormat)
        with patch.object(widget, "settings", store):
            at = QPoint(70, 50)
            offset = QPoint(-12, 9)
            QTest.mousePress(widget, Qt.LeftButton, Qt.NoModifier, at)
            assert widget.drag is not None
            move = QMouseEvent(
                QEvent.MouseMove,
                at + offset,
                widget.mapToGlobal(at + offset),
                Qt.NoButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            app.sendEvent(widget, move)
            QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, at)
            assert (widget.pos() - pos - offset).manhattanLength() <= 2
            assert store.contains("position") and widget.drag is None
            widget.move(pos)
    finally:
        release.set()
    until(lambda: not panel.busy)
    finished.assert_called_once_with(None)
    panel.close()
    assert tracker.cost_window is None
    tracker.cost_action.trigger()
    assert tracker.cost_window is not None and tracker.cost_window is not panel
    # A connection switch during a slow request must discard its result.
    stale = Mock()
    completed = threading.Event()
    started.clear()
    release.clear()
    tracker.cost_window.run("Checking test data", wait_for_aws, stale)
    tracker.cost_window.worker.finished.connect(
        lambda *_: completed.set(), Qt.DirectConnection
    )
    until(started.is_set)
    tracker.close_cost_panel()
    assert tracker.cost_window is None
    release.set()
    until(completed.is_set)
    app.processEvents()
    stale.assert_not_called()
    print("Widget drag and single non-modal panel during AWS refresh passed")


def check_manual_refresh(app):
    import tempfile
    from datetime import UTC, datetime, timedelta
    from pathlib import Path
    from unittest.mock import patch
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    import httpx

    def until(done):
        end = time.monotonic() + 15
        while not done():
            app.processEvents()
            if time.monotonic() > end:
                raise TimeoutError("Manual refresh did not complete")
            time.sleep(0.01)

    calls = []

    def profile(*args):
        calls.append(True)
        now = datetime.now(UTC)
        return dict(
            state="Connected",
            windows=[
                dict(
                    source="Codex account",
                    window="Weekly",
                    observed=now.isoformat(),
                    reset=(now + timedelta(days=1)).isoformat(),
                    used_percent=10 * len(calls),
                )
            ],
        )

    with (
        tempfile.TemporaryDirectory() as temp,
        patch.dict(
            os.environ,
            {
                "NB_DATA_DIR": temp,
                "TRACKER_URL": "",
                "NB_OPENAI_ADMIN_KEY": "",
                "NB_CODEX_SESSIONS": "",
            },
        ),
        patch("embedded.read_account", side_effect=profile),
    ):
        root = Path(temp)
        (root / "codex.enabled").write_bytes(b"no")
        (root / "sources.json").write_text('{"account":true}')
        t = Tracker()
        t.timer.stop()
        try:
            until(
                lambda: t.reply is None and t.local.account.get("state") == "Connected"
            )
            check_modeless_panel(app, t, root, until)
            with httpx.Client(
                base_url=t.base,
                trust_env=False,
                headers={"Authorization": "Bearer " + t.key},
            ) as client:
                assert (
                    client.post(
                        "/api/refresh", headers={"Origin": "https://unrelated.example"}
                    ).status_code
                    == 403
                )
                assert (
                    client.post(
                        "/api/desktop/sync",
                        json={"action": "simulate"},
                        headers={"Origin": "https://unrelated.example"},
                    ).status_code
                    == 403
                )
                assert client.post(
                    "/api/desktop/sync", json={"action": "simulate"}
                ).json() == {"tokens": 120, "conflicts": 1, "duplicates": 1}
                row = dict(
                    id="manual",
                    model="gpt-5-mini",
                    at=datetime.now(UTC).isoformat(),
                    execution="one",
                    project="example",
                    agent="worker",
                    usage=dict(prompt_tokens=70, completion_tokens=10),
                )
                client.post("/api/openai", json=row).raise_for_status()
                button = t.widget.refresh_button
                QTest.mouseClick(button, Qt.LeftButton)
                assert not button.isEnabled() and not t.refresh_action.isEnabled()
                button.click()
                until(lambda: t.reply is None and button.isEnabled())
                assert (
                    t.widget.data["tokens"] == 80 and t.widget.data["remaining"] == 80
                )
                assert len(calls) == 2 and t.widget.data["last_success"]
                assert not t.widget.data["issues"]
                assert not t.widget.grab().isNull()
                t.refresh_action.trigger()
                until(lambda: t.reply is None and button.isEnabled())
                assert len(calls) == 3 and t.widget.data["remaining"] == 70
                assert t.widget.data["tokens"] == 80
                from backup_dialog import BackupCenter, QMessageBox
                import backups

                center = BackupCenter(t, root)
                assert "1 usage events" in center.status.text()
                center.local()
                snap = next((root / "backups").glob("manual-*.db"))
                client.post(
                    "/api/openai", json=dict(row, id="later")
                ).raise_for_status()
                assert backups.inspect(root / "usage.db")["event"] == 2
            with (
                patch(
                    "backup_dialog.QFileDialog.getOpenFileName",
                    return_value=(str(snap), ""),
                ),
                patch(
                    "backup_dialog.QMessageBox.question",
                    return_value=QMessageBox.Cancel,
                ) as confirm,
            ):
                center.restore()
                assert backups.inspect(root / "usage.db")["event"] == 2
                confirm.return_value = QMessageBox.Yes
                center.restore()
                until(lambda: t.reply is None and len(calls) == 4)
                assert t.widget.data["tokens"] == 80
                assert backups.inspect(root / "usage.db")["event"] == 1
                assert (
                    backups.inspect(next(snap.parent.glob("before-restore-*.db")))[
                        "event"
                    ]
                    == 2
                )
                assert t.local and t.local.options["account"]
                center.close()
                t.cost_panel()
                assert t.cost_window is not None
                # Demo refresh never wakes the account or real collectors.
                t.demoBox.setChecked(True)
                t.connect()
                assert t.cost_window is None
                until(lambda: t.reply is None)
                t.refresh_action.trigger()
                until(lambda: t.reply is None and button.isEnabled())
                assert len(calls) == 4 and t.widget.data["demo"]
        finally:
            t.tray.hide()
            t.widget.hide()
            t.stop()
    print(
        "Manual widget and tray refresh, allowance, origin guard, backup, restore and demo isolation passed"
    )


def check_cost_panel(app):
    import tempfile
    from datetime import UTC, datetime
    from decimal import Decimal
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock, patch

    from PySide6.QtCore import QSettings
    from aws_costs import ControlError, Policy, Snapshot
    from cost_panel import CostPanel

    def wait_operation():
        deadline = time.monotonic() + 10
        while panel.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert not panel.busy
        app.processEvents()

    def preview(name):
        app.processEvents()
        if os.getenv("COST_PREVIEW"):
            assert panel.grab().save(
                str(Path(os.environ["COST_PREVIEW"]) / (name + ".png"))
            )

    with tempfile.TemporaryDirectory() as temp:
        local = SimpleNamespace(
            sync=True,
            sharing=SimpleNamespace(result={"state": "Sharing on", "peers": [{}]}),
        )
        service = Mock()
        names = {
            "Relay": "sample-relay-us-east-1",
            "Account": "All services",
            "DynamoDB": "Database",
        }
        view = Snapshot(
            "stack",
            "revision",
            "principal",
            "ExampleOperator",
            (),
            Policy("2.00", True, 0),
            names,
            {},
            {
                "Reads": 12043.5,
                "Writes": 87,
                "Probe": "OK",
                "API errors": "OK",
                "Gate": "Open · pause enabled",
            },
            datetime(2026, 1, 1, 13, 35, tzinfo=UTC),
        )
        warning = {
            "ThresholdType": "ABSOLUTE_VALUE",
            "NotificationType": "ACTUAL",
            "ComparisonOperator": "GREATER_THAN",
            "Threshold": 2,
        }
        for kind, cost, limit in [
            ("Relay", "0.38", "2.00"),
            ("Account", "12.45", "50.00"),
            ("DynamoDB", "0.02", "0.50"),
        ]:
            view.budgets[kind] = {
                "actual": Decimal(cost),
                "limit": limit,
                "alerts": [(warning, ["operator@example.org"])]
                if kind == "Relay"
                else [],
            }
        service.refresh.return_value = view
        service.review.return_value = ("example/plan/id", ("RelayBudget",))

        def fake(target):
            service.target = target
            return service

        settings = QSettings(str(Path(temp) / "settings.ini"), QSettings.IniFormat)
        panel = CostPanel(local, factory=fake, settings=settings)
        panel.show()
        assert panel.tabs.isHidden() and not service.refresh.called
        panel.inputs["account"].setText("123456789012")
        panel.inputs["stack"].setText("sample")
        panel.inputs["profile"].setText("sample-admin")
        panel.inputs["account_budget"].setText("All services")
        panel.inputs["dynamo_budget"].setText("Database")
        preview("connect")
        panel.connect_aws()
        wait_operation()
        assert not panel.tabs.isHidden() and panel.login.isHidden()
        assert not settings.allKeys() and panel.scope.count() == 3
        assert "1 remote" in panel.facts["Folder"].text()
        assert panel.facts["Reads"].text() == "12,043.50"
        preview("overview")
        panel.tabs.setCurrentIndex(1)
        panel.recovery.setCurrentIndex(1)
        panel.amount.setText("3.50")
        preview("settings")
        with patch.object(panel, "confirm", side_effect=[True, False]):
            panel.save_btn.click()
            wait_operation()
            service.review.assert_called_once_with(view, Policy("3.50", True, 15))
            service.execute.assert_not_called()
        panel.scope.setCurrentIndex(1)
        assert panel.pause.isHidden() and panel.amount.text() == "50.00"
        panel.tabs.setCurrentIndex(2)
        assert "operator@example.org" in panel.recipients.text()
        panel.threshold.setText("1.75")
        preview("warnings")
        with patch.object(panel, "confirm", return_value=True):
            panel.warn_btn.click()
            wait_operation()
            service.update_alert.assert_called_once_with(view, "Relay", 0, "1.75")
        # No real sign-in, API charge or preference storage in this test.
        from cost_explorer import Explorer, Report, period
        from datetime import timedelta

        now = datetime.now(UTC)
        view.checked = now
        start, end = period(now, False)
        sample = Report(
            now,
            start,
            end,
            end - timedelta(days=1),
            True,
            {
                "AWS Lambda": Decimal("0.24"),
                "Amazon API Gateway": Decimal("0.12"),
                "Amazon DynamoDB": Decimal("0.02"),
            },
        )
        with (
            patch.object(Explorer, "refresh", return_value=sample) as paid,
            patch(
                "cost_panel.audit",
                return_value=(
                    "Active",
                    {
                        key: "Matches"
                        for key in (
                            "Mailboxes",
                            "Gateway",
                            "GatewayApiGatewayDefaultStage",
                            "Relay",
                            "RelayRole",
                            "Probe",
                            "ProbeRole",
                            "Logs",
                            "ProbeLogs",
                            "ProbeHeartbeat",
                            "OperatorAlerts",
                            "AvailabilityAlarm",
                            "ApiErrors",
                            "RelayBudget",
                        )
                    },
                ),
            ) as tags,
        ):
            panel.tabs.setCurrentIndex(3)
            panel.refresh_btn.click()
            wait_operation()
            panel.audit_btn.click()
            wait_operation()
            tags.assert_called_once()
            assert "DynamoDB · Matches" in panel.tag_status.text()
            with patch.object(panel, "confirm", return_value=False):
                panel.explore_btn.click()
            paid.assert_not_called()
            panel.remember.setChecked(True)
            with patch.object(panel, "confirm", return_value=True):
                panel.explore_btn.click()
                panel.explore_btn.click()
                wait_operation()
            paid.assert_called_once_with(False)
            assert (
                panel.report_total.text() == "$0.38"
                and "estimate" in panel.report_title.text()
            )
            assert panel.services.count() == 9 and "Fetched" in panel.report_time.text()
            preview("explorer")
            panel.month.setCurrentIndex(1)
            assert panel.report_card.isHidden()
            panel.session_reports.clear()
            panel.month.setCurrentIndex(0)
            assert (
                "Cached" in panel.report_time.text()
                and not panel.report_card.isHidden()
            )
            panel.auditor.setText("other")
            assert panel.report_card.isHidden()
            panel.auditor.setText("token-cat-auditor")
            assert not panel.report_card.isHidden()
            paid.side_effect = ControlError("Auditor unavailable")
            with patch.object(panel, "confirm", return_value=True):
                panel.explore_btn.click()
                wait_operation()
            assert "Auditor unavailable" in panel.status.text() and panel.view is view
            assert (
                "Cached" in panel.report_time.text()
                and not panel.report_card.isHidden()
            )
            panel.forget_btn.click()
            assert panel.report_card.isHidden() and not any(
                k.startswith("explorer/") for k in settings.allKeys()
            )
            assert paid.call_count == 2
            panel.remember.setChecked(False)
            panel.tabs.setCurrentIndex(0)
        print(
            "Manual Cost Explorer, confirmed fees, tag status, cache isolation and recovery passed"
        )
        service.refresh.side_effect = ControlError("Sign in again")
        panel.refresh_btn.click()
        wait_operation()
        assert (
            panel.tabs.isHidden()
            and panel.view is None
            and "Sign in again" in panel.status.text()
        )
        panel.close()
        panel.deleteLater()
        app.processEvents()
    print(
        "AWS operator panel, budget preview, cancelled execution, warning edit and revoked access passed"
    )


def check_dual_refresh():
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from embedded import Local
    from sharing import Exchange

    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        folder = path / "shared"
        config = {
            "folder": str(folder),
            "device": "a" * 32,
            "name": "Test PC",
            "code": "a" * 64,
        }
        local = Local(
            path / "data",
            False,
            {
                "sharing_mode": "sync",
                "drive_backup": True,
                "sharing": config,
            },
        )
        try:
            events = [
                {
                    "source": "Codex local",
                    "chat": "synthetic",
                    "id": "test",
                    "quality": "measured",
                    "at": "2026-12-01T10:00:00+00:00",
                    "input": 42,
                    "output": 1,
                    "estimate": None,
                }
            ]
            with patch.object(local.sync, "force", wraps=local.sync.force) as refresh:
                assert local.manual_refresh(events) == ["Shared folder"]
                folder.mkdir()
                assert local.manual_refresh(events) == []
                assert refresh.call_count == 2
            mac = Exchange(dict(config, device="b" * 32, name="Test Mac"))
            try:
                assert mac.exchange([])["peers"][0]["rows"][0][3:5] == [42, 1]
            finally:
                mac.close()
        finally:
            local.close()
    print("Both transports refreshed and the offline backup folder recovered")


if __name__ == "__main__":
    import faulthandler

    faulthandler.dump_traceback_later(75, repeat=True)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    os.environ["TRACKER_URL"] = f"http://127.0.0.1:{sock.getsockname()[1]}"
    os.environ["TRACKER_TOKEN"] = "wrong"
    api = create(
        "sqlite:///file:traytest?mode=memory&cache=shared&uri=true&check_same_thread=false",
        "test",
    )
    server = uvicorn.Server(uvicorn.Config(api, log_level="error"))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    for _ in range(500):
        if server.started:
            break
        time.sleep(0.01)
    assert server.started
    print("Local test server ready")
    app = QApplication([])
    print("Qt platform", app.platformName())
    from sources import SharingSetup

    check_cost_panel(app)
    check_dual_refresh()
    setup = SharingSetup({}, True)
    assert setup.choices["folder"].isChecked() and not setup.logs.isChecked()
    setup.choices["sync"].click()
    setup.next.click()
    assert setup.options["sharing_mode"] == "sync" and not setup.options["drive_backup"]
    setup = SharingSetup({"sharing": {"name": "existing"}, "sharing_mode": "sync"})
    assert not setup.backup.isChecked() and not setup.backup.isHidden()
    setup.backup.click()
    assert not setup.backup_note.isHidden()
    assert "backup folder" in setup.next.text()
    setup.configure_sharing = lambda: False
    setup.next.click()
    assert not setup.result() and "drive_backup" not in setup.options
    setup.configure_sharing = lambda: True
    setup.next.click()
    assert setup.options["drive_backup"] and setup.options["sharing_mode"] == "sync"
    setup = SharingSetup(setup.options)
    assert setup.backup.isChecked()
    setup.choices["local"].click()
    assert setup.backup.isHidden()
    setup.next.click()
    assert not setup.options["drive_backup"]
    setup = SharingSetup({"sharing": {"name": "existing"}})
    assert setup.choices["folder"].isChecked()
    setup.choices["local"].click()
    setup.next.click()
    assert (
        setup.options["sharing_mode"] == "local"
        and setup.options["sharing"]["name"] == "existing"
    )
    widget = Tracker()
    print("Tray and widget initialized")
    wait()
    assert "rejected" in widget.status.text()
    widget.token.setText("test")
    widget.connect()
    wait()
    assert widget.metrics[0].text().endswith("—")
    assert widget.widget.data["tokens"] is None
    assert widget.timer.interval() == 5000
    widget.demoBox.setChecked(True)
    widget.connect()
    wait()
    assert widget.status.text().startswith("DEMO")
    assert widget.widget.data["demo"] and widget.widget.data["tokens"] > 0
    assert not widget.widget.grab().isNull()
    if sys.platform == "darwin":
        assert widget.widget.testAttribute(Qt.WA_MacAlwaysShowToolWindow)
        assert not widget.widget.windowFlags() & Qt.Tool == Qt.Tool
    assert widget.tray.contextMenu() is widget.menu
    widget.sync_menu()
    assert widget.visibility.text() == "Hide Token Cat"
    widget.visibility.trigger()
    assert not widget.widget.isVisible()
    widget.sync_menu()
    assert widget.visibility.text() == "Show Token Cat"
    widget.visibility.trigger()
    assert widget.widget.isVisible()
    before = widget.widget.pinned
    for wanted in (not before, before):
        widget.pin_action.trigger()
        widget.sync_menu()
        assert widget.pin_action.isChecked() == wanted
        assert bool(widget.widget.windowFlags() & Qt.WindowStaysOnTopHint) == wanted
    if os.getenv("WIDGET_PREVIEW"):
        assert widget.widget.grab().save(os.environ["WIDGET_PREVIEW"])
    assert not widget.metrics[0].text().endswith("—")
    assert "Codex" in str([item.text() for item in widget.notices])
    server.should_exit = True
    thread.join(5)
    widget.refresh()
    wait()
    assert "Offline" in widget.status.text() and not widget.metrics[0].isVisible()
    assert widget.widget.data is None
    widget.tray.hide()
    check_manual_refresh(app)
    faulthandler.cancel_dump_traceback_later()
    del api, server, thread
    import gc

    gc.collect()
    print("Authentication, live, demo and offline checks passed")
