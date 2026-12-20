"""Exercise the SQLite persistence boundary with the repository's JSON fixtures."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Barrier

import pytest

from skills.audit import AuditStore, ConflictError, StorageError

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "examples"


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.fixture
def store():
    db = AuditStore(":memory:")
    yield db
    db.close()


def trace(request):
    return {
        **{k: request[k] for k in ("event_id", "run_id", "snapshot_at")},
        "mode": "replay",
        "agent": "operations",
        "layer": "domain",
        "decision": "核对事件区间",
        "input": request["inputs"]["operations"],
        "output": {"status": "confirmed"},
    }


def test_six_step_sequence_survives_restarts(tmp_path):
    plan = load("sequence.json")
    history = {}
    for step in plan["steps"]:
        db = AuditStore(tmp_path / "data" / "audit.sqlite3")
        try:
            request = load(step["base"])
            run = step["run_id"]
            request.update(event_id=plan["event_id"], run_id=run, snapshot_at=step["snapshot_at"])
            request["inputs"]["passenger"]["observed_at"] = step["observed_at"]
            expected = step["expect"]
            if expected["http_status"] == 409:
                with pytest.raises(ConflictError):
                    db.begin(request)
            else:
                result = db.begin(request)
                if run in history:
                    assert result == history[run]
                else:
                    assert result is None
                    response = load(step["base"].replace("request", "response"))
                    response.update(
                        event_id=plan["event_id"], run_id=run, snapshot_at=step["snapshot_at"]
                    )
                    response["domains"]["passenger"]["facts"]["observed_at"] = step["observed_at"]
                    original = deepcopy(response)
                    result = db.finish(request, response)
                    assert response == original
                    history[run] = result
                situation = result["situation"]
                assert situation["rule_id"] == expected["rule_id"]
                assert situation["response_level"] == expected["response_level"]
                assert (situation["draft"] or {}).get("version") == expected["draft_version"]
                (final,) = db.audit(run)
                assert final["layer"] == "version"
                assert final["output"] == situation
                assert final["draft_version"] == expected["draft_version"]
            current = db.current(plan["event_id"])
            assert current == history[expected["current_run_id"]]
            draft = current["situation"]["draft"]
            assert (draft or {}).get("version") == expected["current_draft_version"]
        finally:
            db.close()


def test_history_immutable_and_request_order_irrelevant(store):
    request = load("normal.request.json")
    response = load("normal.response.json")
    assert store.current(request["event_id"]) is None
    assert store.audit(request["run_id"]) == []
    store.begin(request)
    result = store.finish(request, response)
    result["situation"]["draft"]["version"] = 92
    assert store.begin(dict(reversed(request.items()))) == response
    assert store.current(request["event_id"]) == response
    with pytest.raises(ConflictError):
        store.begin({**request, "event_id": "SECOND"})
    with pytest.raises(ConflictError):
        store.begin({**request, "run_id": "SECOND"})
    with pytest.raises(ConflictError):
        store.finish(request, response)
    with pytest.raises(ConflictError):
        store.append(trace(request))


def test_abort_and_event_isolation(store):
    request = load("normal.request.json")
    response = load("normal.response.json")
    second = {**request, "event_id": "EVT-02", "run_id": "RUN-02"}
    other_response = {**response, "event_id": "EVT-02", "run_id": "RUN-02"}
    store.begin(request)
    assert store.begin(second) is None
    with pytest.raises(ConflictError):
        store.begin(request)
    with pytest.raises(ConflictError):
        store.append({**trace(request), "event_id": "EVT-02"})
    with pytest.raises(ConflictError):
        store.finish(request, other_response)
    with pytest.raises(ConflictError):
        store.finish({**request, "inputs": {}}, response)
    store.append(trace(request))
    store.abort(request)
    assert len(store.audit(request["run_id"])) == 1
    with pytest.raises(ConflictError):
        store.finish(request, response)
    assert store.begin(request) is None
    assert store.finish(request, response)["situation"]["draft"]["version"] == 1
    assert store.finish(second, other_response)["situation"]["draft"]["version"] == 1


@pytest.mark.parametrize("shared_connection", [True, False])
def test_concurrent_reservations(tmp_path, shared_connection):
    path = tmp_path / "shared.sqlite"
    first = AuditStore(path)
    second = first if shared_connection else AuditStore(path)
    request = load("normal.request.json")
    barrier = Barrier(2)

    def compete(index):
        barrier.wait(timeout=5)
        try:
            (first, second)[index].begin({**request, "run_id": f"R-{index}"})
            return "accepted"
        except ConflictError:
            return "conflict"

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(compete, [0, 1])) == ["accepted", "conflict"]
    finally:
        first.close()
        second.close()


def test_lease_recovery_and_late_writer(tmp_path, monkeypatch):
    path = tmp_path / "lease.sqlite"
    old, new = AuditStore(path), AuditStore(path)
    request, response = load("normal.request.json"), load("normal.response.json")
    try:
        monkeypatch.setattr("skills.audit.store.time.time", lambda: 1000)
        old.begin(request)
        new.abort(request)  # A different connection cannot release this lease.
        with pytest.raises(ConflictError):
            new.begin(request)
        monkeypatch.setattr("skills.audit.store.time.time", lambda: 1200)
        with pytest.raises(ConflictError):
            old.begin(request)
        assert new.begin(request) is None
        with pytest.raises(ConflictError):
            old.finish(request, response)
        old.abort(request)
        assert new.finish(request, response) == response
    finally:
        old.close()
        new.close()


def test_audit_order_redaction_and_no_argument_mutation(store):
    request = load("normal.request.json")
    request["event_id"] = "SK-01"
    response = load("normal.response.json")
    response["event_id"] = request["event_id"]
    store.begin(request)
    record = trace(request)
    record["input"] = {"items": [{"LLM_API_KEY": "sensitive", "Authorization": "private"}]}
    record["output"] = {"reasoning": "hidden", "body": "Bearer forbidden sk-redact-me"}
    original = deepcopy(record)
    store.append(record)
    store.append({**record, "layer": "aggregate", "agent": "situation"})
    store.finish(request, response)
    assert original == record
    entries = store.audit(request["run_id"])
    assert [e["layer"] for e in entries] == ["domain", "aggregate", "version"]
    assert all(e["recorded_at"].endswith("+08:00") for e in entries)
    assert all(e["event_id"] == request["event_id"] for e in entries)
    for secret in ("sensitive", "private", "hidden", "forbidden", "redact-me"):
        assert secret not in json.dumps(entries)


def test_audit_failure_rolls_back_result_and_version(tmp_path):
    path = tmp_path / "atomic.db"
    store = AuditStore(path)
    request, response = load("normal.request.json"), load("normal.response.json")
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        store.begin(request)
        store.append(trace(request))
        conn.execute(
            "CREATE TRIGGER fail_write BEFORE INSERT ON audit_records "
            "BEGIN SELECT RAISE(ABORT, 'disk error'); END"
        )
        with pytest.raises(StorageError):
            store.finish(request, response)
        assert store.current(request["event_id"]) is None
        assert len(store.audit(request["run_id"])) == 1
        conn.execute("DROP TRIGGER fail_write")
        assert store.finish(request, response)["situation"]["draft"]["version"] == 1
    finally:
        conn.close()
        store.close()


def test_reject_inconsistent_draft(store):
    request = load("incomplete.request.json")
    response = load("incomplete.response.json")
    store.begin(request)
    bad = deepcopy(response)
    bad["situation"]["draft"] = load("normal.response.json")["situation"]["draft"]
    with pytest.raises(StorageError):
        store.finish(request, bad)
    assert store.current(request["event_id"]) is None
    assert store.finish(request, response) == response


def test_invalid_record_and_closed_database(store, tmp_path):
    request = load("normal.request.json")
    store.begin(request)
    with pytest.raises(StorageError):
        store.append({**trace(request), "decision": ""})
    with pytest.raises(StorageError):
        store.append({**trace(request), "input": {"not_json": object()}})
    assert store.audit(request["run_id"]) == []
    store.close()
    with pytest.raises(StorageError):
        store.audit(request["run_id"])
    with pytest.raises(StorageError):
        AuditStore(tmp_path)
