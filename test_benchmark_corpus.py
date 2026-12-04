"""Schema checks for the hand-labelled Thai student benchmark corpus."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

CORPUS_PATH = Path(__file__).parent / "benchmarks" / "thai_student_corpus.json"
MIN_PER_GROUP = {"G1": 50, "G2": 30, "G3": 40, "G4": 30, "G5": 50}
EXPENSE_CATEGORIES = {
    "อาหาร", "เดินทาง", "ที่พัก", "บิลและบริการ", "การศึกษา",
    "สุขภาพ", "ชอปปิง", "บันเทิง", "อื่นๆ",
}
INCOME_CATEGORIES = {"เงินเดือน", "ขายของ", "งานพิเศษ", "เงินได้รับ", "รายรับอื่นๆ"}
LINE_USER_ID = re.compile(r"U[0-9a-f]{32}")


@pytest.fixture(scope="module")
def corpus() -> dict:
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def _check_entry(entry: dict, *, allow_null: bool) -> None:
    kind_type = entry.get("type")
    amount = entry.get("amount_satang")
    category = entry.get("category")
    occurred_on = entry.get("occurred_on")
    if not allow_null:
        assert kind_type in {"expense", "income"}
        assert amount is not None and category is not None and occurred_on is not None
    if kind_type is not None:
        assert kind_type in {"expense", "income"}
    if amount is not None:
        # Integer satang only: never a float, never zero or negative.
        assert type(amount) is int and amount > 0
    if category is not None:
        allowed = INCOME_CATEGORIES if kind_type == "income" else EXPENSE_CATEGORIES
        assert category in allowed
    if occurred_on is not None:
        date.fromisoformat(occurred_on)


def test_header_has_fixed_reference_date(corpus):
    date.fromisoformat(corpus["reference_date"])
    assert corpus["timezone"] == "Asia/Bangkok"
    assert set(corpus["groups"]) == set(MIN_PER_GROUP)


def test_at_least_200_items_with_unique_ids(corpus):
    items = corpus["items"]
    assert len(items) >= 200
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids))


def test_group_minimum_counts(corpus):
    counts = Counter(item["group"] for item in corpus["items"])
    assert set(counts) == set(MIN_PER_GROUP)
    for group, minimum in MIN_PER_GROUP.items():
        assert counts[group] >= minimum, (group, counts[group])


def test_every_item_matches_schema(corpus):
    for item in corpus["items"]:
        assert set(item) <= {"id", "group", "text", "expected", "tag"}, item["id"]
        assert isinstance(item["text"], str) and item["text"].strip(), item["id"]
        assert item["id"].startswith(item["group"].lower() + "-"), item["id"]
        expected = item["expected"]
        kind = expected["kind"]
        assert kind in {"transaction", "incomplete", "abstain"}, item["id"]
        if kind == "transaction":
            if "items" in expected:
                assert "\n" in item["text"], item["id"]
                assert set(expected) == {"kind", "items"}, item["id"]
                assert len(expected["items"]) >= 2, item["id"]
                for entry in expected["items"]:
                    _check_entry(entry, allow_null=False)
            else:
                _check_entry(expected, allow_null=False)
        elif kind == "incomplete":
            assert "type" in expected and "amount_satang" in expected, item["id"]
            # A draft is missing at least one field by definition.
            assert expected["type"] is None or expected["amount_satang"] is None
            _check_entry(expected, allow_null=True)
        else:
            assert set(expected) == {"kind"}, item["id"]


def test_group_kinds_match_their_purpose(corpus):
    kinds = {
        "G1": {"transaction"}, "G2": {"transaction"}, "G3": {"transaction"},
        "G4": {"incomplete"}, "G5": {"abstain"},
    }
    for item in corpus["items"]:
        assert item["expected"]["kind"] in kinds[item["group"]], item["id"]
    g1 = [i for i in corpus["items"] if i["group"] == "G1"]
    g2 = [i for i in corpus["items"] if i["group"] == "G2"]
    assert all(i["expected"]["type"] == "expense" for i in g1)
    assert all(i["expected"]["type"] == "income" for i in g2)
    g3_multiline = [i for i in corpus["items"] if i["group"] == "G3" and "\n" in i["text"]]
    assert len(g3_multiline) >= 10


def test_corpus_holds_no_personal_identifiers(corpus):
    raw = CORPUS_PATH.read_text(encoding="utf-8")
    assert not LINE_USER_ID.search(raw)
    assert "@" not in raw
