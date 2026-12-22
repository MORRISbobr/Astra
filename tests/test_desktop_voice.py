"""Exercise cloud recorder controls and exported bytes without a real key or network."""

import base64
import json
from importlib import import_module
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    pytest.importorskip("tkinter")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    mod = import_module("live_voice")
    monkeypatch.setattr(mod, "base_path", lambda: tmp_path / "cache")
    monkeypatch.setattr(mod, "download", lambda *a: pytest.fail("Unexpected paid request"))
    return mod


def test_recording_is_never_implicit(recorder: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, str]] = []

    def refuse(title: str, prompt: str, **kw: Any) -> bool:
        assert kw["default"] == recorder.messagebox.NO
        seen.append((title, prompt))
        return False

    monkeypatch.setattr(recorder.messagebox, "askyesno", refuse)
    monkeypatch.setattr(recorder.threading, "Thread", lambda *a, **k: pytest.fail("Unsafe start"))
    status: list[str] = []
    state = SimpleNamespace(
        busy=False,
        secret=SimpleNamespace(get=lambda: ""),
        status=SimpleNamespace(set=status.append),
        root=None,
        voice="sofia",
    )
    recorder.Window.begin(state, None)
    assert "API-ключ" in status[0] and not seen
    state.secret = SimpleNamespace(get=lambda: "local-placeholder")
    recorder.Window.begin(state, None)
    assert len(seen) == 1 and "0,75 ₽" in seen[0][1]
    assert "local-placeholder" not in str(seen) and not state.busy


def test_cached_preview_and_full_pack(
    recorder: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = recorder.LINES
    by_text = {text: k for k, text in lines.items()}
    files: Path = recorder.ROOT / "frontend/public/voice"
    seen: list[str] = []

    def mock_download(provider: str, req: Any) -> bytes:
        assert provider == "livetts" and req.host == "tts.api.cloud.yandex.net"
        key = by_text[json.loads(req.data)["text"]]
        seen.append(key)
        return (files / f"tera-ru_f2-{key}.mp3").read_bytes()

    monkeypatch.setattr(recorder, "download", mock_download)
    for k in recorder.missing("sofia", recorder.SAMPLE):
        recorder.clip("sofia", k, "local-placeholder")
    assert len(seen) == 3 and not recorder.missing("sofia", recorder.SAMPLE)
    assert recorder.preview("sofia").read_bytes() == b"".join(
        recorder.asset("sofia", k).read_bytes() for k in recorder.SAMPLE
    )
    todo = recorder.missing("sofia", tuple(lines))
    assert recorder.estimate(len(todo)) == "25,25 ₽"
    for k in todo:
        recorder.clip("sofia", k, "local-placeholder")
    assert len(seen) == len(lines) == len(set(seen)) == 104
    assert len(recorder.missing("denis", tuple(lines))) == 104
    dest = tmp_path / "Для игры.astra"
    recorder.save("sofia", dest)
    assert b"local-placeholder" not in dest.read_bytes()
    clips = json.loads(dest.read_bytes())["clips"]
    for k in lines:
        assert clips[k][0] == lines[k]
        assert base64.b64decode(clips[k][1]) == recorder.asset("sofia", k).read_bytes()


def test_cancel_before_first_clip(recorder: ModuleType) -> None:
    state = SimpleNamespace(cancel=recorder.threading.Event(), pending=recorder.queue.Queue())
    state.cancel.set()
    recorder.Window.worker(state, "sofia", list(recorder.SAMPLE), "local-placeholder", None)
    kind, result = state.pending.get_nowait()
    assert kind == "done" and "остановлена" in result
    assert not recorder.base_path().exists()
