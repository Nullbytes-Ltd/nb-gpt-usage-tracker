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
                # Demo refresh never wakes the account or real collectors.
                t.demoBox.setChecked(True)
                t.connect()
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
