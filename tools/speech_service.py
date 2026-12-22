"""Build-time cloud API boundary. Only a fixed, public training phrase is sent."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

LIVE_VOICES = {
    "sofia": ("Софья", "casual"),
    "vera": ("Вера", "casual"),
    "denis": ("Денис", "casual"),
    "irina": ("Ирина", "narrator"),
    "sergey": ("Сергей", "support"),
    "vasily": ("Василий", "support"),
}
MODELS = {
    "yandex": "general-v1",
    "livetts": "livetts",
    "elevenlabs": "eleven_multilingual_v2",
    "eleven-v3": "eleven_v3",
}
SAMPLE = ("welcome", "move15", "firstOnes")
MAX_BYTES = 2_000_000


def build_request(provider: str, speaker: str, line: str, secret: str) -> urllib.request.Request:
    if provider not in MODELS or not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", speaker):
        raise ValueError("Invalid cloud provider or voice ID")
    if not secret or not re.fullmatch(r"[!-~]{8,512}", secret):
        raise ValueError("Проверьте формат ключа сервиса.")
    if not line.strip() or len(line) > 250:
        raise ValueError("A recording must fit into one short utterance")
    if provider == "yandex":
        return urllib.request.Request(
            "https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize",
            data=urllib.parse.urlencode(
                dict(text=line, lang="ru-RU", voice=speaker, format="mp3")
            ).encode(),
            headers={
                "Authorization": "Api-Key " + secret,
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
    if provider == "livetts":
        if speaker not in LIVE_VOICES:
            raise ValueError("Choose a LiveTTS voice: " + ", ".join(LIVE_VOICES))
        payload: dict[str, Any] = {
            "model": "livetts",
            "text": line,
            "hints": [{"voice": speaker}, {"role": LIVE_VOICES[speaker][1]}],
            "loudnessNormalizationType": "LUFS",
            "outputAudioSpec": {"containerAudio": {"containerAudioType": "MP3"}},
        }
        return urllib.request.Request(
            "https://tts.api.cloud.yandex.net/tts/v3/utteranceSynthesis",
            data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Authorization": "Api-Key " + secret, "Content-Type": "application/json"},
        )
    return urllib.request.Request(
        "https://api.elevenlabs.io/v1/text-to-speech/" + speaker + "?output_format=mp3_44100_128",
        data=json.dumps({"text": line, "model_id": MODELS[provider]}, ensure_ascii=False).encode(),
        headers={"xi-api-key": secret, "Content-Type": "application/json", "Accept": "audio/mpeg"},
    )


class DirectOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        raise ValueError("Unexpected redirect from voice service")


def chunks(raw: bytes) -> bytes:
    """LiveTTS can interleave text-only events with base64 audio chunks."""
    audio = bytearray()
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
            if "error" in event:
                raise ValueError("Remote synthesis error")
            encoded = (event.get("result", {}).get("audioChunk") or {}).get("data")
            if encoded:
                audio.extend(base64.b64decode(encoded, validate=True))
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError(
                "Не удалось прочитать ответ LiveTTS. Проверьте историю запросов."
            ) from error
    return bytes(audio)


def download(provider: str, req: urllib.request.Request) -> bytes:
    # Do not log keys, body or headers. No automatic retries of billable calls.
    try:
        with urllib.request.build_opener(DirectOnly()).open(req, timeout=60) as response:
            data = bytes(response.read(MAX_BYTES + 1))
    except urllib.error.HTTPError as error:
        raise ValueError(
            f"{provider} вернул HTTP {error.code}. Проверьте ключ, права и баланс."
        ) from None
    except (OSError, TimeoutError):
        raise ValueError(
            "Ошибка сети. Проверьте историю запросов в сервисе перед повтором."
        ) from None
    if len(data) > MAX_BYTES:
        raise ValueError("Oversized speech response")
    if provider == "livetts":
        data = chunks(data)
    if not (2048 <= len(data) <= 500000) or not data.startswith((b"ID3", b"\xff")):
        raise ValueError("Сервис не вернул ожидаемый MP3.")
    return data


def cache_id(text: str, speaker: str) -> str:
    version = f"livetts/v1/{speaker}/{LIVE_VOICES[speaker][1]}/{text}"
    return hashlib.sha256(version.encode()).hexdigest()


def export_pack(
    path: Path, label: str, lines: dict[str, str], recordings: dict[str, bytes]
) -> None:
    if set(lines) != set(recordings) or not re.fullmatch(r"[\w -]{1,12}", label):
        raise ValueError("Проверьте имя и полноту набора.")
    if sum(map(len, recordings.values())) > 20_000_000:
        raise ValueError("Набор слишком большой.")
    clips = {}
    for key, text in lines.items():
        data = recordings[key]
        if len(data) < 2048 or len(data) > 500000 or not data.startswith((b"ID3", b"\xff")):
            raise ValueError(f"Недоступна запись {key}")
        clips[key] = [text, base64.b64encode(data).decode("ascii")]
    bundle = {"format": "astra-voice-1", "name": label, "clips": clips}
    temp = path.with_suffix(".partial")
    temp.write_text(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")), "utf-8")
    temp.replace(path)
