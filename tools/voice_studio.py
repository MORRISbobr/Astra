# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "lameenc==1.9.0", "numpy==2.5.5", "onnxruntime==1.32.0",
#   "scipy==1.18.1", "pyloudnorm==0.2.0", "soundfile==0.14.0", "soxr==1.2.0",
# ]
# ///
"""Prepare coach audio offline. Default: print the plan only. No API in the game."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

import speech_service as services
import tera_voice
from audio_master import decode, master
from russian_voice import REV, VOICES, Voice

ROOT = Path(__file__).resolve().parents[1]
CACHED = ROOT / ".build" / "speech"
FRONT = ROOT / "frontend"
PILOT = services.SAMPLE
PROVIDERS = {
    "tera": "TeraTTSv2",
    "silero": "Silero",
    "yandex": "SpeechKit",
    "livetts": "LiveTTS",
    "elevenlabs": "ElevenLabs",
    "eleven-v3": "ElevenLabs V3",
}
VARIABLES = {
    "yandex": "YANDEX_SPEECHKIT_API_KEY",
    "livetts": "YANDEX_SPEECHKIT_API_KEY",
    "elevenlabs": "ELEVENLABS_API_KEY",
    "eleven-v3": "ELEVENLABS_API_KEY",
}
DirectOnly = services.DirectOnly
NAMES = {
    **tera_voice.SPEAKERS,
    **{k: v[0] for k, v in services.LIVE_VOICES.items()},
    "kseniya": "Ксения",
    "aidar": "Айдар",
    "baya": "Бая",
    "eugene": "Евгений",
    "xenia": "Ксюша",
    "alena": "Алёна",
    "filipp": "Филипп",
}


def load_script() -> tuple[dict[str, str], dict[str, str]]:
    text = json.loads((FRONT / "src/phrases.json").read_text("utf-8"))
    script = (ROOT / "tools/pronunciation.txt").read_text("utf-8").splitlines()
    stress = dict(row.split(" ", 1) for row in script)
    if len(stress) != len(script) or any(not re.fullmatch(r"[a-zA-Z0-9_]+", k) for k in stress):
        raise ValueError("Invalid or duplicate key in pronunciation.txt")
    if {k: v.replace("+", "") for k, v in stress.items()} != text:
        raise ValueError("The pronunciation script must match phrases.json")
    return text, stress


def api_request(provider: str, speaker: str, line: str) -> urllib.request.Request:
    if provider not in VARIABLES or not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", speaker):
        raise ValueError("Invalid cloud provider or voice ID")
    variable = VARIABLES[provider]
    secret = os.environ.get(variable, "").strip()
    if not secret:
        raise ValueError("Set the session environment variable " + variable)
    return services.build_request(provider, speaker, line, secret)


def cloud(provider: str, speaker: str, line: str) -> tuple[Any, int]:
    return decode(services.download(provider, api_request(provider, speaker, line)))


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def write_json(path: Path, data: object) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n")
    temp.replace(path)


def install(directory: Path, ident: str, name: str, provider: str, keys: list[str]) -> None:
    config = FRONT / "src/voices.json"
    voices = json.loads(config.read_text("utf-8"))
    public = FRONT / "public/voice"
    public.mkdir(exist_ok=True)
    for key in keys:
        src = directory / (key + ".mp3")
        dest = public / f"{ident}-{key}.mp3"
        temp = dest.with_suffix(".tmp")
        temp.write_bytes(src.read_bytes())
        temp.replace(dest)
    updated = {"id": ident, "name": name, "source": PROVIDERS[provider]}
    for i, old in enumerate(voices):
        if old["id"] == ident:
            voices[i] = updated
            break
    else:
        voices.append(updated)
    write_json(config, voices)
    print("Installed", name, "in frontend/public/voice. Next: npm run build")


def generate(args: argparse.Namespace) -> None:
    provider = args.provider
    speaker = args.voice
    if not speaker:
        if provider in ("elevenlabs", "eleven-v3"):
            raise ValueError("Choose --voice VOICE_ID from your ElevenLabs account")
        speaker = {"silero": "kseniya", "tera": "ru_f2", "livetts": "sofia"}.get(provider, "alena")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", speaker):
        raise ValueError("Invalid voice ID")
    if provider == "silero" and speaker not in VOICES:
        raise ValueError("Silero speakers: " + ", ".join(VOICES))
    if args.sample and args.install:
        raise ValueError("Only a complete voice can be installed")
    name = args.name or NAMES.get(speaker, PROVIDERS[provider])
    if not name.strip() or len(name) > 12 or not name.isprintable():
        raise ValueError("Use a short --name (1 to 12 characters)")
    ident = speaker if provider == "silero" else provider + "-" + speaker
    text, marked = load_script()
    lines = marked if provider in ("silero", "tera") else text
    directory = CACHED / ident
    index = directory / "rendered.json"
    manifest = json.loads(index.read_text("utf-8")) if index.exists() else {}
    keys = list(PILOT) if args.sample else list(lines)
    if provider == "livetts" and speaker not in services.LIVE_VOICES:
        raise ValueError("Check the LiveTTS voice ID")
    config = {"silero": REV, "tera": tera_voice.REV, **services.MODELS}[provider]
    edition = "voice-1/" + config + "/" + speaker
    if provider in ("silero", "tera"):
        edition += digest((ROOT / "tools/audio_master.py").read_bytes())
    if provider == "tera":
        edition += digest((ROOT / "tools/tera_voice.py").read_bytes())
    if provider == "silero":
        edition += digest((ROOT / "tools/russian_voice.py").read_bytes())
    pending = {}
    for key in keys:
        marker = digest((edition + "/" + lines[key]).encode())
        file = directory / (key + ".mp3")
        old = manifest.get(key, {})
        if (
            old.get("input") != marker
            or not file.is_file()
            or digest(file.read_bytes()) != old.get("sha256")
        ):
            pending[key] = marker
    print(
        f"{PROVIDERS[provider]} / {name}: {len(keys)} clips, {len(pending)} to render, "
        f"{sum(len(text[k]) for k in pending)} text characters."
    )
    if provider == "livetts":
        print(
            f"LiveTTS price estimate at 0.25 RUB/request: {len(pending) * 0.25:.2f} RUB for one pass."
        )
    if not args.render and pending:
        if args.install:
            raise ValueError("No complete voice cached. Run with --render first.")
        print("Preview only. No synthesis requests made. --render enables generation.")
        return
    if args.render and pending:
        directory.mkdir(parents=True, exist_ok=True)
        local: Voice | tera_voice.Voice | None = None
        if provider == "silero":
            local = Voice(CACHED / "models", speaker)
        elif provider == "tera":
            local = tera_voice.Voice(CACHED / "tera", speaker)
        for key, marker in pending.items():
            raw = local.render(lines[key]) if local else cloud(provider, speaker, lines[key])
            data, stats = master(*raw)
            (directory / (key + ".mp3")).write_bytes(data)
            manifest[key] = {"input": marker, "sha256": digest(data), **stats}
            write_json(index, manifest)
            print(f"{key}  {stats['seconds']:.2f} s  {stats['lufs']:.1f} LUFS", flush=True)
    if args.render or args.install:
        preview = directory / "preview.mp3"
        preview.write_bytes(b"".join((directory / (key + ".mp3")).read_bytes() for key in PILOT))
        print("Sample", preview)
        if not args.sample:
            pack = directory / (ident + ".astra")
            services.export_pack(
                pack, name, text, {key: (directory / (key + ".mp3")).read_bytes() for key in text}
            )
            print("Voice pack", pack)
    if args.install:
        install(directory, ident, name, provider, keys)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=tuple(PROVIDERS), default="tera")
    parser.add_argument("--voice", help="TeraTTS, Silero, SpeechKit voice or ElevenLabs voice ID")
    parser.add_argument("--name", help="Short label displayed in the game")
    parser.add_argument("--sample", action="store_true", help="Only the first three phrases")
    parser.add_argument(
        "--render",
        action="store_true",
        help="Generate missing audio. Cloud calls may incur charges.",
    )
    parser.add_argument(
        "--install", action="store_true", help="Add a complete cached voice to the app"
    )
    try:
        generate(parser.parse_args())
        return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
