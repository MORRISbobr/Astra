"""Behavior checks over the actual C++ OpenSpiel game, no mocked simulator."""

from __future__ import annotations

from random import Random

import pytest

from signal_ai.beliefs import estimate, table
from signal_ai.engine import Game
from signal_ai.policies import POLICIES, choose
from signal_ai.view import COPIES, FULL, HINT_MASKS, PLAY


def test_different_hidden_hands_give_identical_decisions() -> None:
    # These deals have the exact same visible cards, in the same order,
    # but different private hands for seat 0. No monkeypatch or fake mask.
    first, second = Game(244), Game(3394)
    assert first.view(1).other != second.view(1).other
    a, b = first.view(0), second.view(0)
    assert a == b
    assert estimate(a, table(a)) == estimate(b, table(b))
    for policy in POLICIES:
        assert choose(a, policy, Random(9)) == choose(b, policy, Random(9))


def test_fixed_initial_observation_and_no_peeking() -> None:
    g = Game(87)
    a, b = g.view(0), g.view(1)
    assert a.other == (8, 13, 8, 17, 2)
    assert b.other == (3, 5, 20, 13, 6)
    assert a.hand == b.hand == (FULL,) * 5
    assert not b.legal and a.last is None
    assert a.legal == (5, 6, 7, 8, 9, 10, 11, 12, 13, 17, 18)
    assert (a.deck, a.clues, a.lives, g.player, g.score) == (40, 8, 3, 0, 0)
    with pytest.raises(ValueError):
        choose(b)
    assert not hasattr(a, "seed") and not hasattr(a, "game")


@pytest.mark.parametrize("uid", [10, 11, 12, 13, 17, 18])
def test_positive_and_negative_evidence_survives_shift(uid: int) -> None:
    g = Game(87)
    before = g.view()
    g.step(uid)
    after = g.view()
    h = HINT_MASKS[uid - 10]
    hits = tuple(i for i, c in enumerate(before.other) if (1 << c) & h)
    assert after.last and after.last.touched == hits
    assert after.clues == 7 and after.deck == 40
    assert after.hand == tuple(h if i in hits else FULL & ~h for i in range(5))
    assert after.hand == g.view(0).other_masks
    g.step(1)  # discard second position, other masks must follow the actual physical cards
    assert g.view().other_masks == after.hand[:1] + after.hand[2:] + (FULL,)
    assert g.view().clues == 8 and g.view().deck == 39
    assert g.view().discarded[before.other[1]] == 1


@pytest.mark.parametrize("invalid", [-1, 0, 3, 14, 15, 20, False, True, 5.0, "5", None])
def test_illegal_actions_do_not_advance(invalid: object) -> None:
    g = Game(87)
    baseline = g.view()
    with pytest.raises(ValueError):
        g.step(invalid)  # type: ignore[arg-type]
    assert g.turn == 0 and g.view() == baseline


def test_three_mistakes_reset_existing_points() -> None:
    g = Game(87)
    g.step(PLAY + 1)  # yellow 1
    assert g.score == 1
    for life in (2, 1, 0):
        v = g.view()
        # This test oracle can see both sides. No policy receives this information.
        visible = g.view(1 - g.player).other
        bad = next(i for i, c in enumerate(visible) if not table(v).playable & (1 << c))
        g.step(PLAY + bad)
        assert g.view(0).lives == life
    assert g.over and not g.legal and g.score == 0 and sum(g.view(0).stacks) == 1
    with pytest.raises(ValueError):
        g.step(5)
    with pytest.raises(ValueError):
        g.view()


def test_no_information_tokens_means_no_hints() -> None:
    g = Game(0)
    for _ in range(8):
        g.step(next(i for i in g.legal if i >= 10))
    assert g.view().clues == 0
    assert set(g.legal) == set(range(10))
    g.step(0)
    assert g.view().clues == 1


@pytest.mark.parametrize("name", POLICIES)
def test_complete_games_and_observation_invariants(name: str) -> None:
    for seed in range(4):
        g = Game(320 + seed)
        rng = Random(110 + seed)
        while not g.over:
            v = g.view()
            oracle = g.view(1 - g.player)
            unseen_cards = oracle.other
            assert oracle.hand == v.other_masks
            assert len(v.hand) == len(unseen_cards)
            for card, mask, prob in zip(unseen_cards, v.hand, estimate(v, table(v)), strict=True):
                assert mask & (1 << card)
                assert prob.possible & (1 << card)
                if prob.play == 1:
                    assert (1 << card) & table(v).playable
                if prob.spent == 1:
                    assert (1 << card) & table(v).spent
                assert 0 <= prob.play <= 1 and 0 <= prob.spent <= 1 and 0 <= prob.critical <= 1
            assert sum(v.stacks) + sum(v.discarded) + v.deck + len(v.other) + len(v.hand) == sum(
                COPIES
            )
            assert g.score == sum(v.stacks)
            move = choose(v, name, rng)
            assert move.uid in g.legal
            g.step(move.uid)
            assert g.turn <= 100
        assert g.score == 0 if g.view(0).lives == 0 else g.score == sum(g.view(0).stacks)


def test_last_two_turns_and_five_token() -> None:
    g = Game(125)
    rounds = []
    restored = False
    while not g.over:
        v = g.view()
        if v.deck == 0:
            rounds.append(v.turns_left)
        d = choose(v)
        g.step(d.uid)
        after = g.view(0)
        if (
            after.last
            and after.last.scored
            and after.last.shown is not None
            and after.last.shown % 5 == 4
        ):
            assert after.clues == min(8, v.clues + 1)
            restored = True
    assert rounds == [2, 1] and restored
    assert g.turns_left == 0 and not g.legal
