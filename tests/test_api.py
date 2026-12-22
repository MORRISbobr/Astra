from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from signal_ai.api import create_app
from signal_ai.sessions import Conflict, Store


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with patch("signal_ai.provider.ChatProvider.from_env") as env:
        env.return_value.return_value = {"model": "test", "text": "A", "input": 90, "output": 1}
        with TestClient(
            create_app(tmp_path / "data" / "games.db"), base_url="http://127.0.0.1"
        ) as session:
            yield session


def test_new_session_is_private(client: TestClient) -> None:
    response = client.post("/api/games", json={})
    assert response.status_code == 201
    j = response.json()
    assert len(j["id"]) == 32 and j["revision"] == 0
    assert "seed" not in j and "revealed" not in j and "actual" not in j
    assert set(j["hand"][0]) == {"mask", "possible", "play", "spent", "critical"}
    assert len(j["other"]) == len(j["hand"]) == 5
    assert "advice" not in j
    path = "/api/games/" + j["id"]
    assert client.post(path + "/advice", json={"revision": 0}).json()["uid"] in j["legal"]
    assert client.get(path).json() == j
    assert client.get(path + "/analysis").status_code == 409
    assert client.get(path + "/export").status_code == 409
    assert client.get("/api/games/" + "f" * 32).status_code == 404


@pytest.mark.parametrize("uid", [0, 2, True, 5.0, 99, -1, "5", {}, None])
def test_bad_request_keeps_revision(client: TestClient, uid: object) -> None:
    g = client.post("/api/games", json={}).json()
    path = "/api/games/" + g["id"]
    assert client.post(path + "/move", json={"uid": uid, "revision": 0}).status_code == 422
    assert client.get(path).json() == g


def test_seed_cannot_be_chosen_by_browser_or_another_site(client: TestClient) -> None:
    for body in ({"seed": 2}, {"policy": "random"}, {"policy": "invalid"}, {"seat": 1}):
        assert client.post("/api/games", json=body).status_code == 422
    assert (
        client.post(
            "/api/games", json={}, headers={"Origin": "https://unrelated.invalid"}
        ).status_code
        == 403
    )
    assert (
        client.post("/api/games", json={}, headers={"Host": "unrelated.invalid"}).status_code == 400
    )


def test_duplicate_round_two_tabs(tmp_path: Path) -> None:
    db = tmp_path / "local.db"
    g = Store(db).create("planner")

    def move() -> str:
        try:
            Store(db).move(g["id"], 0, g["legal"][0], lambda _: {"text": "A"})
            return "accepted"
        except Conflict:
            return "rejected"

    with ThreadPoolExecutor(2) as pool:
        attempts = [pool.submit(move) for _ in range(2)]
        assert sorted(f.result() for f in attempts) == ["accepted", "rejected"]
    assert Store(db).fetch(g["id"])["revision"] == 2


@pytest.mark.parametrize("policy", ["planner", "rules", "manual"])
def test_finish_restart_replay_and_refuse_extra_move(client: TestClient, policy: str) -> None:
    state: dict[str, Any] = client.post("/api/games", json={"policy": policy}).json()
    path = "/api/games/" + state["id"]
    while not state["over"]:
        revision = state["revision"]
        assert revision < 100
        assert "seed" not in state and "revealed" not in state
        assert all("reason" not in e and "confidence" not in e for e in state["events"])
        hint = client.post(path + "/advice", json={"revision": revision}).json()
        assert hint["llm"]["label"] == "A" and hint["revision"] == revision
        body = {"uid": hint["uid"], "revision": revision}
        response = client.post(path + "/move", json=body)
        assert response.status_code == 200
        state = response.json()
        assert state["revision"] in (revision + 1, revision + 2)
        assert client.post(path + "/move", json=body).status_code == 409
        if state["revision"] == 2:
            assert client.get(path).json() == state
    assert not state["legal"] and "advice" not in state
    assert state["seed"] and state["revealed"]
    assert (
        client.post(path + "/move", json={"uid": 5, "revision": state["revision"]}).status_code
        == 409
    )
    exported = client.get(path + "/export")
    assert exported.status_code == 200 and "attachment" in exported.headers["Content-Disposition"]
    assert exported.json()["score"] == state["score"]
    assert client.get(path + "/analysis").json()["turns"] == state["revision"]


def test_real_example_and_metrics(client: TestClient) -> None:
    demo = client.get("/api/example").json()
    assert demo["turns"] // 2 == len(demo["frames"]) > 0
    frame = demo["frames"][0]
    assert frame["turn"] == 2 and frame["action"]["llm"]["state"] == "chosen"
    assert frame["prompt"]["labels"] and "user" in frame["prompt"]
    study = client.get("/api/study").json()
    assert study["choices"] == study["partner_turns"] > 0
    assert "paired" not in study
    assert "OpenSpiel" in client.get("/notices.txt").text
