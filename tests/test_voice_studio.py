"""Build-time speech tools. Network and billing are never used by the tests."""

import argparse
import base64
import io
import json
import re
import urllib.parse
from importlib import import_module
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest


@pytest.fixture
def studio(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    mod = import_module("voice_studio")
    monkeypatch.setattr(mod, "CACHED", tmp_path)
    for name in mod.VARIABLES.values():
        monkeypatch.delenv(name, raising=False)

    def unexpected(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("Unexpected network access")

    monkeypatch.setattr(mod.urllib.request, "build_opener", unexpected)
    return mod


def args(**extra: Any) -> argparse.Namespace:
    return argparse.Namespace(
        **{
            "provider": "yandex",
            "voice": "alena",
            "name": None,
            "render": False,
            "sample": True,
            "install": False,
            **extra,
        }
    )


def test_spoken_text_matches_every_label(studio: ModuleType) -> None:
    plain, marked = studio.load_script()
    assert len(plain) == len(marked) >= 100
    assert {k: v.replace("+", "") for k, v in marked.items()} == plain
    for phrase in marked.values():
        assert all(w.count("+") <= 1 for w in re.findall("[А-Яа-яЁё+]+", phrase))
        assert not re.search(r"\+(?![ауоыиэяюёеАУОЫИЭЯЮЁЕ])", phrase)


def test_preview_is_offline_and_missing_key_stops_before_request(
    studio: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    studio.generate(args())
    assert "3 to render" in capsys.readouterr().out
    with pytest.raises(ValueError, match="YANDEX_SPEECHKIT_API_KEY"):
        studio.generate(args(render=True))
    with pytest.raises(ValueError, match="complete voice"):
        studio.generate(args(install=True))
    with pytest.raises(ValueError, match="Invalid voice"):
        studio.generate(args(voice="../unsafe"))


def test_request_format_uses_only_spoken_line(
    studio: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = "Подскажите число один."
    for name in studio.VARIABLES.values():
        monkeypatch.setenv(name, "local-test-placeholder")
    a = studio.api_request("yandex", "alena", text)
    assert a.host == "tts.api.cloud.yandex.net"
    assert a.get_header("Authorization") == "Api-Key local-test-placeholder"
    assert urllib.parse.parse_qs(a.data.decode()) == {
        "voice": ["alena"],
        "lang": ["ru-RU"],
        "format": ["mp3"],
        "text": [text],
    }
    b = studio.api_request("elevenlabs", "TestID_42", text)
    assert b.host == "api.elevenlabs.io"
    assert b.get_header("Xi-api-key") == "local-test-placeholder"
    assert json.loads(b.data) == {"model_id": "eleven_multilingual_v2", "text": text}
    for req in (a, b):
        assert "local-test-placeholder" not in req.full_url
        assert b"local-test-placeholder" not in req.data


def test_bad_service_response_and_redirect_are_rejected(
    studio: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("YANDEX_SPEECHKIT_API_KEY", "test-only")
    fake = SimpleNamespace(open=lambda *a, **k: io.BytesIO(b'{"error":"unavailable"}'))
    monkeypatch.setattr(studio.urllib.request, "build_opener", lambda *a: fake)
    with pytest.raises(ValueError, match="MP3"):
        studio.cloud("yandex", "alena", "Проверка.")
    with pytest.raises(ValueError, match="redirect"):
        studio.DirectOnly().redirect_request()


def test_cached_lines_are_not_billed_twice(
    studio: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    called = []

    def synth(provider: str, speaker: str, line: str) -> tuple[bytes, int]:
        called.append(line)
        return line.encode(), 48000

    monkeypatch.setattr(studio, "cloud", synth)
    monkeypatch.setattr(studio, "master", lambda data, sr: (data, {"seconds": 1.0, "lufs": -19}))
    studio.generate(args(render=True))
    assert len(called) == 3
    studio.generate(args(render=True))
    assert len(called) == 3
    (tmp_path / "yandex-alena/move15.mp3").write_bytes(b"damaged")
    studio.generate(args(render=True))
    assert called[-1] == "Подскажите число один."
    assert len(called) == 4
    with pytest.raises(ValueError, match="No complete"):
        studio.generate(args(install=True, sample=False))


def test_livetts_conversation_keeps_api_credentials_out_of_audio(
    studio: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("YANDEX_SPEECHKIT_API_KEY", "local-test-placeholder")
    req = studio.api_request("livetts", "sofia", "Начнём вместе.")
    assert req.full_url == "https://tts.api.cloud.yandex.net/tts/v3/utteranceSynthesis"
    data = json.loads(req.data)
    assert data["model"] == "livetts"
    assert data["hints"] == [{"voice": "sofia"}, {"role": "casual"}]
    assert data["outputAudioSpec"]["containerAudio"]["containerAudioType"] == "MP3"
    assert "local-test-placeholder" not in req.data.decode()
    b1, b2 = b"ID3" + b"A" * 2000, b"B" * 2048

    def encoded(value: bytes) -> dict[str, object]:
        return {"result": {"audioChunk": {"data": base64.b64encode(value).decode()}}}

    chunks = [encoded(b1), {"result": {"textChunk": {"text": "Локальная проверка"}}}, encoded(b2)]
    stream = chr(10).join(json.dumps(obj) for obj in chunks).encode()
    assert studio.services.chunks(stream) == b1 + b2
    with pytest.raises(ValueError):
        studio.services.chunks(b'{"error":{"code":3}}')
    with pytest.raises(ValueError):
        studio.api_request("livetts", "alena", "Начнём.")


def test_voice_pack_contains_only_current_text_and_mp3s(studio: ModuleType, tmp_path: Path) -> None:
    lines, _ = studio.load_script()
    pack = tmp_path / "test.astra"
    mp3s = {
        k: (studio.FRONT / "public/voice" / ("tera-ru_f2-" + k + ".mp3")).read_bytes()
        for k in lines
    }
    studio.services.export_pack(pack, "Мира", lines, mp3s)
    data = json.loads(pack.read_bytes())
    assert set(data) == {"name", "format", "clips"}
    assert data["format"] == "astra-voice-1"
    for k, value in lines.items():
        assert data["clips"][k][0] == value
        assert base64.b64decode(data["clips"][k][1]) == mp3s[k]
    with pytest.raises(ValueError):
        studio.services.export_pack(pack, "Мира", lines, {})
