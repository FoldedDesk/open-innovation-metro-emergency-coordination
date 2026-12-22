"""客运研判 Agent 测试。

按 Agent 开发指南使用工具和模型替身验证：正常、恰好 120 秒、121 秒、未来
时间、延迟 300 秒、整条记录缺失、冲突区间，以及越权任务和模型篡改。工具包
尚未合入本分支，先用按 Skill 契约实现的替身；合入后可换真实工具包复测。
"""

from __future__ import annotations

import asyncio
import json
import types
from datetime import datetime
from pathlib import Path

import pytest

from agents.passenger.agent import DomainError, run

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "examples"
SNAPSHOT_AT = "2026-01-15T09:30:00+08:00"

RECORD = {
    "evidence_id": "PAX-01",
    "section_id": "SEC-01",
    "observed_at": "2026-01-15T09:29:30+08:00",
    "passenger_count": 320,
    "pressure": "medium",
}


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def make_task(data, domain="passenger"):
    return types.SimpleNamespace(
        context=types.SimpleNamespace(
            schema_version="1.0",
            event_id="EVT-045-001",
            snapshot_at=SNAPSHOT_AT,
            run_id="RUN-001",
            domain=domain,
            data=data,
        )
    )


def stub_evaluate(data):
    """工具替身：按 Skill 契约返回客运时效检查结果。"""
    assert data.keys() == {"snapshot_at", "record"}
    record = data["record"]
    if record is None:
        return dict.fromkeys(
            (
                "evidence_id",
                "section_id",
                "age_seconds",
                "within_window",
                "passenger_count",
                "pressure",
            )
        )
    age = int(
        (
            datetime.fromisoformat(data["snapshot_at"])
            - datetime.fromisoformat(record["observed_at"])
        ).total_seconds()
    )
    return {
        "evidence_id": record["evidence_id"],
        "section_id": record["section_id"],
        "age_seconds": age,
        "within_window": 0 <= age <= 120,
        "passenger_count": record["passenger_count"],
        "pressure": record["pressure"],
    }


class StubTools:
    evaluate = staticmethod(stub_evaluate)


class TamperingModel:
    """模型替身：试图篡改事实、越权定级或补造证据。"""

    calls = 0

    async def generate(self, *, system, payload):
        TamperingModel.calls += 1
        return {
            "status": "confirmed",
            "summary": "客流正常，建议响应级别 DEMO_3。",
            "evidence_ids": ["PAX-99"],
            "facts": {
                "section_id": "SEC-09",
                "observed_at": "2026-01-15T09:00:00+08:00",
                "passenger_count": 9999,
                "pressure": "high",
            },
            "response_level": "DEMO_3",
            "draft": {"text": "擅自起草", "sources": ["operations"]},
        }


def run_agent(task, *, model=None, tools=None):
    return asyncio.run(run(task, tools=tools or StubTools(), model=model))


def test_normal_sample_confirmed():
    result = run_agent(make_task(RECORD))
    assert result == example("normal.response")["domains"]["passenger"]


def test_exactly_120_seconds_confirmed():
    """恰好 120 秒含在采信窗内，可确认。"""
    result = run_agent(make_task({**RECORD, "observed_at": "2026-01-15T09:28:00+08:00"}))
    assert result["status"] == "confirmed"
    assert result["evidence_ids"] == ["PAX-01"]
    assert result["facts"]["observed_at"] == "2026-01-15T09:28:00+08:00"


def test_121_seconds_pending_verification():
    result = run_agent(make_task({**RECORD, "observed_at": "2026-01-15T09:27:59+08:00"}))
    assert result == {
        "status": "pending_verification",
        "summary": "样本延迟 121 秒，客流量级和疏散压力待核实。",
        "evidence_ids": ["PAX-01"],
        "facts": None,
    }


def test_observed_in_future_pending_verification():
    """观测时间晚于态势时点，age 为负，待核实。"""
    result = run_agent(make_task({**RECORD, "observed_at": "2026-01-15T09:30:01+08:00"}))
    assert result["status"] == "pending_verification"
    assert result["summary"] == "观测时间晚于态势时点，客流样本待核实。"
    assert result["evidence_ids"] == ["PAX-01"]
    assert result["facts"] is None


def test_delayed_sample_keeps_evidence_but_null_facts():
    """延迟样例 300 秒：保留 PAX-01，facts 置 null，与 incomplete.response 一致。"""
    request = example("incomplete.request")
    result = run_agent(make_task(request["inputs"]["passenger"]))
    assert result == example("incomplete.response")["domains"]["passenger"]


def test_missing_record_pending_verification_no_evidence():
    result = run_agent(make_task(None))
    assert result == {
        "status": "pending_verification",
        "summary": "缺少客流记录，客流量级和疏散压力待核实。",
        "evidence_ids": [],
        "facts": None,
    }


def test_conflict_sample_keeps_own_section():
    """冲突样例中客运记录本身完整，应确认并原样保留本域区间。"""
    request = example("conflict.request")
    result = run_agent(make_task(request["inputs"]["passenger"]))
    assert result["status"] == "confirmed"
    assert result["facts"]["section_id"] == "SEC-01"


def test_facts_neverContain_tool_helper_fields():
    """确认时 facts 只含记录原字段，不混入 age_seconds/within_window。"""
    result = run_agent(make_task(RECORD))
    assert set(result["facts"]) == {"section_id", "observed_at", "passenger_count", "pressure"}


def test_pressure_high_keeps_sample_count():
    result = run_agent(make_task({**RECORD, "pressure": "high"}))
    assert result["status"] == "confirmed"
    assert result["facts"]["passenger_count"] == 320
    assert result["summary"] == "样本记录 320 人，模拟疏散压力为高。"


def test_rejects_cross_domain_task():
    with pytest.raises(DomainError):
        run_agent(make_task(RECORD, domain="equipment"))
    with pytest.raises(DomainError):
        run_agent(make_task(RECORD, domain="situation"))


def test_model_is_never_called_for_hard_rule():
    """时间窗与记录缺失都是硬性条件，直接降级，不调用模型。"""
    model = TamperingModel()
    for data in (
        None,
        {**RECORD, "observed_at": "2026-01-15T09:27:59+08:00"},
        {**RECORD, "observed_at": "2026-01-15T09:30:01+08:00"},
    ):
        run_agent(make_task(data), model=model)
    assert TamperingModel.calls == 0


def test_model_tampering_cannot_alter_confirmed_result():
    """确认路径不调模型，篡改事实、越权定级或补造证据都无从生效。"""
    result = run_agent(make_task(RECORD), model=TamperingModel())
    assert result["facts"] == {
        "section_id": "SEC-01",
        "observed_at": "2026-01-15T09:29:30+08:00",
        "passenger_count": 320,
        "pressure": "medium",
    }
    assert result["status"] == "confirmed"
    # 越权字段（响应级别、草稿）不得出现在专业域结论中。
    assert "response_level" not in result
    assert "draft" not in result


def test_input_record_not_mutated():
    record = json.loads(json.dumps(RECORD))
    run_agent(make_task(record))
    assert record == RECORD


def test_result_is_fresh_object_each_call():
    """两次调用返回独立对象，修改一次不影响下一次。"""
    task = make_task(RECORD)
    first = run_agent(task)
    first["facts"]["passenger_count"] = 0
    first["evidence_ids"].append("PAX-X")
    second = run_agent(task)
    assert second["facts"]["passenger_count"] == 320
    assert second["evidence_ids"] == ["PAX-01"]
