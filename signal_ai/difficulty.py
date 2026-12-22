"""Evaluate the three teammates against a fixed first seat on identical deals."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from statistics import mean

from .benchmark import ci95
from .engine import ROOT, Game
from .policies import choose

LEVELS = {"easy": "planner", "medium": "manual", "hard": "rules"}


TARGETS = {"easy": 12, "medium": 16, "hard": 20}


def evaluate(start: int, count: int, output: Path) -> None:
    if count < 1 or start < 50_000:
        raise ValueError("Provide positive count and separate test seeds")
    output.mkdir(exist_ok=True, parents=True)
    scores: dict[str, dict[str, list[int]]] = {}
    with (output / "games.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["seed", "first_seat", "difficulty", "teammate", "score", "moves"])
        for player in ("planner", "rules"):
            scores[player] = {}
            for level, teammate in LEVELS.items():
                points: list[int] = []
                for seed in range(start, start + count):
                    game = Game(seed)
                    while not game.over:
                        view = game.view()
                        answer = choose(view, player if game.player == 0 else teammate)
                        if answer.uid not in view.legal or game.turn > 100:
                            raise RuntimeError(f"Bad turn on {seed}")
                        game.step(answer.uid)
                    writer.writerow([seed, player, level, teammate, game.score, game.turn])
                    points.append(game.score)
                scores[player][level] = points
                print(player, level, mean(points), flush=True)
    result = {
        "start": start,
        "count": count,
        "levels": LEVELS,
        "targets": TARGETS,
        "target_rates": {
            player: {
                level: sum(s >= TARGETS[level] for s in points) / count
                for level, points in levels.items()
            }
            for player, levels in scores.items()
        },
        "means": {
            player: {level: mean(points) for level, points in levels.items()}
            for player, levels in scores.items()
        },
        "paired_ci95": {
            player: {
                a + "_minus_" + b: ci95([x - y for x, y in zip(levels[a], levels[b], strict=True)])
                for a, b in [("easy", "medium"), ("medium", "hard"), ("easy", "hard")]
            }
            for player, levels in scores.items()
        },
    }
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=1202000)
    parser.add_argument("--games", type=int, default=500)
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "local-difficulty")
    args = parser.parse_args()
    evaluate(args.start, args.games, args.out)
