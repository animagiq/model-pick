"""CLI entrypoint for model-pick.

Default runtime paths (configurable via config/model-pick.toml):
- Capability table JSON : state/capability-table.json
- providers.json backups: state/backups/providers.json.<YYYYMMDD-HHMMSS>.bak
- Target magpie config  : ~/.config/magpie/providers.json (groups[id="free-loop"].members)
- Default loop interval : 0.25 hours / 15 minutes (aligned with our-free-model probeIntervalMinutes)
- Default Web UI bind   : http://127.0.0.1:8425 (--web)
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from dataclasses import replace
from pathlib import Path

from model_pick.config import load_config
from model_pick.pipeline import run_once
from model_pick.runtime import ControlPlaneCoordinator
from model_pick.web.server import create_web_server


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            reconf(encoding="utf-8", errors="replace")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="model-pick",
        description="Offline maintainer for magpie's free-loop model group.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to TOML configuration file (default: config/model-pick.toml if present).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single maintenance cycle and exit.",
    )
    parser.add_argument(
        "--interval-hours",
        type=float,
        default=None,
        help="Override loop sleep interval in hours (default: 0.25 = 15 minutes).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run discovery, scoring, and probing without writing providers.json or capability table.",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="Start single-process background scheduler + local 127.0.0.1 Web Control Plane.",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="Loopback host for --web (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="TCP port for --web (default: 8425).",
    )
    return parser


def _emit_log(event: dict[str, object]) -> None:
    print(json.dumps(event, ensure_ascii=False), flush=True)


def main(argv: list[str] | None = None) -> int:
    _configure_stdio_utf8()
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    if args.interval_hours is not None:
        cfg = replace(
            cfg,
            magpie=replace(cfg.magpie, interval_hours=args.interval_hours),
        )

    if args.web:
        coordinator = ControlPlaneCoordinator(cfg, config_path=args.config)
        server = create_web_server(coordinator, host=args.host, port=args.port)
        bind_host, bind_port = server.server_address[0], int(server.server_address[1])
        coordinator.start_scheduler(run_immediately=True)
        _emit_log(
            {
                "event": "web_started",
                "url": f"http://{bind_host}:{bind_port}",
                "interval_hours": cfg.magpie.interval_hours,
            }
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            _emit_log({"event": "stopped", "reason": "KeyboardInterrupt"})
        finally:
            server.shutdown()
            server.server_close()
            coordinator.stop_scheduler()
        return 0

    if args.once:
        report = run_once(cfg, dry_run=args.dry_run)
        _emit_log(report.to_dict())
        return 1 if report.post_verify_online is False else 0

    sleep_seconds = max(36.0, float(cfg.magpie.interval_hours) * 3600.0)
    stop_event = threading.Event()
    while not stop_event.is_set():
        try:
            report = run_once(cfg, dry_run=args.dry_run)
            _emit_log(report.to_dict())
        except Exception as exc:
            _emit_log({"event": "cycle_error", "error": str(exc)})

        try:
            stop_event.wait(timeout=sleep_seconds)
        except KeyboardInterrupt:
            _emit_log({"event": "stopped", "reason": "KeyboardInterrupt"})
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
