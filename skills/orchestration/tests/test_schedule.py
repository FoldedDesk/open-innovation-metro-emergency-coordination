"""Test execution order, provenance and fail-closed behavior without network calls."""

import asyncio
import json
import time
from copy import deepcopy
from pathlib import Path

import pytest

from app.model import InvalidResponseJSON, ReplayModel
from app.replay import stand_in
from skills import orchestration as scheduler
from skills.audit import AuditStore, ConflictError, StorageError


def sample(name="normal"):
    path = Path(__file__).parents[3] / "docs" / "examples" / f"{name}.request.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def store():
    db = AuditStore(":memory:")
    try:
        yield db
    finally:
        db.close()


def run(store, data):
    return asyncio.run(scheduler.assess(data, store=store, model=ReplayModel()))


def trace(store, domain):
    return next(
        r
        for r in store.audit("RUN-001")
        if r["agent"] == domain and r["layer"] in {"domain", "situation"}
    )


def test_execution_plan():
    req = sample()
    assert scheduler.plan(req) == {
        "parallel": ["operations", "passenger", "equipment"],
        "after_join": "situation",
        "timeout_seconds": 15,
    }
    assert req == sample()


def test_concurrent_isolated_dispatch_and_join(monkeypatch, store):
    data = sample()
    started = asyncio.Event()
    names = []
    results = {}
    received = {}
    tokens = {k: object() for k in [*data["inputs"], "situation"]}

    async def inspect(task, *, tools, model):
        ctx = task.context
        name = ctx.domain
        assert tools is tokens[name]
        assert (ctx.event_id, ctx.run_id, ctx.snapshot_at) == (
            data["event_id"],
            data["run_id"],
            data["snapshot_at"],
        )
        received[name] = deepcopy(ctx.data)
        if name == "situation":
            assert len(results) == 3
            assert results == ctx.data
            return await stand_in(task, tools=tools, model=model)
        names.append(name)
        if len(names) == 3:
            started.set()
        await asyncio.wait_for(started.wait(), timeout=1)
        # Force the first domain to finish last.
        if name == "operations":
            await asyncio.sleep(0.01)
        results[name] = await stand_in(task, tools=tools, model=model)
        return results[name]

    monkeypatch.setattr(scheduler, "resolve", lambda domain, mode: (inspect, tokens[domain]))
    result = run(store, data)
    assert result["situation"]["rule_id"] == "R2"
    assert list(results)[-1] == "operations"
    assert received.pop("situation") == result["domains"]
    assert received == data["inputs"]
    assert data == sample()


@pytest.mark.parametrize("fault", ["id", "facts", "context", "error", "timeout", "overwrite"])
def test_domain_failure_preserves_siblings(fault, monkeypatch, store):
    async def faulty(task, *, tools, model):
        result = await stand_in(task, tools=tools, model=model)
        if task.context.domain != "passenger":
            return result
        if fault == "id":
            result["evidence_ids"] = ["EQ-01"]
        elif fault == "facts":
            result["facts"]["passenger_count"] += 1
        elif fault == "context":
            task.context.run_id = "RUN-OLD"
        elif fault == "error":
            raise RuntimeError("sensitive text")
        elif fault == "timeout":
            await asyncio.sleep(1)
        elif fault == "overwrite":
            task.context.data["passenger_count"] = 0
            result["facts"]["passenger_count"] = 0
        return result

    original = scheduler.plan
    monkeypatch.setattr(scheduler, "plan", lambda req: {**original(req), "timeout_seconds": 0.05})
    monkeypatch.setattr(scheduler, "resolve", lambda *args: (faulty, None))
    data = sample()
    result = run(store, data)
    assert data == sample()
    for domain in ("equipment", "operations"):
        assert result["domains"][domain]["status"] == "confirmed"
    pax = result["domains"]["passenger"]
    assert pax["status"] == "pending_verification" and pax["facts"] is None
    assert pax["evidence_ids"] == ["PAX-01"]
    assert result["situation"]["rule_id"] == "R_INCOMPLETE"
    assert result["situation"]["draft"] is None
    code = {"error": "AGENT_FAILED", "timeout": "TIMEOUT"}.get(fault, "INVALID_OUTPUT")
    assert trace(store, "passenger")["error_code"] == code
    assert "sensitive text" not in json.dumps(store.audit(data["run_id"]))


@pytest.mark.parametrize("expired_before_retry", [False, True])
def test_json_retry_obeys_agent_deadline(monkeypatch, store, expired_before_retry):
    class SlowRetry:
        mode = "model"
        name = "test-only"
        json_retries = 1
        attempts = 0

        async def generate(self, *, system, payload):
            self.attempts += 1
            if self.attempts == 1:
                if expired_before_retry:
                    time.sleep(0.06)  # noqa: ASYNC251 - simulate blocking JSON decoding
                raise InvalidResponseJSON
            await asyncio.sleep(1)
            raise AssertionError("The retry outlived its Agent")

    original = scheduler.plan
    monkeypatch.setattr(scheduler, "plan", lambda req: {**original(req), "timeout_seconds": 0.05})
    model = SlowRetry()
    result = asyncio.run(scheduler.assess(sample(), store=store, model=model))
    record = trace(store, "operations")
    assert record["error_code"] == "TIMEOUT"
    assert len(record["model_calls"]) == model.attempts == (1 if expired_before_retry else 2)
    first = record["model_calls"][0]
    assert first["status"] == "error" and first["error_type"] == "InvalidResponseJSON"
    if not expired_before_retry:
        assert record["model_calls"][1]["status"] == "cancelled"
    assert result["situation"]["rule_id"] == "R_INCOMPLETE"
    assert result["situation"]["draft"] is None


def test_invalid_delegation_prevents_execution(monkeypatch, store):
    validate = scheduler.validate_delegation
    monkeypatch.setattr(
        scheduler,
        "validate_delegation",
        lambda task: {"valid": False} if task.context.domain == "operations" else validate(task),
    )
    result = run(store, sample())
    assert result["domains"]["operations"]["status"] == "pending_collection"
    record = trace(store, "operations")
    assert record["error_code"] == "INVALID_DELEGATION"
    assert record["model_calls"] == []


@pytest.mark.parametrize(
    ("case", "fault", "expected"),
    [
        ("normal", "draft", "R_ERROR"),
        ("normal", "version", "R_ERROR"),
        ("normal", "rule", "R_ERROR"),
        ("normal", "timeout", "R_ERROR"),
        ("incomplete", "timeout", "R_INCOMPLETE"),
        ("conflict", "timeout", "R_CONFLICT"),
    ],
)
def test_upper_blockers_and_failure_priority(case, fault, expected, monkeypatch, store):
    async def upper(task, *, tools, model):
        if task.context.domain == "situation" and fault == "timeout":
            raise TimeoutError
        reply = await stand_in(task, tools=tools, model=model)
        if task.context.domain == "situation":
            if fault == "draft":
                reply["draft"]["text"] += "十分钟后恢复。"
            elif fault == "version":
                reply["draft"]["version"] = 99
            elif fault == "rule":
                reply.update(rule_id="R3", response_level="DEMO_3")
        return reply

    monkeypatch.setattr(scheduler, "resolve", lambda *args: (upper, None))
    data = sample(case)
    if case == "conflict":
        data["inputs"]["passenger"] = None
    situation = run(store, data)["situation"]
    assert situation["rule_id"] == expected
    assert situation["response_level"] is None and situation["draft"] is None
    assert store.audit(data["run_id"])[-2]["error_code"] == (
        "TIMEOUT" if fault == "timeout" else "INVALID_OUTPUT"
    )


def test_cancel_and_retry_duplicate_while_active(monkeypatch, store):
    data = sample()
    active = asyncio.Event()

    async def wait_for_cancel(task, *, tools, model):
        active.set()
        await asyncio.Event().wait()

    async def test():
        with monkeypatch.context() as patch:
            patch.setattr(scheduler, "resolve", lambda *args: (wait_for_cancel, None))
            model = ReplayModel()
            worker = asyncio.create_task(scheduler.assess(data, store=store, model=model))
            await asyncio.wait_for(active.wait(), timeout=1)
            with pytest.raises(ConflictError):
                await scheduler.assess(data, store=store, model=model)
            worker.cancel()
            with pytest.raises(asyncio.CancelledError):
                await worker
        assert store.current(data["event_id"]) is None

    asyncio.run(test())
    assert run(store, data)["situation"]["draft"]["version"] == 1


def test_audit_failure_unwinds_all_writers(monkeypatch, store):
    data = sample()
    append = store.append

    def fail_one(record):
        if record["agent"] == "operations":
            raise StorageError("disk full")
        append(record)

    with monkeypatch.context() as patch:
        patch.setattr(store, "append", fail_one)
        with pytest.raises(StorageError):
            run(store, data)
    assert store.current(data["event_id"]) is None
    assert run(store, data)["situation"]["draft"]["version"] == 1


def test_direct_entrypoint_and_idempotency(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler, "settings", lambda: {"METRO_DB_PATH": tmp_path / "audit.db"})
    data = sample()
    result = asyncio.run(scheduler.assess(data))
    assert asyncio.run(scheduler.assess(data)) == result
    with_db = AuditStore(tmp_path / "audit.db")
    try:
        assert len(with_db.audit(data["run_id"])) == 9
        assert trace(with_db, "operations")["implementation"] == "agent"
    finally:
        with_db.close()
