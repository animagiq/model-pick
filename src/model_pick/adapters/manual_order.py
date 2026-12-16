"""SQLite persistence for manually dragged free-loop member order."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from model_pick.domain.models import ManualOrderState


class ManualOrderStore:
    """Persist and load manual order lock state for a target group in SQLite."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=10.0)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS manual_order_state (
                group_id TEXT PRIMARY KEY,
                locked INTEGER NOT NULL,
                ordered_members_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        return conn

    def load(self, group_id: str) -> ManualOrderState:
        if not self._db_path.exists():
            return ManualOrderState()
        with closing(self._connect()) as conn:
            with conn:
                row = conn.execute(
                    "SELECT locked, ordered_members_json, updated_at FROM manual_order_state WHERE group_id = ?",
                    (group_id,),
                ).fetchone()
        if not row:
            return ManualOrderState()
        locked, members_json, updated_at = row
        raw_members = json.loads(members_json)
        members = tuple(str(m) for m in raw_members) if isinstance(raw_members, list) else ()
        return ManualOrderState(
            locked=bool(locked),
            ordered_members=members,
            updated_at=str(updated_at) if updated_at else None,
        )

    def save(self, group_id: str, state: ManualOrderState, updated_at: str) -> ManualOrderState:
        ts = state.updated_at or updated_at
        payload = json.dumps(list(state.ordered_members), ensure_ascii=False)
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO manual_order_state (group_id, locked, ordered_members_json, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(group_id) DO UPDATE SET
                        locked = excluded.locked,
                        ordered_members_json = excluded.ordered_members_json,
                        updated_at = excluded.updated_at
                    """,
                    (group_id, 1 if state.locked else 0, payload, ts),
                )
        return ManualOrderState(
            locked=state.locked,
            ordered_members=state.ordered_members,
            updated_at=ts,
        )

    def unlock(self, group_id: str, updated_at: str) -> ManualOrderState:
        return self.save(
            group_id,
            ManualOrderState(locked=False, ordered_members=(), updated_at=updated_at),
            updated_at=updated_at,
        )
