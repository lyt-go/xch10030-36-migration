"""标准效期迁移的持久化仓库：与主库存同一个 sqlite 文件，独立关系表。

主库存 ``modules`` 表按模块存 JSON 文档；迁移域有版本时间线、迁移单、回执、
入库请求、废止材料、事件台账和补训任务，使用独立关系表，便于按版本/单号
精确查回，且回滚只改迁移单读路径与追加事件，绝不删除或改写证据。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from app.migration import scenario as canon
from app.store import store

JSON_COLUMNS = {
    "std_version": ["clauses"],
    "migration_order": ["switch_policy"],
    "training_receipt": [
        "basis_snapshot", "effectiveness_snapshot", "applicable_clauses",
        "judgment", "original_submission",
    ],
    "score_ingestion": ["payload"],
    "repeal_material": ["original_submission"],
    "migration_event": ["detail"],
}

TABLES = [
    """CREATE TABLE IF NOT EXISTS std_version (
        id INTEGER PRIMARY KEY,
        version_code TEXT UNIQUE NOT NULL,
        family_code TEXT NOT NULL,
        name TEXT NOT NULL,
        version_label TEXT DEFAULT '',
        publisher TEXT DEFAULT '',
        publish_date TEXT,
        museum_notice_date TEXT,
        effective_date TEXT,
        repeal_date TEXT,
        replaces TEXT DEFAULT '',
        clauses_json TEXT NOT NULL DEFAULT '[]'
    )""",
    """CREATE TABLE IF NOT EXISTS migration_order (
        id INTEGER PRIMARY KEY,
        order_no TEXT UNIQUE NOT NULL,
        title TEXT DEFAULT '',
        family_code TEXT DEFAULT '',
        old_version_code TEXT DEFAULT '',
        new_version_code TEXT DEFAULT '',
        status TEXT DEFAULT '草稿',
        read_path TEXT DEFAULT 'legacy',
        switch_policy_json TEXT DEFAULT '{}',
        created_at TEXT,
        updated_at TEXT,
        created_by TEXT DEFAULT '',
        note TEXT DEFAULT ''
    )""",
    """CREATE TABLE IF NOT EXISTS training_receipt (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        receipt_no TEXT UNIQUE NOT NULL,
        training_id INTEGER,
        session_title TEXT DEFAULT '',
        team TEXT DEFAULT '',
        assessed_on TEXT,
        submitted_at TEXT,
        received_at TEXT,
        issued_at TEXT,
        score TEXT DEFAULT '',
        result TEXT DEFAULT '',
        order_no TEXT DEFAULT '',
        adopted_version_code TEXT DEFAULT '',
        read_path_at_issue TEXT DEFAULT '',
        basis_snapshot_json TEXT DEFAULT '{}',
        effectiveness_snapshot_json TEXT DEFAULT '{}',
        applicable_clauses_json TEXT DEFAULT '[]',
        judgment_json TEXT DEFAULT '{}',
        original_submission_json TEXT DEFAULT '{}',
        status TEXT DEFAULT '有效',
        created_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS score_ingestion (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_no TEXT UNIQUE NOT NULL,
        order_no TEXT DEFAULT '',
        training_id INTEGER,
        team TEXT DEFAULT '',
        assessed_on TEXT,
        submitted_at TEXT,
        received_at TEXT,
        score TEXT DEFAULT '',
        result TEXT DEFAULT '',
        payload_json TEXT DEFAULT '{}',
        resolved_version_code TEXT DEFAULT '',
        rollback_triggered INTEGER DEFAULT 0,
        receipt_no TEXT DEFAULT '',
        ingested_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS repeal_material (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        material_no TEXT UNIQUE NOT NULL,
        order_no TEXT DEFAULT '',
        version_code TEXT DEFAULT '',
        title TEXT DEFAULT '',
        submitted_at TEXT,
        submitter TEXT DEFAULT '',
        evidence_ref TEXT DEFAULT '',
        confirm_status TEXT DEFAULT '待确认',
        confirmer TEXT DEFAULT '',
        confirmed_at TEXT,
        confirm_note TEXT DEFAULT '',
        original_submission_json TEXT DEFAULT '{}',
        created_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS migration_event (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_no TEXT UNIQUE,
        order_no TEXT DEFAULT '',
        type TEXT NOT NULL,
        at TEXT,
        actor TEXT DEFAULT '',
        from_path TEXT DEFAULT '',
        to_path TEXT DEFAULT '',
        reason TEXT DEFAULT '',
        ref_type TEXT DEFAULT '',
        ref_no TEXT DEFAULT '',
        detail_json TEXT DEFAULT '{}',
        created_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS retrain_task (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_no TEXT UNIQUE,
        training_id INTEGER,
        order_no TEXT DEFAULT '',
        receipt_no TEXT DEFAULT '',
        version_code TEXT DEFAULT '',
        clause TEXT DEFAULT '',
        reason TEXT DEFAULT '',
        status TEXT DEFAULT '待补训',
        created_at TEXT
    )""",
]


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _columns(table: str) -> list[str]:
    return {
        "std_version": ["id", "version_code", "family_code", "name", "version_label",
                        "publisher", "publish_date", "museum_notice_date", "effective_date",
                        "repeal_date", "replaces", "clauses_json"],
        "migration_order": ["id", "order_no", "title", "family_code", "old_version_code",
                            "new_version_code", "status", "read_path", "switch_policy_json",
                            "created_at", "updated_at", "created_by", "note"],
        "training_receipt": ["id", "receipt_no", "training_id", "session_title", "team",
                             "assessed_on", "submitted_at", "received_at", "issued_at",
                             "score", "result", "order_no", "adopted_version_code",
                             "read_path_at_issue", "basis_snapshot_json",
                             "effectiveness_snapshot_json", "applicable_clauses_json",
                             "judgment_json", "original_submission_json", "status",
                             "created_at"],
        "score_ingestion": ["id", "request_no", "order_no", "training_id", "team",
                            "assessed_on", "submitted_at", "received_at", "score", "result",
                            "payload_json", "resolved_version_code", "rollback_triggered",
                            "receipt_no", "ingested_at"],
        "repeal_material": ["id", "material_no", "order_no", "version_code", "title",
                            "submitted_at", "submitter", "evidence_ref", "confirm_status",
                            "confirmer", "confirmed_at", "confirm_note",
                            "original_submission_json", "created_at"],
        "migration_event": ["id", "event_no", "order_no", "type", "at", "actor",
                            "from_path", "to_path", "reason", "ref_type", "ref_no",
                            "detail_json", "created_at"],
        "retrain_task": ["id", "task_no", "training_id", "order_no", "receipt_no",
                         "version_code", "clause", "reason", "status", "created_at"],
    }[table]


class MigrationRepository:
    def __init__(self) -> None:
        self.db_path = store.path
        self._init_schema()
        self.seed_canonical_if_empty()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.connect() as conn:
            for stmt in TABLES:
                conn.execute(stmt)

    # ── 通用读写 ───────────────────────────────────────────────────
    def fetch_all(self, table: str, where: str = "", params: tuple[Any, ...] = (),
                  order_by: str = "id") -> list[dict[str, Any]]:
        sql = f"SELECT * FROM {table}"
        if where:
            sql += f" WHERE {where}"
        sql += f" ORDER BY {order_by}"
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._decode(table, row) for row in rows]

    def fetch_one(self, table: str, where: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(f"SELECT * FROM {table} WHERE {where} LIMIT 1", params).fetchone()
        return self._decode(table, row) if row is not None else None

    @staticmethod
    def _json_value(value: Any) -> str:
        if isinstance(value, str):
            return value
        return json.dumps(value if value is not None else {}, ensure_ascii=False)

    def insert(self, table: str, data: dict[str, Any], conn: sqlite3.Connection | None = None) -> int:
        """插入一行；dict 中以 ``*_json`` 结尾或在 JSON_COLUMNS 中的字段自动序列化。"""
        cols: list[str] = []
        vals: list[Any] = []
        json_cols = set(JSON_COLUMNS.get(table, []))
        for key, value in data.items():
            col = key if key in _columns(table) else None
            if col is None:
                # 允许传入领域字段名（如 clauses / switch_policy），映射到 *_json 列
                if key in json_cols:
                    col = f"{key}_json" if key != "clauses" or table != "std_version" else "clauses_json"
                    if col not in _columns(table):
                        col = f"{key}_json"
                if col is None or col not in _columns(table):
                    continue
            if key in json_cols and not key.endswith("_json"):
                value = self._json_value(value)
            elif col.endswith("_json") and isinstance(value, (dict, list)):
                value = self._json_value(value)
            cols.append(col)
            vals.append(value)
        sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
        if conn is not None:
            cur = conn.execute(sql, vals)
            return int(cur.lastrowid)
        with self.connect() as c:
            cur = c.execute(sql, vals)
            c.commit()
            return int(cur.lastrowid)

    def update(self, table: str, row_id: int, data: dict[str, Any],
               conn: sqlite3.Connection | None = None) -> None:
        sets: list[str] = []
        vals: list[Any] = []
        json_cols = set(JSON_COLUMNS.get(table, []))
        for key, value in data.items():
            col = key if key in _columns(table) else None
            if col is None and key in json_cols:
                col = f"{key}_json" if f"{key}_json" in _columns(table) else key
            if col is None or col not in _columns(table):
                continue
            if key in json_cols and not key.endswith("_json"):
                value = self._json_value(value)
            elif col.endswith("_json") and isinstance(value, (dict, list)):
                value = self._json_value(value)
            sets.append(f"{col}=?")
            vals.append(value)
        if not sets:
            return
        vals.append(row_id)
        sql = f"UPDATE {table} SET {', '.join(sets)} WHERE id=?"
        if conn is not None:
            conn.execute(sql, vals)
        else:
            with self.connect() as c:
                c.execute(sql, vals)
                c.commit()

    def count(self, table: str) -> int:
        with self.connect() as conn:
            return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    def delete_all(self, table: str) -> None:
        with self.connect() as conn:
            conn.execute(f"DELETE FROM {table}")
            conn.commit()

    @staticmethod
    def _decode(table: str, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for col in JSON_COLUMNS.get(table, []):
            json_col = "clauses_json" if table == "std_version" and col == "clauses" else f"{col}_json"
            raw = data.pop(json_col, None)
            if raw is None:
                data[col] = [] if col in ("clauses", "applicable_clauses") else {}
            else:
                try:
                    data[col] = json.loads(raw)
                except (TypeError, ValueError):
                    data[col] = [] if col in ("clauses", "applicable_clauses") else {}
        if "rollback_triggered" in data:
            data["rollback_triggered"] = bool(data["rollback_triggered"])
        return data

    # ── canonical 场景种子 ─────────────────────────────────────────
    def seed_canonical_if_empty(self) -> None:
        if self.count("migration_order") > 0:
            return
        self.seed_canonical()

    def seed_canonical(self) -> None:
        """清空迁移域表并写入题目场景的完整 canonical 数据（幂等重置用）。"""
        for table in ["retrain_task", "migration_event", "repeal_material",
                      "score_ingestion", "training_receipt", "migration_order",
                      "std_version"]:
            self.delete_all(table)
        with self.connect() as conn:
            for v in canon.VERSIONS:
                self.insert("std_version", v, conn=conn)
            for o in canon.ORDERS:
                self.insert("migration_order", o, conn=conn)
            for r in canon.RECEIPTS:
                self.insert("training_receipt", r, conn=conn)
            for g in canon.INGESTIONS:
                self.insert("score_ingestion", g, conn=conn)
            for m in canon.REPEAL_MATERIALS:
                self.insert("repeal_material", m, conn=conn)
            for e in canon.EVENTS:
                self.insert("migration_event", e, conn=conn)
            for t in canon.RETRAINS:
                self.insert("retrain_task", t, conn=conn)
            conn.commit()


repository = MigrationRepository()
