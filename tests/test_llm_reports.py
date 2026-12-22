"""Verify the shipped experiment offline. No model or API credentials are used here."""

import csv
import gzip
import json
from collections import Counter
from itertools import permutations
from statistics import mean, median

from signal_ai.benchmark import ci95, run_game
from signal_ai.engine import ROOT
from signal_ai.llm import LABELS, SYSTEM
from signal_ai.llm_eval import measure
from signal_ai.replay import analyze, load_demo

REPORTS = ROOT / "reports" / "llm"


def test_replay_experiment_and_recompute_metrics() -> None:
    report = json.loads((REPORTS / "summary.json").read_text(encoding="utf-8"))
    example = json.loads((REPORTS / "example.json").read_text(encoding="utf-8"))
    with (REPORTS / "games.csv").open(newline="", encoding="utf-8") as file:
        rows = [{k: int(v) for k, v in row.items()} for row in csv.DictReader(file)]
    assert len(rows) == report["games"] == 200
    assert [r["seed"] for r in rows] == list(range(report["first_seed"], report["last_seed"] + 1))
    assert report["system"] == SYSTEM
    labels: Counter[str] = Counter()
    times = []
    example_found = False
    with gzip.open(REPORTS / "games.jsonl.gz", "rt", encoding="utf-8") as history:
        for record, line in zip(rows, history, strict=True):
            game = json.loads(line)
            assert game["format"] == "astra-llm-1"
            assert game["policy"] == report["level"]
            frames = analyze(game, audit_policy=True)["frames"]
            for frame in frames:
                answer = frame["action"]["llm"]
                assert answer["model"] == report["model"]
                assert answer["input"] > 0 and answer["output"] == 1
                labels[answer["label"]] += 1
                times.append(answer["ms"])
            baseline = run_game("planner", record["seed"])[0]
            assert record == {
                **measure(game),
                "baseline": baseline.score,
                "reference_plays": baseline.plays,
                "reference_misplays": baseline.misplays,
            }
            example_found |= game == example
    assert example_found
    assert report["labels"] == labels and report["median_ms"] == median(times)
    assert report["choices"] == report["partner_turns"] == len(times)
    for key in rows[0].keys() - {"seed", "score", "baseline"}:
        assert sum(r[key] for r in rows) == report[key]
    scores = [r["score"] for r in rows]
    changes = [r["score"] - r["baseline"] for r in rows]
    assert report["reference_mean"] == mean(r["baseline"] for r in rows)
    assert report["mean"] == mean(scores)
    assert report["ci95"] == ci95(scores)
    assert report["error_per_turn"] == report["misplays"] / report["turns"]
    assert report["error_per_play"] == report["misplays"] / report["plays"]
    assert report["paired"] == {
        "mean_change": mean(changes),
        "ci95": ci95(changes),
        "higher": sum(d > 0 for d in changes),
        "same": sum(d == 0 for d in changes),
        "lower": sum(d < 0 for d in changes),
    }


def test_recover_candidate_orders_from_lesson() -> None:
    report = json.loads((REPORTS / "order.json").read_text(encoding="utf-8"))
    with (REPORTS / "order.csv").open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    frames = load_demo()["frames"]
    assert len(rows) == report["requests"]
    assert len(frames) == report["positions"]
    assert {int(r["turn"]) for r in rows} == {f["turn"] for f in frames}
    stable = 0
    for frame in frames:
        trace = frame["action"]["llm"]
        group = [r for r in rows if int(r["turn"]) == frame["turn"]]
        orders = ["".join(p) for p in permutations(frame["prompt"]["labels"])]
        assert [r["order"] for r in group] == orders
        for row in group:
            assert len(row["reply"]) == 1 and row["reply"] in row["order"]
            original = row["order"][LABELS.index(row["reply"])]
            assert int(row["uid"]) == trace["candidates"][LABELS.index(original)]
        stable += int(len({r["uid"] for r in group}) == 1)
    assert report["first"] == sum(r["reply"] == "A" for r in rows)
    assert report["unchanged_action"] == stable
    assert report["changed_action"] == len(frames) - stable
