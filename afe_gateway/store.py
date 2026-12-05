"""SQLite append-only intake store for local/staging demonstrations.

SQLite triggers protect the normal application path. This is not a WORM store,
not a substitute for OLA's PostgreSQL evidence chain, and not production storage.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any


@dataclass(frozen=True)
class StoredEvent:
    tenant_id: str
    event_id: str
    idempotency_key_sha256: str
    event_type: str
    occurred_at: str
    producer_system: str
    producer_component: str
    source_commit: str
    content_sha256: str
    event_json: str
    received_at: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "event_id": self.event_id,
            "idempotency_key_sha256": self.idempotency_key_sha256,
            "event_type": self.event_type,
            "occurred_at": self.occurred_at,
            "producer": {
                "system": self.producer_system,
                "component": self.producer_component,
                "source_commit": self.source_commit,
            },
            "content_sha256": self.content_sha256,
            "event": json.loads(self.event_json),
            "received_at": self.received_at,
        }


class EventStore:
    def __init__(self, database_path: str | os.PathLike[str]):
        self.path = Path(database_path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._initialize()
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            # Some filesystems (for example a test tmpfs) do not support chmod.
            pass

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = FULL")
        journal_mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).casefold()
        synchronous = conn.execute("PRAGMA synchronous").fetchone()[0]
        if journal_mode != "wal" or synchronous != 2:
            conn.close()
            raise RuntimeError("SQLite WAL/FULL durability settings are no longer active")
        return conn

    def _initialize(self) -> None:
        conn = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        try:
            user_version = conn.execute("PRAGMA user_version").fetchone()[0]
            existing_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'afe_events'"
            ).fetchone()
            if user_version not in {0, 1}:
                raise RuntimeError(f"unsupported AFE event store schema version: {user_version}")
            if user_version == 0 and existing_table:
                raise RuntimeError("unversioned AFE event store requires an explicit migration")
            journal_mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if str(journal_mode).casefold() != "wal":
                raise RuntimeError("SQLite WAL mode is required for the event intake store")
            conn.execute("PRAGMA synchronous = FULL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS afe_events (
                    tenant_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    idempotency_key_sha256 TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    producer_system TEXT NOT NULL,
                    producer_component TEXT NOT NULL,
                    source_commit TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    event_json TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, event_id),
                    UNIQUE (tenant_id, idempotency_key_sha256)
                );
                CREATE TRIGGER IF NOT EXISTS afe_events_no_update
                BEFORE UPDATE ON afe_events
                BEGIN
                    SELECT RAISE(ABORT, 'AFE event records are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS afe_events_no_delete
                BEFORE DELETE ON afe_events
                BEGIN
                    SELECT RAISE(ABORT, 'AFE event records are append-only');
                END;
                """
            )
            if user_version == 0:
                conn.execute("PRAGMA user_version = 1")
            required_columns = {
                "tenant_id", "event_id", "idempotency_key_sha256", "event_type",
                "occurred_at", "producer_system", "producer_component", "source_commit",
                "content_sha256", "event_json", "received_at",
            }
            actual_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(afe_events)").fetchall()
            }
            if actual_columns != required_columns:
                raise RuntimeError("AFE event store schema is incompatible; refusing implicit migration")
            unique_column_sets: set[tuple[str, ...]] = set()
            for index in conn.execute("PRAGMA index_list(afe_events)").fetchall():
                if index[2]:
                    quoted_index = '"' + str(index[1]).replace('"', '""') + '"'
                    columns = tuple(
                        row[2] for row in conn.execute(f"PRAGMA index_info({quoted_index})").fetchall()
                    )
                    unique_column_sets.add(columns)
            if unique_column_sets != {
                ("tenant_id", "event_id"),
                ("tenant_id", "idempotency_key_sha256"),
            }:
                raise RuntimeError("AFE event store tenant-scoped uniqueness constraints are missing")
            triggers = {
                row[0]: " ".join((row[1] or "").casefold().split())
                for row in conn.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'afe_events'"
                ).fetchall()
            }
            update_trigger = triggers.get("afe_events_no_update", "")
            delete_trigger = triggers.get("afe_events_no_delete", "")
            if (
                "before update on afe_events" not in update_trigger
                or "raise(abort, 'afe event records are append-only')" not in update_trigger
                or "before delete on afe_events" not in delete_trigger
                or "raise(abort, 'afe event records are append-only')" not in delete_trigger
            ):
                raise RuntimeError("AFE event store append-only trigger definitions are invalid")
        finally:
            conn.close()

    def append(self, *, tenant_id: str, event: dict[str, Any], idempotency_key: str) -> tuple[StoredEvent, bool]:
        canonical_json = json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        content_hash = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
        idempotency_hash = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        received_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT * FROM afe_events WHERE tenant_id = ? AND idempotency_key_sha256 = ?",
                (tenant_id, idempotency_hash),
            ).fetchone()
            if existing is not None:
                if existing["content_sha256"] != content_hash:
                    conn.rollback()
                    raise ValueError("idempotency key was already used with a different event body")
                conn.commit()
                return self._row_to_event(existing), True

            by_event_id = conn.execute(
                "SELECT * FROM afe_events WHERE tenant_id = ? AND event_id = ?",
                (tenant_id, event["event_id"]),
            ).fetchone()
            if by_event_id is not None:
                conn.rollback()
                raise ValueError("event_id already exists with a different idempotency key")

            conn.execute(
                """
                INSERT INTO afe_events (
                    tenant_id, event_id, idempotency_key_sha256, event_type, occurred_at,
                    producer_system, producer_component, source_commit,
                    content_sha256, event_json, received_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tenant_id,
                    event["event_id"],
                    idempotency_hash,
                    event["event_type"],
                    event["occurred_at"],
                    event["producer"]["system"],
                    event["producer"]["component"],
                    event["producer"]["source_commit"],
                    content_hash,
                    canonical_json,
                    received_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM afe_events WHERE tenant_id = ? AND event_id = ?",
                (tenant_id, event["event_id"]),
            ).fetchone()
            conn.commit()
            return self._row_to_event(row), False

    def get(self, tenant_id: str, event_id: str) -> StoredEvent:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM afe_events WHERE tenant_id = ? AND event_id = ?",
                (tenant_id, event_id),
            ).fetchone()
        if row is None:
            raise KeyError(event_id)
        return self._row_to_event(row)

    def health_check(self) -> bool:
        with closing(self._connect()) as conn:
            return conn.execute("SELECT 1").fetchone()[0] == 1

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> StoredEvent:
        return StoredEvent(
            tenant_id=row["tenant_id"],
            event_id=row["event_id"],
            idempotency_key_sha256=row["idempotency_key_sha256"],
            event_type=row["event_type"],
            occurred_at=row["occurred_at"],
            producer_system=row["producer_system"],
            producer_component=row["producer_component"],
            source_commit=row["source_commit"],
            content_sha256=row["content_sha256"],
            event_json=row["event_json"],
            received_at=row["received_at"],
        )
