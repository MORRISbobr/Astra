"""Start one private CPU-only llama.cpp server for the optional coding exercise."""

from __future__ import annotations

import hashlib
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException

from signal_ai.engine import ROOT
from signal_ai.provider import ChatProvider

MODEL = "qwen2.5-0.5b-instruct"
DIGEST = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
HOST = "127.0.0.1"


def ready(port: int) -> bool:
    connection = HTTPConnection(HOST, port, timeout=1)
    try:
        connection.request("GET", "/health")
        return connection.getresponse().status == 200
    except (OSError, HTTPException):
        return False
    finally:
        connection.close()


@contextmanager
def local_qwen() -> Iterator[ChatProvider]:
    """Ignore cloud configuration. Only use the verified model in this project."""
    exe = shutil.which("llama-server")
    if not exe:
        raise RuntimeError("Для упражнения нужен llama-server из llama.cpp. См. docs/llm.md.")
    file = ROOT / "models" / "qwen.gguf"
    if not file.is_file():
        raise RuntimeError("Выполни npm run model в папке Astra-A1 и повтори запуск.")
    with file.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise RuntimeError("Ошибка проверки qwen.gguf. Нужен файл из архива Астры.")
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    command = [
        exe,
        "-m",
        str(file),
        "--host",
        HOST,
        "--port",
        str(port),
        "--offline",
        "--no-webui",
        "--no-mmproj",
        "-np",
        "1",
        "-ngl",
        "0",
        "-c",
        "1024",
        "-t",
        "4",
        "--alias",
        MODEL,
    ]
    with subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        try:
            deadline = time.monotonic() + 60
            while process.poll() is None and time.monotonic() < deadline:
                if ready(port) and process.poll() is None:
                    url = f"http://{HOST}:{port}/v1/chat/completions"
                    yield ChatProvider(url, MODEL, grammar=True)
                    return
                time.sleep(0.1)
            raise RuntimeError(
                "Не удалось запустить локальную Qwen. Проверь llama-server и память."
            )
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
