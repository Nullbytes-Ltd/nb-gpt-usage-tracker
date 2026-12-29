"""One manual scan at a time per tracker. Never put tokens or raw exceptions in status."""

from datetime import datetime, UTC
from threading import Lock, Thread


class Refresh:
    def __init__(self, scan, after_scan=None):
        self.scan = scan
        self.after_scan = after_scan
        self.lock = Lock()
        self.thread = None
        self.stopped = False
        self.status = dict(running=False, completed=None, success=None, issues=[])

    def start(self):
        with self.lock:
            if not self.stopped and not self.status["running"]:
                self.status = dict(self.status, running=True, issues=[])
                self.thread = Thread(
                    target=self.run, name="manual-refresh", daemon=True
                )
                self.thread.start()
            return self.status

    def run(self):
        issues = []
        try:
            issues.extend(self.scan())
        except Exception:
            issues.append("Local sessions")
        try:
            if self.after_scan and not self.stopped:
                issues.extend(self.after_scan())
        except Exception:
            issues.append("Desktop sources")
        now = datetime.now(UTC).isoformat()
        with self.lock:
            self.status = dict(
                running=False,
                completed=now,
                success=self.status["success"] if issues else now,
                issues=issues,
            )

    def close(self):
        with self.lock:
            self.stopped = True
        if self.thread:
            self.thread.join(3)
