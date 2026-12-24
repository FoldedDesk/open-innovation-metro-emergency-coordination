"""Verify the offline scenario catalog against the four real Agent modules."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from app import main
from app.model import ROOT

DOCS = ROOT / "docs"
CASES = json.loads((DOCS / "examples/replay.json").read_text(encoding="utf-8"))


def schema(name):
    text = (DOCS / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8")
    return Draft202012Validator(json.loads(text), format_checker=FormatChecker())


REQUEST = schema("request")
RESPONSE = schema("response")


def test_catalog_coverage():
    assert len(CASES) >= 30
    assert len({case["input"]["event_id"] for case in CASES}) == len(CASES)
    assert len({case["input"]["run_id"] for case in CASES}) == len(CASES)
    rules = {case["result"]["situation"]["rule_id"] for case in CASES}
    assert {"R1", "R2", "R3", "R_CONFLICT", "R_INCOMPLETE"} <= rules


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["input"]["run_id"])
def test_replay_catalog(case, monkeypatch):
    def offline_only(*args, **kwargs):
        pytest.fail("Replay must not contact external services")

    monkeypatch.setattr(main, "settings", lambda: {"AGENT_MODE": "replay"})
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline_only)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline_only)
    payload, expected = case["input"], case["result"]
    REQUEST.validate(payload)
    RESPONSE.validate(expected)
    with TestClient(main.create_app(db_path=":memory:")) as client:
        response = client.post("/api/v1/assessments", json=payload)
        assert response.status_code == 200, response.text
        result = response.json()
        audit = client.get(f"/api/v1/runs/{payload['run_id']}/audit")

    RESPONSE.validate(result)
    assert result["mode"] == "replay"
    # Summaries may be rephrased. Compare all structured facts and exact draft text.
    for domain, block in result["domains"].items():
        block["summary"] = expected["domains"][domain]["summary"]
    result["situation"]["summary"] = expected["situation"]["summary"]
    assert result == expected

    assert audit.status_code == 200
    rows = audit.json()
    assert len(rows) == 9
    decisions = [row for row in rows if row["layer"] in {"domain", "situation"}]
    assert {row["agent"] for row in decisions} == {*payload["inputs"], "situation"}
    assert all(row["implementation"] == "agent" for row in decisions)
    assert all(call["model"] == "local-replay" for row in decisions for call in row["model_calls"])
    assert all(row["committed"] and row["error_code"] is None for row in rows)
    assert rows[-1]["layer"] == "version"
    assert rows[-1]["output"]["draft"] == expected["situation"]["draft"]
