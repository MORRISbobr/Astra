"""Rebuild the tiny OpenSpiel API bridge, including the official Hanabi module."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
COMMIT = "54e79594f4b6fb40ebb3004289c6db0e34a8b5fb"  # OpenSpiel 2.0.2 install.sh
HLE_SHA256 = "5fe31dd87c82c09910246c75a40a8fe7e32c3c5455009706cfdeef6bef87f9d7"


def get_hle() -> Path:
    archive = BUILD / "hle.zip"
    if not archive.exists():
        url = (
            f"https://codeload.github.com/google-deepmind/hanabi-learning-environment/zip/{COMMIT}"
        )
        with urllib.request.urlopen(url, timeout=90) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != HLE_SHA256:
            raise RuntimeError("HLE archive checksum failed")
        archive.write_bytes(data)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != HLE_SHA256:
        raise RuntimeError("Bad cached HLE archive")
    dest = BUILD / "hle"
    root = dest / f"hanabi-learning-environment-{COMMIT}" / "hanabi_learning_environment"
    if not (root / "hanabi_lib/hanabi_game.cc").exists():
        with ZipFile(archive) as source:
            source.extractall(dest)
    return root


def setup_msvc() -> None:
    if shutil.which("cl.exe") and shutil.which("ninja") and shutil.which("cmake"):
        return
    locator = (
        Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    )
    vs = subprocess.check_output(
        [
            locator,
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
            "-utf8",
        ],
        encoding="utf-8",
    ).strip()
    if not vs:
        raise RuntimeError("Install Visual Studio Build Tools with Desktop development with C++")
    tools = Path(vs) / "Common7"
    setup = tools / "Tools/VsDevCmd.bat"
    # Read the environment of the compiler developer prompt, never edit user settings.
    output = subprocess.check_output(
        f'cmd.exe /d /u /c "call "{setup}" -no_logo -arch=x64 >nul && set"',
        encoding="utf-16-le",
    )
    for line in output.splitlines():
        key, sep, value = line.partition("=")
        if key and sep:
            os.environ[key] = value
    cmake_dir = tools / "IDE/CommonExtensions/Microsoft/CMake"
    os.environ["PATH"] = os.pathsep.join(
        (str(cmake_dir / "CMake/bin"), str(cmake_dir / "Ninja"), os.environ["PATH"])
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wasm", action="store_true", help="Rebuild the portable module with an activated emsdk"
    )
    opts = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    spiel = Path(str(importlib.metadata.distribution("open-spiel").locate_file("open_spiel")))
    hle = get_hle()
    if sys.platform == "win32" and not opts.wasm:
        setup_msvc()
    cmake = shutil.which("cmake")
    if not cmake:
        raise RuntimeError("CMake 3.20+ required")
    platform_dir = "wasm32" if opts.wasm else f"{sys.platform}-{platform.machine().lower()}"
    target = ROOT / "vendor" / platform_dir
    build_dir = BUILD / ("cmake-" + platform_dir)
    args = [
        cmake,
        "-S",
        str(ROOT / "native"),
        "-B",
        str(build_dir),
        f"-DSPIEL={spiel.as_posix()}",
        f"-DHLE={hle.as_posix()}",
        "-DCMAKE_BUILD_TYPE=Release",
    ]
    if opts.wasm:
        emcmake = shutil.which("emcmake")
        if not emcmake:
            raise RuntimeError("Activate Emscripten 4.0.23 first")
        args.insert(0, emcmake)
    if shutil.which("ninja"):
        args += ["-G", "Ninja"]
    subprocess.run(args, check=True)
    subprocess.run(
        [
            cmake,
            "--build",
            str(build_dir),
            "--target",
            "signal_spiel",
            "--config",
            "Release",
            "-j",
            str(min(6, os.cpu_count() or 2)),
        ],
        check=True,
    )
    subprocess.run(
        [cmake, "--install", str(build_dir), "--config", "Release", "--prefix", str(target)],
        check=True,
    )
    for artifact in target.glob("signal_spiel.*"):
        print(artifact.name, hashlib.sha256(artifact.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
