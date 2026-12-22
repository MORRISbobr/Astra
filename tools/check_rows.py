"""Cross-check the CSV against OpenSpiel without reusing the benchmark collector."""

from __future__ import annotations

import csv
from io import StringIO
from random import Random

from signal_ai.beliefs import table
from signal_ai.engine import Game
from signal_ai.policies import choose


def check_csv(text: str) -> int:
    total = 0
    for row in csv.DictReader(StringIO(text)):
        seed = int(row["seed"])
        strategies = row["seats"].split("+")
        rng = Random(seed ^ 0xA5A50B41)
        g = Game(seed)
        attempts = errors = clues = lost = 0
        while not g.over:
            player = g.player
            view = g.view()
            move = choose(view, strategies[player], rng)
            g.step(move.uid)
            event = g.view(player).last
            assert event is not None
            if move.uid >= 10:
                clues += 1
            elif move.uid >= 5:
                attempts += 1
                errors += int(not event.scored)
            elif not g.over and event.shown is not None:
                lost += int(bool(table(view).critical & (1 << event.shown)))
        actual = (g.turn, g.score, attempts, errors, lost, clues, g.view(0).lives)
        want = tuple(
            int(row[k])
            for k in ("turns", "score", "plays", "misplays", "critical_discards", "hints", "lives")
        )
        if actual != want:
            raise ValueError(f"{row['scenario']} seed {seed}: {actual} != {want}")
        total += g.turn
    return total
