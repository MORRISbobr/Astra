"""The lesson must compare two actual recordings, never trigger a remote request."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from signal_ai import lesson, local_qwen
from signal_ai.llm import offer
from signal_ai.replay import DEMO


def test_same_position_different_real_replies(capsys: pytest.CaptureFixture[str]) -> None:
    first, second = lesson.read_examples()
    plan = offer(lesson.before_turn(first).view(1), first["policy"])
    assert plan == offer(lesson.before_turn(second).view(1), second["policy"])
    assert [action.uid for action in plan.options] == [14, 12, 4]
    assert [g["events"][11]["llm"]["label"] for g in (first, second)] == ["C", "A"]
    assert "5 → 6, колода 34 → 33" in lesson.describe(first, 4)
    assert "5 → 4, колода 34 → 34" in lesson.describe(second, 14)
    assert "зелёный" in lesson.describe(first, 12)
    lesson.check_error(first, first["events"][11]["llm"]["label"])
    assert "503" in capsys.readouterr().out


def test_live_lesson_never_uses_cloud_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASTRA_LLM_URL", "https://example.invalid/v1/chat/completions")
    monkeypatch.setenv("ASTRA_LLM_MODEL", "not-authorized")
    with (
        patch("signal_ai.local_qwen.shutil.which", return_value=None),
        patch("signal_ai.provider.build_opener") as network,
        pytest.raises(RuntimeError, match="llama-server"),
    ):
        lesson.lesson(False)
    network.assert_not_called()


def test_refuse_damaged_lesson_weights(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local_qwen, "ROOT", tmp_path)
    (tmp_path / "models").mkdir()
    (tmp_path / "models/qwen.gguf").write_bytes(b"not the bundled weights")
    with (
        patch("signal_ai.local_qwen.shutil.which", return_value="llama-server"),
        patch("signal_ai.local_qwen.subprocess.Popen") as launch,
        pytest.raises(RuntimeError, match="qwen.gguf"),
        local_qwen.local_qwen(),
    ):
        pytest.fail("A local service should not be reached")
    launch.assert_not_called()


def test_abort_if_hands_differ(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = json.loads(DEMO.read_text(encoding="utf-8"))
    alternate = DEMO.with_name("example.json").read_text(encoding="utf-8")
    (tmp_path / "example.json").write_text(alternate, encoding="utf-8")
    other = tmp_path / "lesson.json"
    data["seed"] = "7"
    other.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(lesson, "DEMO", other)
    with pytest.raises(ValueError):
        lesson.read_examples()
