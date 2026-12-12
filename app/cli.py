"""Command line entry point for RenFlow."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from .config import APP_VERSION
from .network import wildcard_notice


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="renflow",
        description="RenFlow · a workflow cockpit for Ren'Py visual novel teams",
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Enable development auto-reload")
    parser.add_argument("--workers", type=int, default=1, help="Worker processes (default: 1)")
    parser.add_argument(
        "--restart-time",
        default="00:00",
        help="Daily forced restart time in HH:MM local time (default: 00:00)",
    )
    parser.add_argument("--no-supervisor", action="store_true", help="Run uvicorn without automatic restarts")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=f"RenFlow {APP_VERSION}")
    return parser


def _run_worker(args: argparse.Namespace) -> None:
    notice = wildcard_notice(args.host, args.port)
    if notice:
        print(notice, flush=True)
    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        workers=args.workers if not args.reload else 1,
    )


def main() -> None:
    args = build_parser().parse_args()
    if args.worker or args.no_supervisor:
        _run_worker(args)
        return

    from .supervisor import run_supervisor

    worker_args: list[str] = []
    if args.reload:
        worker_args.append("--reload")
    if args.workers != 1:
        worker_args.extend(["--workers", str(args.workers)])
    raise SystemExit(
        run_supervisor(
            worker_base=[sys.executable, "-m", "app"],
            worker_args=worker_args,
            host=args.host,
            port=args.port,
            restart_time=args.restart_time,
        )
    )


if __name__ == "__main__":
    main()
