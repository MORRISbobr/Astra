from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from statistics import mean

import pytest

from signal_ai.benchmark import SCENARIOS, evaluate, run_game
from signal_ai.engine import ROOT
from signal_ai.policies import learned
from signal_ai.replay import analyze

DEMO = ROOT / "reports" / "demo.json"


def test_real_mistake_can_be_explained_without_hindsight() -> None:
    frame = analyze(json.loads(DEMO.read_text(encoding="utf-8")))["frames"][22]
    assert frame["turn"] == 46 and frame["action"]["shown"] == 22
    assert frame["threshold"] == pytest.approx(0.64822)
    assert [case["card"] for case in frame["cases"]] == [7, 12, 22]
    assert [case["playable"] for case in frame["cases"]] == [True, True, False]
    assert sum(case["weight"] for case in frame["cases"] if case["playable"]) == pytest.approx(
        2 / 3
    )
    assert frame["hand"][0]["play"] == pytest.approx(2 / 3)


def test_replay_does_not_trust_forged_results() -> None:
    data = json.loads(DEMO.read_text(encoding="utf-8"))
    analyzed = analyze(data, audit_policy=True)
    assert analyzed["errors"] == 1 and analyzed["score"] == 23
    data["events"][1]["score"] = 10
    with pytest.raises(ValueError):
        analyze(data)


def test_train_validation_and_test_are_disjoint() -> None:
    history = json.loads((ROOT / "reports/training.json").read_text())
    summary = json.loads((ROOT / "reports/summary.json").read_text())
    assert (
        max(it["start"] + it["count_per_candidate"] for it in history["train"])
        <= history["validation_start"]
    )
    assert history["validation_start"] + history["validation_count"] <= summary["first_seed"]
    assert (
        history["finalists"][history["winner_index"]]["weights"]
        == asdict(learned())
        == summary["weights"]
    )


def test_report_matches_raw_rows() -> None:
    results = ROOT / "reports"
    summary = json.loads((results / "summary.json").read_text())
    with (results / "games.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    expected = list(range(summary["first_seed"], summary["last_seed"] + 1))
    assert len(rows) == len(SCENARIOS) * len(expected)
    for name in SCENARIOS:
        subset = [r for r in rows if r["scenario"] == name]
        s = summary["scenarios"][name]
        assert [int(r["seed"]) for r in subset] == expected
        assert mean(int(r["score"]) for r in subset) == s["mean"]
        for key in ["turns", "plays", "misplays", "critical_discards"]:
            assert sum(int(r[key]) for r in subset) == s[key]
        assert s["misplays"] / s["turns"] == s["error_per_turn"]
        assert s["misplays"] / s["plays"] == s["error_per_play"]
        assert s["illegal"] == 0
        # Independently replay the two ends of the evaluation partition.
        for r in (subset[0], subset[-1]):
            actual = run_game(name, int(r["seed"]))[0]
            assert actual.score == int(r["score"]) and actual.turns == int(r["turns"])
    issues = Counter(
        json.loads(line)["type"]
        for line in (results / "issues.jsonl").read_text(encoding="utf-8").splitlines()
    )
    assert issues["misplay"] == summary["scenarios"]["planner"]["misplays"]
    assert issues["critical_discard"] == summary["scenarios"]["planner"]["critical_discards"]


def test_runner_rejects_overlap(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        evaluate(1, 10_000, tmp_path)


def test_runner_on_another_sample(tmp_path: Path) -> None:
    result = evaluate(2, 80_001, tmp_path)
    assert set(result["scenarios"]) == set(SCENARIOS)
    assert result["last_seed"] == 80_002
    for metrics in result["paired"].values():
        assert metrics["wins"] + metrics["ties"] + metrics["losses"] == 2
