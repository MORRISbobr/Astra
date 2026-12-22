"""Replay each observation with permuted candidate labels. Local providers only."""

from __future__ import annotations

import argparse
import csv
import json
from itertools import permutations
from pathlib import Path
from typing import Any

from .llm import LABELS, ModelError
from .provider import ChatProvider
from .replay import load_demo


def check_order(provider: ChatProvider, dest: Path) -> dict[str, Any]:
    """Hold the state and action descriptions fixed and change presentation order."""
    if not provider.local:
        raise ValueError("Run this experiment on loopback only")
    examples = load_demo()["frames"]
    rows = []
    stable = first = 0
    for frame in examples:
        trace = frame["action"]["llm"]
        prompt = frame["prompt"]
        labels = prompt["labels"]
        candidates = trace["candidates"]
        lines = prompt["user"].splitlines()
        # First one or two lines contain the public counters. Last is the cue.
        head = lines[: -len(labels) - 1]
        texts = [line[3:] for line in lines[-len(labels) - 1 : -1]]
        choices = set()
        for order in permutations(range(len(labels))):
            options = [
                f"{letter}. {texts[index]}" for letter, index in zip(labels, order, strict=True)
            ]
            question = {**prompt, "user": "\n".join([*head, *options, lines[-1]])}
            response = provider(question)
            answer = str(response.get("text", "")).strip()
            if response.get("error") or len(answer) != 1 or answer not in labels:
                raise ModelError("invalid")
            uid = candidates[order[labels.index(answer)]]
            choices.add(uid)
            first += int(answer == "A")
            rows.append(
                {
                    "turn": frame["turn"],
                    "order": "".join(LABELS[i] for i in order),
                    "reply": answer,
                    "uid": uid,
                    "input": response.get("input", 0),
                    "output": response.get("output", 0),
                }
            )
        stable += int(len(choices) == 1)
    summary = {
        "model": provider.model,
        "positions": len(examples),
        "requests": len(rows),
        "first": first,
        "unchanged_action": stable,
        "changed_action": len(examples) - stable,
    }
    dest.mkdir(parents=True, exist_ok=True)
    with (dest / "order.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (dest / "order.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=Path("reports/local-llm"))
    args = parser.parse_args()
    provider = ChatProvider.from_env()
    if not provider or not provider.local:
        parser.error("Use a local loopback model. See docs/llm.md.")
    print(json.dumps(check_order(provider, args.dest), indent=2))
