"""柜台持久化：独立 SQLite（WAL）。保存预演回单、放行代次、幂等回执与审计。"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .jsonio import dumps, loads

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    dataset_version TEXT NOT NULL,
    dataset_fingerprint TEXT NOT NULL,
    selected_edition TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('staged','released','superseded')),
    report TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS live_edition (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    edition TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    key TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    response TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    event INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    action TEXT NOT NULL,
    details TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class CounterStore:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        return db

    def initialize(self):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with self.transaction(write=True, prepare=True) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @contextmanager
    def transaction(self, write=False, prepare=False):
        db = self.connect()
        try:
            if prepare:
                db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    # ---- 预演回单 ----
    def insert_run(self, run):
        with self.transaction(write=True) as db:
            db.execute(
                "INSERT INTO runs(run_id,dataset_version,dataset_fingerprint,"
                "selected_edition,status,report) VALUES (?,?,?,?,?,?)",
                (run["run_id"], run["dataset_version"], run["dataset_fingerprint"],
                 run["selected_edition"], run["status"], dumps(run["report"])),
            )
            self._audit(db, run["run_id"], "rehearse",
                        {"dataset_version": run["dataset_version"],
                         "selected_edition": run["selected_edition"]})

    def get_run(self, run_id):
        with self.transaction() as db:
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                return None
            run = dict(row)
            run["report"] = loads(run["report"])
            return run

    def list_runs(self):
        with self.transaction() as db:
            rows = db.execute("SELECT run_id,dataset_version,selected_edition,status,created "
                              "FROM runs ORDER BY created DESC, rowid DESC").fetchall()
            return [dict(row) for row in rows]

    # ---- 放行 / 当班版 ----
    def release(self, run_id):
        """把某轮回单放行成当班版；重试不重复开版，旧当班版标记 superseded。"""
        with self.transaction(write=True) as db:
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                return None
            live = db.execute("SELECT run_id FROM live_edition WHERE singleton=1").fetchone()
            if live is not None and live["run_id"] == run_id and row["status"] == "released":
                # 幂等：同一回单再次放行，不产生新版、不重复审计。
                return self._run_brief(db, run_id)
            if live is not None:
                db.execute("UPDATE runs SET status='superseded' WHERE run_id=?",
                           (live["run_id"],))
            db.execute("UPDATE runs SET status='released' WHERE run_id=?", (run_id,))
            db.execute(
                "INSERT INTO live_edition(singleton,run_id,edition) VALUES (1,?,?) "
                "ON CONFLICT(singleton) DO UPDATE SET run_id=excluded.run_id, edition=excluded.edition",
                (run_id, row["selected_edition"]),
            )
            self._audit(db, run_id, "release", {"edition": row["selected_edition"]})
            return self._run_brief(db, run_id)

    def live(self):
        """返回当班版 (run_id, edition)；从未放行时回退到在售版 live。"""
        with self.transaction() as db:
            row = db.execute("SELECT * FROM live_edition WHERE singleton=1").fetchone()
            if row is None:
                return None
            return {"run_id": row["run_id"], "edition": row["edition"]}

    # ---- 幂等回执 ----
    def once(self, key, fingerprint, operation):
        with self.transaction(write=True) as db:
            saved = db.execute("SELECT fingerprint,response FROM receipts WHERE key=?",
                               (key,)).fetchone()
            if saved is not None:
                from .errors import CounterConflict
                if saved["fingerprint"] != fingerprint:
                    raise CounterConflict("幂等回执属于不同的请求内容")
                return loads(saved["response"]), True
            result = operation(db)
            db.execute("INSERT INTO receipts(key,fingerprint,response) VALUES (?,?,?)",
                       (key, fingerprint, dumps(result)))
            return result, False

    # ---- 审计 ----
    def audit_trail(self, limit=100):
        with self.transaction() as db:
            rows = db.execute("SELECT * FROM audit ORDER BY event DESC LIMIT ?", (limit,)).fetchall()
            return [{**dict(row), "details": loads(row["details"])} for row in rows]

    @staticmethod
    def _audit(db, run_id, action, details):
        db.execute("INSERT INTO audit(run_id,action,details) VALUES (?,?,?)",
                   (run_id, action, dumps(details)))

    @staticmethod
    def _run_brief(db, run_id):
        row = db.execute("SELECT run_id,dataset_version,selected_edition,status FROM runs "
                         "WHERE run_id=?", (run_id,)).fetchone()
        return dict(row)
