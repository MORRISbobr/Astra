# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["piper-tts==1.9.2","lameenc==1.9.0","numpy==2.5.5","onnxruntime==1.32.0"]
# ///
"""Optional Piper baseline. Render a separate comparison set, outside the shipped app."""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "ru_RU-denis-medium.onnx"
FILES = {
    MODEL: "879bc365cb14d1380e3f5ed6044162ccf54c99f6161871569b7f830aec3ce841",
    MODEL + ".json": "5891b94580ae739a8cdc5d17591db6800333f85164d13599aca893883d99b9eb",
}
URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/denis/medium/"


def render(models: Path) -> None:
    models.mkdir(exist_ok=True, parents=True)
    for name, expected in FILES.items():
        dest = models / name
        if not dest.exists():
            with urllib.request.urlopen(URL + name + "?download=true", timeout=120) as response:
                content = response.read()
            if hashlib.sha256(content).hexdigest() != expected:
                raise RuntimeError(f"Invalid download: {name}")
            dest.write_bytes(content)
        if hashlib.sha256(dest.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"Invalid model: {name}")

    piper = import_module("piper_tts")
    encoder = import_module("lameenc")
    np = import_module("numpy")
    session = import_module("onnxruntime")
    session.set_seed(80517)
    voice = piper.PiperVoice.load(models / MODEL)
    synth = piper.SynthesisConfig(
        length_scale=1.02, noise_scale=0.40, noise_w_scale=0.28, volume=0.86, sentence_silence=0.13
    )
    out = ROOT / ".build/piper-comparison"
    out.mkdir(exist_ok=True, parents=True)
    lines = json.loads((ROOT / "frontend/src/phrases.json").read_text("utf-8"))
    rate = voice.config.sample_rate
    selected = sys.argv[2:]
    for key, text in lines.items():
        if selected and key not in selected:
            continue
        chunks = [c.audio_int16_array for c in voice.synthesize(text, syn_config=synth)]
        samples = np.concatenate(chunks)
        indices = np.flatnonzero(np.abs(samples) > 120)
        left = max(0, int(indices[0]) - int(rate * 0.06))
        right = int(indices[-1]) + int(rate * 0.12)
        sound = samples[left:right]
        mp3 = encoder.Encoder()
        mp3.set_channels(1)
        mp3.set_in_sample_rate(rate)
        mp3.set_bit_rate(64)
        mp3.set_quality(2)
        mp3.silence()
        (out / (key + ".mp3")).write_bytes(mp3.encode(sound.tobytes()) + mp3.flush())
        print(key, round(len(sound) / rate, 2), text, flush=True)


if __name__ == "__main__":
    render(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".build/voice")
