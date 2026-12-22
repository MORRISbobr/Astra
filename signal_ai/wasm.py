"""Pyodide binding to the same C ABI as native.py. No server or OS-specific DLL."""

from __future__ import annotations

import weakref
from importlib import import_module

from .view import TENSOR_SIZE


class WasmState:
    def __init__(self) -> None:
        self.m = import_module("astra_wasm").engine
        # Pointer slot, 25 int32 UIDs, 25 float64 probabilities, observation.
        self.buf = int(self.m._malloc(304 + TENSOR_SIZE))
        self.ids = self.buf + 4
        self.probs = self.buf + 104
        self.obs = self.buf + 304
        self._release_buffer = weakref.finalize(self, self.m._free, self.buf)
        size = self._check(self.m._os_create(self.buf))
        self.ptr = int(self.m.HEAP32[self.buf // 4])
        self._release = weakref.finalize(self, self.m._os_free, self.ptr)
        if size != TENSOR_SIZE:
            raise RuntimeError(f"OpenSpiel returned tensor size {size}")

    def _check(self, result: int) -> int:
        if result == -100:
            raise RuntimeError(self.m.UTF8ToString(self.m._os_error()))
        return result

    def player(self) -> int:
        return self._check(self.m._os_player(self.ptr))

    def score(self) -> int:
        return self._check(self.m._os_score(self.ptr))

    def apply(self, uid: int) -> int:
        return self._check(self.m._os_apply(self.ptr, uid))

    def observe(self, seat: int) -> bytes:
        self._check(self.m._os_observe(self.ptr, seat, self.obs, TENSOR_SIZE))
        return bytes(self.m.HEAPU8.subarray(self.obs, self.obs + TENSOR_SIZE).to_py())

    def _count(self) -> int:
        return self._check(self.m._os_actions(self.ptr, self.ids, self.probs, 25))

    def actions(self) -> tuple[int, ...]:
        start = self.ids // 4
        return tuple(self.m.HEAP32.subarray(start, start + self._count()).to_py())

    def chance(self, draw: float) -> int:
        n = self._count()
        if not n:
            raise RuntimeError("Chance node without outcomes")
        offset = self.probs // 8
        values = self.m.HEAPF64
        index = 0
        while index < n - 1 and draw >= values[offset + index]:
            draw -= values[offset + index]
            index += 1
        return int(self.m.HEAP32[self.ids // 4 + index])
