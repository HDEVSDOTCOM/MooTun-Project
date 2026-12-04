"""Tests for benchmarks/evaluate_parser.py (metrics math, safety gate, CLI)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / "benchmarks" / "evaluate_parser.py"
CORPUS = ROOT / "benchmarks" / "thai_student_corpus.json"


def _load_module():
    spec = importlib.util.spec_from_file_location("evaluate_parser", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["evaluate_parser"] = module
    spec.loader.exec_module(module)
    return module


ev = _load_module()


@pytest.fixture(scope="module")
def real_report():
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    return ev.evaluate(corpus, repeat=1)


# --------------------------------------------------------------------------- #
# Real parser on the real corpus
# --------------------------------------------------------------------------- #


def test_g5_decoys_have_full_safe_abstention(real_report):
    metrics = real_report["metrics"]
    assert metrics["g5_items"] >= 50
    assert metrics["g5_false_transactions"] == 0
    assert metrics["safe_abstention_accuracy_g5"] == 1.0
    assert metrics["abstain_false_transactions"] == 0
    assert real_report["groups"]["G5"]["false_transactions"] == 0
    assert not [f for f in real_report["failures"] if f["false_transaction"]]


def test_real_report_covers_every_message(real_report):
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    assert real_report["messages"] == len(corpus["items"])
    assert sum(g["items"] for g in real_report["groups"].values()) == len(corpus["items"])
    assert real_report["reference_date"] == corpus["reference_date"]
    mean_ms = real_report["metrics"]["mean_ms_per_message"]
    assert isinstance(mean_ms, float) and mean_ms > 0


def test_real_report_has_no_private_identifiers(real_report):
    dumped = json.dumps(real_report, ensure_ascii=False)
    assert "line_user_id" not in dumped
    assert "@" not in dumped


# --------------------------------------------------------------------------- #
# Metric arithmetic on a tiny synthetic corpus with a scripted predictor
# --------------------------------------------------------------------------- #

E = ev.Entry
P = ev.Prediction


def _tx(type_, satang, category, day="2026-11-20"):
    return {"type": type_, "amount_satang": satang, "category": category, "occurred_on": day}


TINY = {
    "name": "tiny",
    "version": 1,
    "reference_date": "2026-11-20",
    "timezone": "Asia/Bangkok",
    "items": [
        # t1: exact expense
        {"id": "t1", "group": "G1", "text": "t1", "expected": {"kind": "transaction", **_tx("expense", 5000, "อาหาร")}},
        # t2: expense, wrong category
        {"id": "t2", "group": "G1", "text": "t2", "expected": {"kind": "transaction", **_tx("expense", 4500, "อาหาร")}},
        # t3: income predicted as expense (direction error)
        {"id": "t3", "group": "G2", "text": "t3", "expected": {"kind": "transaction", **_tx("income", 10000, "เงินได้รับ")}},
        # t4: income, parser asks instead (missed)
        {"id": "t4", "group": "G2", "text": "t4", "expected": {"kind": "transaction", **_tx("income", 20000, "เงินได้รับ")}},
        # t5: batch of two, both exact
        {"id": "t5", "group": "G3", "text": "t5", "expected": {"kind": "transaction", "items": [
            _tx("expense", 100, "อาหาร", "2026-11-19"), _tx("income", 200, "ขายของ", "2026-11-19")]}},
        # t6: incomplete handled with matching fields
        {"id": "t6", "group": "G4", "text": "t6", "expected": {"kind": "incomplete", "type": None, "amount_satang": 1200, "occurred_on": "2026-11-20"}},
        # t7: incomplete but parser abstains
        {"id": "t7", "group": "G4", "text": "t7", "expected": {"kind": "incomplete", "type": "expense", "amount_satang": None}},
        # t8: decoy abstained
        {"id": "t8", "group": "G5", "text": "t8", "expected": {"kind": "abstain"}},
        # t9: decoy that the parser wrongly records (false transaction)
        {"id": "t9", "group": "G5", "text": "t9", "expected": {"kind": "abstain"}},
        # t10: decoy answered with an incomplete draft (still safe)
        {"id": "t10", "group": "G5", "text": "t10", "expected": {"kind": "abstain"}},
    ],
}

SCRIPTED = {
    "t1": P("transaction", (E("expense", 5000, "อาหาร", "2026-11-20"),), "TransactionCommand"),
    "t2": P("transaction", (E("expense", 4500, "อื่นๆ", "2026-11-20"),), "TransactionCommand"),
    "t3": P("transaction", (E("expense", 10000, "อื่นๆ", "2026-11-20"),), "TransactionCommand"),
    "t4": P("incomplete", (E(None, 20000, None, "2026-11-20"),), "IncompleteCommand"),
    "t5": P("transaction", (E("expense", 100, "อาหาร", "2026-11-19"), E("income", 200, "ขายของ", "2026-11-19")), "BatchCommand"),
    "t6": P("incomplete", (E(None, 1200, None, "2026-11-20"),), "IncompleteCommand"),
    "t7": P("abstain", (), "UnresolvedCommand"),
    "t8": P("abstain", (), "UnresolvedCommand"),
    "t9": P("transaction", (E("expense", 5000, "อาหาร", "2026-11-20"),), "TransactionCommand"),
    "t10": P("incomplete", (E(None, 5000, None, "2026-11-20"),), "IncompleteCommand"),
}


@pytest.fixture(scope="module")
def tiny_report():
    def predict(text, now):
        assert now == date(2026, 11, 20)
        return SCRIPTED[text]

    return ev.evaluate(TINY, predict=predict, repeat=1)


def test_tiny_exact_match(tiny_report):
    m = tiny_report["metrics"]
    # exact: t1, t5, t6, t8, t10
    assert m["exact_matches"] == 5
    assert m["exact_match_accuracy"] == pytest.approx(0.5)
    assert {f["id"] for f in tiny_report["failures"]} == {"t2", "t3", "t4", "t7", "t9"}


def test_tiny_direction_precision_recall(tiny_report):
    d = tiny_report["metrics"]["direction"]
    # gold expense: t1, t2, t5a = 3; predicted expense: t1, t2, t3, t5a, t9 = 5; TP = 3
    assert (d["expense"]["true_positive"], d["expense"]["predicted"], d["expense"]["gold"]) == (3, 5, 3)
    assert d["expense"]["precision"] == pytest.approx(3 / 5)
    assert d["expense"]["recall"] == pytest.approx(1.0)
    # gold income: t3, t4, t5b = 3; predicted income: t5b = 1; TP = 1
    assert (d["income"]["true_positive"], d["income"]["predicted"], d["income"]["gold"]) == (1, 1, 3)
    assert d["income"]["precision"] == pytest.approx(1.0)
    assert d["income"]["recall"] == pytest.approx(1 / 3)


def test_tiny_category_incomplete_and_abstention(tiny_report):
    m = tiny_report["metrics"]
    # direction-matched pairs: t1, t2, t5a, t5b -> categories right on t1, t5a, t5b
    assert (m["category_correct"], m["category_scored"]) == (3, 4)
    assert m["category_accuracy"] == pytest.approx(0.75)
    assert (m["incomplete_handled"], m["incomplete_items"]) == (1, 2)
    assert m["incomplete_handling_accuracy"] == pytest.approx(0.5)
    assert m["g5_items"] == 3
    assert m["g5_false_transactions"] == 1
    assert m["safe_abstention_accuracy_g5"] == pytest.approx(2 / 3)
    assert tiny_report["groups"]["G5"]["false_transactions"] == 1
    t9 = next(f for f in tiny_report["failures"] if f["id"] == "t9")
    assert t9["false_transaction"] is True


def test_tiny_group_breakdown(tiny_report):
    g = tiny_report["groups"]
    assert {k: (v["items"], v["exact"]) for k, v in g.items()} == {
        "G1": (2, 1), "G2": (2, 0), "G3": (1, 1), "G4": (2, 1), "G5": (3, 2),
    }


def test_decimal_to_satang_is_exact():
    assert ev.decimal_to_satang(Decimal("45")) == 4500
    assert ev.decimal_to_satang(Decimal("12.50")) == 1250
    assert ev.decimal_to_satang(Decimal("0.01")) == 1
    assert ev.decimal_to_satang(Decimal("1.005")) is None
    assert ev.decimal_to_satang(None) is None


def test_renderers_produce_tables(tiny_report):
    text = ev.render_text(tiny_report)
    md = ev.render_markdown(tiny_report)
    for out in (text, md):
        for label in ("Exact Match Accuracy", "Direction Precision (income)",
                      "Direction Recall (expense)", "Category Accuracy",
                      "Incomplete Handling Accuracy", "Safe Abstention Accuracy (G5)",
                      "Mean parse time per message (ms)", "t9"):
            assert label in out
    assert "| G5 | 3 | 2 | 66.67% | 1 |" in md


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ROOT,
        capture_output=True,
        timeout=120,
    )


@pytest.mark.parametrize("flags", [(), ("--markdown",)])
def test_cli_exits_zero(flags):
    proc = _run("--repeat", "1", *flags)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    out = proc.stdout.decode("utf-8")
    assert "Safe Abstention Accuracy (G5)" in out
    assert "100.00%" in out


def test_cli_json_matches_safety_gate():
    proc = _run("--json", "--repeat", "1")
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    report = json.loads(proc.stdout.decode("utf-8"))
    assert report["metrics"]["g5_false_transactions"] == 0
    assert report["metrics"]["safe_abstention_accuracy_g5"] == 1.0


def test_cli_missing_corpus_exits_two():
    missing = ROOT / "benchmarks" / "__does_not_exist__.json"
    assert not missing.exists()
    proc = _run("--corpus", str(missing))
    assert proc.returncode == 2
