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

    setup = SharingSetup({}, True)
    assert setup.choices["folder"].isChecked() and not setup.logs.isChecked()
    setup.choices["sync"].click()
    setup.next.click()
    assert setup.options["sharing_mode"] == "sync"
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
    faulthandler.cancel_dump_traceback_later()
    del api, server, thread
    import gc

    gc.collect()
    print("Authentication, live, demo and offline checks passed")
