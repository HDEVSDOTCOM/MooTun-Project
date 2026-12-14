"""SQLAlchemy engine and session configuration."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext

from dotenv import load_dotenv
from sqlalchemy import Connection, Engine, create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateTable

from models import Base, Transaction


DEFAULT_DATABASE_URL = "sqlite:///./mootoon.db"
# Stable 64-bit PostgreSQL advisory lock key serializing concurrent serverless cold-start DDL.
_INIT_DB_LOCK_KEY = 61007001

load_dotenv()


def normalize_database_url(database_url: str) -> str:
    """Accept the legacy ``postgres://`` URL commonly supplied by hosts."""

    if database_url.startswith("postgres://"):
        return "postgresql+psycopg://" + database_url.removeprefix("postgres://")
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url.removeprefix("postgresql://")
    return database_url


def create_db_engine(database_url: str | None = None) -> Engine:
    url = normalize_database_url(
        database_url or os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
    )
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    # Each Vercel instance keeps its own pool; keep it small so a burst of
    # instances stays far below the Neon Free connection limit.
    pool_args = (
        {"pool_size": 2, "max_overflow": 3}
        if os.getenv("VERCEL") and not url.startswith("sqlite")
        else {}
    )
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True, **pool_args)


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def configure_database(database_url: str) -> Engine:
    """Replace the process-wide engine, primarily for tests and app startup."""

    global engine, SessionLocal
    engine.dispose()
    engine = create_db_engine(database_url)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)
    return engine


def _ddl_connection(bind: Engine | Connection):
    return nullcontext(bind) if isinstance(bind, Connection) else bind.begin()


def init_db(db_engine: Engine | None = None) -> None:
    """Create all application tables if they do not exist."""

    active_engine = db_engine or engine
    if active_engine.dialect.name == "postgresql":
        # Two serverless instances cold-starting together can race on PostgreSQL's
        # pg_type catalog during CREATE TABLE IF NOT EXISTS; serialize DDL per DB.
        with active_engine.begin() as connection:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": _INIT_DB_LOCK_KEY},
            )
            Base.metadata.create_all(bind=connection)
            _upgrade_webhook_event_table(connection)
            _upgrade_pending_transaction_table(connection)
            _upgrade_pending_action_table(connection)
            _upgrade_transaction_table(connection)
            _upgrade_ai_consent_table(connection)
        return
    Base.metadata.create_all(bind=active_engine)
    _upgrade_webhook_event_table(active_engine)
    _upgrade_pending_transaction_table(active_engine)
    _upgrade_pending_action_table(active_engine)
    _upgrade_transaction_table(active_engine)
    _upgrade_ai_consent_table(active_engine)


def _upgrade_ai_consent_table(db_engine: Engine | Connection) -> None:
    """Add the consented recipient to an existing consent table."""

    columns = {column["name"] for column in inspect(db_engine).get_columns("ai_consent")}
    if "provider" not in columns:
        with _ddl_connection(db_engine) as connection:
            connection.execute(text("ALTER TABLE ai_consent ADD COLUMN provider VARCHAR(255)"))


def _upgrade_transaction_table(db_engine: Engine | Connection) -> None:
    """Add edit history and explicit transaction time to existing tables."""

    table_name = "transactions"
    columns = {column["name"] for column in inspect(db_engine).get_columns(table_name)}
    timestamp_type = (
        "TIMESTAMP WITH TIME ZONE"
        if db_engine.dialect.name == "postgresql"
        else "DATETIME"
    )
    additions = {"edited_from": "TEXT", "edited_at": timestamp_type, "occurred_time": "TIME"}
    statements = [
        f"ALTER TABLE {table_name} ADD COLUMN {name} {sql_type}"
        for name, sql_type in additions.items()
        if name not in columns
    ]
    if "account_id" not in columns:
        if db_engine.dialect.name == "sqlite":
            _upgrade_sqlite_transactions(db_engine)
            return
        statements.extend([
            "ALTER TABLE transactions ADD COLUMN account_id INTEGER REFERENCES accounts(id)",
            "ALTER TABLE transactions ADD COLUMN to_account_id INTEGER REFERENCES accounts(id)",
        ])
        constraints = {item.name: item for item in Transaction.__table__.constraints}
        statements.append("ALTER TABLE transactions DROP CONSTRAINT IF EXISTS ck_transactions_valid_type")
        for name in ("ck_transactions_valid_type", "ck_transactions_account_sides"):
            statements.append(f"ALTER TABLE transactions ADD CONSTRAINT {name} CHECK ({constraints[name].sqltext})")
    if statements:
        with _ddl_connection(db_engine) as connection:
            for statement in statements:
                connection.execute(text(statement))


def _upgrade_sqlite_transactions(db_engine: Engine) -> None:
    """Replace the SQLite table to change its CHECK constraints, retaining row IDs and sequence."""
    table = Transaction.__table__
    with db_engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        # A concurrent startup might have completed the migration while we waited.
        columns = {column["name"] for column in inspect(connection).get_columns(table.name)}
        if "account_id" in columns:
            return
        has_sequence = connection.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE name = 'sqlite_sequence'"
        ).scalar()
        sequence = connection.exec_driver_sql(
            "SELECT seq FROM sqlite_sequence WHERE name = 'transactions'"
        ).scalar() if has_sequence else None
        ddl = str(CreateTable(table).compile(dialect=connection.dialect))
        connection.exec_driver_sql(ddl.replace("CREATE TABLE transactions", "CREATE TABLE transactions_upgrade", 1))
        shared = ", ".join(column.name for column in table.columns if column.name in columns)
        connection.exec_driver_sql(f"INSERT INTO transactions_upgrade ({shared}) SELECT {shared} FROM transactions")
        connection.exec_driver_sql("DROP TABLE transactions")
        connection.exec_driver_sql("ALTER TABLE transactions_upgrade RENAME TO transactions")
        if sequence is not None:
            connection.exec_driver_sql("DELETE FROM sqlite_sequence WHERE name = 'transactions'")
            connection.exec_driver_sql("INSERT INTO sqlite_sequence (name, seq) VALUES ('transactions', ?)", (sequence,))
        for index in table.indexes:
            index.create(connection)


def _upgrade_webhook_event_table(db_engine: Engine | Connection) -> None:
    """Apply the small pre-Alembic v0.1 webhook-state schema upgrade."""

    table_name = "processed_webhook_events"
    columns = {column["name"] for column in inspect(db_engine).get_columns(table_name)}
    statements: list[str] = []
    if "response_text" not in columns:
        statements.append(
            f"ALTER TABLE {table_name} ADD COLUMN response_text VARCHAR(5000)"
        )
    if "reply_sent" not in columns:
        statements.append(
            f"ALTER TABLE {table_name} ADD COLUMN reply_sent BOOLEAN NOT NULL DEFAULT FALSE"
        )
    if "response_messages" not in columns:
        statements.append(f"ALTER TABLE {table_name} ADD COLUMN response_messages TEXT")
    if statements:
        with _ddl_connection(db_engine) as connection:
            for statement in statements:
                connection.execute(text(statement))


def _upgrade_pending_transaction_table(db_engine: Engine | Connection) -> None:
    """Add pending-state fields introduced before schema migrations exist."""

    table_name = "pending_transactions"
    columns = {column["name"] for column in inspect(db_engine).get_columns(table_name)}
    additions = {"inference_rule": "VARCHAR(100)", "occurred_time": "TIME"}
    statements = [
        f"ALTER TABLE {table_name} ADD COLUMN {name} {sql_type}"
        for name, sql_type in additions.items()
        if name not in columns
    ]
    if statements:
        with _ddl_connection(db_engine) as connection:
            for statement in statements:
                connection.execute(text(statement))


def _upgrade_pending_action_table(db_engine: Engine | Connection) -> None:
    """Add the Phase 1E undo snapshot columns to an existing action table."""

    table_name = "pending_actions"
    columns = {column["name"] for column in inspect(db_engine).get_columns(table_name)}
    timestamp_type = (
        "TIMESTAMP WITH TIME ZONE"
        if db_engine.dialect.name == "postgresql"
        else "DATETIME"
    )
    additions = {
        "snapshot_transaction_id": "INTEGER",
        "snapshot_account_id": "INTEGER",
        "snapshot_to_account_id": "INTEGER",
        "snapshot_transaction_type": "VARCHAR(16)",
        "snapshot_amount_satang": "BIGINT",
        "snapshot_category": "VARCHAR(100)",
        "snapshot_description": "VARCHAR(500)",
        "snapshot_occurred_on": "DATE",
        "snapshot_occurred_time": "TIME",
        "snapshot_created_at": timestamp_type,
    }
    statements = [
        f"ALTER TABLE {table_name} ADD COLUMN {name} {sql_type}"
        for name, sql_type in additions.items()
        if name not in columns
    ]
    if statements:
        with _ddl_connection(db_engine) as connection:
            for statement in statements:
                connection.execute(text(statement))


@contextmanager
def session_scope() -> Iterator[Session]:
    """Provide a committing session and roll it back on failure."""

    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
