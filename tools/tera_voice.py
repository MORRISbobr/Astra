"""Synthesize marked Russian lines with the pinned TeraTTSv2 ONNX interface."""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
import urllib.request
from importlib import import_module
from pathlib import Path
from typing import Any

REV = "4c3bf2eb99c148cb657af10bd3bf717befb714c8"
BASE = f"https://huggingface.co/TeraSpace/TeraTTSv2/resolve/{REV}/"
HASHES = json.loads(Path(__file__).with_name("tera_checksums.json").read_text("utf-8"))
SPEAKERS = {"ru_f2": "Мира", "ru_m1": "Лев", "ru_f1": "Искра", "ru_m5": "Мартин"}


def asset(directory: Path, key: str) -> Path:
    checksum = HASHES[key]
    dest = directory / key
    if not dest.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(BASE + key, timeout=180) as response:
            data = response.read(257_000_000)
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError(f"Unexpected download for {key}")
        dest.write_bytes(data)
    with dest.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != checksum:
            raise ValueError(f"Invalid cached file {dest}")
    return dest


class Voice:
    """The model predicts the natural duration of each line. Playback is always 1x."""

    def __init__(self, directory: Path, speaker: str) -> None:
        if speaker not in SPEAKERS:
            raise ValueError("Invalid TeraTTSv2 style")
        self.speaker = speaker
        self.np = np = import_module("numpy")
        ort = import_module("onnxruntime")
        self.index = json.loads(asset(directory, "unicode_indexer.json").read_text("utf-8"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.networks = {
            key: ort.InferenceSession(
                str(asset(directory, f"models/{key}.onnx")),
                options,
                providers=["CPUExecutionProvider"],
            )
            for key in (
                "duration_predictor",
                "text_encoder",
                "sampler_distilled_cfg3_8step",
                "vocoder",
            )
        }
        self.styles = {
            role: np.load(
                asset(directory, f"styles/{speaker}/style_{role}.npy"), allow_pickle=False
            )
            for role in ("dp", "ttl")
        }

    def encode(self, text: str) -> dict[str, Any]:
        np = self.np
        tokens = [self.index[ord(c)] for c in text]
        if min(tokens) < 0:
            raise ValueError(f"Unknown text symbol in {text}")
        return {
            "text_ids": np.array([tokens], dtype=np.int64),
            "text_mask": np.ones((1, 1, len(tokens)), dtype=np.float32),
        }

    def render(self, line: str, *, seed: int = 1234) -> tuple[Any, int]:
        np = self.np
        tagged = unicodedata.normalize("NFKD", "<ru>" + line + "</ru>")
        words = self.encode(tagged)
        timing = self.encode(tagged.replace("+", ""))
        speaker = self.styles["ttl"]
        features = self.networks["text_encoder"].run(None, dict(style_ttl=speaker, **words))[0]
        duration = self.networks["duration_predictor"].run(
            None, dict(style_dp=self.styles["dp"], **timing)
        )[0]
        # Conversion factor from TeraTTSv2's reference duration predictor.
        seconds = float(duration.item()) / 1.05
        if not 0.5 <= seconds <= 12:
            raise ValueError("Unexpected duration from TeraTTSv2")
        length = math.ceil(seconds * 44100 / 3072)
        noise = np.random.default_rng(seed).standard_normal((1, 144, length)).astype(np.float32)
        latent = self.networks["sampler_distilled_cfg3_8step"].run(
            None,
            {
                "initial_latent": noise,
                "text_emb": features,
                "style_ttl": speaker,
                "latent_mask": np.ones((1, 1, length), np.float32),
                "text_mask": words["text_mask"],
                "guidance": np.array([3.0], dtype=np.float32),
            },
        )[0]
        samples = self.networks["vocoder"].run(None, {"latent": latent})[0]
        return samples[0, : round(seconds * 44100)], 44100
