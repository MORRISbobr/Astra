"""Build-time mono speech mastering. Only the resulting MP3 files ship with Astra."""

from __future__ import annotations

import io
from importlib import import_module
from typing import Any


def decode(data: bytes) -> tuple[Any, int]:
    sf = import_module("soundfile")
    with sf.SoundFile(io.BytesIO(data)) as file:
        if file.channels > 2 or not (8000 <= file.samplerate <= 96000):
            raise ValueError("Invalid channel count or sample rate")
        audio = file.read(file.samplerate * 15, dtype="float32", always_2d=True)
        return audio.mean(axis=1), file.samplerate


def master(audio: Any, sample_rate: int) -> tuple[bytes, dict[str, float]]:
    """Trim long pauses, remove rumble, match levels and verify the encoded result."""
    np = import_module("numpy")
    signal = import_module("scipy.signal")
    loudness = import_module("pyloudnorm")
    encoder = import_module("lameenc")
    rate = 48000
    if not (0.50 <= len(audio) / sample_rate < 15) or not np.isfinite(audio).all():
        raise ValueError("Invalid speech samples")
    if sample_rate != rate:
        audio = import_module("soxr").resample(audio, sample_rate, rate)
    hp = signal.butter(2, 60, btype="highpass", output="sos", fs=rate)
    wave = signal.sosfiltfilt(hp, audio)
    peak = float(np.abs(wave).max())
    if peak < 0.001:
        raise ValueError("No speech in audio")
    nonzero = np.flatnonzero(np.abs(wave) > peak * 0.007)
    lo = max(0, int(nonzero[0]) - round(0.055 * rate))
    hi = int(nonzero[-1]) + round(0.092 * rate)
    wave = wave[lo:hi].copy()
    if not (0.5 <= len(wave) / rate <= 12):
        raise ValueError("Check duration after silence trim")
    fade = round(rate * 0.006)
    wave[:fade] *= np.linspace(0, 1, fade)
    wave[-fade:] *= np.linspace(1, 0, fade)
    # Leave headroom for MP3 reconstruction. Measure the encoded file again.
    meter = loudness.Meter(rate)
    level = meter.integrated_loudness(wave)
    wave *= 10 ** ((-19.0 - level) / 20)
    # A gentle knee for short plosives. Keep normal speech linear.
    loud = np.abs(wave) > 0.60
    wave[loud] = np.sign(wave[loud]) * (0.60 + 0.18 * np.tanh((np.abs(wave[loud]) - 0.60) / 0.18))
    wave = np.pad(wave, (round(rate * 0.030), round(rate * 0.02)))
    enc = encoder.Encoder()
    enc.set_bit_rate(128)
    enc.set_channels(1)
    enc.set_in_sample_rate(rate)
    enc.set_quality(2)
    enc.silence()
    data = bytes(enc.encode(np.int16(np.clip(wave, -1.0, 1.0) * 32767).tobytes()) + enc.flush())
    check, sr = decode(data)
    lu = meter.integrated_loudness(check)
    peak = float(np.abs(check).max())
    if sr != rate or not (-24 <= lu <= -15) or not (0.08 <= peak < 0.99):
        raise ValueError(f"Bad playback levels: {lu:.1f} LUFS, peak {peak:.3f}")
    return data, {
        "seconds": round(len(check) / rate, 3),
        "lufs": round(float(lu), 2),
        "peak": round(peak, 4),
    }
