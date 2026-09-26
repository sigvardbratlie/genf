"""Lokal SQLite-database for alt som ikke finnes i buk.cash:
kjønn/eksludering per bruker, under-jobber på lørdager, skiftplaner og skiftkø.
"""
from __future__ import annotations

import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd

DEFAULT_PATH = Path(os.environ.get("JOBBFORDELING_DB", Path(__file__).resolve().parent / "data" / "jobbfordeling.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS user_meta (
    user_id  TEXT PRIMARY KEY,
    gender   TEXT,
    excluded INTEGER NOT NULL DEFAULT 0,
    note     TEXT
);
CREATE TABLE IF NOT EXISTS saturday (
    work_request_id TEXT PRIMARY KEY,
    title           TEXT,
    date            TEXT
);
CREATE TABLE IF NOT EXISTS sub_job (
    id              TEXT PRIMARY KEY,
    work_request_id TEXT NOT NULL,
    name            TEXT NOT NULL,
    n_genf          INTEGER NOT NULL DEFAULT 0,
    n_hjelpementor  INTEGER NOT NULL DEFAULT 0,
    n_mentor        INTEGER NOT NULL DEFAULT 0,
    gender_pref     TEXT NOT NULL DEFAULT 'likegyldig',
    sort            INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sub_job_assignment (
    work_request_id TEXT NOT NULL,
    user_id         TEXT NOT NULL,
    sub_job_id      TEXT,
    PRIMARY KEY (work_request_id, user_id)
);
CREATE TABLE IF NOT EXISTS shift_plan (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    locked     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS shift (
    id             TEXT PRIMARY KEY,
    plan_id        TEXT NOT NULL REFERENCES shift_plan(id) ON DELETE CASCADE,
    date           TEXT NOT NULL,
    name           TEXT NOT NULL,
    time           TEXT,
    n_genf         INTEGER NOT NULL DEFAULT 0,
    n_hjelpementor INTEGER NOT NULL DEFAULT 0,
    n_mentor       INTEGER NOT NULL DEFAULT 0,
    gender_pref    TEXT NOT NULL DEFAULT 'likegyldig'
);
CREATE TABLE IF NOT EXISTS shift_assignment (
    shift_id TEXT NOT NULL REFERENCES shift(id) ON DELETE CASCADE,
    user_id  TEXT NOT NULL,
    PRIMARY KEY (shift_id, user_id)
);
CREATE TABLE IF NOT EXISTS plan_unavailable (
    plan_id TEXT NOT NULL REFERENCES shift_plan(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    PRIMARY KEY (plan_id, user_id)
);
-- base_count justerer køplassen: effektivt antall = låste skift + base_count
CREATE TABLE IF NOT EXISTS queue_member (
    user_id    TEXT PRIMARY KEY,
    base_count INTEGER NOT NULL DEFAULT 0
);
"""

JOB_COLUMNS = ["id", "name", "n_genf", "n_hjelpementor", "n_mentor", "gender_pref"]
SHIFT_COLUMNS = ["id", "date", "name", "time", "n_genf", "n_hjelpementor", "n_mentor", "gender_pref"]


def new_id() -> str:
    return uuid.uuid4().hex


class Database:
    def __init__(self, path: Path | str = DEFAULT_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def _df(self, sql: str, params: tuple = ()) -> pd.DataFrame:
        with self._conn() as con:
            return pd.read_sql_query(sql, con, params=params)

    # ---------- brukere ----------
    def get_user_meta(self) -> pd.DataFrame:
        return self._df("SELECT user_id, gender, excluded, note FROM user_meta")

    def upsert_user_meta(self, rows: list[dict]) -> None:
        with self._conn() as con:
            con.executemany(
                """INSERT INTO user_meta (user_id, gender, excluded, note)
                   VALUES (:user_id, :gender, :excluded, :note)
                   ON CONFLICT(user_id) DO UPDATE SET
                     gender = excluded.gender, excluded = excluded.excluded, note = excluded.note""",
                rows,
            )

    # ---------- lørdag ----------
    def get_sub_jobs(self, work_request_id: str) -> pd.DataFrame:
        return self._df(
            f"SELECT {', '.join(JOB_COLUMNS)} FROM sub_job WHERE work_request_id = ? ORDER BY sort",
            (work_request_id,),
        )

    def save_sub_jobs(self, work_request_id: str, title: str, date: str, jobs: list[dict]) -> None:
        with self._conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO saturday (work_request_id, title, date) VALUES (?, ?, ?)",
                (work_request_id, title, date),
            )
            con.execute("DELETE FROM sub_job WHERE work_request_id = ?", (work_request_id,))
            con.executemany(
                """INSERT INTO sub_job (id, work_request_id, name, n_genf, n_hjelpementor, n_mentor, gender_pref, sort)
                   VALUES (:id, :work_request_id, :name, :n_genf, :n_hjelpementor, :n_mentor, :gender_pref, :sort)""",
                [{**job, "work_request_id": work_request_id, "sort": i} for i, job in enumerate(jobs)],
            )
            # Plasseringer på jobber som er slettet blir "ikke fordelt"
            con.execute(
                """UPDATE sub_job_assignment SET sub_job_id = NULL
                   WHERE work_request_id = ? AND sub_job_id NOT IN (SELECT id FROM sub_job WHERE work_request_id = ?)""",
                (work_request_id, work_request_id),
            )

    def saturdays_with_jobs(self, exclude: str | None = None) -> pd.DataFrame:
        return self._df(
            """SELECT s.work_request_id, s.title, s.date FROM saturday s
               WHERE EXISTS (SELECT 1 FROM sub_job j WHERE j.work_request_id = s.work_request_id)
                 AND s.work_request_id != ?
               ORDER BY s.date DESC""",
            (exclude or "",),
        )

    def get_saturday_assignments(self, work_request_id: str) -> dict[str, str | None]:
        with self._conn() as con:
            rows = con.execute(
                "SELECT user_id, sub_job_id FROM sub_job_assignment WHERE work_request_id = ?",
                (work_request_id,),
            ).fetchall()
        return {r["user_id"]: r["sub_job_id"] for r in rows}

    def save_saturday_assignments(self, work_request_id: str, mapping: dict[str, str | None]) -> None:
        with self._conn() as con:
            con.execute("DELETE FROM sub_job_assignment WHERE work_request_id = ?", (work_request_id,))
            con.executemany(
                "INSERT INTO sub_job_assignment (work_request_id, user_id, sub_job_id) VALUES (?, ?, ?)",
                [(work_request_id, uid, job) for uid, job in mapping.items()],
            )

    # ---------- skiftplaner ----------
    def list_plans(self) -> pd.DataFrame:
        return self._df(
            """SELECT p.id, p.name, p.locked, MIN(s.date) AS first_date, MAX(s.date) AS last_date
               FROM shift_plan p LEFT JOIN shift s ON s.plan_id = p.id
               GROUP BY p.id ORDER BY p.created_at DESC"""
        )

    def create_plan(self, name: str) -> str:
        plan_id = new_id()
        with self._conn() as con:
            con.execute(
                "INSERT INTO shift_plan (id, name, created_at) VALUES (?, ?, ?)",
                (plan_id, name, datetime.now().isoformat(timespec="seconds")),
            )
        return plan_id

    def delete_plan(self, plan_id: str) -> None:
        with self._conn() as con:
            con.execute("DELETE FROM shift_plan WHERE id = ?", (plan_id,))

    def set_plan_locked(self, plan_id: str, locked: bool) -> None:
        with self._conn() as con:
            con.execute("UPDATE shift_plan SET locked = ? WHERE id = ?", (int(locked), plan_id))

    def get_shifts(self, plan_id: str) -> pd.DataFrame:
        return self._df(
            f"SELECT {', '.join(SHIFT_COLUMNS)} FROM shift WHERE plan_id = ? ORDER BY date, time, name",
            (plan_id,),
        )

    def save_shifts(self, plan_id: str, shifts: list[dict]) -> None:
        with self._conn() as con:
            keep = [s["id"] for s in shifts]
            con.execute(
                f"DELETE FROM shift WHERE plan_id = ? AND id NOT IN ({','.join('?' * len(keep))})",
                (plan_id, *keep),
            )
            con.executemany(
                """INSERT INTO shift (id, plan_id, date, name, time, n_genf, n_hjelpementor, n_mentor, gender_pref)
                   VALUES (:id, :plan_id, :date, :name, :time, :n_genf, :n_hjelpementor, :n_mentor, :gender_pref)
                   ON CONFLICT(id) DO UPDATE SET date = excluded.date, name = excluded.name, time = excluded.time,
                     n_genf = excluded.n_genf, n_hjelpementor = excluded.n_hjelpementor,
                     n_mentor = excluded.n_mentor, gender_pref = excluded.gender_pref""",
                [{**s, "plan_id": plan_id} for s in shifts],
            )

    def get_shift_assignments(self, plan_id: str) -> pd.DataFrame:
        return self._df(
            """SELECT a.shift_id, a.user_id FROM shift_assignment a
               JOIN shift s ON s.id = a.shift_id WHERE s.plan_id = ?""",
            (plan_id,),
        )

    def save_shift_assignments(self, plan_id: str, pairs: list[tuple[str, str]]) -> None:
        with self._conn() as con:
            con.execute(
                "DELETE FROM shift_assignment WHERE shift_id IN (SELECT id FROM shift WHERE plan_id = ?)",
                (plan_id,),
            )
            con.executemany(
                "INSERT OR IGNORE INTO shift_assignment (shift_id, user_id) VALUES (?, ?)", pairs
            )

    def get_unavailable(self, plan_id: str) -> list[str]:
        with self._conn() as con:
            rows = con.execute("SELECT user_id FROM plan_unavailable WHERE plan_id = ?", (plan_id,)).fetchall()
        return [r["user_id"] for r in rows]

    def set_unavailable(self, plan_id: str, user_ids: list[str]) -> None:
        with self._conn() as con:
            con.execute("DELETE FROM plan_unavailable WHERE plan_id = ?", (plan_id,))
            con.executemany(
                "INSERT INTO plan_unavailable (plan_id, user_id) VALUES (?, ?)", [(plan_id, u) for u in user_ids]
            )

    # ---------- kø ----------
    def locked_shift_stats(self) -> dict[str, tuple[int, str]]:
        """user_id -> (antall skift i låste planer, siste skiftdato)."""
        with self._conn() as con:
            rows = con.execute(
                """SELECT a.user_id, COUNT(*) AS n, MAX(s.date) AS last_date
                   FROM shift_assignment a
                   JOIN shift s ON s.id = a.shift_id
                   JOIN shift_plan p ON p.id = s.plan_id
                   WHERE p.locked = 1 GROUP BY a.user_id"""
            ).fetchall()
        return {r["user_id"]: (r["n"], r["last_date"]) for r in rows}

    def get_queue_bases(self) -> dict[str, int]:
        with self._conn() as con:
            rows = con.execute("SELECT user_id, base_count FROM queue_member").fetchall()
        return {r["user_id"]: r["base_count"] for r in rows}

    def set_queue_bases(self, bases: dict[str, int]) -> None:
        with self._conn() as con:
            con.executemany(
                """INSERT INTO queue_member (user_id, base_count) VALUES (?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET base_count = excluded.base_count""",
                list(bases.items()),
            )
