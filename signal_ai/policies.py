"""Interchangeable policies. They receive only the acting seat's immutable View."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from math import log2
from pathlib import Path
from random import Random

from .beliefs import Table, estimate, table
from .view import FULL, HINT, HINT_MASKS, PLAY, RANK, View, types

POLICIES = ("random", "rules", "independent", "no_plan", "manual", "planner")


@dataclass(frozen=True, slots=True)
class Weights:
    play_at: float = 0.81
    hinted_bonus: float = 0.0
    give_hint: float = 1.6
    protect: float = 2.3
    critical: float = 5.0
    keep_play: float = 2.1
    keep_known: float = 0.0
    age: float = 0.025
    keep_chip: float = 0.0
    information: float = 0.20
    prefer_play: float = 1.3


@lru_cache(maxsize=1)
def learned() -> Weights:
    source = Path(__file__).with_name("weights.json")
    return Weights(**json.loads(source.read_text(encoding="utf-8")))


@dataclass(frozen=True, slots=True)
class Decision:
    uid: int
    reason: str
    confidence: float | None = None  # P(success) for plays, P(spent) for discards


def _simple(v: View, t: Table) -> Decision:
    """Rule baseline: literal certain plays, direct hints, known junk, oldest."""
    for i, mask in enumerate(v.hand):
        if not (mask & ~t.playable):
            return Decision(PLAY + i, "certain", 1.0)
    if v.clues:
        for i, card in enumerate(v.other):
            if (1 << card) & t.playable:
                for uid in (RANK + card % 5, HINT + card // 5):
                    if v.other_masks[i] & ~HINT_MASKS[uid - HINT] and uid in v.legal:
                        return Decision(uid, "point")
    if 0 in v.legal:
        for i, mask in enumerate(v.hand):
            if not (mask & ~t.spent):
                return Decision(i, "spent", 1.0)
        return Decision(0, "oldest")
    return Decision(next(uid for uid in v.legal if uid >= HINT), "pass")


def _hint_value(v: View, t: Table, uid: int, w: Weights) -> tuple[float, str]:
    """One-step public partner model. Simulate *positive and negative* evidence.

    Never use a hypothetical partner's real observation: it contains our cards.
    Estimate their alternatives from public information only. The partner may
    know more because they can see our hand.
    """
    hinted = HINT_MASKS[uid - HINT]
    total = certain = progress = saved = 0.0
    for i, (card, known) in enumerate(zip(v.other, v.other_masks, strict=True)):
        bit = 1 << card
        before = known & t.public
        after = before & (hinted if hinted & bit else ~hinted)
        if after == before:
            continue
        gain = log2(before.bit_count() / after.bit_count())
        total += w.information * gain
        if t.playable & bit:
            old = (before & t.playable).bit_count() / before.bit_count()
            new = (after & t.playable).bit_count() / after.bit_count()
            if new == 1 and old < 1:
                certain += 9.0
            elif new > old:
                progress += 3.8 * (new - old) + (w.prefer_play if bit & hinted else 0.0)
            if bit & hinted:
                total += gain * 0.37
        elif t.spent & bit:
            if not (after & ~t.spent) and (before & ~t.spent):
                total += 0.65
        elif hinted & bit:
            if t.critical & bit and known == FULL:
                saved += w.protect * (1 if i < 2 else 0.48)
            if t.distance[card] == 1:
                total += 0.48 * gain
    reason = "unlock" if certain else "point" if progress else "save" if saved else "narrow"
    return total + certain + progress + saved, reason


def _next_hint(v: View, t: Table, w: Weights, *, plan: bool) -> tuple[float, Decision] | None:
    if not v.clues:
        return None
    if not plan:
        for i, card in enumerate(v.other):
            if (1 << card) & t.playable:
                for a in (RANK + card % 5, HINT + card // 5):
                    if a in v.legal and v.other_masks[i] & ~HINT_MASKS[a - HINT]:
                        return 8.0, Decision(a, "point")
        return 0.0, Decision(next(uid for uid in v.legal if uid >= HINT), "pass")
    options = [(uid, *_hint_value(v, t, uid, w)) for uid in v.legal if uid >= HINT]
    if not options:
        return None
    uid, value, reason = max(options, key=lambda a: (a[1], a[0] >= RANK, -a[0]))
    return value, Decision(uid, reason if value else "pass")


def play_threshold(v: View, position: int, w: Weights) -> float:
    """Risk gate shared with the post-game explanation."""
    threshold = {3: w.play_at, 2: (1 + w.play_at) / 2, 1: 1.0}[v.lives]
    if v.lives > 1 and v.last and position in v.last.touched:
        threshold = max(0.35, threshold - w.hinted_bonus)
    if v.turns_left == 2 and v.lives > 1:
        threshold = 0.35
    return threshold


def _plan(v: View, t: Table, name: str, w: Weights) -> Decision:
    hand = estimate(v, t, independent=name == "independent")
    sure = [i for i, e in enumerate(hand) if e.play == 1]
    if sure:
        # Prefer a card unlocking the partner's next play, then a completed stack.
        def priority(i: int) -> tuple[float, int]:
            items = types(hand[i].possible)
            opening = sum(c % 5 < 4 and c + 1 in v.other for c in items)
            closing = sum(c % 5 == 4 for c in items)
            return ((2 * opening + (v.clues < 8) * closing) / len(items), -i)

        return Decision(PLAY + max(sure, key=priority), "certain", 1.0)

    best = max(range(len(hand)), key=lambda i: (hand[i].play, -hand[i].critical))
    chance = hand[best].play
    if v.turns_left == 1:
        if v.lives > 1 and chance > 0:
            return Decision(PLAY + best, "last", chance)
        if 0 in v.legal:
            return Decision(0, "end", hand[0].spent)
        return Decision(next(uid for uid in v.legal if uid >= HINT), "end")

    hint = _next_hint(v, t, w, plan=name != "no_plan")
    if hint and (hint[0] >= 8 or 0 not in v.legal):
        return hint[1]

    if chance >= play_threshold(v, best, w):
        return Decision(PLAY + best, "risk", chance)
    reserve = w.keep_chip if v.clues == 1 else 0
    if hint and (
        hint[0] >= max(3.0, w.give_hint) + reserve
        or v.turns_left == 2
        or v.deck == 1
        and hint[0] > 0
    ):
        return hint[1]

    if 0 in v.legal:
        for i, e in enumerate(hand):
            if e.spent == 1:
                return Decision(i, "spent", 1.0)

        def risk(i: int) -> float:
            e = hand[i]
            known = int(v.hand[i].bit_count() <= 5)
            return (
                w.critical * e.critical
                + w.keep_play * e.play
                + 0.55 * e.near
                - 1.5 * e.spent
                + w.age * i
                + w.keep_known * known
            )

        discard = min(range(len(hand)), key=risk)
        if hint and (
            hint[0] >= w.give_hint + reserve or risk(discard) > 1.15 + reserve or v.clues >= 6
        ):
            return hint[1]
        return Decision(discard, "low_risk", hand[discard].spent)
    if hint:
        return hint[1]
    raise ValueError("No compatible decision")


def choose(
    v: View, name: str = "planner", rng: Random | None = None, *, weights: Weights | None = None
) -> Decision:
    if not v.legal:
        raise ValueError("Not the acting seat")
    if name not in POLICIES:
        raise ValueError("Unknown strategy")
    if name == "random":
        if rng is None:
            raise ValueError("Random policy requires an isolated RNG")
        return Decision(rng.choice(v.legal), "random")
    t = table(v)
    if name == "rules":
        decision = _simple(v, t)
    else:
        w = weights or (Weights() if name == "manual" else learned())
        decision = _plan(v, t, name, w)
    if decision.uid not in v.legal:
        raise RuntimeError(f"Illegal proposal from {name}")
    return decision
