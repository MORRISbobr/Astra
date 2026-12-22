"""Build-time Russian speech from a pinned, data-only ONNX export of Silero v5.6."""

from __future__ import annotations

import hashlib
import json
import urllib.request
from importlib import import_module
from pathlib import Path
from typing import Any

REV = "e292af96a257b3015689647dd31f1b80c092c62f"
BASE = f"https://huggingface.co/aiparkmsg/silero-tts-v5_6-ru/resolve/{REV}/"
HASHES = {
    "pack.json": "fa9c4d67650050cd84ef1dadf92c567491c7ddfeb5b3bcd8cb14fd7cb1e7862d",
    "dur_predictor": "0c2b7aa3ecf4b7288ea158228ada75eb966b8a10b5bf38bb1445498247d95c0c",
    "pitch_predictor": "b280b2bd65a0f36f750fe9de80a37c605c2af29b97a4d2cd90308c88a920346c",
    "acoustic": "da129dfadbd10741d836b9401508a257e24615d9d60af03811549a8f14bf6a57",
    "vocoder": "723df4f52b5dacebfc4fb96505be30f625f66a983e2fcc892ebb480bcd3e4d9a",
}
VOICES = ("kseniya", "aidar", "baya", "eugene", "xenia")


def asset(directory: Path, key: str) -> Path:
    name = key if key.endswith(".json") else f"onnx/{key}_v5_6_ru.onnx"
    dest = directory / Path(name).name
    if not dest.is_file():
        with urllib.request.urlopen(BASE + name, timeout=180) as response:
            data = response.read(170_000_000)
        if hashlib.sha256(data).hexdigest() != HASHES[key]:
            raise ValueError(f"Unexpected download for {key}")
        dest.write_bytes(data)
    with dest.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != HASHES[key]:
            raise ValueError(f"Invalid cached file {dest}")
    return dest


class Voice:
    """The pronunciation script supplies the stress, so no remote accentor is needed."""

    def __init__(self, directory: Path, speaker: str) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.np = import_module("numpy")
        ort = import_module("onnxruntime")
        config = json.loads(asset(directory, "pack.json").read_text(encoding="utf-8"))
        self.ids = config["symbol_to_id"]
        self.speaker = self.np.asarray([config["speakers"][speaker]], dtype=self.np.int64)
        self.rate = {"aidar": 1.03, "eugene": 0.90, "xenia": 0.97}.get(speaker, 1)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.models = {
            key: ort.InferenceSession(
                str(asset(directory, key)), options, providers=["CPUExecutionProvider"]
            )
            for key in HASHES
            if key != "pack.json"
        }

    def render(self, line: str) -> tuple[Any, int]:
        np = self.np
        text = "|" + line.lower() + "~"
        seq = np.asarray([[self.ids[ch] for ch in text]], dtype=np.int64)
        types = np.zeros_like(seq)
        if line.endswith("!"):
            types.fill(5)
        shared = dict(speaker_ids=self.speaker, type_ids=types, focus_mask=np.zeros_like(seq))
        args = dict(text=seq, mask=np.zeros_like(seq, dtype=bool), **shared)
        dur = self.models["dur_predictor"].run(None, args)[0]
        pitch = self.models["pitch_predictor"].run(None, args)[0]
        # Map log duration to frames before rendering the mel spectrum.
        frames = np.maximum(0, np.expm1(dur) / self.rate)
        controls = np.ones_like(dur)
        mel, _ = self.models["acoustic"].run(
            None,
            dict(
                sequence=seq,
                gt_durs=frames,
                gt_pitch=pitch,
                pitch_coefs=controls,
                durs_rate=controls,
                **shared,
            ),
        )
        audio = self.models["vocoder"].run(None, dict(mel=mel))[0][0]
        return audio, 48000
