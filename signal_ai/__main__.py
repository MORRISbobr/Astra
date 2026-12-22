"""Start a loopback-only server. A second launch reopens the existing tab URL."""

from __future__ import annotations

import argparse
import json
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from .api import create_app
from .engine import ROOT


def ready(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=0.4) as response:
            return bool(json.load(response).get("app") == "astra-a1")
    except (OSError, ValueError, AttributeError):
        return False


def open_when_ready(url: str) -> None:
    for _ in range(60):
        if ready(url):
            webbrowser.open(url)
            return
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise SystemExit("Build the UI first: cd frontend && npm ci && npm run build")
    server = create_app()
    host = "127.0.0.1"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, args.port))
        except OSError:
            url = f"http://{host}:{args.port}"
            if ready(url):
                print("ASTRA is already running at", url, flush=True)
                if not args.no_browser:
                    webbrowser.open(url)
                return
            sock.bind((host, 0))
        url = f"http://{host}:{sock.getsockname()[1]}"
        print(f"ASTRA   {url}   |   Ctrl+C to stop", flush=True)
        if not args.no_browser:
            threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
        config = uvicorn.Config(
            server, host=host, port=sock.getsockname()[1], access_log=False, log_level="warning"
        )
        uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
