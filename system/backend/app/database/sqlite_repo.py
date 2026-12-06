"""SQLite persistence for historian records, prediction execution logs, alarms, and audit events."""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Iterable, List, Optional


class SqliteRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS historian_points (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tag_id TEXT NOT NULL,
                    ts_ms INTEGER NOT NULL,
                    ts_iso TEXT NOT NULL,
                    value REAL NOT NULL,
                    quality TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_hist_tag_ts ON historian_points(tag_id, ts_ms);

                CREATE TABLE IF NOT EXISTS prediction_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    eval_time TEXT NOT NULL,
                    tag_id TEXT NOT NULL,
                    system_id TEXT NOT NULL,
                    submain_id TEXT NOT NULL,
                    measurement_type TEXT NOT NULL,
                    scenario TEXT NOT NULL,
                    current_value REAL NOT NULL,
                    base_avg_60 REAL NOT NULL,
                    m60 INTEGER NOT NULL,
                    m10 INTEGER NOT NULL,
                    n10 REAL NOT NULL,
                    slope REAL NOT NULL,
                    slope_ols REAL NOT NULL,
                    r2 REAL NOT NULL,
                    ttl_minutes REAL,
                    state TEXT NOT NULL,
                    detector TEXT NOT NULL,
                    risk_score INTEGER NOT NULL,
                    trigger_path TEXT NOT NULL,
                    drift_y INTEGER,
                    drift_x1 INTEGER,
                    drift_x2 REAL,
                    drift_n REAL,
                    drift_level TEXT,
                    drift_quality_status TEXT,
                    drift_zero_denominator INTEGER NOT NULL DEFAULT 0,
                    model_version TEXT NOT NULL DEFAULT 'legacy',
                    integrated_direction TEXT,
                    integrated_limit_value REAL,
                    integrated_minutes REAL,
                    integrated_fitted_at_t REAL,
                    integrated_rmse REAL,
                    integrated_output_path TEXT NOT NULL DEFAULT 'NONE',
                    integrated_reason TEXT,
                    integrated_message TEXT,
                    n_up REAL,
                    n_down REAL,
                    same_direction_n REAL,
                    drift_threshold REAL NOT NULL DEFAULT 2.0,
                    drift_up_level TEXT NOT NULL DEFAULT 'NORMAL',
                    drift_down_level TEXT NOT NULL DEFAULT 'NORMAL'
                );
                CREATE INDEX IF NOT EXISTS idx_pred_result_tag_time ON prediction_results(tag_id, eval_time);

                CREATE TABLE IF NOT EXISTS alarm_logs (
                    alarm_id TEXT PRIMARY KEY,
                    tag_id TEXT NOT NULL,
                    system_id TEXT NOT NULL,
                    submain_id TEXT NOT NULL,
                    alarm_type TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    state TEXT NOT NULL,
                    message TEXT NOT NULL,
                    value REAL NOT NULL,
                    limit_val REAL NOT NULL,
                    unit TEXT NOT NULL,
                    activated_at TEXT NOT NULL,
                    acknowledged_at TEXT,
                    cleared_at TEXT,
                    acknowledged_by TEXT,
                    source TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    detail TEXT
                );
                """
            )
            existing = {row[1] for row in conn.execute("PRAGMA table_info(prediction_results)")}
            migrations = {
                "drift_y": "INTEGER",
                "drift_x1": "INTEGER",
                "drift_x2": "REAL",
                "drift_n": "REAL",
                "drift_level": "TEXT",
                "drift_quality_status": "TEXT",
                "drift_zero_denominator": "INTEGER NOT NULL DEFAULT 0",
                "model_version": "TEXT NOT NULL DEFAULT 'legacy'",
                "integrated_direction": "TEXT",
                "integrated_limit_value": "REAL",
                "integrated_minutes": "REAL",
                "integrated_fitted_at_t": "REAL",
                "integrated_rmse": "REAL",
                "integrated_output_path": "TEXT NOT NULL DEFAULT 'NONE'",
                "integrated_reason": "TEXT",
                "integrated_message": "TEXT",
                "same_direction_n": "REAL",
                "drift_threshold": "REAL NOT NULL DEFAULT 2.0",
                "drift_up_level": "TEXT NOT NULL DEFAULT 'NORMAL'",
                "drift_down_level": "TEXT NOT NULL DEFAULT 'NORMAL'",
                "n_up": "REAL",
                "n_down": "REAL",
            }
            for column, declaration in migrations.items():
                if column not in existing:
                    conn.execute(f"ALTER TABLE prediction_results ADD COLUMN {column} {declaration}")
            conn.execute(
                """DELETE FROM prediction_results WHERE id NOT IN (
                       SELECT MAX(id) FROM prediction_results
                       GROUP BY tag_id, eval_time, model_version
                   )"""
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_pred_result_eval ON prediction_results(tag_id, eval_time, model_version)"
            )

    def insert_historian_batch(self, rows: Iterable[tuple]) -> None:
        data = list(rows)
        if not data:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                "INSERT INTO historian_points (tag_id, ts_ms, ts_iso, value, quality) VALUES (?, ?, ?, ?, ?)",
                data,
            )

    def query_raw_history(self, tag: str, start_ms: int, end_ms: int, limit: int) -> list[dict]:
        with self._lock, self._connect() as conn:
            points = conn.execute(
                """SELECT ts_iso, value, quality FROM historian_points
                   WHERE tag_id = ? AND ts_ms >= ? AND ts_ms <= ?
                   ORDER BY ts_ms DESC, id DESC LIMIT ?""",
                (f"{tag}_Raw1s", start_ms, end_ms, limit),
            ).fetchall()
        return [dict(row) for row in reversed(points)]

    def insert_prediction_batch(self, rows: Iterable[tuple]) -> None:
        data = list(rows)
        if not data:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO prediction_results (
                    eval_time, tag_id, system_id, submain_id, measurement_type, scenario,
                    current_value, base_avg_60, m60, m10, n10, slope, slope_ols, r2,
                    ttl_minutes, state, detector, risk_score, trigger_path,
                    drift_y, drift_x1, drift_x2, drift_n, drift_level, drift_quality_status,
                    drift_zero_denominator, model_version, integrated_direction,
                    integrated_limit_value, integrated_minutes, integrated_fitted_at_t,
                    integrated_rmse, integrated_output_path, integrated_reason,
                    integrated_message, n_up, n_down, same_direction_n, drift_threshold,
                    drift_up_level, drift_down_level
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tag_id, eval_time, model_version) DO UPDATE SET
                    scenario=excluded.scenario,
                    current_value=excluded.current_value,
                    base_avg_60=excluded.base_avg_60,
                    m60=excluded.m60,
                    m10=excluded.m10,
                    n10=excluded.n10,
                    slope=excluded.slope,
                    slope_ols=excluded.slope_ols,
                    r2=excluded.r2,
                    ttl_minutes=excluded.ttl_minutes,
                    state=excluded.state,
                    detector=excluded.detector,
                    risk_score=excluded.risk_score,
                    trigger_path=excluded.trigger_path,
                    drift_y=excluded.drift_y,
                    drift_x1=excluded.drift_x1,
                    drift_x2=excluded.drift_x2,
                    drift_n=excluded.drift_n,
                    drift_level=excluded.drift_level,
                    drift_quality_status=excluded.drift_quality_status,
                    drift_zero_denominator=excluded.drift_zero_denominator,
                    integrated_direction=excluded.integrated_direction,
                    integrated_limit_value=excluded.integrated_limit_value,
                    integrated_minutes=excluded.integrated_minutes,
                    integrated_fitted_at_t=excluded.integrated_fitted_at_t,
                    integrated_rmse=excluded.integrated_rmse,
                    integrated_output_path=excluded.integrated_output_path,
                    integrated_reason=excluded.integrated_reason,
                    integrated_message=excluded.integrated_message,
                    n_up=excluded.n_up,
                    n_down=excluded.n_down,
                    same_direction_n=excluded.same_direction_n,
                    drift_threshold=excluded.drift_threshold,
                    drift_up_level=excluded.drift_up_level,
                    drift_down_level=excluded.drift_down_level
                """,
                data,
            )

    def upsert_alarms(self, rows: Iterable[tuple]) -> None:
        data = list(rows)
        if not data:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO alarm_logs (
                    alarm_id, tag_id, system_id, submain_id, alarm_type, priority, state,
                    message, value, limit_val, unit, activated_at, acknowledged_at, cleared_at,
                    acknowledged_by, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(alarm_id) DO UPDATE SET
                    state=excluded.state,
                    value=excluded.value,
                    limit_val=excluded.limit_val,
                    message=excluded.message,
                    priority=excluded.priority,
                    acknowledged_at=excluded.acknowledged_at,
                    cleared_at=excluded.cleared_at,
                    acknowledged_by=excluded.acknowledged_by
                """,
                data,
            )

    def append_audit(self, ts: str, actor: str, action: str, target: str, detail: Optional[str] = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO audit_log (ts, actor, action, target, detail) VALUES (?, ?, ?, ?, ?)",
                (ts, actor, action, target, detail),
            )

    def query_prediction_logs(
        self,
        tag_id: Optional[str] = None,
        state: Optional[str] = None,
        limit: int = 500,
    ) -> List[dict]:
        clauses = []
        params: list = []
        if tag_id:
            clauses.append("tag_id = ?")
            params.append(tag_id)
        if state:
            clauses.append("state = ?")
            params.append(state)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM prediction_results {where} ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def count_prediction_logs(self) -> dict:
        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM prediction_results").fetchone()[0]
            unique_tags = conn.execute("SELECT COUNT(DISTINCT tag_id) FROM prediction_results").fetchone()[0]
            non_normal = conn.execute(
                "SELECT COUNT(*) FROM prediction_results WHERE state IN ('TREND_WARNING','LIMIT_REACHED')"
            ).fetchone()[0]
            drift_hi = conn.execute("SELECT COUNT(*) FROM prediction_results WHERE drift_level = 'HI'").fetchone()[0]
            drift_hihi = conn.execute("SELECT COUNT(*) FROM prediction_results WHERE drift_level = 'HIHI'").fetchone()[0]
            return {"totalRows": total, "uniqueTags": unique_tags, "nonNormalRows": non_normal,
                    "driftHiRows": drift_hi, "driftHiHiRows": drift_hihi}

    def clear_runtime_tables(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                DELETE FROM historian_points;
                DELETE FROM prediction_results;
                DELETE FROM alarm_logs;
                """
            )

