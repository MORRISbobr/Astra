"""Decode the fixed, two-seat HLE card_knowledge tensor into a safe model input.

Types of cards have integer IDs 5*color+rank0. A mask uses one bit per type.
No instance of the simulator, RNG or full deal is accessible from a View.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

COLORS = ("красный", "жёлтый", "зелёный", "белый", "синий")
COPIES = (3, 2, 2, 2, 1) * 5
FULL = (1 << 25) - 1
COLOR_MASKS = tuple(31 << (5 * color) for color in range(5))
RANK_MASKS = tuple(sum(1 << (5 * color + rank) for color in range(5)) for rank in range(5))
HINT_MASKS = COLOR_MASKS + RANK_MASKS
TENSOR_SIZE = 658
PLAY = 5
HINT = 10
RANK = 15


@lru_cache(maxsize=2048)
def types(mask: int) -> tuple[int, ...]:
    return tuple(i for i in range(25) if mask & (1 << i))


def card_text(card: int) -> str:
    return f"{COLORS[card // 5]} {card % 5 + 1}"


@dataclass(frozen=True, slots=True)
class PublicMove:
    actor: int
    uid: int
    shown: int | None
    touched: tuple[int, ...]
    scored: bool


@dataclass(frozen=True, slots=True)
class View:
    seat: int
    hand: tuple[int, ...]  # masks, never actual cards
    other: tuple[int, ...]  # visible types
    other_masks: tuple[int, ...]  # what hints tell the partner
    stacks: tuple[int, ...]
    discarded: tuple[int, ...]
    clues: int
    lives: int
    deck: int
    turns_left: int | None
    legal: tuple[int, ...]  # empty unless this is the acting seat
    last: PublicMove | None


def _last(bits: bytes, seat: int) -> PublicMove | None:
    if not any(bits[:2]):
        return None
    actor = (seat + bits.index(1, 0, 2)) % 2
    kind = bits.index(1, 2, 6) - 2
    if kind < 2:
        slot = bits.index(1, 23, 28) - 23
        card = bits.index(1, 28, 53) - 28
        return PublicMove(actor, (PLAY if kind == 0 else 0) + slot, card, (), bool(bits[53]))
    uid = HINT + bits.index(1, 8, 18) - 8
    touched = tuple(i for i, bit in enumerate(bits[18:23]) if bit)
    return PublicMove(actor, uid, None, touched, False)


@lru_cache(maxsize=1024)
def _mask(bits: bytes) -> int:
    return sum(1 << i for i, bit in enumerate(bits) if bit)


def decode(bits: bytes, seat: int, legal: tuple[int, ...], turns_left: int | None) -> View:
    """See canonical_encoders.cc at HLE commit 54e7959, color order RYGWB."""
    if len(bits) != TENSOR_SIZE or seat not in (0, 1):
        raise ValueError("Expected a two-player, 658-element observation")
    other = tuple(
        bits.index(1, off, off + 25) - off for off in range(0, 125, 25) if 1 in bits[off : off + 25]
    )
    stacks = tuple(bits[off : off + 5].find(b"\x01") + 1 for off in range(167, 192, 5))
    discarded = []
    pos = 203
    for count in COPIES:
        discarded.append(sum(bits[pos : pos + count]))
        pos += count
    masks = [_mask(bits[off : off + 25]) for off in range(308, 658, 35)]
    hand = tuple(filter(None, masks[:5]))
    other_masks = tuple(filter(None, masks[5:]))
    if len(other_masks) != len(other) or not hand:
        raise ValueError("Inconsistent lengths in observation")
    return View(
        seat=seat,
        hand=hand,
        other=other,
        other_masks=other_masks,
        stacks=stacks,
        discarded=tuple(discarded),
        clues=sum(bits[192:200]),
        lives=sum(bits[200:203]),
        deck=sum(bits[127:167]),
        turns_left=turns_left,
        legal=legal,
        last=_last(bits[253:308], seat),
    )
