"""Evaluate the MooToon Thai finance parser on the hand-labelled student corpus.

Usage::

    python benchmarks/evaluate_parser.py            # plain-text table
    python benchmarks/evaluate_parser.py --markdown # Markdown tables
    python benchmarks/evaluate_parser.py --json     # machine-readable JSON

Stdlib only. Every message goes through the same dispatch the webhook uses
(``parse_batch`` first, then ``parse_command``) with ``now`` fixed to the
corpus ``reference_date`` so results are reproducible. Money is compared as
integer satang (never floats).

Exit status: 0 when the run completes and the decoy group (G5) has zero false
transactions; 1 when any abstain-labelled message created a transaction
(safety gate); 2 when the corpus cannot be loaded.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_CORPUS = Path(__file__).resolve().parent / "thai_student_corpus.json"
DIRECTIONS = ("income", "expense")
GROUPS = ("G1", "G2", "G3", "G4", "G5")


# --------------------------------------------------------------------------- #
# Normalised prediction
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Entry:
    """One transaction-like record (gold or predicted)."""

    type: str | None
    amount_satang: int | None
    category: str | None
    occurred_on: str | None


@dataclass(frozen=True)
class Prediction:
    """Parser output reduced to what the benchmark scores.

    ``kind`` is ``transaction`` (a record would be written), ``incomplete``
    (a draft would be opened and the user asked) or ``abstain`` (anything
    else: help, unresolved, batch error, other commands).
    """

    kind: str
    entries: tuple[Entry, ...] = ()
    result_type: str = ""


def decimal_to_satang(amount: Decimal | None) -> int | None:
    """Convert a baht Decimal to integer satang; None if not exact."""

    if amount is None:
        return None
    scaled = Decimal(amount) * 100
    integral = scaled.to_integral_value()
    if integral != scaled:
        return None
    return int(integral)


def _enum_value(value: Any) -> str | None:
    if value is None:
        return None
    return str(getattr(value, "value", value))


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _entry_from_transaction(command: Any) -> Entry:
    return Entry(
        type=_enum_value(command.kind),
        amount_satang=decimal_to_satang(command.amount),
        category=command.category,
        occurred_on=_iso(command.transaction_date),
    )


def parser_predict(text: str, now: date) -> Prediction:
    """Run the real parser with the webhook's dispatch order."""

    import parser as mootoon_parser

    batch = mootoon_parser.parse_batch(text, now=now)
    if isinstance(batch, mootoon_parser.BatchCommand):
        return Prediction(
            "transaction",
            tuple(_entry_from_transaction(item) for item in batch.items),
            "BatchCommand",
        )
    if isinstance(batch, mootoon_parser.BatchError):
        return Prediction("abstain", (), "BatchError")

    command = mootoon_parser.parse_command(text, now=now)
    name = type(command).__name__
    if isinstance(command, mootoon_parser.TransactionCommand):
        return Prediction("transaction", (_entry_from_transaction(command),), name)
    if isinstance(command, mootoon_parser.IncompleteCommand):
        return Prediction(
            "incomplete",
            (
                Entry(
                    type=_enum_value(command.transaction_type),
                    amount_satang=decimal_to_satang(command.amount),
                    category=command.category,
                    occurred_on=_iso(command.transaction_date),
                ),
            ),
            name,
        )
    # Any other result writes no new transaction from this message.
    return Prediction("abstain", (), name)


# --------------------------------------------------------------------------- #
# Gold labels
# --------------------------------------------------------------------------- #


def gold_entries(expected: dict[str, Any]) -> tuple[Entry, ...]:
    if expected["kind"] == "abstain":
        return ()
    raw_items = expected.get("items") or [expected]
    return tuple(
        Entry(
            type=item.get("type"),
            amount_satang=item.get("amount_satang"),
            category=item.get("category"),
            occurred_on=item.get("occurred_on"),
        )
        for item in raw_items
    )


def is_exact_match(expected: dict[str, Any], prediction: Prediction) -> bool:
    kind = expected["kind"]
    if kind == "abstain":
        return prediction.kind != "transaction"
    if prediction.kind != kind:
        return False
    if kind == "transaction":
        return prediction.entries == gold_entries(expected)
    # incomplete: every field the label states must match.
    predicted = prediction.entries[0]
    for key in ("type", "amount_satang", "category", "occurred_on"):
        if key in expected and getattr(predicted, key) != expected[key]:
            return False
    return True


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #


def _ratio(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


@dataclass
class ItemResult:
    id: str
    group: str
    tag: str | None
    expected_kind: str
    predicted_kind: str
    result_type: str
    exact: bool
    false_transaction: bool
    elapsed_ms: float
    text: str
    expected: dict[str, Any] = field(repr=False, default_factory=dict)
    predicted: list[dict[str, Any]] = field(default_factory=list)


def evaluate(
    corpus: dict[str, Any],
    predict: Callable[[str, date], Prediction] = parser_predict,
    repeat: int = 1,
) -> dict[str, Any]:
    """Score ``predict`` on ``corpus`` and return a JSON-serialisable report."""

    now = date.fromisoformat(corpus["reference_date"])
    repeat = max(1, int(repeat))
    items = corpus["items"]

    results: list[ItemResult] = []
    gold_count = {d: 0 for d in DIRECTIONS}
    pred_count = {d: 0 for d in DIRECTIONS}
    true_pos = {d: 0 for d in DIRECTIONS}
    category_pairs = 0
    category_correct = 0
    total_ms = 0.0

    for item in items:
        expected = item["expected"]
        prediction: Prediction | None = None
        elapsed = 0.0
        for _ in range(repeat):
            start = time.perf_counter()
            prediction = predict(item["text"], now)
            elapsed += time.perf_counter() - start
        assert prediction is not None
        elapsed_ms = elapsed * 1000.0 / repeat
        total_ms += elapsed_ms

        gold = gold_entries(expected) if expected["kind"] == "transaction" else ()
        created = prediction.entries if prediction.kind == "transaction" else ()

        for entry in gold:
            if entry.type in gold_count:
                gold_count[entry.type] += 1
        for entry in created:
            if entry.type in pred_count:
                pred_count[entry.type] += 1
        # Align gold and predicted transactions line by line.
        for gold_entry, created_entry in zip(gold, created):
            if gold_entry.type == created_entry.type and gold_entry.type in true_pos:
                true_pos[gold_entry.type] += 1
                category_pairs += 1
                if gold_entry.category == created_entry.category:
                    category_correct += 1

        results.append(
            ItemResult(
                id=item["id"],
                group=item["group"],
                tag=item.get("tag"),
                expected_kind=expected["kind"],
                predicted_kind=prediction.kind,
                result_type=prediction.result_type,
                exact=is_exact_match(expected, prediction),
                false_transaction=(
                    expected["kind"] == "abstain" and prediction.kind == "transaction"
                ),
                elapsed_ms=elapsed_ms,
                text=item["text"],
                expected=expected,
                predicted=[entry.__dict__.copy() for entry in prediction.entries],
            )
        )

    def subset(predicate: Callable[[ItemResult], bool]) -> list[ItemResult]:
        return [r for r in results if predicate(r)]

    incomplete_items = subset(lambda r: r.expected_kind == "incomplete")
    abstain_items = subset(lambda r: r.expected_kind == "abstain")
    g5_items = subset(lambda r: r.group == "G5")
    g5_false = sum(r.false_transaction for r in g5_items)
    all_false = sum(r.false_transaction for r in abstain_items)

    direction = {}
    for d in DIRECTIONS:
        direction[d] = {
            "true_positive": true_pos[d],
            "predicted": pred_count[d],
            "gold": gold_count[d],
            "precision": _ratio(true_pos[d], pred_count[d]),
            "recall": _ratio(true_pos[d], gold_count[d]),
        }

    groups = {}
    for group in GROUPS:
        members = subset(lambda r, g=group: r.group == g)
        groups[group] = {
            "items": len(members),
            "exact": sum(r.exact for r in members),
            "exact_match_accuracy": _ratio(sum(r.exact for r in members), len(members)),
            "false_transactions": sum(r.false_transaction for r in members),
            "mean_ms": _ratio_f(sum(r.elapsed_ms for r in members), len(members)),
        }

    failures = [
        {
            "id": r.id,
            "group": r.group,
            "tag": r.tag,
            "text": r.text,
            "expected_kind": r.expected_kind,
            "predicted_kind": r.predicted_kind,
            "result_type": r.result_type,
            "false_transaction": r.false_transaction,
            "expected": r.expected,
            "predicted": r.predicted,
        }
        for r in results
        if not r.exact
    ]

    return {
        "corpus": corpus.get("name"),
        "corpus_version": corpus.get("version"),
        "reference_date": corpus["reference_date"],
        "timezone": corpus.get("timezone"),
        "messages": len(results),
        "repeat": repeat,
        "metrics": {
            "exact_match_accuracy": _ratio(sum(r.exact for r in results), len(results)),
            "exact_matches": sum(r.exact for r in results),
            "direction": direction,
            "category_accuracy": _ratio(category_correct, category_pairs),
            "category_correct": category_correct,
            "category_scored": category_pairs,
            "incomplete_handling_accuracy": _ratio(
                sum(r.predicted_kind == "incomplete" for r in incomplete_items),
                len(incomplete_items),
            ),
            "incomplete_handled": sum(
                r.predicted_kind == "incomplete" for r in incomplete_items
            ),
            "incomplete_items": len(incomplete_items),
            "safe_abstention_accuracy_g5": _ratio(len(g5_items) - g5_false, len(g5_items)),
            "g5_items": len(g5_items),
            "g5_false_transactions": g5_false,
            "abstain_false_transactions": all_false,
            "mean_ms_per_message": _ratio_f(total_ms, len(results)),
        },
        "groups": groups,
        "failures": failures,
    }


def _ratio_f(numerator: float, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.2f}%"


def _ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def summary_rows(report: dict[str, Any]) -> list[tuple[str, str, str]]:
    m = report["metrics"]
    d = m["direction"]
    return [
        ("Exact Match Accuracy", _pct(m["exact_match_accuracy"]),
         f"{m['exact_matches']}/{report['messages']}"),
        ("Direction Precision (income)", _pct(d["income"]["precision"]),
         f"{d['income']['true_positive']}/{d['income']['predicted']}"),
        ("Direction Recall (income)", _pct(d["income"]["recall"]),
         f"{d['income']['true_positive']}/{d['income']['gold']}"),
        ("Direction Precision (expense)", _pct(d["expense"]["precision"]),
         f"{d['expense']['true_positive']}/{d['expense']['predicted']}"),
        ("Direction Recall (expense)", _pct(d["expense"]["recall"]),
         f"{d['expense']['true_positive']}/{d['expense']['gold']}"),
        ("Category Accuracy (direction-matched)", _pct(m["category_accuracy"]),
         f"{m['category_correct']}/{m['category_scored']}"),
        ("Incomplete Handling Accuracy", _pct(m["incomplete_handling_accuracy"]),
         f"{m['incomplete_handled']}/{m['incomplete_items']}"),
        ("Safe Abstention Accuracy (G5)", _pct(m["safe_abstention_accuracy_g5"]),
         f"{m['g5_items'] - m['g5_false_transactions']}/{m['g5_items']}"),
        ("False transactions on G5 decoys", str(m["g5_false_transactions"]),
         f"of {m['g5_items']}"),
        ("Mean parse time per message (ms)", _ms(m["mean_ms_per_message"]),
         f"repeat={report['repeat']}"),
    ]


def group_rows(report: dict[str, Any]) -> list[tuple[str, ...]]:
    rows = []
    for group, g in report["groups"].items():
        rows.append((
            group,
            str(g["items"]),
            str(g["exact"]),
            _pct(g["exact_match_accuracy"]),
            str(g["false_transactions"]),
            _ms(g["mean_ms"]),
        ))
    return rows


GROUP_HEADER = ("Group", "Items", "Exact", "Exact %", "False tx", "Mean ms")


def _plain_table(header: tuple[str, ...], rows: Iterable[tuple[str, ...]]) -> str:
    rows = list(rows)
    widths = [max(len(str(c)) for c in col) for col in zip(header, *rows)]
    line = "-+-".join("-" * w for w in widths)
    out = [line, " | ".join(h.ljust(w) for h, w in zip(header, widths)), line]
    out += [" | ".join(str(c).ljust(w) for c, w in zip(row, widths)) for row in rows]
    out.append(line)
    return "\n".join(out)


def _md_table(header: tuple[str, ...], rows: Iterable[tuple[str, ...]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |" for row in rows]
    return "\n".join(out)


def _failure_line(f: dict[str, Any]) -> str:
    text = f["text"].replace("\n", " / ")
    flag = " FALSE-TRANSACTION" if f["false_transaction"] else ""
    line = (
        f"{f['id']} [{f['group']}] expected={f['expected_kind']} "
        f"got={f['predicted_kind']} ({f['result_type']}){flag}: {text}"
    )
    if f["predicted"] and f["expected_kind"] != "abstain":
        gold = [
            _entry_brief(e)
            for e in (f["expected"].get("items") or [f["expected"]])
        ]
        got = [_entry_brief(e) for e in f["predicted"]]
        line += f" | want {'; '.join(gold)} | got {'; '.join(got)}"
    return line


def _entry_brief(entry: dict[str, Any]) -> str:
    return "{}/{}/{}/{}".format(
        entry.get("type"),
        entry.get("amount_satang"),
        entry.get("category"),
        entry.get("occurred_on"),
    )


def render_text(report: dict[str, Any]) -> str:
    parts = [
        f"MooToon parser benchmark - {report['messages']} messages, "
        f"reference date {report['reference_date']} ({report['timezone']})",
        "",
        _plain_table(("Metric", "Value", "Count"), summary_rows(report)),
        "",
        "Per-group breakdown",
        _plain_table(GROUP_HEADER, group_rows(report)),
        "",
        f"Failures ({len(report['failures'])})",
    ]
    parts += [f"  {_failure_line(f)}" for f in report["failures"]] or ["  none"]
    return "\n".join(parts)


def render_markdown(report: dict[str, Any]) -> str:
    parts = [
        "## MooToon parser benchmark",
        "",
        f"{report['messages']} messages, reference date `{report['reference_date']}` "
        f"({report['timezone']}), timing repeat={report['repeat']}.",
        "",
        _md_table(("Metric", "Value", "Count"), summary_rows(report)),
        "",
        "### Per-group breakdown",
        "",
        _md_table(GROUP_HEADER, group_rows(report)),
        "",
        f"### Failures ({len(report['failures'])})",
        "",
    ]
    parts += [f"- `{_failure_line(f)}`" for f in report["failures"]] or ["- none"]
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def load_corpus(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def main(argv: list[str] | None = None) -> int:
    arg_parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    fmt = arg_parser.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="print JSON")
    fmt.add_argument("--markdown", action="store_true", help="print Markdown tables")
    arg_parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    arg_parser.add_argument(
        "--repeat", type=int, default=5,
        help="parse each message N times for the timing mean (default 5)",
    )
    args = arg_parser.parse_args(argv)

    try:
        corpus = load_corpus(args.corpus)
    except (OSError, ValueError) as exc:
        print(f"cannot load corpus: {exc}", file=sys.stderr)
        return 2

    report = evaluate(corpus, repeat=args.repeat)
    if args.json:
        output = json.dumps(report, ensure_ascii=False, indent=2)
    elif args.markdown:
        output = render_markdown(report)
    else:
        output = render_text(report)

    stream = sys.stdout
    try:
        stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    print(output, file=stream)
    return 1 if report["metrics"]["abstain_false_transactions"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
