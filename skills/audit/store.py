"""Store completed assessments and append-only audit records in SQLite."""

import hashlib
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4


class ConflictError(Exception):
    """An assessment conflicts with an active or completed run (HTTP 409)."""


class StorageError(Exception):
    """The requested operation could not be persisted safely (HTTP 503)."""


# The upstream task budget is 15 seconds per layer. A lease bounds the impact
# of a process crash without holding a database transaction during inference.
_LEASE_SECONDS = 120
_ZONE = timezone(timedelta(hours=8))
_KEYS = ("event_id", "run_id", "snapshot_at")
_RELEASE = (
    "UPDATE runs SET owner=NULL, expires_at=NULL WHERE run_id=? AND owner=? AND request_hash=?"
)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    snapshot_at TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    owner TEXT,
    expires_at REAL,
    result TEXT,
    draft_version INTEGER,
    attempt_id INTEGER NOT NULL DEFAULT 0,
    UNIQUE (event_id, draft_version)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_run ON runs(event_id)
    WHERE owner IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS event_history ON runs(event_id, snapshot_at)
    WHERE result IS NOT NULL;
CREATE TABLE IF NOT EXISTS audit_records (
    seq INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    content TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_order ON audit_records(run_id, seq);
"""
_PRIVATE = re.compile(
    r"authorization|api[_-]?key|token|password|secret|cookie|headers?|private[_-]?key"
    r"|prompt|reasoning|chain[_-]?of[_-]?thought|messages|thoughts?|thinking|^system$",
    re.IGNORECASE,
)
# Uppercase SK-... is a valid event or evidence ID in the simulation contract.
_INLINE_SECRET = re.compile(
    r"\bbearer\s+\S+|\b(?-i:sk-)[\w-]+|(?:api[_-]?key|password|token|secret)\s*[:=]\s*\S+",
    re.IGNORECASE,
)


def _redact(value):
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if _PRIVATE.search(key) else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _INLINE_SECRET.sub("[REDACTED]", value)
    return value


def _dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _fingerprint(request):
    # A digest suffices for idempotency. Keep raw input out of the runs table.
    return hashlib.sha256(_dump(request).encode()).hexdigest()


class AuditStore:
    """One connection per store. Never hold a transaction while agents run."""

    def __init__(self, path: str | Path):
        self._lock = RLock()
        self._owner = uuid4().hex
        self._pending_aborts: set[tuple[str, str, str]] = set()
        self._closed = False
        try:
            if str(path) != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(
                path, isolation_level=None, check_same_thread=False, timeout=2
            )
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.executescript(_SCHEMA)
            # Serialize the one-time upgrade across processes. Existing audit
            # entries lack attempt IDs and must not be grouped into a retry.
            with self._db:
                self._db.execute("BEGIN IMMEDIATE")
                columns = {row["name"] for row in self._db.execute("PRAGMA table_info(runs)")}
                if "attempt_id" not in columns:
                    self._db.execute(
                        "ALTER TABLE runs ADD COLUMN attempt_id INTEGER NOT NULL DEFAULT 0"
                    )
        except (sqlite3.Error, OSError) as exc:
            if hasattr(self, "_db"):
                self._db.close()
            raise StorageError("无法打开审计数据库") from exc

    @contextmanager
    def _connection(self, *, write=False):
        # BEGIN IMMEDIATE also serializes competing writers on separate connections.
        with self._lock:
            try:
                with self._db:
                    if write:
                        self._db.execute("BEGIN IMMEDIATE")
                        if self._pending_aborts:
                            self._db.executemany(_RELEASE, self._pending_aborts)
                    yield self._db
                if write:
                    # A failed transaction also rolls back the deferred releases.
                    self._pending_aborts.clear()
            except (sqlite3.Error, KeyError, ValueError, TypeError, OverflowError) as exc:
                raise StorageError("审计记录读取或写入失败") from exc

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            try:
                with self._connection(write=True) as db:
                    db.execute(
                        "UPDATE runs SET owner=NULL, expires_at=NULL WHERE owner=?",
                        (self._owner,),
                    )
            finally:
                self._db.close()
                self._closed = True

    @staticmethod
    def _check_snapshot(db, request):
        # The API contract fixes timestamps to whole seconds in UTC+08:00.
        latest = db.execute(
            "SELECT MAX(snapshot_at) FROM runs WHERE event_id=? AND result IS NOT NULL",
            (request["event_id"],),
        ).fetchone()[0]
        if latest and request["snapshot_at"] <= latest:
            raise ConflictError("态势时点必须晚于该事件的最新时点")

    def begin(self, request: dict) -> dict | None:
        """Reserve the event or return a previously persisted response."""
        with self._connection(write=True) as db:
            event, run = request["event_id"], request["run_id"]
            fingerprint = _fingerprint(request)
            stored = db.execute("SELECT * FROM runs WHERE run_id=?", (run,)).fetchone()
            if stored:
                if stored["request_hash"] != fingerprint:
                    raise ConflictError("运行编号已用于另一份请求")
                if stored["result"] is not None:
                    return json.loads(stored["result"])
                # An older worker on this connection could still abort or finish
                # a new reservation of the same run. It must release its own first.
                if stored["owner"] == self._owner:
                    raise ConflictError("该运行仍在处理中")

            self._check_snapshot(db, request)
            now = time.time()
            db.execute(
                "UPDATE runs SET owner=NULL, expires_at=NULL WHERE event_id=? AND expires_at<=?",
                (event, now),
            )
            if db.execute(
                "SELECT 1 FROM runs WHERE event_id=? AND owner IS NOT NULL", (event,)
            ).fetchone():
                raise ConflictError("该事件仍在处理中")

            db.execute(
                "INSERT INTO runs(run_id,event_id,snapshot_at,request_hash,owner,expires_at,attempt_id) "
                "VALUES(?,?,?,?,?,?,1) ON CONFLICT(run_id) DO UPDATE SET "
                "owner=excluded.owner, expires_at=excluded.expires_at, attempt_id=runs.attempt_id+1",
                (
                    run,
                    event,
                    request["snapshot_at"],
                    fingerprint,
                    self._owner,
                    now + _LEASE_SECONDS,
                ),
            )
            return None

    def abort(self, request: dict) -> None:
        """Release our own reservation while retaining any records for diagnosis."""
        with self._lock:
            release = (request["run_id"], self._owner, _fingerprint(request))
            try:
                with self._connection(write=True) as db:
                    db.execute(_RELEASE, release)
            except StorageError:
                # Only an explicit abort proves that the worker has stopped.
                # An expired lease alone cannot safely free another local task.
                self._pending_aborts.add(release)
                raise

    def _active(self, db, data):
        row = db.execute(
            "SELECT * FROM runs WHERE run_id=? AND owner=? AND expires_at>?",
            (data["run_id"], self._owner, time.time()),
        ).fetchone()
        if not row or any(data[key] != row[key] for key in _KEYS):
            raise ConflictError("运行未预留、已失效或事件标识不匹配")
        return row

    @staticmethod
    def _insert(db, record, attempt_id):
        trace = {
            "input": None,
            "output": None,
            "rule_ids": [],
            "error_code": None,
            "response_level": None,
            "draft_version": None,
            **record,
            "attempt_id": attempt_id,
            "recorded_at": datetime.now(_ZONE).isoformat(timespec="milliseconds"),
        }
        db.execute(
            "INSERT INTO audit_records(run_id,content) VALUES(?,?)",
            (record["run_id"], _dump(_redact(trace))),
        )

    def append(self, record: dict) -> None:
        """Persist a sanitized dispatch, domain or aggregate decision."""
        with self._connection(write=True) as db:
            row = self._active(db, record)
            if not all(record.get(k) for k in ("layer", "agent", "mode", "decision")):
                raise StorageError("审计记录缺少层级、执行者、模式或决定")
            self._insert(db, record, row["attempt_id"])

    def finish(self, request: dict, response: dict) -> dict:
        """Assign the next version and commit the snapshot and final audit together."""
        with self._connection(write=True) as db:
            row = self._active(db, request)
            if row["request_hash"] != _fingerprint(request) or any(
                request[k] != response[k] for k in (*_KEYS, "schema_version")
            ):
                raise ConflictError("请求或响应与预留运行不匹配")
            self._check_snapshot(db, request)
            result = deepcopy(response)
            situation = result["situation"]
            draft = situation["draft"]
            if situation["status"] not in {"ready", "needs_consultation", "incomplete"}:
                raise StorageError("未知的态势状态")
            ready = situation["status"] == "ready"
            if ready != (draft is not None) or ready != (situation["response_level"] is not None):
                raise StorageError("草稿或级别与研判状态不一致")

            version = None
            if ready:
                version = db.execute(
                    "SELECT COALESCE(MAX(draft_version), 0) + 1 FROM runs WHERE event_id=?",
                    (request["event_id"],),
                ).fetchone()[0]
                draft["version"] = version
            db.execute(
                "UPDATE runs SET result=?, draft_version=?, owner=NULL, expires_at=NULL "
                "WHERE run_id=?",
                (_dump(result), version, request["run_id"]),
            )
            self._insert(
                db,
                {
                    **{key: request[key] for key in _KEYS},
                    "layer": "version",
                    "agent": "audit",
                    "mode": result["mode"],
                    "input": {"status": situation["status"]},
                    "output": situation,
                    "decision": "保存待审核草稿" if ready else "清空当前草稿",
                    "rule_ids": [situation["rule_id"]],
                    "response_level": situation["response_level"],
                    "draft_version": version,
                },
                row["attempt_id"],
            )
            return result

    def current(self, event_id: str) -> dict | None:
        """The latest completed snapshot may intentionally have no draft."""
        with self._connection() as db:
            row = db.execute(
                "SELECT result FROM runs WHERE event_id=? AND result IS NOT NULL "
                "ORDER BY snapshot_at DESC LIMIT 1",
                (event_id,),
            ).fetchone()
            return json.loads(row[0]) if row else None

    def audit(self, run_id: str) -> list[dict]:
        """Annotate without rewriting audit history or exposing a pending draft as committed."""
        with self._connection() as db:
            rows = db.execute(
                "SELECT content, CASE WHEN result IS NOT NULL THEN attempt_id END AS committed_id "
                "FROM audit_records JOIN runs USING(run_id) WHERE run_id=? ORDER BY seq",
                (run_id,),
            )
            records = []
            for row in rows:
                record = json.loads(row["content"])
                attempt = record.setdefault("attempt_id", None)
                if attempt is None:
                    # Only legacy version records prove a successful commit.
                    record["committed"] = True if record["layer"] == "version" else None
                else:
                    record["committed"] = attempt == row["committed_id"]
                records.append(record)
            return records
