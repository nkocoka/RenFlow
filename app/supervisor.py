"""Keep a RenFlow worker alive and restart it daily or after a hang."""

from __future__ import annotations

import ctypes
import datetime as dt
import logging
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
import webbrowser

from .network import is_wildcard, lan_ipv4_addresses

logger = logging.getLogger("renflow.supervisor")


def disable_quick_edit() -> None:
    """Stop Windows QuickEdit from pausing the server when text is selected."""

    if os.name != "nt":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.c_uint()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return
        enable_quick_edit = 0x0040
        enable_extended_flags = 0x0080
        mode.value = (mode.value & ~enable_quick_edit) | enable_extended_flags
        kernel32.SetConsoleMode(handle, mode)
    except (AttributeError, OSError, TypeError):
        logger.debug("Console QuickEdit mode could not be disabled", exc_info=True)


def find_free_port(host: str, preferred: int, attempts: int = 20) -> int:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    for port in range(preferred, preferred + attempts):
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"No free TCP port found in range {preferred}-{preferred + attempts - 1}")


def parse_restart_time(value: str) -> tuple[int, int]:
    try:
        hour_text, minute_text = value.strip().split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour, minute
    except (AttributeError, ValueError):
        pass
    return 0, 0


def next_restart_at(now: dt.datetime, restart_time: str) -> dt.datetime:
    hour, minute = parse_restart_time(restart_time)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += dt.timedelta(days=1)
    return target


def _health_ok(port: int, timeout: float) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=timeout) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def _stop_process(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=6)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


def run_supervisor(
    *,
    worker_base: list[str],
    worker_args: list[str],
    host: str,
    port: int,
    restart_time: str,
    open_browser: bool = False,
    health_interval: float = 10.0,
    health_timeout: float = 3.0,
    failure_threshold: int = 4,
    startup_grace: float = 45.0,
) -> int:
    """Run a worker process and supervise it until the user stops the console."""

    disable_quick_edit()
    preferred_port = port
    restart_at = next_restart_at(dt.datetime.now(), restart_time)
    proc: subprocess.Popen | None = None
    started = 0.0
    failures = 0
    browser_opened = False
    current_port = port

    print("=" * 68)
    print("  RenFlow supervisor")
    print(f"  Host        : {host}")
    print(f"  Daily restart: {restart_time} (local time)")
    print(f"  Watchdog    : health check every {int(health_interval)}s, "
          f"restart after {failure_threshold} failures")
    print("  Stop        : press Ctrl+C in this window")
    print("=" * 68)
    if is_wildcard(host):
        print("WARNING: RenFlow is reachable from the local network. Complete /setup immediately.")

    try:
        while True:
            if proc is None or proc.poll() is not None:
                if proc is not None:
                    print(f"[supervisor] worker exited with code {proc.returncode}; restarting...")
                    _stop_process(proc)
                current_port = find_free_port(host, preferred_port)
                command = worker_base + [
                    "--worker",
                    "--host", host,
                    "--port", str(current_port),
                    *worker_args,
                ]
                print(f"[supervisor] starting worker on {host}:{current_port}")
                if is_wildcard(host):
                    for address in lan_ipv4_addresses():
                        print(f"[supervisor] LAN URL: http://{address}:{current_port}")
                proc = subprocess.Popen(command, env=os.environ.copy(), cwd=os.getcwd())
                started = time.monotonic()
                failures = 0
                time.sleep(1.0)

            now = dt.datetime.now()
            if now >= restart_at:
                print(f"[supervisor] daily restart at {restart_time}; replacing worker...")
                _stop_process(proc)
                proc = None
                failures = 0
                restart_at = next_restart_at(now, restart_time)
                time.sleep(1.0)
                continue

            if time.monotonic() - started >= startup_grace:
                if _health_ok(current_port, health_timeout):
                    failures = 0
                else:
                    failures += 1
                    print(f"[supervisor] health check failed ({failures}/{failure_threshold})")
                    if failures >= failure_threshold:
                        print("[supervisor] worker looks hung; restarting...")
                        _stop_process(proc)
                        proc = None
                        failures = 0
                        time.sleep(1.0)
                        continue
            if (
                open_browser
                and not browser_opened
                and time.monotonic() - started >= 1.5
                and _health_ok(current_port, health_timeout)
            ):
                try:
                    webbrowser.open(f"http://127.0.0.1:{current_port}", new=2)
                except (OSError, webbrowser.Error):
                    logger.debug("Could not open browser", exc_info=True)
                browser_opened = True
            time.sleep(health_interval)
    except KeyboardInterrupt:
        print("\n[supervisor] stopping RenFlow...")
        return 0
    finally:
        _stop_process(proc)
