"""设备域工具包测试。

覆盖任务书自测清单与 Issue #9 的九组非法输入拒绝用例：配对规则、缺失降
级、冲突样例区间保留、纯函数性，以及编号、区段和时点的契约校验。
"""

from copy import deepcopy

import pytest

from skills.equipment.toolkit import evaluate

SNAPSHOT_AT = "2026-01-15T09:30:00+08:00"

RECORD = {
    "evidence_id": "EQ-01",
    "section_id": "SEC-01",
    "device_id": "DEV-07",
    "alarm_code": "ALM-07",
}


def call(record, *, snapshot_at=SNAPSHOT_AT):
    return evaluate({"snapshot_at": snapshot_at, "record": record})


def test_alarm_present_is_confirmed_pair():
    result = call(RECORD)
    assert result == {
        "evidence_id": "EQ-01",
        "section_id": "SEC-01",
        "device_id": "DEV-07",
        "alarm_code": "ALM-07",
        "pair_complete": True,
        "has_alarm": True,
    }


def test_no_alarm_none_still_pairs():
    result = call({**RECORD, "alarm_code": "NONE"})
    assert result["pair_complete"] is True
    assert result["has_alarm"] is False


def test_alarm_unknown_pairs_incomplete():
    result = call({**RECORD, "alarm_code": None})
    assert result["pair_complete"] is False
    assert result["has_alarm"] is None
    assert result["evidence_id"] == "EQ-01"


def test_device_unknown_pairs_incomplete():
    result = call({**RECORD, "device_id": None})
    assert result["pair_complete"] is False
    assert result["has_alarm"] is None


def test_missing_record_keeps_all_keys_null():
    result = call(None)
    assert set(result) == {
        "evidence_id",
        "section_id",
        "device_id",
        "alarm_code",
        "pair_complete",
        "has_alarm",
    }
    assert all(value is None for value in result.values())


def test_record_is_kept_intact_and_result_deterministic():
    record = deepcopy(RECORD)
    first = call(record)
    second = call(record)
    assert first == second
    assert record == RECORD  # 输入未被修改


def test_extra_argument_keys_fail_validation():
    with pytest.raises(ValueError):
        evaluate({"snapshot_at": SNAPSHOT_AT, "record": RECORD, "extra": 1})


def test_missing_argument_key_fails_validation():
    with pytest.raises(ValueError):
        evaluate({"record": None})


def test_unknown_record_field_fails_validation():
    with pytest.raises(ValueError):
        call({**RECORD, "device_id_extra": "X"})


def test_conflict_sample_record_is_confirmed_as_is():
    """冲突样例中设备记录完整，应确认并原样保留 SEC-02。"""
    result = call({**RECORD, "section_id": "SEC-02"})
    assert result["pair_complete"] is True
    assert result["has_alarm"] is True
    assert result["section_id"] == "SEC-02"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("device_id", " "),
        ("alarm_code", " "),
        ("alarm_code", "none"),
        ("alarm_code", "A" * 65),
        ("evidence_id", "a"),
        ("section_id", "SEC-1"),
    ],
)
def test_rejects_invalid_record_fields(field, value):
    with pytest.raises(ValueError):
        call({**RECORD, field: value})


@pytest.mark.parametrize(
    "snapshot_at",
    [
        "2026-02-30T09:30:00+08:00",
        "2026-01-15T09:30:00Z",
        "not-a-date",
    ],
)
def test_rejects_invalid_snapshot_at(snapshot_at):
    with pytest.raises(ValueError):
        call(RECORD, snapshot_at=snapshot_at)
