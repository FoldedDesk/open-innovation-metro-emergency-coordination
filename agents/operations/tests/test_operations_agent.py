import asyncio
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from agents.operations.agent import run

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "examples"


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def task():
    data = example("normal.request")
    return SimpleNamespace(
        context=SimpleNamespace(
            domain="operations",
            data=data["inputs"]["operations"],
            snapshot_at=data["snapshot_at"],
            run_id=data["run_id"],
            event_id=data["event_id"],
        )
    )


@pytest.fixture
def tools(task):
    return SimpleNamespace(
        evaluate=Mock(
            return_value={
                **deepcopy(task.context.data),
                "contains_stop": True,
            }
        )
    )


@pytest.fixture
def model():
    response = example("normal.response")["domains"]["operations"]
    return SimpleNamespace(generate=AsyncMock(return_value=response))


def assess(task, tools, model):
    return asyncio.run(run(task, tools=tools, model=model))


def test_injection_and_exact_scope(task, tools, model):
    result = assess(task, tools, model)
    assert result == example("normal.response")["domains"]["operations"]
    data = {"record": task.context.data, "snapshot_at": task.context.snapshot_at}
    tools.evaluate.assert_called_once_with(data)
    model.generate.assert_awaited_once()
    args = model.generate.await_args.kwargs
    assert args["payload"] == {
        **data,
        "domain": "operations",
        "checks": tools.evaluate.return_value,
    }
    assert "SEC-01" not in args["system"]
    assert '"evidence_ids":[' in args["system"]
    assert '"facts":{"section_id":' in args["system"]
    result["facts"]["affected_sections"].append("SEC-99")
    assert task.context.data["affected_sections"] == ["SEC-01"]


def test_preserves_order_without_repeating_unverified_text(task, tools, model):
    for obj in (
        task.context.data,
        tools.evaluate.return_value,
        model.generate.return_value["facts"],
    ):
        obj["affected_sections"] = ["SEC-03", "SEC-01"]
    model.generate.return_value["summary"] = "设备故障，十分钟后恢复。"
    output = assess(task, tools, model)
    assert output["facts"]["affected_sections"] == ["SEC-03", "SEC-01"]
    assert output["summary"] == "已确认 SEC-01 区间停车，影响范围为 SEC-03、SEC-01。"


def test_missing_record_skips_model(task, tools, model):
    task.context.data = None
    tools.evaluate.return_value = dict.fromkeys(tools.evaluate.return_value)
    assert assess(task, tools, model) == example("incomplete.response")["domains"]["operations"]
    model.generate.assert_not_awaited()


def test_missing_stop_skips_model_and_preserves_evidence(task, tools, model):
    task.context.data["affected_sections"] = ["SEC-03"]
    tools.evaluate.return_value = {**task.context.data, "contains_stop": False}
    output = assess(task, tools, model)
    assert output["status"] == "pending_collection"
    assert output["evidence_ids"] == ["OPS-01"]
    assert output["facts"] is None
    model.generate.assert_not_awaited()


def test_model_may_withhold_confirmation(task, tools, model):
    model.generate.return_value.update(status="pending_collection", facts=None)
    result = assess(task, tools, model)
    assert result["status"] == "pending_collection"
    assert result["facts"] is None
    assert result["evidence_ids"] == ["OPS-01"]


def test_foreign_task_rejected_before_invocations(task, tools, model):
    task.context.domain = "equipment"
    with pytest.raises(ValueError):
        assess(task, tools, model)
    tools.evaluate.assert_not_called()
    model.generate.assert_not_awaited()


@pytest.mark.parametrize(
    "changes",
    [
        {"contains_stop": False},
        {"contains_stop": 1},
        {"section_id": "SEC-02"},
        {"pressure": "high"},
        {"evidence_id": "OTHER"},
    ],
)
def test_tampered_checks_never_reach_model(task, tools, model, changes):
    tools.evaluate.return_value.update(changes)
    with pytest.raises(ValueError):
        assess(task, tools, model)
    model.generate.assert_not_awaited()


@pytest.mark.parametrize(
    "changes",
    [
        {"draft": {}},
        {"response_level": "DEMO_3"},
        {"event_id": "EVT-123"},
        {"evidence_ids": []},
        {"evidence_ids": ["OTHER"]},
        {"status": "pending_investigation"},
        {"summary": None},
        {"summary": "  "},
        {"summary": "行" * 301},
        {"status": "pending_collection"},
        {"facts": None},
        {"facts": {"section_id": "SEC-01", "affected_sections": ["SEC-02"]}},
        {"facts": {"section_id": "SEC-01", "affected_sections": ["SEC-01"], "device_id": "DEV-07"}},
    ],
)
def test_rejects_model_claims_outside_contract(task, tools, model, changes):
    model.generate.return_value.update(changes)
    with pytest.raises(ValueError):
        assess(task, tools, model)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"extra": "private"}, "InvalidOperationsFields"),
        ({"summary": ""}, "InvalidOperationsSummary"),
        ({"evidence_ids": ["OTHER"]}, "InvalidOperationsEvidence"),
        ({"status": "pending_collection"}, "InvalidOperationsStatus"),
        ({"facts": None}, "InvalidOperationsFacts"),
    ],
)
def test_rejection_type_without_model_content(task, tools, model, changes, reason):
    model.generate.return_value.update(changes)
    with pytest.raises(ValueError) as error:
        assess(task, tools, model)
    assert type(error.value).__name__ == reason
    assert not str(error.value)


def test_mutating_model_cannot_change_source(task, tools, model):
    async def mutate(*, system, payload):
        payload["record"]["affected_sections"].append("SEC-99")
        result = model.generate.return_value
        result["facts"]["affected_sections"] = payload["record"]["affected_sections"]
        return result

    model.generate.side_effect = mutate
    with pytest.raises(ValueError):
        assess(task, tools, model)
    assert task.context.data == example("normal.request")["inputs"]["operations"]


def test_propagates_errors_for_audited_fallback(task, tools, model):
    model.generate.return_value = "not an object"
    with pytest.raises(ValueError):
        assess(task, tools, model)
    model.generate.side_effect = RuntimeError("model unavailable")
    with pytest.raises(ValueError, match="model call failed"):
        assess(task, tools, model)
    for exception in (TimeoutError, asyncio.CancelledError):
        model.generate.side_effect = exception()
        with pytest.raises(exception):
            assess(task, tools, model)
