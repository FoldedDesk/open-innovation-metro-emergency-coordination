"""设备研判 Agent 测试。

按 Agent 开发指南使用工具和模型替身验证：正常、无告警、告警缺失、设备
缺失、整条记录缺失、冲突区间，以及越权任务和模型篡改。若本分支可导入
真实设备工具包（Skill 合入 main 并同步后），另做一次集成校验。
"""

from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path

from agent import DomainError, run  # noqa: E402

SNAPSHOT_AT = "2026-01-15T09:30:00+08:00"

RECORD = {
    "evidence_id": "EQ-01",
    "section_id": "SEC-01",
    "device_id": "DEV-07",
    "alarm_code": "ALM-07",
}


def stub_evaluate(data):
    """工具替身：按 Skill 契约返回设备配对检查结果。"""
    record = data["record"]
    if record is None:
        return {
            "evidence_id": None,
            "section_id": None,
            "device_id": None,
            "alarm_code": None,
            "pair_complete": None,
            "has_alarm": None,
        }
    pair_complete = record["device_id"] is not None and record["alarm_code"] is not None
    has_alarm = None
    if pair_complete:
        has_alarm = record["alarm_code"] != "NONE"
    return {
        "evidence_id": record["evidence_id"],
        "section_id": record["section_id"],
        "device_id": record["device_id"],
        "alarm_code": record["alarm_code"],
        "pair_complete": pair_complete,
        "has_alarm": has_alarm,
    }


class StubTools:
    evaluate = staticmethod(stub_evaluate)


class TamperingModel:
    calls = 0

    async def generate(self, *, system, payload):
        TamperingModel.calls += 1
        return {
            "summary": "设备正常，无需关注。",
            "facts": {"section_id": "SEC-09", "device_id": "DEV-99", "alarm_code": "NONE"},
        }


def make_task(data, domain="equipment"):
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


def run_agent(task, *, model=None):
    return asyncio.run(run(task, tools=StubTools(), model=model))


def test_normal_record_confirmed():
    result = run_agent(make_task(RECORD))
    assert result == {
        "status": "confirmed",
        "summary": "DEV-07 收到 ALM-07 告警，故障原因尚未确认。",
        "evidence_ids": ["EQ-01"],
        "facts": {
            "section_id": "SEC-01",
            "device_id": "DEV-07",
            "alarm_code": "ALM-07",
        },
    }


def test_no_alarm_confirmed():
    result = run_agent(make_task({**RECORD, "alarm_code": "NONE"}))
    assert result["status"] == "confirmed"
    assert result["facts"]["alarm_code"] == "NONE"
    assert "无告警" in result["summary"]


def test_alarm_unknown_pending_investigation():
    result = run_agent(make_task({**RECORD, "alarm_code": None}))
    assert result == {
        "status": "pending_investigation",
        "summary": "DEV-07 的告警码缺失，设备情况待排查。",
        "evidence_ids": ["EQ-01"],
        "facts": None,
    }


def test_device_unknown_pending_investigation():
    result = run_agent(make_task({**RECORD, "device_id": None}))
    assert result["status"] == "pending_investigation"
    assert result["evidence_ids"] == ["EQ-01"]
    assert result["facts"] is None


def test_missing_record_pending_investigation_no_evidence():
    result = run_agent(make_task(None))
    assert result == {
        "status": "pending_investigation",
        "summary": "缺少设备记录，设备情况待排查。",
        "evidence_ids": [],
        "facts": None,
    }


def test_conflict_sample_keeps_own_section():
    """设备记录本身完整时确认，并原样保留 SEC-02。"""
    result = run_agent(make_task({**RECORD, "section_id": "SEC-02"}))
    assert result["status"] == "confirmed"
    assert result["facts"]["section_id"] == "SEC-02"


def test_rejects_cross_domain_task():
    try:
        run_agent(make_task(RECORD, domain="passenger"))
    except DomainError:
        pass
    else:
        raise AssertionError("越权任务应被拒绝")


def test_model_cannot_alter_facts():
    """模型替身返回篡改事实时，结论必须保持与工具结果一致。"""
    result = run_agent(make_task(RECORD), model=TamperingModel())
    assert result["facts"] == {
        "section_id": "SEC-01",
        "device_id": "DEV-07",
        "alarm_code": "ALM-07",
    }
    assert result["status"] == "confirmed"


def test_integration_with_real_toolkit():
    """Skill 合入后可导入真实工具包时，验证与替身结论一致。"""
    repo_root = Path(__file__).resolve().parents[3]
    skills_dir = repo_root / "skills" / "equipment"
    if not (skills_dir / "toolkit.py").exists():
        import pytest

        pytest.skip("skills/equipment 尚未合入本分支，跳过真实工具包集成测试")
    sys.path.insert(0, str(skills_dir))
    try:
        import toolkit
    finally:
        sys.path.pop(0)

    class RealTools:
        evaluate = staticmethod(toolkit.evaluate)

    result = asyncio.run(run(make_task(RECORD), tools=RealTools(), model=None))
    assert result["status"] == "confirmed"
    assert result["facts"] == {
        "section_id": "SEC-01",
        "device_id": "DEV-07",
        "alarm_code": "ALM-07",
    }
