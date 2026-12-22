"""Durable local sessions, turn validation and redaction at the human boundary."""

from __future__ import annotations

import json
import secrets
import sys
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .beliefs import estimate, table
from .engine import Game
from .llm import Assisted, Provider, decide, offer, pack, resolve, unpack
from .policies import Decision
from .view import HINT, PLAY, View

if sys.platform != "emscripten":
    import sqlite3

Json = dict[str, Any]


class MissingGame(Exception):
    pass


class Conflict(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Record:
    token: str
    seed: int
    policy: str
    actions: tuple[Decision, ...] = ()


def _act(g: Game, decision: Decision) -> Json:
    """Only public information. In particular no advice from the other seat."""
    before = g.view(0) if g.player == 0 else None
    g.step(decision.uid)
    last = g.view(0).last
    if last is None or last.uid != decision.uid:
        raise RuntimeError("Bad public event from OpenSpiel")
    event: Json = {"turn": g.turn, "score": g.score, **asdict(last)}
    if before is not None:
        # Feedback must use only the human observation and the now-public result.
        if last.shown is None:
            event["eliminated"] = sum(m.bit_count() for m in before.other_masks) - sum(
                m.bit_count() for m in g.view(0).other_masks
            )
        else:
            features = table(before)
            bit = 1 << last.shown
            event["wasCritical"] = bool(features.critical & bit)
            event["wasSpent"] = bool(features.spent & bit)
            event["wasPlayable"] = bool(features.playable & bit)
    return event


def restore(record: Record) -> tuple[Game, list[Json]]:
    g = Game(record.seed)
    return g, [_act(g, d) for d in record.actions]


def _own_hand(v: View) -> list[Json]:
    # The coach has exactly the same observation as the human, including exclusions.
    return [
        {
            "mask": m,
            "possible": e.possible,
            "play": e.play,
            "spent": e.spent,
            "critical": e.critical,
        }
        for m, e in zip(v.hand, estimate(v, table(v)), strict=True)
    ]


def snapshot(record: Record, g: Game, events: list[Json]) -> Json:
    if not g.over and g.player != 0:
        raise RuntimeError("Human snapshot taken in the middle of a round")
    v = g.view(0)
    data: Json = {
        "id": record.token,
        "policy": record.policy,
        "revision": g.turn,
        "score": g.score,
        "deck": v.deck,
        "clues": v.clues,
        "lives": v.lives,
        "stacks": v.stacks,
        "discarded": v.discarded,
        "hand": _own_hand(v),
        "other": v.other,
        "otherMasks": v.other_masks,
        "legal": v.legal,
        "turnsLeft": g.turns_left,
        "over": g.over,
        "events": events,
    }
    if record.actions and isinstance(record.actions[-1], Assisted):
        # A summary of the last call is safe. Its prompt/options are private until game over.
        trace = record.actions[-1].trace
        data["inference"] = {
            key: value for key, value in trace.items() if key in ("state", "ms", "model", "error")
        }
    if g.over:
        # Now the public transcript is complete. Revealing the deal identifier
        # and the assistant's past reasoning no longer gives extra moves.
        data["seed"] = str(record.seed)
        data["revealed"] = g.view(1).other
        data["ending"] = "lives" if not v.lives else "complete" if g.score == 25 else "deck"
        for e, d in zip(events, record.actions, strict=True):
            if e["actor"] == 1:
                e["reason"] = d.reason
                e["confidence"] = d.confidence
                if isinstance(d, Assisted):
                    e["llm"] = d.trace
    return data


def advise(current: Record, revision: int, provider: Provider) -> Json:
    """A read-only LLM request anchored to the human view of this exact revision."""
    if revision != len(current.actions):
        raise Conflict("Партия уже изменилась")
    g, _ = restore(current)
    if g.over or g.player != 0:
        raise Conflict("Совет для этого хода недоступен")
    plan = offer(g.view(0), "planner")
    advice = resolve(plan, provider(plan.prompt))
    return {
        "uid": advice.uid,
        "reason": advice.reason,
        "confidence": advice.confidence,
        "revision": revision,
        "llm": advice.trace,
        "prompt": plan.prompt,
    }


def advance(current: Record, revision: int, uid: int, provider: Provider) -> tuple[Record, Json]:
    """Apply one complete human/partner turn before committing to either store."""
    if revision != len(current.actions):
        raise Conflict("Партия уже изменилась")
    g, events = restore(current)
    if g.over:
        raise Conflict("Партия завершена")
    if g.player != 0 or uid not in g.legal:
        raise ValueError("Такой ход сейчас недоступен")
    pair = [Decision(uid, "human")]
    events.append(_act(g, pair[0]))
    if not g.over:
        if g.player != 1:
            raise RuntimeError("Unexpected player")
        ai = decide(g.view(1), current.policy, provider)
        events.append(_act(g, ai))
        pair.append(ai)
    finished = Record(current.token, current.seed, current.policy, current.actions + tuple(pair))
    response = snapshot(finished, g, events)
    return finished, response


class Store:
    """A private seed plus UIDs is enough to reconstruct every OpenSpiel state.

    The conditional revision update prevents two tabs from advancing one turn
    twice. A failed operation does not leave a half-finished round on disk.
    """

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS games (
                  token TEXT PRIMARY KEY, seed INTEGER NOT NULL, policy TEXT NOT NULL,
                  actions TEXT NOT NULL, revision INTEGER NOT NULL,
                  touched INTEGER NOT NULL DEFAULT (unixepoch())
                )
            """)

    def create(self, policy: str) -> Json:
        if policy not in ("planner", "rules", "manual"):
            raise ValueError("Стратегия недоступна")
        record = Record(secrets.token_hex(16), secrets.randbits(62), policy)
        result = snapshot(record, Game(record.seed), [])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO games(token,seed,policy,actions,revision) VALUES(?,?,?,'[]',0)",
                (record.token, record.seed, record.policy),
            )
        return result

    def _read(self, token: str) -> Record:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT seed,policy,actions FROM games WHERE token=?", (token,)
            ).fetchone()
        if row is None:
            raise MissingGame
        return Record(token, row[0], row[1], unpack(json.loads(row[2])))

    def fetch(self, token: str) -> Json:
        record = self._read(token)
        return snapshot(record, *restore(record))

    def advice(self, token: str, revision: int, provider: Provider) -> Json:
        return advise(self._read(token), revision, provider)

    def move(self, token: str, revision: int, uid: int, provider: Provider) -> Json:
        current = self._read(token)
        finished, response = advance(current, revision, uid, provider)
        actions = json.dumps(pack(finished.actions))
        with closing(sqlite3.connect(self.path)) as db, db:
            changed = db.execute(
                "UPDATE games SET actions=?, revision=?, touched=unixepoch() "
                "WHERE token=? AND revision=?",
                (actions, len(finished.actions), token, revision),
            ).rowcount
            if changed != 1:
                raise Conflict("Ход уже принят в другой вкладке")
        return response


def transcript(data: Json) -> Json:
    """Portable human-readable public replay for a *finished* session."""
    if not data["over"]:
        raise Conflict("Разбор доступен после завершения партии")
    events = data["events"]
    return {
        "format": "astra-llm-1"
        if all("llm" in e for e in events if e["actor"] == 1)
        else "astra-1",
        "engine": "OpenSpiel 2.0.2 / hanabi",
        "seed": data["seed"],
        "policy": data["policy"],
        "score": data["score"],
        "ending": data["ending"],
        "misplays": sum(1 for e in events if PLAY <= e["uid"] < HINT and not e["scored"]),
        "events": events,
    }
