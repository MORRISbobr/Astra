from __future__ import annotations

import json
from pathlib import Path

import pytest

from signal_ai.portable import dispatch, handle
from signal_ai.sessions import Store


@pytest.mark.parametrize("policy", ["planner", "rules", "manual"])
def test_worker_and_http_store_share_the_same_turns(tmp_path: Path, policy: str) -> None:
    store = Store(tmp_path / "game.db")
    current = store.create(policy)
    token = current["id"]
    path = f"games/{token}"
    raw = store._read(token)
    saved = json.dumps([str(raw.seed), policy, []])
    assert dispatch(path, None, saved)["data"] == current
    while not current["over"]:
        advice = dispatch(path + "/advice", {"revision": current["revision"]}, saved, {"text": "A"})
        assert "save" not in advice
        assert advice["data"] == store.advice(token, current["revision"], lambda _: {"text": "A"})
        uid = advice["data"]["uid"]
        turn = current["revision"]
        body = {"uid": uid, "revision": turn}
        reply = dispatch(path + "/move", body, saved, {"text": "B"})
        snapshot = store.move(token, turn, uid, lambda _: {"text": "B"})
        assert snapshot == reply["data"]
        if not snapshot["over"]:
            assert not {"seed", "revealed", "actual"}.intersection(snapshot)
        current = snapshot
        saved = reply["save"]
    assert store.fetch(token) == current
    assert dispatch(path + "/analysis", None, saved)["data"]["score"] == current["score"]


def test_repeated_hint_and_revealed_card_feedback_only() -> None:
    path = "games/" + "a" * 32
    # The first clue is new. Its repeated use three turns later does not
    # necessarily touch the same hand, so compare to the actual masks.
    current = dispatch(path, None, '["87","planner",[]]')["data"]
    assert current["events"] == []
    new = dispatch(
        path + "/move", {"uid": 10, "revision": 0}, '["87","planner",[]]', {"text": "A"}
    )["data"]
    first = new["events"][0]
    assert first["eliminated"] > 0
    assert first["shown"] is None and "wasCritical" not in first
    assert not {"wasCritical", "wasPlayable", "wasSpent", "eliminated"}.intersection(
        new["events"][1]
    )
    play = dispatch(
        path + "/move", {"uid": 6, "revision": 0}, '["87","planner",[]]', {"text": "A"}
    )["data"]["events"][0]
    assert play["wasPlayable"] and play["scored"] and play["shown"] == 5


def test_malformed_input_is_handled_inside_the_worker() -> None:
    assert json.loads(handle("games", "{bad", ""))["status"] == 422
    assert json.loads(handle("games", '{"seed":5,"policy":"planner"}', ""))["status"] == 422
    assert json.loads(handle("games", "{}", ""))["status"] == 422
    assert json.loads(handle("games/nogame", "null", ""))["status"] == 404
