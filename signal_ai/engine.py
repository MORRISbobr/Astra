"""One interface and RNG for the native and WebAssembly builds of OpenSpiel."""

from __future__ import annotations

import sys
from pathlib import Path
from random import Random

from .view import View, decode

if sys.platform == "emscripten":
    from .wasm import WasmState as State
else:
    from .native import NativeState as State

CHANCE = -1
TERMINAL = -4
ROOT = Path(__file__).resolve().parents[1]


class Game:
    """One trusted state. Nothing here is offered to a policy.

    We draw from OpenSpiel's explicit ChanceOutcomes with a separate stream.
    The same seed gives identical draw order across policies, independent of
    the number of hints and any randomness used for choosing a move.
    """

    def __init__(self, seed: int):
        self._core = State()
        self._rng = Random(seed)
        self._draws = 0
        self.turn = 0
        self.turns_left: int | None = None
        self._views: dict[int, View] = {}
        self.player = self._core.player()
        self.legal: tuple[int, ...] = ()
        self._resolve()

    @property
    def over(self) -> bool:
        return self.player == TERMINAL

    @property
    def score(self) -> int:
        return self._core.score()

    def _resolve(self) -> None:
        while self.player == CHANCE:
            action = self._core.chance(self._rng.random())
            self.player = self._core.apply(action)
            self._draws += 1
            if self._draws == 50:
                self.turns_left = 2
        self.legal = self._core.actions()
        if self.over:
            self.turns_left = 0
        elif self.player not in (0, 1) or not self.legal:
            raise RuntimeError("Unknown decision node")

    def view(self, seat: int | None = None) -> View:
        if seat is None:
            seat = self.player
        if seat not in (0, 1):
            raise ValueError("An explicit seat is required after the game ends")
        if seat not in self._views:
            legal = self.legal if self.player == seat else ()
            self._views[seat] = decode(self._core.observe(seat), seat, legal, self.turns_left)
        return self._views[seat]

    def step(self, uid: int) -> None:
        if type(uid) is not int or uid not in self.legal:
            raise ValueError("Недопустимый ход")
        self.player = self._core.apply(uid)
        self._views.clear()
        self.turn += 1
        if self.turns_left is not None:
            self.turns_left -= 1
        self._resolve()
