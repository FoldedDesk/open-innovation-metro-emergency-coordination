"""Exercise CASE 45 over HTTP, including persistence, without any external model."""

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from app.main import create_app
from skills.audit import AuditStore, StorageError

DOCS = Path(__file__).resolve().parents[2] / "docs"
API = "/api/v1"
POST = f"{API}/assessments"


def example(name):
    return json.loads((DOCS / "examples" / name).read_text(encoding="utf-8"))


def schema(name):
    text = (DOCS / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8")
    return Draft202012Validator(json.loads(text), format_checker=FormatChecker())


REQUEST = schema("request")
RESPONSE = schema("response")


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "replay")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    return tmp_path / "test.sqlite3"


@pytest.fixture
def client(database):
    with TestClient(create_app(db_path=database)) as session:
        yield session


def assess(client, payload):
    REQUEST.validate(payload)
    response = client.post(POST, json=payload)
    assert response.status_code == 200, response.text
    result = response.json()
    RESPONSE.validate(result)
    assert result["mode"] == "replay"
    for key in ("schema_version", "event_id", "run_id", "snapshot_at"):
        assert result[key] == payload[key]
    return result


def read(client, path):
    response = client.get(API + path)
    assert response.status_code == 200, response.text
    return response.json()


def assert_error(response, status):
    assert response.status_code == status, response.text
    body = response.json()
    assert body.keys() == {"error"}
    error = body["error"]
    assert error.keys() == {"code", "message", "path"}
    assert error["code"] and error["message"].strip()
    return error


@pytest.mark.parametrize("name", ["normal", "incomplete", "conflict"])
def test_documented_assessment(client, name):
    payload = example(f"{name}.request.json")
    expected = example(f"{name}.response.json")
    RESPONSE.validate(expected)
    result = assess(client, payload)
    assert read(client, f"/events/{payload['event_id']}/current") == result
    # Allow prose to vary while checking every structured field, including the draft text.
    for block in [*result["domains"].values(), result["situation"]]:
        assert block["summary"].strip()
    for domain, block in expected["domains"].items():
        block["summary"] = result["domains"][domain]["summary"]
    expected["situation"]["summary"] = result["situation"]["summary"]
    assert result == expected


def version(result):
    draft = result["situation"]["draft"]
    return draft["version"] if draft else None


def test_six_step_history_and_current_draft(client):
    plan = example("sequence.json")
    history = {}
    audits = {}
    for step in plan["steps"]:
        run = step["run_id"]
        event = plan["event_id"]
        payload = example(step["base"])
        payload.update(event_id=event, run_id=run, snapshot_at=step["snapshot_at"])
        payload["inputs"]["passenger"]["observed_at"] = step["observed_at"]
        expected = step["expect"]
        if expected["http_status"] == 200:
            result = assess(client, payload)
            for key in ("rule_id", "response_level"):
                assert result["situation"][key] == expected[key]
            assert version(result) == expected["draft_version"]
            audit = read(client, f"/runs/{run}/audit")
            if run in history:
                assert result == history[run]
                assert audit == audits[run]
            history[run] = result
            audits[run] = audit
        else:
            assert_error(client.post(POST, json=payload), expected["http_status"])
        current = read(client, f"/events/{event}/current")
        assert current == history[expected["current_run_id"]]
        assert version(current) == expected["current_draft_version"]


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("broadcast", True),
        ("inputs.passenger.device_id", "DEV-07"),
        ("inputs.passenger.passenger_count", -1),
        ("inputs.passenger.passenger_count", True),
        ("inputs.passenger.pressure", "unknown"),
        ("inputs.operations.section_id", "SEC-1"),
        ("snapshot_at", "2026-02-30T09:30:00+08:00"),
    ],
)
def test_invalid_request_stops_before_dispatch(client, path, value):
    payload = example("normal.request.json")
    target = payload
    *parents, field = path.split(".")
    for key in parents:
        target = target[key]
    target[field] = value
    error = assert_error(client.post(POST, json=payload), 422)
    assert error["code"] == "INVALID_REQUEST"
    assert error["path"] == path
    assert_error(client.get(f"{API}/runs/{payload['run_id']}/audit"), 404)
    assert_error(client.get(f"{API}/events/{payload['event_id']}/current"), 404)


def test_unknown_api_never_serves_frontend(client):
    response = client.get(f"{API}/unknown")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize(
    ("time", "confirmed"),
    [("09:28:00", True), ("09:27:59", False), ("09:30:01", False)],
)
def test_passenger_freshness_window(client, time, confirmed):
    payload = example("normal.request.json")
    payload["inputs"]["passenger"]["observed_at"] = f"2026-01-15T{time}+08:00"
    result = assess(client, payload)
    passenger = result["domains"]["passenger"]
    assert passenger["evidence_ids"] == ["PAX-01"]
    for domain in ("operations", "equipment"):
        assert result["domains"][domain]["status"] == "confirmed"
    if confirmed:
        assert passenger["status"] == "confirmed"
        assert result["situation"]["rule_id"] == "R2"
    else:
        assert passenger["status"] == "pending_verification"
        assert passenger["facts"] is None
        assert result["situation"]["rule_id"] == "R_INCOMPLETE"


def test_conflict_precedes_missing_passenger(client):
    payload = example("conflict.request.json")
    payload["inputs"]["passenger"] = None
    result = assess(client, payload)
    assert result["domains"]["passenger"]["evidence_ids"] == []
    assert result["situation"]["rule_id"] == "R_CONFLICT"
    assert result["situation"]["status"] == "needs_consultation"
    assert result["situation"]["response_level"] is None
    assert result["situation"]["draft"] is None


@pytest.mark.parametrize(
    ("pressure", "alarm", "sections", "level"),
    [
        ("low", "NONE", ["SEC-01"], 1),
        ("medium", "NONE", ["SEC-01"], 2),
        ("low", "ALM-07", ["SEC-01"], 2),
        ("high", "NONE", ["SEC-01"], 3),
        ("low", "NONE", ["SEC-02", "SEC-01"], 3),
    ],
)
def test_response_level_and_exact_draft(client, pressure, alarm, sections, level):
    payload = example("normal.request.json")
    inputs = payload["inputs"]
    inputs["passenger"]["pressure"] = pressure
    inputs["equipment"]["alarm_code"] = alarm
    inputs["operations"]["affected_sections"] = sections
    situation = assess(client, payload)["situation"]
    assert situation["rule_id"] == f"R{level}"
    assert situation["response_level"] == f"DEMO_{level}"
    assert situation["draft"] == {
        "version": 1,
        "sources": ["operations"],
        "text": (
            f"【演练草稿·待审核】列车在 SEC-01 区间停车，受影响区段为 {'、'.join(sections)}。"
            "后续信息以授权岗位发布为准。"
        ),
    }


def test_hierarchical_audit_and_restart(database):
    payload = example("normal.request.json")
    audit_path = f"/runs/{payload['run_id']}/audit"
    current_path = f"/events/{payload['event_id']}/current"
    with TestClient(create_app(db_path=database)) as first:
        result = assess(first, payload)
        records = read(first, audit_path)
    layers = [entry["layer"] for entry in records]
    assert Counter(layers) == {"dispatch": 4, "domain": 3, "situation": 1, "version": 1}
    assert layers[-2:] == ["situation", "version"]
    assert {r["agent"] for r in records if r["layer"] == "domain"} == set(payload["inputs"])
    for entry in records:
        for key in ("event_id", "snapshot_at", "run_id", "mode"):
            assert entry[key] == result[key]
        assert datetime.fromisoformat(entry["recorded_at"]).tzinfo is not None
        assert entry["decision"].strip() and entry["error_code"] is None
        assert {"input", "output", "rule_ids"} <= entry.keys()
    assert "R2" in records[-1]["rule_ids"]
    assert records[-1]["response_level"] == "DEMO_2"
    assert records[-1]["draft_version"] == 1
    with TestClient(create_app(db_path=database)) as second:
        assert read(second, current_path) == result
        assert assess(second, payload) == result
        assert read(second, audit_path) == records
        payload.update(run_id="RUN-NEW", snapshot_at="2026-01-15T09:31:00+08:00")
        assert version(assess(second, payload)) == 2


def test_storage_failure_never_returns_unsaved_draft(client, monkeypatch):
    def unavailable(*args, **kwargs):
        raise StorageError("模拟提交失败")

    payload = example("normal.request.json")
    with monkeypatch.context() as patch:
        patch.setattr(AuditStore, "finish", unavailable)
        assert_error(client.post(POST, json=payload), 503)
        assert_error(client.get(f"{API}/events/{payload['event_id']}/current"), 404)
    assert version(assess(client, payload)) == 1
