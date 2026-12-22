"""Build the standalone recording tool on Windows with uv's release group."""

import subprocess
import sys
from pathlib import Path


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("Build this .exe on Windows. The source GUI also runs with Python and Tk.")
    root = Path(__file__).resolve().parents[1]
    build = root / ".build" / "voicepack"
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--noconsole",
        "--noupx",
        "--noconfirm",
        "--name",
        "Astra-VoiceStudio",
        "--icon",
        str(root / "frontend/astra.ico"),
        "--add-data",
        str(root / "frontend/src/phrases.json") + ":frontend/src",
        "--workpath",
        str(build / "temp"),
        "--specpath",
        str(build),
        "--distpath",
        str(build / "out"),
        str(root / "tools/live_voice.py"),
    ]
    subprocess.run(args, cwd=root, check=True)
    exe = build / "out/Astra-VoiceStudio.exe"
    subprocess.run([str(exe), "--self-test"], check=True, timeout=60)
    print(f"Checked {exe}")


if __name__ == "__main__":
    main()
