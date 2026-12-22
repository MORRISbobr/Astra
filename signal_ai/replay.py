"""Check a finished JSON transcript against OpenSpiel and inspect the AI's turns."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .beliefs import joint_weights, table, unseen
from .engine import ROOT, Game
from .llm import ModelError, offer, resolve
from .policies import Weights, choose, learned, play_threshold
from .sessions import Json, _own_hand
from .view import HINT, View

DEMO = ROOT / "reports" / "llm" / "lesson.json"


def evidence(v: View, event: Json, policy: str) -> Json:
    """Explain a choice without seeing the actual hand or the move outcome."""
    if event["uid"] >= HINT:
        return {}
    slot = event["uid"] % 5
    counts = joint_weights(v.hand, unseen(v))[slot]
    t = table(v)
    cases = [
        {"card": i, "weight": n / sum(counts), "playable": bool(t.playable & (1 << i))}
        for i, n in enumerate(counts)
        if n
    ]
    result: Json = {"cases": cases}
    if event["reason"] == "risk":
        weights = Weights() if policy == "manual" else learned()
        result["threshold"] = play_threshold(v, slot, weights)
    return result


def analyze(data: Json, *, audit_policy: bool = False) -> Json:
    """Resolve all chance nodes again. Only for a finished transcript."""
    if data["format"] not in ("astra-1", "astra-llm-1") or not 1 <= len(data["events"]) <= 100:
        raise ValueError("Invalid transcript format or length")
    g = Game(int(data["seed"]))
    frames = []
    errors = 0
    for e in data["events"]:
        if g.over or e["turn"] != g.turn + 1 or e["actor"] != g.player:
            raise ValueError(f"Bad event order at turn {g.turn + 1}")
        if g.player == 1:
            v = g.view()
            prompt = None
            if "llm" in e:
                trace = e["llm"]
                plan = offer(v, data["policy"])
                prompt = plan.prompt
                # Check the logged choice against the recomputed shortlist, without
                # another model request. This does not certify external model identity.
                try:
                    replayed = resolve(plan, {**trace, "text": trace.get("label")})
                except ModelError as exc:
                    raise ValueError(f"LLM choice mismatch at turn {e['turn']}") from exc
                if replayed.trace != trace or (e["uid"], e["reason"], e["confidence"]) != (
                    replayed.uid,
                    replayed.reason,
                    replayed.confidence,
                ):
                    raise ValueError(f"LLM choice mismatch at turn {e['turn']}")
            elif data["format"] == "astra-llm-1":
                raise ValueError(f"Missing LLM choice at turn {e['turn']}")
            elif audit_policy:
                decision = choose(v, data["policy"])
                if (e["uid"], e["reason"], e["confidence"]) != (
                    decision.uid,
                    decision.reason,
                    decision.confidence,
                ):
                    raise ValueError(f"Policy mismatch at turn {e['turn']}")
            frames.append(
                {
                    "turn": e["turn"],
                    "human": data["events"][g.turn - 1],
                    "action": e,
                    "hand": _own_hand(v),
                    "visible": v.other,
                    "actual": g.view(0).other,
                    "clues": v.clues,
                    "lives": v.lives,
                    "stacks": v.stacks,
                    "deck": v.deck,
                    **({"prompt": prompt} if prompt else {}),
                    **evidence(v, e, data["policy"]),
                }
            )
        g.step(e["uid"])
        if e["actor"] == 1 and e["uid"] >= HINT:
            frames[-1]["eliminated"] = sum(m.bit_count() for m in v.other_masks) - sum(
                m.bit_count() for m in g.view(0).hand
            )
        last = g.view(0).last
        if not last or (e["shown"], tuple(e["touched"]), e["scored"], e["score"]) != (
            last.shown,
            last.touched,
            last.scored,
            g.score,
        ):
            raise ValueError(f"Public result mismatch at turn {g.turn}")
        errors += int(5 <= last.uid < 10 and not last.scored)
    expected = "lives" if not g.view(0).lives else "complete" if g.score == 25 else "deck"
    if (
        not g.over
        or g.score != data["score"]
        or data["misplays"] != errors
        or data["ending"] != expected
    ):
        raise ValueError("Invalid terminal result")
    return {
        "frames": frames,
        "score": g.score,
        "turns": g.turn,
        "errors": errors,
        "policy": data["policy"],
    }


def load_demo() -> Json:
    return analyze(json.loads(DEMO.read_text(encoding="utf-8")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?", default=DEMO)
    parser.add_argument("--turn", type=int, help="Inspect a specific AI turn")
    parser.add_argument(
        "--audit-policy",
        action="store_true",
        help="Recompute policies and validate recorded LLM choices",
    )
    args = parser.parse_args()
    result = analyze(
        json.loads(args.file.read_text(encoding="utf-8")), audit_policy=args.audit_policy
    )
    print(
        "Verified", result["turns"], "turns, score", result["score"], "misplays", result["errors"]
    )
    if args.turn is not None:
        frame = next((f for f in result["frames"] if f["turn"] == args.turn), None)
        if frame is None:
            parser.error("Choose an existing even-numbered AI turn")
        print(json.dumps(frame, indent=2, ensure_ascii=False))
