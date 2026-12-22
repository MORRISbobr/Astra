"""OpenSpiel adapter. All transitions, observations and terminal returns come from C++."""

from __future__ import annotations

import ctypes as c
import platform
import sys
import weakref
from functools import lru_cache
from pathlib import Path

from .view import TENSOR_SIZE

ROOT = Path(__file__).resolve().parents[1]
SUFFIX = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
BINARY = ROOT / "vendor" / f"{sys.platform}-{platform.machine().lower()}" / f"signal_spiel{SUFFIX}"
IntArray = c.c_int * 25
ProbArray = c.c_double * 25
ObsArray = c.c_uint8 * TENSOR_SIZE


@lru_cache(maxsize=1)
def _load() -> c.CDLL:
    if not BINARY.is_file():
        raise FileNotFoundError(
            f"{BINARY} is missing. Run uv run --group engine python tools/build_engine.py"
        )
    lib = c.CDLL(str(BINARY))
    ptr, num = c.c_void_p, c.c_int
    lib.os_error.argtypes = []
    lib.os_error.restype = c.c_char_p
    lib.os_create.argtypes = [c.POINTER(ptr)]
    lib.os_free.argtypes = [ptr]
    lib.os_free.restype = None
    lib.os_player.argtypes = [ptr]
    lib.os_score.argtypes = [ptr]
    lib.os_apply.argtypes = [ptr, num]
    lib.os_actions.argtypes = [ptr, c.POINTER(num), c.POINTER(c.c_double), num]
    lib.os_observe.argtypes = [ptr, num, c.POINTER(c.c_uint8), num]
    return lib


class NativeState:
    def __init__(self) -> None:
        self._lib = _load()
        self._state = c.c_void_p()
        size = self._check(self._lib.os_create(c.byref(self._state)))
        self._release = weakref.finalize(self, self._lib.os_free, self._state)
        if size != TENSOR_SIZE:
            raise RuntimeError(f"OpenSpiel returned tensor size {size}")
        self._ids = IntArray()
        self._probs = ProbArray()
        self._obs = ObsArray()

    def _check(self, result: int) -> int:
        if result == -100:
            raise RuntimeError(self._lib.os_error().decode("utf-8", errors="replace"))
        return result

    def player(self) -> int:
        return self._check(self._lib.os_player(self._state))

    def score(self) -> int:
        return self._check(self._lib.os_score(self._state))

    def apply(self, uid: int) -> int:
        return self._check(self._lib.os_apply(self._state, uid))

    def observe(self, seat: int) -> bytes:
        self._check(self._lib.os_observe(self._state, seat, self._obs, TENSOR_SIZE))
        return bytes(self._obs)

    def actions(self) -> tuple[int, ...]:
        n = self._check(self._lib.os_actions(self._state, self._ids, self._probs, 25))
        return tuple(self._ids[:n])

    def chance(self, draw: float) -> int:
        n = self._check(self._lib.os_actions(self._state, self._ids, self._probs, 25))
        if not n:
            raise RuntimeError("Chance node without outcomes")
        index = 0
        while index < n - 1 and draw >= self._probs[index]:
            draw -= self._probs[index]
            index += 1
        return self._ids[index]
