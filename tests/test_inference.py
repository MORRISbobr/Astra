"""Numerical checks independent of OpenSpiel's own encoding."""

from __future__ import annotations

from dataclasses import replace
from itertools import permutations
from random import Random

import pytest

from signal_ai.beliefs import estimate, joint_weights, table, unseen
from signal_ai.engine import Game
from signal_ai.view import COPIES, FULL, RANK_MASKS, decode


def enumerate_copies(masks: tuple[int, ...], pool: tuple[int, ...]) -> tuple[tuple[int, ...], ...]:
    # Deliberately slow, different algorithm. Each duplicate is a distinct physical copy.
    cards = [i for i, n in enumerate(pool) for _ in range(n)]
    result = [[0] * 25 for _ in masks]
    for hand in permutations(cards, len(masks)):
        if all((1 << c) & m for m, c in zip(masks, hand, strict=True)):
            for pos, card in enumerate(hand):
                result[pos][card] += 1
    return tuple(tuple(r) for r in result)


@pytest.mark.parametrize("size", [1, 2, 3, 4, 5])
def test_exact_marginals_match_enumeration(size: int) -> None:
    rng = Random(31121 + size)
    for _ in range(25):
        physical = [rng.randrange(5) for _ in range(7)]
        pool = tuple(physical.count(i) for i in range(25))
        masks = tuple(rng.randrange(32) | (1 << c) for c in physical[:size])
        assert joint_weights(masks, pool) == enumerate_copies(masks, pool)


def test_competition_for_the_last_copy() -> None:
    pool = (1, 1) + (0,) * 23
    w = joint_weights((1, 3), pool)
    assert w[0][:2] == (1, 0) and w[1][:2] == (0, 1)
    with pytest.raises(ValueError):
        joint_weights((1, 1), pool)


def test_unknown_hand_uses_actual_multiplicities() -> None:
    v = Game(0).view()
    assert v.hand == (FULL,) * 5
    counts = unseen(v)
    assert sum(counts) == 45
    expected = sum(counts[::5]) / 45
    for card in estimate(v, table(v)):
        assert card.play == pytest.approx(expected)
        assert card.spent == 0
        assert card.critical == pytest.approx(sum(counts[4::5]) / 45)


def test_blocked_color_is_never_playable_or_critical() -> None:
    v = Game(13).view()
    v = replace(v, discarded=(3,) + (0,) * 24)
    features = table(v)
    assert features.spent & 30 == 30
    assert features.playable & 31 == 0
    assert features.critical & 31 == 0
    assert features.playable == RANK_MASKS[0] & ~31


def test_invalid_observations_are_rejected() -> None:
    with pytest.raises(ValueError):
        decode(b"", 0, (), None)
    with pytest.raises(ValueError):
        decode(bytes(658), -1, (), None)
    with pytest.raises(ValueError):
        unseen(replace(Game(0).view(), discarded=COPIES))
    with pytest.raises(ValueError):
        joint_weights((), COPIES)
