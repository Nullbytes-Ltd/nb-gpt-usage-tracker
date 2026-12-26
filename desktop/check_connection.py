"""Exercise Qt networking with a temporary authenticated tracker instance."""

import os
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
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    os.environ["TRACKER_URL"] = f"http://127.0.0.1:{sock.getsockname()[1]}"
    os.environ["TRACKER_TOKEN"] = "wrong"
    api = create("sqlite:///file:traytest?mode=memory&cache=shared&uri=true", "test")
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
    app = QApplication([])
    widget = Tracker()
    wait()
    assert "rejected" in widget.status.text()
    widget.token.setText("test")
    widget.connect()
    wait()
    assert widget.metrics[0].text().endswith("—")
    widget.demoBox.setChecked(True)
    widget.connect()
    wait()
    assert widget.status.text().startswith("DEMO")
    assert not widget.metrics[0].text().endswith("—")
    assert "Codex" in str([item.text() for item in widget.notices])
    server.should_exit = True
    thread.join(5)
    widget.refresh()
    wait()
    assert "Offline" in widget.status.text() and not widget.metrics[0].isVisible()
    widget.tray.hide()
    del api, server, thread
    import gc

    gc.collect()
    print("Authentication, live, demo and offline checks passed")
