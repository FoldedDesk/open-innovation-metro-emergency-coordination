import asyncio
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from agents.situation.agent import run

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "examples"

TEMPLATE = (
    "【演练草稿·待审核】列车在 SEC-01 区间停车，受影响区段为 SEC-01。后续信息以授权岗位发布为准。"
)
NORMAL_CHECKS = {
    "pending_domains": [],
    "sections": {"operations": "SEC-01", "passenger": "SEC-01", "equipment": "SEC-01"},
    "rule_id": "R2",
    "response_level": "DEMO_2",
    "draft_fields": {"section_id": "SEC-01", "affected_sections": ["SEC-01"]},
}


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def candidate_of(name):
    """The model proposes a draft candidate; only the server assigns version."""
    candidate = deepcopy(example(name)["situation"])
    if candidate["draft"] is not None:
        del candidate["draft"]["version"]
    return candidate


@pytest.fixture
def task():
    body = example("normal.response")
    return SimpleNamespace(
        context=SimpleNamespace(
            domain="situation",
            data=deepcopy(body["domains"]),
            snapshot_at=body["snapshot_at"],
            run_id=body["run_id"],
            event_id=body["event_id"],
        )
    )


@pytest.fixture
def tools():
    return SimpleNamespace(evaluate=Mock(return_value=deepcopy(NORMAL_CHECKS)))


@pytest.fixture
def model():
    return SimpleNamespace(generate=AsyncMock(return_value=candidate_of("normal.response")))


def assess(task, tools, model):
    return asyncio.run(run(task, tools=tools, model=model))


def test_injection_and_exact_scope(task, tools, model):
    result = assess(task, tools, model)
    assert result == candidate_of("normal.response")
    data = {"snapshot_at": task.context.snapshot_at, "domains": task.context.data}
    tools.evaluate.assert_called_once_with(data)
    model.generate.assert_awaited_once()
    args = model.generate.await_args.kwargs
    assert args["payload"] == {
        **data,
        "domain": "situation",
        "checks": NORMAL_CHECKS,
        "draft_text": TEMPLATE,
    }
    assert "SEC-01" not in args["system"]
    assert "逐字照录" in args["system"]
    assert 'sources 必须为 ["operations"]' in args["system"]
    result["draft"]["text"] += "故障原因为信号故障。"
    assert task.context.data == example("normal.response")["domains"]


@pytest.mark.parametrize(
    ("name", "checks", "summary"),
    [
        (
            "incomplete.response",
            {
                "pending_domains": ["operations", "passenger", "equipment"],
                "sections": {},
                "rule_id": "R_INCOMPLETE",
                "response_level": None,
                "draft_fields": None,
            },
            "行车、客运和设备待确认，暂缓分级和起草。",
        ),
        (
            "conflict.response",
            {
                "pending_domains": [],
                "sections": {
                    "operations": "SEC-01",
                    "passenger": "SEC-01",
                    "equipment": "SEC-02",
                },
                "rule_id": "R_CONFLICT",
                "response_level": None,
                "draft_fields": None,
            },
            "行车和客运记录关联 SEC-01，设备记录关联 SEC-02，事件区间冲突，待会商。",
        ),
    ],
)
def test_blocked_paths_skip_model(task, tools, model, name, checks, summary):
    body = example(name)
    task.context.data = deepcopy(body["domains"])
    tools.evaluate.return_value = deepcopy(checks)
    result = assess(task, tools, model)
    expected = candidate_of(name)
    expected["summary"] = summary
    assert result == expected
    model.generate.assert_not_awaited()


def test_partial_pending_lists_missing_domain(task, tools, model):
    body = deepcopy(example("normal.response"))
    body["domains"]["operations"] = {
        "status": "pending_collection",
        "summary": "缺少行车记录，影响区段待采集。",
        "evidence_ids": [],
        "facts": None,
    }
    task.context.data = body["domains"]
    tools.evaluate.return_value = {
        "pending_domains": ["operations"],
        "sections": {"passenger": "SEC-01", "equipment": "SEC-01"},
        "rule_id": "R_INCOMPLETE",
        "response_level": None,
        "draft_fields": None,
    }
    result = assess(task, tools, model)
    assert result == {
        "status": "incomplete",
        "summary": "行车待确认，暂缓分级和起草。",
        "rule_id": "R_INCOMPLETE",
        "response_level": None,
        "draft": None,
    }
    model.generate.assert_not_awaited()


def test_conflict_precedes_missing_domain(task, tools, model):
    body = deepcopy(example("conflict.response"))
    body["domains"]["passenger"] = {
        "status": "pending_verification",
        "summary": "样本延迟 300 秒，客流量级和疏散压力待核实。",
        "evidence_ids": ["PAX-01"],
        "facts": None,
    }
    task.context.data = body["domains"]
    tools.evaluate.return_value = {
        "pending_domains": ["passenger"],
        "sections": {"operations": "SEC-01", "equipment": "SEC-02"},
        "rule_id": "R_CONFLICT",
        "response_level": None,
        "draft_fields": None,
    }
    result = assess(task, tools, model)
    assert result == {
        "status": "needs_consultation",
        "summary": "行车记录关联 SEC-01，设备记录关联 SEC-02，事件区间冲突，待会商。",
        "rule_id": "R_CONFLICT",
        "response_level": None,
        "draft": None,
    }
    model.generate.assert_not_awaited()


def test_r1_ready_candidate_is_verified(task, tools, model):
    body = deepcopy(example("normal.response"))
    body["domains"]["passenger"]["facts"]["pressure"] = "low"
    body["domains"]["equipment"]["facts"]["alarm_code"] = "NONE"
    task.context.data = body["domains"]
    tools.evaluate.return_value = {**NORMAL_CHECKS, "rule_id": "R1", "response_level": "DEMO_1"}
    model.generate.return_value = {
        "status": "ready",
        "summary": "三域事件区间一致，单区段、低压力且无告警，建议演练级别 DEMO_1。",
        "rule_id": "R1",
        "response_level": "DEMO_1",
        "draft": {"text": TEMPLATE, "sources": ["operations"]},
    }
    assert assess(task, tools, model) == model.generate.return_value


def test_r3_for_second_section_keeps_original_order(task, tools, model):
    body = deepcopy(example("normal.response"))
    body["domains"]["operations"]["facts"]["affected_sections"] = ["SEC-02", "SEC-01"]
    body["domains"]["passenger"]["facts"]["pressure"] = "low"
    body["domains"]["equipment"]["facts"]["alarm_code"] = "NONE"
    task.context.data = body["domains"]
    tools.evaluate.return_value = {
        **NORMAL_CHECKS,
        "rule_id": "R3",
        "response_level": "DEMO_3",
        "draft_fields": {"section_id": "SEC-01", "affected_sections": ["SEC-02", "SEC-01"]},
    }
    model.generate.return_value = {
        "status": "ready",
        "summary": "三域事件区间一致，影响多个区段，建议演练级别 DEMO_3。",
        "rule_id": "R3",
        "response_level": "DEMO_3",
        "draft": {
            "text": (
                "【演练草稿·待审核】列车在 SEC-01 区间停车，受影响区段为 SEC-02、SEC-01。"
                "后续信息以授权岗位发布为准。"
            ),
            "sources": ["operations"],
        },
    }
    assert assess(task, tools, model) == model.generate.return_value
    args = model.generate.await_args.kwargs
    assert args["payload"]["draft_text"] == (
        "【演练草稿·待审核】列车在 SEC-01 区间停车，受影响区段为 SEC-02、SEC-01。"
        "后续信息以授权岗位发布为准。"
    )
    assert "顿号连接" in args["system"]


def test_r3_for_high_pressure_alone(task, tools, model):
    body = deepcopy(example("normal.response"))
    body["domains"]["passenger"]["facts"]["pressure"] = "high"
    body["domains"]["equipment"]["facts"]["alarm_code"] = "NONE"
    task.context.data = body["domains"]
    tools.evaluate.return_value = {**NORMAL_CHECKS, "rule_id": "R3", "response_level": "DEMO_3"}
    model.generate.return_value = {
        "status": "ready",
        "summary": "三域事件区间一致，客运压力为高，建议演练级别 DEMO_3。",
        "rule_id": "R3",
        "response_level": "DEMO_3",
        "draft": {"text": TEMPLATE, "sources": ["operations"]},
    }
    assert assess(task, tools, model) == model.generate.return_value


@pytest.mark.parametrize(
    "changes",
    [
        {"rule_id": "R1"},
        {"rule_id": "R_ERROR"},
        {"response_level": "DEMO_1"},
        {"response_level": None},
        {"pending_domains": ["passenger"]},
        {"sections": {"operations": "SEC-01", "passenger": "SEC-01"}},
        {"draft_fields": None},
        {"draft_fields": {"section_id": "SEC-02", "affected_sections": ["SEC-01"]}},
        {"draft_fields": {**NORMAL_CHECKS["draft_fields"], "version": 1}},
        {"extra": 1},
    ],
)
def test_tampered_checks_never_reach_model(task, tools, model, changes):
    tools.evaluate.return_value = {**deepcopy(NORMAL_CHECKS), **changes}
    with pytest.raises(ValueError):
        assess(task, tools, model)
    model.generate.assert_not_awaited()


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "incomplete"},
        {"status": "needs_consultation"},
        {"rule_id": "R1"},
        {"rule_id": "R3"},
        {"response_level": "DEMO_1"},
        {"response_level": "DEMO_3"},
        {"summary": None},
        {"summary": "  "},
        {"summary": "字" * 301},
        {"draft": None},
        {"draft": {"text": TEMPLATE, "sources": ["passenger"]}},
        {"draft": {"text": TEMPLATE, "sources": []}},
        {"draft": {"text": TEMPLATE}},
        {"draft": {"text": TEMPLATE, "sources": ["operations"], "version": 1}},
        {
            "draft": {
                "text": "【演练草稿·待审核】列车在 SEC-01 区间停车，受影响区段为 SEC-02。"
                "后续信息以授权岗位发布为准。",
                "sources": ["operations"],
            }
        },
        {"broadcast": True},
        {"evidence_ids": ["OPS-01"]},
    ],
)
def test_rejects_model_claims_outside_contract(task, tools, model, changes):
    model.generate.return_value = {**candidate_of("normal.response"), **changes}
    with pytest.raises(ValueError):
        assess(task, tools, model)


def test_model_cannot_downgrade_a_ready_situation(task, tools, model):
    model.generate.return_value = {
        "status": "incomplete",
        "summary": "部分记录待核实。",
        "rule_id": "R_INCOMPLETE",
        "response_level": None,
        "draft": None,
    }
    with pytest.raises(ValueError):
        assess(task, tools, model)


def test_mutating_model_cannot_change_source(task, tools, model):
    async def mutate(*, system, payload):
        payload["domains"]["operations"]["facts"]["affected_sections"].append("SEC-99")
        payload["checks"]["draft_fields"]["affected_sections"].append("SEC-99")
        return {
            "status": "ready",
            "summary": "三域一致，含新增区段。",
            "rule_id": "R3",
            "response_level": "DEMO_3",
            "draft": {
                "text": (
                    "【演练草稿·待审核】列车在 SEC-01 区间停车，受影响区段为 SEC-01、SEC-99。"
                    "后续信息以授权岗位发布为准。"
                ),
                "sources": ["operations"],
            },
        }

    model.generate.side_effect = mutate
    with pytest.raises(ValueError):
        assess(task, tools, model)
    assert task.context.data == example("normal.response")["domains"]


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


def test_foreign_task_rejected_before_invocations(task, tools, model):
    task.context.domain = "operations"
    with pytest.raises(ValueError):
        assess(task, tools, model)
    tools.evaluate.assert_not_called()
    model.generate.assert_not_awaited()
