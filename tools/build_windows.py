"""Package the local server with the built React app and engine, without network at runtime."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    if sys.platform != "win32":
        raise RuntimeError("The Windows bundle needs to be built on Windows x64")
    files = [
        ("signal_ai/weights.json", "signal_ai"),
        ("frontend/dist", "frontend/dist"),
        ("reports/summary.json", "reports"),
        ("reports/demo.json", "reports"),
        ("reports/llm/summary.json", "reports/llm"),
        ("reports/llm/lesson.json", "reports/llm"),
        ("reports/linux_holdout/summary.json", "reports/linux_holdout"),
        ("licenses", "licenses"),
    ]
    exe_dir = ROOT / ".build" / "portable"
    exe_dir.mkdir(parents=True, exist_ok=True)
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--noupx",
        "--name",
        "Astra",
        "--workpath",
        str(exe_dir / "work"),
        "--specpath",
        str(exe_dir),
        "--distpath",
        str(exe_dir),
        "--icon",
        str(ROOT / "frontend/astra.ico"),
        "--add-binary",
        f"{ROOT / 'vendor/win32-amd64/signal_spiel.dll'}:vendor/win32-amd64",
        "--collect-submodules",
        "uvicorn",
        "--exclude-module",
        "scipy",
        "--exclude-module",
        "numpy",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "httpx2",
        "--exclude-module",
        "pyspiel",
        "--exclude-module",
        "open_spiel",
        "--exclude-module",
        "mypy",
    ]
    for src, dest in files:
        args += ["--add-data", f"{ROOT / src}:{dest}"]
    subprocess.run([*args, str(ROOT / "start.py")], cwd=ROOT, check=True)
    print("Built", exe_dir / "Astra.exe")


if __name__ == "__main__":
    main()
