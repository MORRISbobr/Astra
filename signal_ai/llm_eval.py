"""Offline A1 experiment. Each partner move in the app requires an actual reply."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median
from typing import Any

from .benchmark import ci95, run_game
from .llm import SYSTEM, Provider
from .policies import choose
from .provider import ChatProvider
from .replay import analyze
from .sessions import Json, Record, advance, restore, transcript


def episode(seed: int, provider: Provider, level: str = "planner") -> Json:
    """A fixed test bot substitutes for the human. Every partner turn requires the LLM."""
    record = Record("0" * 32, seed, level)
    while True:
        g, _ = restore(record)
        uid = choose(g.view(0), "planner").uid
        record, state = advance(record, len(record.actions), uid, provider)
        if state["over"]:
            result = transcript(state)
            analyze(result, audit_policy=True)
            return result


def measure(t: Json) -> Json:
    events = t["events"]
    partner = [e for e in events if e["actor"] == 1]
    if not partner or any(e.get("llm", {}).get("state") != "chosen" for e in partner):
        raise RuntimeError("Missing partner response")
    return {
        "seed": int(t["seed"]),
        "score": t["score"],
        "turns": len(events),
        "plays": sum(5 <= e["uid"] < 10 for e in events),
        "misplays": t["misplays"],
        "partner_turns": len(partner),
        "partner_plays": sum(5 <= e["uid"] < 10 for e in partner),
        "partner_misses": sum(5 <= e["uid"] < 10 and not e["scored"] for e in partner),
        "choices": len(partner),
        "input_tokens": sum(e["llm"]["input"] for e in partner),
        "output_tokens": sum(e["llm"]["output"] for e in partner),
    }


def evaluate(
    provider: ChatProvider, first: int, games: int, dest: Path, level: str = "planner"
) -> Json:
    if not provider.local:
        raise ValueError("Use a local provider for offline evaluation")
    if games < 1:
        raise ValueError("Expected at least one pair")
    dest.mkdir(parents=True, exist_ok=True)
    records: list[Json] = []
    times: list[int] = []
    labels: Counter[str] = Counter()
    example = None
    issue = None
    journals: list[Json] = []
    for seed in range(first, first + games):
        # The comparison is research only. There is no baseline provider in the live game.
        reference = run_game("planner", seed)[0]
        played = episode(seed, provider, level)
        row = measure(played)
        journals.append(played)
        records.append(
            dict(
                **row,
                baseline=reference.score,
                reference_plays=reference.plays,
                reference_misplays=reference.misplays,
            )
        )
        for e in played["events"]:
            trace = e.get("llm")
            if trace:
                times.append(trace["ms"])
                labels[trace["label"]] += 1
        if example is None:
            example = played
        if row["partner_misses"] and issue is None:
            issue = played
        if (seed - first + 1) % 5 == 0:
            print("Checked pairs", seed - first + 1, flush=True)
    with (dest / "games.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    # Keep an auditable record of each call, independent of the model server and its cache.
    with gzip.open(dest / "games.jsonl.gz", "wt", encoding="utf-8", newline="") as stream:
        for journal in journals:
            stream.write(json.dumps(journal, separators=(",", ":")) + "\n")
    scores = [row["score"] for row in records]
    deltas = [row["score"] - row["baseline"] for row in records]
    totals: dict[str, Any] = {
        k: sum(r[k] for r in records) for k in records[0] if k not in ("seed", "score", "baseline")
    }
    summary: Json = {
        "games": games,
        "first_seed": first,
        "last_seed": first + games - 1,
        "model": provider.model,
        "level": level,
        "grammar": provider.grammar,
        "system": SYSTEM,
        "labels": dict(labels),
        "median_ms": median(times),
        "api_cost_usd": 0 if provider.local else None,
        "mean": mean(scores),
        "ci95": ci95(scores),
        **totals,
        "error_per_turn": totals["misplays"] / totals["turns"],
        "error_per_play": totals["misplays"] / totals["plays"] if totals["plays"] else None,
        "reference_mean": mean(r["baseline"] for r in records),
        "paired": {
            "mean_change": mean(deltas),
            "ci95": ci95(deltas),
            "higher": sum(d > 0 for d in deltas),
            "same": sum(d == 0 for d in deltas),
            "lower": sum(d < 0 for d in deltas),
        },
    }
    # Pick a reproducible error for study when possible. All games count toward the mean.
    for filename, data in [("summary", summary), ("example", issue or example)]:
        if data:
            (dest / f"{filename}.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8"
            )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=int, default=1_500_000)
    parser.add_argument("--games", type=int, default=5)
    parser.add_argument("--level", choices=("planner", "manual", "rules"), default="planner")
    parser.add_argument("--dest", type=Path, default=Path("reports/local-llm"))
    args = parser.parse_args()
    provider = ChatProvider.from_env()
    if not provider or not provider.local:
        parser.error("Use a local loopback model for batch evaluation. See docs/llm.md.")
    print(json.dumps(evaluate(provider, args.first, args.games, args.dest, args.level), indent=2))
