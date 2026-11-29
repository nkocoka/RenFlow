"""Portable Windows launcher for RenFlow.

Run from source with ``python run_renflow.py`` or build a standalone
``RenFlow.exe`` with ``python -m PyInstaller --clean --noconfirm renflow.spec``.
The first launch creates the writable ``data/`` workspace next to the executable.
"""

from __future__ import annotations

import argparse
import logging
import multiprocessing
import os
import socket
import threading
import time
import traceback
import webbrowser
from pathlib import Path

from app.network import wildcard_notice

logger = logging.getLogger("renflow.launcher")


def _find_port(host: str, preferred: int, attempts: int = 20) -> int:
    for port in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"No free TCP port found in range {preferred}-{preferred + attempts - 1}")


def _open_browser_when_ready(host: str, port: int, url: str) -> None:
    browse_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    def _open() -> None:
        for _ in range(160):
            try:
                with socket.create_connection((browse_host, port), timeout=0.25):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            return
        try:
            webbrowser.open(url, new=2)
        except Exception:  # browser launch is best-effort
            logger.debug("Could not open browser", exc_info=True)

    threading.Thread(target=_open, name="renflow-browser", daemon=True).start()


def _set_console_title() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW("RenFlow")
    except Exception:  # cosmetic Windows API call
        logger.debug("Could not set console title", exc_info=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run RenFlow as a local or LAN-accessible app.")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0, all interfaces)")
    parser.add_argument("--port", type=int, default=8000, help="Preferred port (default: 8000)")
    parser.add_argument("--data-dir", type=Path, help="Writable data directory (default: <exe>/data)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser")
    parser.add_argument("--log-level", default="info", choices=["critical", "error", "warning", "info", "debug"])
    parser.add_argument("--version", action="version", version="RenFlow 0.2.0")
    return parser


def main() -> int:
    multiprocessing.freeze_support()
    args = build_parser().parse_args()
    if args.data_dir:
        os.environ["RENFLOW_DATA_DIR"] = str(args.data_dir.expanduser().resolve())

    _set_console_title()
    from app.config import APP_AUTHOR, APP_VERSION
    from app.main import app

    settings = app.state.settings
    settings.ensure_directories()
    port = _find_port(args.host, args.port)
    browse_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
    url = f"http://{browse_host}:{port}"

    print("=" * 68)
    print(f"  RenFlow {APP_VERSION}  ·  {APP_AUTHOR}")
    print("=" * 68)
    print(f"  URL         : {url}")
    print(f"  Data folder : {settings.data_dir}")
    print(f"  Database    : {settings.database_path}")
    print("  First run   : open /setup to create the super administrator")
    print("  Stop        : press Ctrl+C in this window")
    print("=" * 68)
    notice = wildcard_notice(args.host, port)
    if notice:
        print(notice)
        print("=" * 68)

    if not args.no_browser:
        _open_browser_when_ready(args.host, port, url)

    import uvicorn

    try:
        uvicorn.run(
            app,
            host=args.host,
            port=port,
            log_level=args.log_level,
            access_log=False,
        )
    except KeyboardInterrupt:
        print("\nRenFlow stopped.")
    except Exception:  # noqa: BLE001 - show startup failure to desktop users
        traceback.print_exc()
        if not args.no_browser:
            try:
                input("\nRenFlow could not start. Press Enter to close...")
            except EOFError:
                pass
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
