from __future__ import annotations

import argparse
import os
from pathlib import Path
import socket

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    support = Path(
        os.environ.get(
            "ROBO_APP_DATA", Path.home() / "Library/Application Support/robo-desktop"
        )
    )
    (support / "profile").mkdir(parents=True, exist_ok=True, mode=0o700)
    (support / ".console-data").mkdir(exist_ok=True, mode=0o700)
    os.environ["VIBE_HOME"] = str(support / "profile")
    os.environ["ROBO_CONSOLE_ROOT"] = str(support)
    from vibe.core.config.harness_files import init_harness_files_manager

    init_harness_files_manager("user")
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", args.port))
    os.environ["ROBO_APP_PORT"] = str(sock.getsockname()[1])
    print(f"ROBO_URL=http://127.0.0.1:{sock.getsockname()[1]}", flush=True)
    server = uvicorn.Server(
        uvicorn.Config(
            "vibe.cli.web_ui.server:app",
            access_log=False,
            log_level="warning",
            timeout_graceful_shutdown=20,
        )
    )
    server.run(sockets=[sock])


if __name__ == "__main__":
    main()
