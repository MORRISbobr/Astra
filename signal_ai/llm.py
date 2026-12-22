"""A language model ranks a small set of legal actions. It never receives a Game."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .beliefs import estimate, table
from .policies import Decision, Weights, _hint_value, learned, play_threshold
from .view import HINT, PLAY, RANK, View, types

SYSTEM = (
    "Choose the best letter. Maximize the value of the clue. Minimize risk of discard. "
    "Prefer a sure point and help your partner in Hanabi."
)
LABELS = "ABC"
COLORS = ("red", "yellow", "green", "white", "blue")
HINTS = {
    "unlock": "enables a sure play",
    "point": "helps a play",
    "save": "protects a last copy",
    "narrow": "narrows choices",
    "pass": "passes the turn",
}
Json = dict[str, Any]
Provider = Callable[[Json], Json]


@dataclass(frozen=True, slots=True)
class Assisted(Decision):
    trace: Json = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Offer:
    options: tuple[Decision, ...]
    prompt: Json


class NeedAnswer(Exception):
    """Ask the private Worker to run inference before committing the turn."""

    def __init__(self, prompt: Json):
        self.prompt = prompt


class ModelError(Exception):
    """No LLM answer means no decision and no database update."""

    def __init__(self, code: str):
        super().__init__(
            {
                "timeout": "Модель не успела ответить.",
                "busy": "Модель занята другим запросом.",
                "invalid": "Модель вернула ответ вне списка.",
            }.get(code, "Не удалось получить ответ от модели.")
        )


def _percent(chance: float) -> str:
    if 0 < chance < 0.01:
        return "<1%"
    if 0.99 < chance < 1:
        return ">99%"
    return f"{round(chance * 100)}%"


def offer(v: View, policy: str) -> Offer:
    """Describe 2–3 legal options from this seat. No default action or hidden deal."""
    if policy not in ("planner", "manual", "rules") or not v.legal:
        raise ValueError("Invalid level or seat")
    t = table(v)
    hand = estimate(v, t)
    w = learned() if policy == "planner" else Weights()
    last = v.turns_left == 1
    # Numbers rank candidates for inclusion. Only the LLM can commit a choice.
    ranked: list[tuple[float, Decision, str]] = []
    for uid in v.legal:
        if uid >= HINT:
            value, why = _hint_value(v, t, uid, w)
            hint = COLORS[uid - HINT] if uid < RANK else str(uid - RANK + 1)
            if value == 0:
                why = "pass"
            priority = min(16, value) - (w.keep_chip if v.clues == 1 else 0)
            if policy == "rules":
                # On hard, leave the human more of the planning.
                priority = (4 if why in ("point", "unlock") else 0) + (uid >= RANK)
            text = f"hint {hint}, {HINTS[why]}, value {value:.1f}"
            decision = Decision(uid, "end" if last else why)
        elif uid >= PLAY:
            i = uid - PLAY
            card = hand[i]
            sure = card.play == 1
            if not sure and (
                policy == "rules"
                or v.lives < 2
                or not card.play
                or (not last and card.play < play_threshold(v, i, w))
            ):
                continue
            possible = types(card.possible)
            chain = sum(c % 5 < 4 and c + 1 in v.other for c in possible)
            finish = v.clues < 8 and all(c % 5 == 4 for c in possible)
            priority = (30 if sure else 19 if last else 7) + card.play + chain / len(possible)
            text = f"play #{i + 1}, {_percent(card.play)} score"
            if chain:
                text += ", may help partner"
            if finish:
                text += ", restores a clue"
                priority += 0.5
            decision = Decision(uid, "certain" if sure else "last" if last else "risk", card.play)
        else:
            card = hand[uid]
            risk = (
                w.critical * card.critical
                + w.keep_play * card.play
                + 0.55 * card.near
                + w.keep_known * (v.hand[uid].bit_count() <= 5)
                + w.age * uid
            )
            priority = 3.0 - risk + 1.5 * card.spent
            if v.clues >= 6:
                priority -= 3
            if card.spent == 1:
                priority = 5.0
            if card.critical == 1 or card.play == 1:
                priority -= 30
            text = (
                f"discard #{uid + 1}, {_percent(card.spent)} useless, "
                f"{_percent(card.critical)} last copy"
            )
            reason = "spent" if card.spent == 1 else "preserve"
            decision = Decision(uid, "end" if last else reason, card.spent)
        if last and not (PLAY <= uid < HINT):
            priority = min(1.0, priority)
        ranked.append((priority, decision, text))

    ranked.sort(key=lambda item: (-item[0], item[1].uid))
    options = tuple(item[1] for item in ranked[: len(LABELS)])
    if len(options) < 2:
        # With 8 clues at least a color and a rank are legal. Otherwise we can discard.
        raise RuntimeError("Expected multiple actions in two-player Hanabi")
    lines = [
        f"Lives: {v.lives}, clues: {v.clues}, deck: {v.deck}. What is the most helpful action?"
    ]
    if v.turns_left is not None:
        lines.append(f"Turns remaining: {v.turns_left}.")
    for label, (_, _, text) in zip(LABELS, ranked, strict=False):
        lines.append(f"{label}. {text}")
    lines.append("The best choice is")
    return Offer(
        options, {"system": SYSTEM, "user": "\n".join(lines), "labels": LABELS[: len(options)]}
    )


def _integer(value: object, limit: int) -> int:
    return value if type(value) is int and 0 <= value <= limit else 0


def resolve(plan: Offer, answer: Json) -> Assisted:
    """Accept only a listed letter. No answer, no move."""
    if not isinstance(answer, dict):
        raise ModelError("invalid")
    if answer.get("error"):
        raise ModelError(str(answer["error"]))
    text = answer.get("text")
    label = text.strip() if isinstance(text, str) else ""
    if len(label) != 1 or label not in plan.prompt["labels"]:
        raise ModelError("invalid")
    selected = plan.options[LABELS.index(label)]
    name = answer.get("model")
    trace: Json = {
        "state": "chosen",
        "candidates": [d.uid for d in plan.options],
        "label": label,
        "model": name[:100] if isinstance(name, str) else "",
        "ms": _integer(answer.get("ms"), 300_000),
        "input": _integer(answer.get("input"), 1_000_000),
        "output": _integer(answer.get("output"), 1_000_000),
    }
    return Assisted(selected.uid, selected.reason, selected.confidence, trace)


def decide(v: View, policy: str, provider: Provider) -> Assisted:
    plan = offer(v, policy)
    result = resolve(plan, provider(plan.prompt))
    if result.uid not in v.legal:
        raise RuntimeError("Invalid decision")
    return result


def pack(actions: tuple[Decision, ...]) -> list[list[Any]]:
    # Keep old three-item actions readable and only extend assisted turns.
    return [
        [d.uid, d.reason, d.confidence] + ([d.trace] if isinstance(d, Assisted) else [])
        for d in actions
    ]


def unpack(rows: list[list[Any]]) -> tuple[Decision, ...]:
    return tuple(Assisted(*row) if len(row) == 4 else Decision(*row) for row in rows)
