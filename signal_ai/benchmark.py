"""Frozen-policy tournament, same explicit chance stream on every paired deal."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import platform
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from random import Random
from statistics import mean, median, stdev
from time import perf_counter_ns, process_time_ns
from typing import Any

from .beliefs import table
from .engine import ROOT, Game
from .native import BINARY
from .policies import POLICIES, choose, learned
from .view import HINT, PLAY, card_text

SCENARIOS = (*POLICIES, "mixed")
Json = dict[str, Any]


@dataclass
class Episode:
    scenario: str
    seed: int
    seats: str
    turns: int
    score: int
    plays: int
    misplays: int
    critical_discards: int
    hints: int
    lives: int
    elapsed_ms: float
    cpu_ms: float


def run_game(scenario: str, seed: int) -> tuple[Episode, list[int], list[Json]]:
    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")
    seats = (scenario, scenario)
    if scenario == "mixed":
        seats = ("planner", "rules") if seed % 2 == 0 else ("rules", "planner")
    rng = Random(seed ^ 0xA5A50B41)
    times: list[int] = []
    issues: list[Json] = []
    plays = errors = hints = lost = 0
    start, cpu = perf_counter_ns(), process_time_ns()
    g = Game(seed)
    while not g.over:
        v = g.view()
        start_action = perf_counter_ns()
        d = choose(v, seats[g.player], rng)
        times.append(perf_counter_ns() - start_action)
        if d.uid not in v.legal:
            raise RuntimeError(f"Illegal action in {scenario}, deal {seed}, turn {g.turn + 1}")
        g.step(d.uid)
        after = g.view(v.seat if g.over else g.player)
        event = after.last
        if not event or event.uid != d.uid or event.actor != v.seat:
            raise RuntimeError("Misaligned event")
        if g.turn > 100 or not 0 <= g.score <= 25:
            raise RuntimeError("Invalid trace")
        if d.uid >= HINT:
            hints += 1
            continue
        if event.shown is None:
            raise RuntimeError("Expected public card")
        problem = None
        if d.uid >= PLAY:
            plays += 1
            if not event.scored:
                errors += 1
                problem = "misplay"
        elif not g.over and table(v).critical & (1 << event.shown):
            lost += 1
            problem = "critical_discard"
        if problem and scenario == "planner":
            issues.append(
                {
                    "seed": seed,
                    "turn": g.turn,
                    "seat": v.seat,
                    "type": problem,
                    "reason": d.reason,
                    "position": d.uid % 5 + 1,
                    "card": card_text(event.shown),
                    "clues_before": v.clues,
                    "lives_before": v.lives,
                    "deck_before": v.deck,
                    "stacks_before": v.stacks,
                    "confidence": d.confidence,
                    "score_after": g.score,
                }
            )
    if 3 - after.lives != errors or g.score != (plays - errors if after.lives else 0):
        raise RuntimeError("Inconsistent terminal returns")
    episode = Episode(
        scenario,
        seed,
        "+".join(seats),
        g.turn,
        g.score,
        plays,
        errors,
        lost,
        hints,
        after.lives,
        (perf_counter_ns() - start) / 1e6,
        (process_time_ns() - cpu) / 1e6,
    )
    return episode, times, issues


def ci95(values: list[int]) -> list[float]:
    # Approximate paired or unpaired interval across independent seed clusters.
    half = 1.96 * stdev(values) / math.sqrt(len(values)) if len(values) > 1 else 0.0
    return [round(mean(values) - half, 4), round(mean(values) + half, 4)]


def summarize(episodes: list[Episode], times: list[int]) -> Json:
    scores = [e.score for e in episodes]
    turns = sum(e.turns for e in episodes)
    plays = sum(e.plays for e in episodes)
    errors = sum(e.misplays for e in episodes)
    hist = Counter(scores)
    times.sort()
    if len(times) != turns or not turns:
        raise RuntimeError("Missing or repeated timing")
    return {
        "games": len(scores),
        "mean": mean(scores),
        "ci95": ci95(scores),
        "perfect": hist[25],
        "losses": sum(e.lives == 0 for e in episodes),
        "distribution": [hist[n] for n in range(26)],
        "turns": turns,
        "plays": plays,
        "misplays": errors,
        "illegal": 0,
        "critical_discards": sum(e.critical_discards for e in episodes),
        "error_per_turn": errors / turns,
        "error_per_play": errors / plays if plays else None,
        "decision_median_ms": median(times) / 1e6,
        "decision_p95_ms": times[math.ceil(0.95 * len(times)) - 1] / 1e6,
        "game_ms": mean(e.elapsed_ms for e in episodes),
        "cpu_ms": mean(e.cpu_ms for e in episodes),
        "tokens": 0,
        "api_cost_usd": 0,
    }


def evaluate(games: int, start: int, out: Path) -> Json:
    if games < 1 or start < 50_000:
        raise ValueError("Use positive count and held-out seeds >= 50000")
    out.mkdir(exist_ok=True, parents=True)
    by_name: dict[str, list[int]] = {}
    report: Json = {
        "engine": "OpenSpiel 2.0.2 / HLE 54e7959",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "library_sha256": hashlib.sha256(BINARY.read_bytes()).hexdigest(),
        "weights": asdict(learned()),
        "first_seed": start,
        "last_seed": start + games - 1,
        "games_per_scenario": games,
        "scenarios": {},
        "paired": {},
    }
    # Warm up one unrelated deal before measuring any strategy.
    for name in SCENARIOS:
        run_game(name, 7)
    rows: list[Episode] = []
    issues: list[Json] = []
    for name in SCENARIOS:
        episodes = []
        timing: list[int] = []
        for seed in range(start, start + games):
            ep, times, mistakes = run_game(name, seed)
            episodes.append(ep)
            issues.extend(mistakes)
            timing.extend(times)
        if len({e.seed for e in episodes}) != games:
            raise RuntimeError("Duplicate or missing seeds")
        summary = summarize(episodes, timing)
        rows.extend(episodes)
        report["scenarios"][name] = summary
        by_name[name] = [e.score for e in episodes]
        print(
            f"{name:12s}  {summary['mean']:.3f}   {summary['error_per_turn']:.3%}  "
            f"p95={summary['decision_p95_ms']:.3f}ms",
            flush=True,
        )
    for name, scores in by_name.items():
        if name == "planner":
            continue
        delta = [a - b for a, b in zip(by_name["planner"], scores, strict=True)]
        report["paired"][name] = {
            "mean_diff": mean(delta),
            "ci95": ci95(delta),
            "wins": sum(x > 0 for x in delta),
            "ties": delta.count(0),
            "losses": sum(x < 0 for x in delta),
        }
    with (out / "games.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(asdict(rows[0])))
        writer.writeheader()
        writer.writerows(map(asdict, rows))
    (out / "issues.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in issues), encoding="utf-8"
    )
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=1000)
    parser.add_argument("--start", type=int, default=900000)
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "rerun")
    evaluate(**vars(parser.parse_args()))
