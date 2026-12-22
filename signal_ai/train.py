"""Cross-entropy policy search using independent OpenSpiel self-play deals."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from random import Random
from statistics import mean, pstdev

from .engine import ROOT, Game
from .policies import Weights, choose
from .view import HINT, PLAY

# Search bounds follow the order of the dataclass fields.
BOUNDS = {
    "play_at": (0.50, 1.0),
    "hinted_bonus": (0.0, 0.4),
    "give_hint": (0.5, 6.0),
    "protect": (0.0, 6.5),
    "critical": (0.5, 10.0),
    "keep_play": (0.0, 6.0),
    "keep_known": (-0.3, 3.0),
    "age": (0.0, 0.7),
    "keep_chip": (0.0, 5.0),
    "information": (0.0, 0.7),
    "prefer_play": (0, 6.0),
}
SEED = 80517
TRAIN_START = 10_000
VALID_START = 40_000


def evaluate(job: tuple[Weights, int, int]) -> tuple[float, float, int]:
    w, start, games = job
    points = errors = 0
    for seed in range(start, start + games):
        g = Game(seed)
        while not g.over:
            v = g.view()
            move = choose(v, weights=w)
            g.step(move.uid)
            if PLAY <= move.uid < HINT and g.view(0).lives < v.lives:
                errors += 1
        points += g.score
    # Prefer reliable collaboration over spending all lives for a tiny improvement.
    return (points - 0.75 * errors) / games, points / games, errors


def train(
    generations: int, candidates: int, games: int, valid: int, workers: int, dest: Path, log: Path
) -> None:
    if min(generations, games, valid, workers) < 1 or candidates < 4:
        raise ValueError("Invalid training size")
    if games * generations > VALID_START - TRAIN_START or valid > 10_000:
        raise ValueError("Overlapping train/validation partitions")
    rng = Random(SEED)
    center = {k: (lo + hi) / 2 for k, (lo, hi) in BOUNDS.items()}
    sigma = {k: (hi - lo) * 0.31 for k, (lo, hi) in BOUNDS.items()}
    finalists = [Weights()]
    history = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for iteration in range(generations):
            start = TRAIN_START + games * iteration
            population = [finalists[-1], Weights(**center)]
            for _ in range(candidates - 2):
                population.append(
                    Weights(
                        **{
                            k: round(min(hi, max(lo, rng.gauss(center[k], sigma[k]))), 5)
                            for k, (lo, hi) in BOUNDS.items()
                        }
                    )
                )
            results = list(pool.map(evaluate, [(w, start, games) for w in population]))
            ranked = sorted(range(candidates), key=lambda i: results[i], reverse=True)
            top = [asdict(population[i]) for i in ranked[: max(2, candidates // 4)]]
            for k, (lo, hi) in BOUNDS.items():
                values = [w[k] for w in top]
                center[k] = round(0.20 * center[k] + 0.80 * mean(values), 5)
                sigma[k] = max((hi - lo) * 0.04, 0.2 * sigma[k] + 0.8 * pstdev(values))
            finalists.append(population[ranked[0]])
            history.append(
                {
                    "generation": iteration + 1,
                    "start": start,
                    "count_per_candidate": games,
                    "candidates": candidates,
                    "center": center.copy(),
                    "best": asdict(finalists[-1]),
                    "objective": results[ranked[0]][0],
                    "mean_score": results[ranked[0]][1],
                    "misplays": results[ranked[0]][2],
                }
            )
            print("Generation", iteration + 1, "score", results[ranked[0]][1], flush=True)
        finalists.append(Weights(**center))
        validation = list(pool.map(evaluate, [(w, VALID_START, valid) for w in finalists]))
        winner = max(range(len(finalists)), key=lambda i: validation[i])
    record = {
        "sampler_seed": SEED,
        "objective": "mean(score - 0.75 * misplays)",
        "train": history,
        "validation_start": VALID_START,
        "validation_count": valid,
        "finalists": [
            {"weights": asdict(w), "objective": objective, "mean_score": score, "misplays": errors}
            for w, (objective, score, errors) in zip(finalists, validation, strict=True)
        ],
        "winner_index": winner,
    }
    log.parent.mkdir(exist_ok=True, parents=True)
    log.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    dest.write_text(json.dumps(asdict(finalists[winner]), indent=2) + "\n", encoding="utf-8")
    print("Selected", winner, validation[winner], dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generations", type=int, default=8)
    parser.add_argument("--candidates", type=int, default=20)
    parser.add_argument("--games", type=int, default=140)
    parser.add_argument("--valid", type=int, default=400)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--dest", type=Path, default=Path(__file__).with_name("weights.json"))
    parser.add_argument("--log", type=Path, default=ROOT / "reports" / "training.json")
    train(**vars(parser.parse_args()))
