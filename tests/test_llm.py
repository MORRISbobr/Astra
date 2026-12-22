"""Regression tests at the information, choice, storage and transport boundaries."""

from __future__ import annotations

import json
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from signal_ai.api import create_app
from signal_ai.engine import Game
from signal_ai.llm import Assisted, ModelError, decide, offer, pack, resolve, unpack
from signal_ai.llm_eval import episode
from signal_ai.policies import choose
from signal_ai.portable import handle
from signal_ai.provider import ChatProvider
from signal_ai.replay import analyze
from signal_ai.sessions import Record, advance

SEED = 3093010791453025411
PATH = "games/" + "a" * 32
SAVED = json.dumps([str(SEED), "planner", []])
PAYLOAD = json.dumps({"uid": 15, "revision": 0})


def test_unseen_cards_cannot_change_prompt() -> None:
    a, b = Game(244), Game(3394)
    assert a.view(1).other != b.view(1).other
    for level in ("planner", "manual", "rules"):
        assert offer(a.view(0), level) == offer(b.view(0), level)
    # The coach may show its human-view prompt; the two indistinguishable hands must match.
    hints = [
        json.loads(
            handle(
                PATH + "/advice",
                '{"revision":0}',
                json.dumps([str(seed), "planner", []]),
                '{"text":"B"}',
            )
        )["data"]
        for seed in [244, 3394]
    ]
    assert hints[0] == hints[1]
    assert hints[0]["prompt"] == offer(a.view(0), "planner").prompt
    request = json.loads(handle(PATH + "/move", PAYLOAD, SAVED))
    assert set(request) == {"prompt"}
    prompt = request["prompt"]
    assert prompt["labels"] == "ABC"
    assert set(prompt) == {"system", "user", "labels"}
    assert str(SEED) not in str(prompt) and "actual" not in str(prompt)
    assert "play #4" in prompt["user"] and "play #5" in prompt["user"]


def test_private_reply_changes_move_but_not_information_boundary() -> None:
    # First turn of the demonstration: a real choice between two certain plays.
    out = json.loads(
        handle(
            PATH + "/move",
            PAYLOAD,
            SAVED,
            json.dumps({"model": "test", "text": " B\n", "input": 100, "output": 1, "ms": 500}),
        )
    )
    data = out["data"]
    assert data["events"][1]["uid"] == 9 and data["score"] == 1 and data["revision"] == 2
    assert data["inference"] == {"model": "test", "state": "chosen", "ms": 500}
    for secret in ("candidates", "baseline", "system", "labels", "seed", "reasoning", "prompt"):
        assert secret not in json.dumps(data)
    assert json.loads(handle(PATH, "null", out["save"]))["data"] == data
    assert json.loads(handle(PATH + "/move", PAYLOAD, out["save"]))["status"] == 409
    assert json.loads(handle(PATH + "/export", "null", out["save"]))["status"] == 409
    actions = unpack(json.loads(out["save"])[2])
    assert isinstance(actions[1], Assisted)
    assert actions[1].trace["candidates"] == [8, 9, 15]
    assert actions[1].trace["label"] == "B"
    assert actions == unpack(pack(actions))
    assert (
        json.loads(
            handle(
                PATH + "/move",
                json.dumps({"uid": 15, "revision": 0, "llm": True, "text": "B"}),
                SAVED,
            )
        )["status"]
        == 422
    )


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"text": "D"},
        {"text": "A or B"},
        {"text": False},
        {"text": {"uid": 17}},
        {"text": "A\n<script>"},
        {"text": "B", "error": "timeout"},
        {"error": "unavailable"},
    ],
)
def test_bad_answer_cannot_commit_arbitrary_action(reply: dict[str, object]) -> None:
    out = json.loads(handle(PATH + "/move", PAYLOAD, SAVED, json.dumps(reply)))
    assert out["status"] == 503
    assert "data" not in out and "save" not in out
    assert "<script>" not in out["error"]
    assert json.loads(handle(PATH, "null", SAVED))["data"]["revision"] == 0


@pytest.mark.parametrize("level", ["planner", "manual", "rules"])
def test_shortlists_are_safe_across_all_difficulties(level: str) -> None:
    choices = 0
    for seed in range(10):
        g = Game(seed)
        while not g.over:
            v = g.view()
            if g.player == 0:
                g.step(choose(v).uid)
                continue
            plan = offer(v, level)
            assert 2 <= len(plan.options) <= 3
            assert len({d.uid for d in plan.options}) == len(plan.options)
            for i, option in enumerate(plan.options):
                assert option.uid in v.legal
                decision = resolve(plan, {"text": "ABC"[i]})
                assert decision.uid == option.uid
                if 5 <= decision.uid < 10 and (level == "rules" or v.lives == 1):
                    assert decision.confidence == 1
            fake = Mock(return_value={"text": "A"})
            chosen = decide(v, level, fake)
            fake.assert_called_once_with(plan.prompt)
            choices += 1
            g.step(chosen.uid)
    assert choices > 10


def test_replay_checks_actions_without_calling_model() -> None:
    full = episode(
        SEED, lambda q: {"text": q["labels"][-1], "model": "mock", "input": 92, "output": 1}
    )
    frames = analyze(full, audit_policy=True)["frames"]
    f = next(frame for frame in frames if frame.get("prompt"))
    assert f["prompt"]["labels"] and f["action"]["llm"]["state"] == "chosen"
    f["action"]["llm"]["label"] = "Z"
    with pytest.raises(ValueError, match="LLM choice mismatch"):
        analyze(full, audit_policy=True)


def test_no_provider_on_stale_or_illegal_move() -> None:
    record = Record("a" * 32, SEED, "planner")
    fake = Mock()
    with pytest.raises(ValueError):
        advance(record, 0, 0, fake)
    from signal_ai.sessions import Conflict

    with pytest.raises(Conflict):
        advance(record, 2, 15, fake)
    fake.assert_not_called()


def test_server_is_opt_in_and_does_not_expose_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("ASTRA_LLM_URL", "ASTRA_LLM_MODEL", "ASTRA_LLM_KEY", "ASTRA_LLM_GRAMMAR"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(create_app(tmp_path / "closed.db"), base_url="http://127.0.0.1") as client:
        assert not client.get("/api/llm").json()["available"]
        assert client.post("/api/games", json={}).status_code == 503
        assert (
            client.post("/api/games/" + "a" * 32 + "/move", json=json.loads(PAYLOAD)).status_code
            == 503
        )
    monkeypatch.setenv("ASTRA_LLM_URL", "https://sample.invalid/v1/chat/completions")
    monkeypatch.setenv("ASTRA_LLM_MODEL", "example")
    monkeypatch.setenv("ASTRA_LLM_KEY", "test-secret")
    with (
        TestClient(create_app(tmp_path / "enabled.db"), base_url="http://127.0.0.1") as client,
        patch("signal_ai.sessions.secrets.randbits", return_value=SEED),
        patch("signal_ai.provider.build_opener") as factory,
    ):
        config = client.get("/api/llm").json()
        assert config == {"mode": "remote", "model": "example", "available": True}
        token = client.post("/api/games", json={}).json()["id"]
        factory.assert_not_called()
        response = factory.return_value.open.return_value.__enter__.return_value
        response.read.return_value = b'{"choices":[{"message":{"content":"B"}}],"usage":{"prompt_tokens":50,"completion_tokens":1}}'
        url = "/api/games/" + token + "/move"
        sent = client.post(url, json=json.loads(PAYLOAD))
        assert sent.json()["events"][-1]["uid"] == 9
        assert "test-secret" not in sent.text
        req = factory.return_value.open.call_args.args[0]
        assert req.headers["Authorization"] == "Bearer test-secret"
        assert set(json.loads(req.data)) == {
            "model",
            "temperature",
            "max_tokens",
            "stream",
            "messages",
        }
        assert token not in str(req.data) and str(SEED) not in str(req.data)
        assert client.post(url, json=json.loads(PAYLOAD)).status_code == 409
        factory.return_value.open.assert_called_once()


def test_transport_restrictions_and_failures() -> None:
    for url in (
        "http://example.org/v1/chat/completions",
        "https://name:secret@api.invalid/chat/completions",
        "https://api.invalid/chat/completions?key=secret",
        "file:///tmp/chat/completions",
    ):
        with pytest.raises(ValueError):
            ChatProvider(url, "model")
    provider = ChatProvider("http://127.0.0.1:8080/v1/chat/completions", "local", grammar=True)
    with patch("signal_ai.provider.build_opener") as factory:
        prompt = {"system": "system", "user": "test", "labels": "AB"}
        factory.return_value.open.side_effect = URLError(TimeoutError())
        assert provider(prompt)["error"] == "timeout"
        factory.return_value.open.side_effect = IncompleteRead(b"")
        assert provider(prompt)["error"] == "unavailable"
        factory.return_value.open.side_effect = URLError("offline")
        assert provider(prompt)["error"] == "unavailable"
        assert (
            json.loads(factory.return_value.open.call_args.args[0].data)["grammar"]
            == "root ::= [AB]"
        )


@pytest.mark.parametrize("route", ["move", "advice"])
def test_no_bypass_or_implicit_fallback(route: str) -> None:
    body = {"revision": 0, **({"uid": 15} if route == "move" else {})}
    url = PATH + "/" + route
    for extra in ({"llm": False}, {"llm": True}, {"text": "A"}, {"uid": True}):
        assert json.loads(handle(url, json.dumps({**body, **extra}), SAVED))["status"] == 422
    first = json.loads(handle(url, json.dumps(body), SAVED))
    assert set(first) == {"prompt"} and len(first["prompt"]["labels"]) >= 2
    for bad_reply in ({}, {"text": ""}, {"error": "timeout"}, {"text": "B", "error": "busy"}):
        result = json.loads(handle(url, json.dumps(body), SAVED, json.dumps(bad_reply)))
        assert result["status"] == 503 and "save" not in result and "data" not in result
    good = json.loads(handle(url, json.dumps(body), SAVED, '{"text":"B","model":"tiny"}'))
    if route == "advice":
        assert "save" not in good and good["data"]["uid"] == 13
        assert good["data"]["llm"]["label"] == "B"
    else:
        assert good["data"]["events"][1]["uid"] == 9
        assert good["data"]["revision"] == 2


def test_bad_answer_rolls_back_sqlite_and_allows_same_request(tmp_path: Path) -> None:
    from signal_ai.sessions import Store

    store = Store(tmp_path / "game.db")
    with patch("signal_ai.sessions.secrets.randbits", return_value=SEED):
        before = store.create("planner")
    token = before["id"]
    with pytest.raises(ModelError):
        store.move(token, 0, 15, lambda _: {"error": "timeout"})
    assert store.fetch(token) == before
    helper = Mock(return_value={"text": "B"})
    assert store.advice(token, 0, helper)["uid"] == 13
    assert store.fetch(token) == before
    assert store.move(token, 0, 15, helper)["events"][-1]["uid"] == 9
    assert helper.call_count == 2
    assert helper.call_args_list[0].args[0] != helper.call_args_list[1].args[0]


def test_demo_all_turns_are_model_decisions_and_verified() -> None:
    from signal_ai.replay import DEMO

    data = json.loads(DEMO.read_text(encoding="utf-8"))
    frames = analyze(data, audit_policy=True)["frames"]
    for frame in frames:
        trace = frame["action"]["llm"]
        assert trace["input"] and trace["output"] == 1
        assert trace["label"] in frame["prompt"]["labels"]
        assert len(trace["candidates"]) >= 2
        assert trace["candidates"]["ABC".index(trace["label"])] == frame["action"]["uid"]
    del data["events"][1]["llm"]
    with pytest.raises(ValueError, match="Missing LLM choice"):
        analyze(data)
