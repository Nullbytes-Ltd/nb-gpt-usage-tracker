"""Read-only, short-lived Codex stdio client. No login, token or thread requests."""

import json
import hmac
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime, UTC, date


def find_cli():
    name = "codex.exe" if sys.platform == "win32" else "codex"
    for folder in os.get_exec_path() + [
        "/Applications/Codex.app/Contents/Resources",
        "/opt/homebrew/bin",
        "/usr/local/bin",
        str(Path.home() / ".local/bin"),
    ]:
        if not Path(folder).is_absolute():
            continue
        file = Path(folder) / name
        if file.is_file() and os.access(file, os.X_OK):
            return str(file)
    if sys.platform == "win32":
        shell = (
            Path(os.environ["SystemRoot"])
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        result = subprocess.run(
            [
                str(shell),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1).InstallLocation",
            ],
            capture_output=True,
            timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        folder = result.stdout.decode(errors="replace").strip()
        exe = Path(folder) / "app/resources/codex.exe"
        if exe.is_absolute() and exe.is_file():
            return str(exe)
    raise FileNotFoundError("Codex CLI unavailable")


def normalize(account, limits, usage, salt=None):
    now = datetime.now(UTC)
    value = account.get("account")
    if not value:
        return {"state": "Signed out"}
    kind = {
        "chatgpt": "ChatGPT",
        "apiKey": "API key",
        "amazonBedrock": "Amazon Bedrock",
        "gcp": "Google Cloud",
    }.get(value.get("type"), "Other")
    plan = value.get("planType")
    plans = {
        "free",
        "go",
        "plus",
        "pro",
        "prolite",
        "promax",
        "team",
        "business",
        "enterprise",
        "edu",
        "edu_plus",
        "edu_pro",
        "sci",
        "sci_plus",
        "self_serve_business_prolite",
        "self_serve_business_usage_based",
        "enterprise_cbp_automation",
        "enterprise_cbp_usage_based",
        "ent26",
        "hc_consumption",
        "finserv",
        "law",
    }
    state = {
        "state": "Connected",
        "method": kind,
        "plan": plan.replace("_", " ").title()
        if isinstance(plan, str) and plan in plans
        else None,
        "observed": now.isoformat(),
        "windows": [],
        "daily": [],
    }

    identity = value.get("accountId") or value.get("email") or account.get("userId")
    if salt and isinstance(identity, str) and identity.strip():
        state["profile"] = hmac.digest(
            salt, identity.strip().casefold().encode(), "sha256"
        ).hex()[:12]

    def count(n):
        return n if type(n) is int and 0 <= n <= 9007199254740991 else None

    state["lifetime"] = count((usage.get("summary") or {}).get("lifetimeTokens"))
    for entry in usage.get("dailyUsageBuckets") or []:
        try:
            day = date.fromisoformat(entry["startDate"])
            tokens = count(entry.get("tokens"))
            if tokens is not None:
                state["daily"].append({"day": day.isoformat(), "tokens": tokens})
        except (ValueError, TypeError, KeyError):
            continue
    state["daily"] = sorted(state["daily"], key=lambda d: d["day"])[-30:]
    snapshot = limits.get("rateLimits") or {}
    for key in ("primary", "secondary"):
        win = snapshot.get(key) or {}
        minutes = count(win.get("windowDurationMins"))
        used = win.get("usedPercent")
        try:
            reset = datetime.fromtimestamp(win["resetsAt"], UTC)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
        if (
            not minutes
            or type(used) not in (int, float)
            or not 0 <= used <= 100
            or reset <= now
        ):
            continue
        state["windows"].append(
            dict(
                source="Codex account",
                window={300: "5 hours", 10080: "Weekly", 1440: "Daily"}.get(
                    minutes, f"{minutes} min"
                ),
                observed=state["observed"],
                reset=reset.isoformat(),
                used_percent=used,
            )
        )
    return state


def read_account(stop, executable="", salt=None):
    cli = executable or find_cli()
    if not Path(cli).is_absolute() or (
        sys.platform == "win32" and Path(cli).suffix.lower() != ".exe"
    ):
        raise ValueError("Select the native Codex executable")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("NB_", "TRACKER_", "_PYI")) and k != "DATABASE_URL"
    }
    proc = subprocess.Popen(
        [cli, "app-server", "--listen", "stdio://"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        cwd=Path.home(),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    inbox = queue.SimpleQueue()

    def read():
        try:
            for line in proc.stdout:
                try:
                    msg = json.loads(line)
                    if (
                        isinstance(msg, dict)
                        and type(msg.get("id")) is int
                        and "method" not in msg
                    ):
                        inbox.put(msg)
                except (ValueError, RecursionError):
                    continue
        finally:
            inbox.put(None)

    def send(message):
        proc.stdin.write(json.dumps(message).encode() + b"\n")
        proc.stdin.flush()

    def rpc(i, method, params):
        send(dict(id=i, method=method, params=params))
        deadline = time.monotonic() + 12
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                reply = inbox.get(timeout=0.15)
            except queue.Empty:
                continue
            if reply is None:
                raise RuntimeError("Codex unavailable")
            if reply["id"] == i:
                if "error" in reply and i <= 2:
                    raise RuntimeError("Unsupported Codex")
                return reply.get("result") or {}
        if i <= 2 or stop.is_set():
            raise TimeoutError
        return {}

    threading.Thread(target=read, daemon=True).start()
    try:
        rpc(
            1,
            "initialize",
            {
                "clientInfo": {
                    "name": "token_cat",
                    "title": "Token Cat",
                    "version": "0.7.3",
                }
            },
        )
        send({"method": "initialized"})
        account = rpc(2, "account/read", {"refreshToken": False})
        if (account.get("account") or {}).get("type") != "chatgpt":
            return normalize(account, {}, {})
        limits = rpc(3, "account/rateLimits/read", {})
        usage = rpc(4, "account/usage/read", {})
        return normalize(account, limits, usage, salt)
    finally:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
