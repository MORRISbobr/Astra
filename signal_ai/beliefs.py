"""Inference under a uniform deal, conditioned on all literal hints.

This deliberately excludes conversational conventions. An agent cannot assume
that the human always hints the newest playable card. See docs/architecture.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .view import COPIES, FULL, View, types

# Möbius coefficients for a block of k slots forced to share a physical card.
COEFF = (0, 1, -1, 2, -6, 24)
Weights = tuple[tuple[int, ...], ...]


def public_counts(v: View) -> tuple[int, ...]:
    """Cards still in hands or deck. All plays and discards are public."""
    return tuple(c - v.discarded[i] - (i % 5 < v.stacks[i // 5]) for i, c in enumerate(COPIES))


def unseen(v: View) -> tuple[int, ...]:
    pool = list(public_counts(v))
    for card in v.other:
        pool[card] -= 1
    if min(pool) < 0 or sum(pool) != v.deck + len(v.hand):
        raise ValueError("Invalid visible card counts")
    return tuple(pool)


@lru_cache(maxsize=256)
def _blocks(n: int) -> tuple[tuple[tuple[int, int, int], ...], ...]:
    """For each subset S, split off the unique block containing its lowest bit."""
    rows: list[tuple[tuple[int, int, int], ...]] = []
    for subset in range(1 << n):
        block = subset
        terms = []
        while block:
            if block & (subset & -subset):
                terms.append((block, subset ^ block, COEFF[block.bit_count()]))
            block = (block - 1) & subset
        rows.append(tuple(terms))
    return tuple(rows)


def joint_weights(masks: tuple[int, ...], pool: tuple[int, ...]) -> Weights:
    """Count all injective assignments, returning per-slot counts by card type.

    Compute N(S) by inclusion-exclusion. For a fixed slot i and card c, mark
    the block containing i and sum its contributions with one fixed copy of c.
    This costs O(3**n + 25*n*2**n) for n <= 5, with integer arithmetic.
    """
    n = len(masks)
    if not 1 <= n <= 5 or len(pool) != 25 or min(pool) < 0:
        raise ValueError("Malformed hand or pool")
    full = (1 << n) - 1
    compatible = [FULL] * (full + 1)
    totals = [1] + [0] * full
    blocks = _blocks(n)
    sizes: dict[int, int] = {}
    available = [0] * (full + 1)
    for subset in range(1, full + 1):
        bit = subset & -subset
        mask = compatible[subset ^ bit] & masks[bit.bit_length() - 1]
        compatible[subset] = mask
        if mask not in sizes:
            sizes[mask] = sum(pool[t] for t in types(mask))
        available[subset] = sizes[mask]
        totals[subset] = sum(
            scale * available[b] * totals[rest] for b, rest, scale in blocks[subset]
        )
    if totals[full] <= 0:
        raise ValueError("Hints and card counts allow no complete hand")
    rows = []
    for i in range(n):
        # Merge repeated intersections, common with unhinted cards.
        factors: dict[int, int] = {}
        for block in range(1, full + 1):
            if block & (1 << i):
                mask = compatible[block]
                factors[mask] = (
                    factors.get(mask, 0) + COEFF[block.bit_count()] * totals[full ^ block]
                )
        weights = [0] * 25
        for mask, factor in factors.items():
            for t in types(mask):
                weights[t] += factor * pool[t]
        if sum(weights) != totals[full] or min(weights) < 0:
            raise ArithmeticError("Marginal assignment counts do not match partition function")
        rows.append(tuple(weights))
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class Table:
    public: int
    playable: int
    spent: int
    critical: int
    distance: tuple[int, ...]


def table(v: View) -> Table:
    """Construct strategic features, without deciding whether a move is legal."""
    public = playable = spent = critical = 0
    distance = []
    for card, count in enumerate(public_counts(v)):
        rank = card % 5
        stack = v.stacks[card // 5]
        if rank == 0:
            blocked = False
        if count:
            public |= 1 << card
        if rank < stack or blocked:
            spent |= 1 << card
        elif not count:
            blocked = True
        else:
            if rank == stack:
                playable |= 1 << card
            if count == 1:
                critical |= 1 << card
        distance.append(rank - stack)
    return Table(public, playable, spent, critical, tuple(distance))


@dataclass(frozen=True, slots=True)
class Estimate:
    possible: int
    play: float
    spent: float
    critical: float
    near: float


def estimate(v: View, t: Table, *, independent: bool = False) -> tuple[Estimate, ...]:
    pool = unseen(v)
    if independent:
        weights = tuple(tuple(n if m & (1 << i) else 0 for i, n in enumerate(pool)) for m in v.hand)
    else:
        weights = joint_weights(v.hand, pool)
    result = []
    for row in weights:
        total = sum(row)
        possible = play = spent = critical = near = 0
        for card, w in enumerate(row):
            if not w:
                continue
            bit = 1 << card
            possible |= bit
            if t.playable & bit:
                play += w
            if t.spent & bit:
                spent += w
            if t.critical & bit:
                critical += w
            if t.distance[card] == 1 and not (t.spent & bit):
                near += w
        result.append(
            Estimate(possible, play / total, spent / total, critical / total, near / total)
        )
    return tuple(result)
