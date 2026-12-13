"""UAGS sidecar CLI entrypoint: loopback-only bind + stdin bearer token handshake (Ch. 11)."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import secrets
import socket
import sys
from pathlib import Path

import uvicorn

from uags import __version__
from uags.app import create_app
from uags.config import load_config


def _ensure_adapter_paths() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    adapters_dir = repo_root / "adapters"
    if adapters_dir.is_dir():
        for sub in adapters_dir.iterdir():
            if sub.is_dir() and str(sub) not in sys.path:
                sys.path.insert(0, str(sub))


def _assert_loopback(host: str) -> None:
    if host in {"localhost"}:
        return
    addr = ipaddress.ip_address(host)
    if not addr.is_loopback:
        raise SystemExit(f"Refusing to bind non-loopback address: {host}")


def main(argv: list[str] | None = None) -> int:
    _ensure_adapter_paths()
    parser = argparse.ArgumentParser(description="UAGS FastAPI sidecar backend")
    parser.add_argument("--host", default="127.0.0.1", help="Must be loopback (127.0.0.1)")
    parser.add_argument("--port", type=int, default=0, help="Port to bind (0 = OS ephemeral port)")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument(
        "--token-stdin",
        action="store_true",
        help="Read per-launch Bearer token from stdin (never passed via argv)",
    )
    args = parser.parse_args(argv)

    _assert_loopback(args.host)

    if args.token_stdin:
        token = sys.stdin.readline().strip()
        if len(token) < 16:
            print("Invalid or missing Bearer token on stdin", file=sys.stderr)
            return 2
    else:
        token = secrets.token_urlsafe(32)

    if args.data_dir is not None:
        os.environ["UAGS_DATA_DIR"] = str(args.data_dir.resolve())

    settings, _warnings = load_config(args.config)
    if args.data_dir is not None:
        settings.data_dir = args.data_dir.resolve()
        if not settings.workspace.roots:
            settings.workspace.roots = [str(settings.data_dir / "projects")]

    app = create_app(settings=settings, bearer_token=token, start_jobs=True)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((args.host, args.port))
    sock.listen(128)
    actual_port = int(sock.getsockname()[1])

    ready_payload = {
        "uags_ready": True,
        "host": args.host,
        "port": actual_port,
        "pid": os.getpid(),
        "version": __version__,
    }
    if not args.token_stdin:
        ready_payload["dev_token"] = token
    print(json.dumps(ready_payload), flush=True)

    config = uvicorn.Config(
        app,
        host=args.host,
        port=actual_port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
