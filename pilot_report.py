"""Developer CLI: aggregate, privacy-preserving pilot report.

Usage:
    python pilot_report.py --format markdown|json [--db DATABASE_URL_OR_SQLITE_PATH]
                           [--as-of YYYY-MM-DD]

The database is opened read-only (SQLite ``mode=ro``; PostgreSQL
``SET TRANSACTION READ ONLY``).  Output holds cohort-level numbers only; any
group smaller than ``MIN_COHORT`` users is shown as ``n<5``.  See
``pilot_metrics`` for the metric definitions.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from pilot_metrics import compute_report, render_markdown

DEFAULT_DATABASE_URL = "sqlite:///./mootoon.db"


def _normalize(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


def read_only_engine(db: str | None) -> Engine:
    """Engine for a SQLAlchemy URL or a plain SQLite file path, read-only."""

    target = db or os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
    if "://" not in target:
        path = Path(target)
    elif target.startswith("sqlite:///"):
        path = Path(target.removeprefix("sqlite:///"))
    else:
        return create_engine(_normalize(target), pool_pre_ping=True)
    if not path.is_file():
        raise FileNotFoundError(f"database file not found: {path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    return create_engine(
        "sqlite:///" + uri.replace("file:///", "file:/", 1) + "&uri=true",
        connect_args={"check_same_thread": False},
    )


def build_report(engine: Engine, *, as_of: date | None = None) -> dict:
    with Session(engine) as session:
        if engine.dialect.name == "postgresql":
            session.execute(text("SET TRANSACTION READ ONLY"))
        try:
            return compute_report(session, as_of=as_of)
        finally:
            session.rollback()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MooToon aggregate pilot report")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--db", help="SQLAlchemy URL or SQLite file path (default: DATABASE_URL)")
    parser.add_argument("--as-of", type=date.fromisoformat, help="report day YYYY-MM-DD (Asia/Bangkok)")
    args = parser.parse_args(argv)

    engine = read_only_engine(args.db)
    try:
        report = build_report(engine, as_of=args.as_of)
    finally:
        engine.dispose()
    if args.format == "json":
        output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    else:
        output = render_markdown(report)
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
