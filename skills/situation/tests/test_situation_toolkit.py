from copy import deepcopy

import pytest

from skills.situation.toolkit import evaluate

AT = "2026-01-15T09:30:00+08:00"

OPS = {
    "status": "confirmed",
    "summary": "已确认 SEC-01 区间停车，影响范围为 SEC-01。",
    "evidence_ids": ["OPS-01"],
    "facts": {"section_id": "SEC-01", "affected_sections": ["SEC-01"]},
}
PAX = {
    "status": "confirmed",
    "summary": "样本记录 320 人，模拟疏散压力为中。",
    "evidence_ids": ["PAX-01"],
    "facts": {
        "section_id": "SEC-01",
        "observed_at": "2026-01-15T09:29:30+08:00",
        "passenger_count": 320,
        "pressure": "medium",
    },
}
EQ = {
    "status": "confirmed",
    "summary": "DEV-07 收到 ALM-07 告警，故障原因尚未确认。",
    "evidence_ids": ["EQ-01"],
    "facts": {"section_id": "SEC-01", "device_id": "DEV-07", "alarm_code": "ALM-07"},
}
PENDING = {
    "operations": {
        "status": "pending_collection",
        "summary": "缺少行车记录，影响区段待采集。",
        "evidence_ids": [],
        "facts": None,
    },
    "passenger": {
        "status": "pending_verification",
        "summary": "样本延迟 300 秒，客流量级和疏散压力待核实。",
        "evidence_ids": ["PAX-01"],
        "facts": None,
    },
    "equipment": {
        "status": "pending_investigation",
        "summary": "告警码缺失，设备情况待排查。",
        "evidence_ids": ["EQ-01"],
        "facts": None,
    },
}


def snapshot(ops=OPS, pax=PAX, eq=EQ):
    return {
        "snapshot_at": AT,
        "domains": {
            "operations": deepcopy(ops),
            "passenger": deepcopy(pax),
            "equipment": deepcopy(eq),
        },
    }


def with_facts(conclusion, **changes):
    return {**conclusion, "facts": {**conclusion["facts"], **changes}}


def test_normal_sample_hits_r2():
    data = snapshot()
    assert (
        evaluate(data)
        == evaluate(data)
        == {
            "pending_domains": [],
            "sections": {
                "operations": "SEC-01",
                "passenger": "SEC-01",
                "equipment": "SEC-01",
            },
            "rule_id": "R2",
            "response_level": "DEMO_2",
            "draft_fields": {"section_id": "SEC-01", "affected_sections": ["SEC-01"]},
        }
    )
    assert data == snapshot()


def test_result_is_isolated_from_input():
    data = snapshot()
    result = evaluate(data)
    result["pending_domains"].append("operations")
    result["sections"]["operations"] = "SEC-09"
    result["draft_fields"]["affected_sections"].append("SEC-09")
    assert evaluate(data) == {
        "pending_domains": [],
        "sections": {"operations": "SEC-01", "passenger": "SEC-01", "equipment": "SEC-01"},
        "rule_id": "R2",
        "response_level": "DEMO_2",
        "draft_fields": {"section_id": "SEC-01", "affected_sections": ["SEC-01"]},
    }


def test_r1_when_pressure_low_and_no_alarm():
    result = evaluate(
        snapshot(pax=with_facts(PAX, pressure="low"), eq=with_facts(EQ, alarm_code="NONE"))
    )
    assert result["rule_id"] == "R1"
    assert result["response_level"] == "DEMO_1"
    assert result["draft_fields"] == {"section_id": "SEC-01", "affected_sections": ["SEC-01"]}


def test_r3_for_second_affected_section_keeps_original_order():
    ops = with_facts(OPS, affected_sections=["SEC-02", "SEC-01"])
    result = evaluate(
        snapshot(ops=ops, pax=with_facts(PAX, pressure="low"), eq=with_facts(EQ, alarm_code="NONE"))
    )
    assert result["rule_id"] == "R3"
    assert result["response_level"] == "DEMO_3"
    assert result["draft_fields"]["affected_sections"] == ["SEC-02", "SEC-01"]


def test_r3_for_high_pressure_alone():
    result = evaluate(
        snapshot(pax=with_facts(PAX, pressure="high"), eq=with_facts(EQ, alarm_code="NONE"))
    )
    assert result["rule_id"] == "R3"
    assert result["response_level"] == "DEMO_3"


def test_r2_for_alarm_even_when_pressure_low():
    result = evaluate(snapshot(pax=with_facts(PAX, pressure="low")))
    assert result["rule_id"] == "R2"
    assert result["response_level"] == "DEMO_2"


def test_incomplete_sample():
    data = snapshot(ops=PENDING["operations"], pax=PENDING["passenger"], eq=PENDING["equipment"])
    assert evaluate(data) == {
        "pending_domains": ["operations", "passenger", "equipment"],
        "sections": {},
        "rule_id": "R_INCOMPLETE",
        "response_level": None,
        "draft_fields": None,
    }


def test_partial_pending_lists_missing_domain():
    result = evaluate(snapshot(ops=PENDING["operations"]))
    assert result["pending_domains"] == ["operations"]
    assert result["sections"] == {"passenger": "SEC-01", "equipment": "SEC-01"}
    assert result["rule_id"] == "R_INCOMPLETE"
    assert result["response_level"] is None
    assert result["draft_fields"] is None


def test_conflict_sample():
    result = evaluate(snapshot(eq=with_facts(EQ, section_id="SEC-02")))
    assert result == {
        "pending_domains": [],
        "sections": {
            "operations": "SEC-01",
            "passenger": "SEC-01",
            "equipment": "SEC-02",
        },
        "rule_id": "R_CONFLICT",
        "response_level": None,
        "draft_fields": None,
    }


def test_conflict_precedes_missing_domain():
    result = evaluate(snapshot(pax=PENDING["passenger"], eq=with_facts(EQ, section_id="SEC-02")))
    assert result["rule_id"] == "R_CONFLICT"
    assert result["pending_domains"] == ["passenger"]
    assert result["response_level"] is None
    assert result["draft_fields"] is None


def test_conflict_precedes_ready_rules():
    ops = with_facts(OPS, affected_sections=["SEC-02", "SEC-01"])
    result = evaluate(
        snapshot(
            ops=ops, pax=with_facts(PAX, pressure="high"), eq=with_facts(EQ, section_id="SEC-02")
        )
    )
    assert result["rule_id"] == "R_CONFLICT"
    assert result["response_level"] is None
    assert result["draft_fields"] is None


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {},
        {"snapshot_at": AT},
        {"domains": {"operations": OPS, "passenger": PAX, "equipment": EQ}},
        {
            "snapshot_at": AT,
            "domains": {"operations": OPS, "passenger": PAX, "equipment": EQ},
            "extra": 1,
        },
    ],
)
def test_reject_wrong_envelope(bad):
    with pytest.raises(ValueError):
        evaluate(bad)


@pytest.mark.parametrize(
    "at",
    [
        None,
        42,
        "2026-01-15",
        "2026-02-30T09:30:00+08:00",
        "2026-01-15T09:30:00Z",
        "2026-01-15T09:30:00.001+08:00",
        AT + "\n",
    ],
)
def test_reject_bad_snapshot_at(at):
    data = snapshot()
    data["snapshot_at"] = at
    with pytest.raises(ValueError):
        evaluate(data)


@pytest.mark.parametrize(
    "domains",
    [
        None,
        [],
        {"operations": OPS, "passenger": PAX},
        {"operations": OPS, "passenger": PAX, "equipment": EQ, "situation": OPS},
        {"operations": OPS, "passenger": PAX, "equipment": None},
        {"operations": None, "passenger": PAX, "equipment": EQ},
    ],
)
def test_reject_bad_domains_shape(domains):
    with pytest.raises(ValueError):
        evaluate({"snapshot_at": AT, "domains": domains})


@pytest.mark.parametrize(
    "field",
    [
        "status",
        "summary",
        "evidence_ids",
        "facts",
    ],
)
def test_conclusion_field_is_required(field):
    conclusion = {k: v for k, v in PAX.items() if k != field}
    with pytest.raises(ValueError):
        evaluate(snapshot(pax=conclusion))


@pytest.mark.parametrize(
    "conclusion",
    [
        {**PAX, "extra": 1},
        {**PAX, "status": "pending_investigation"},
        {**PAX, "status": "unknown"},
        {**PAX, "status": None},
        {**PAX, "summary": None},
        {**PAX, "summary": ""},
        {**PAX, "summary": "   "},
        {**PAX, "summary": "字" * 301},
        {**PAX, "evidence_ids": None},
        {**PAX, "evidence_ids": "PAX-01"},
        {**PAX, "evidence_ids": []},
        {**PAX, "evidence_ids": ["PAX-01", "PAX-02"]},
        {**PAX, "evidence_ids": ["pax-01"]},
        {**PENDING["passenger"], "facts": {}},
        {**PENDING["passenger"], "facts": PAX["facts"]},
        {**PAX, "facts": None},
    ],
)
def test_reject_bad_conclusion(conclusion):
    with pytest.raises(ValueError):
        evaluate(snapshot(pax=conclusion))


@pytest.mark.parametrize(
    "facts",
    [
        None,
        {},
        {**PAX["facts"], "extra": 1},
        {**PAX["facts"], "section_id": None},
        {**PAX["facts"], "section_id": "SEC-1"},
        {**PAX["facts"], "section_id": "sec-01"},
        {**PAX["facts"], "section_id": "SEC-01\n"},
        {**PAX["facts"], "section_id": "SEC-0000001"},
        {**PAX["facts"], "observed_at": "2026-01-15"},
        {**PAX["facts"], "observed_at": "2026-01-15T09:29:30Z"},
        {**PAX["facts"], "observed_at": None},
        {**PAX["facts"], "passenger_count": None},
        {**PAX["facts"], "passenger_count": -1},
        {**PAX["facts"], "passenger_count": True},
        {**PAX["facts"], "passenger_count": "320"},
        {**PAX["facts"], "passenger_count": 3.0},
        {**PAX["facts"], "pressure": None},
        {**PAX["facts"], "pressure": "HIGH"},
        {**PAX["facts"], "pressure": True},
    ],
)
def test_reject_bad_passenger_facts(facts):
    with pytest.raises(ValueError):
        evaluate(snapshot(pax={**PAX, "facts": facts}))


@pytest.mark.parametrize(
    "affected",
    [
        None,
        [],
        "SEC-01",
        ["SEC-01", "SEC-01"],
        ["SEC-01", {}],
        [f"SEC-{i:02d}" for i in range(1, 14)],
        [""],
    ],
)
def test_reject_bad_affected_sections(affected):
    facts = {"section_id": "SEC-01", "affected_sections": affected}
    with pytest.raises(ValueError):
        evaluate(snapshot(ops={**OPS, "facts": facts}))


@pytest.mark.parametrize(
    "facts",
    [
        {**EQ["facts"], "device_id": None},
        {**EQ["facts"], "device_id": "dev-07"},
        {**EQ["facts"], "alarm_code": None},
        {**EQ["facts"], "alarm_code": ""},
    ],
)
def test_reject_bad_equipment_facts(facts):
    with pytest.raises(ValueError):
        evaluate(snapshot(eq={**EQ, "facts": facts}))
