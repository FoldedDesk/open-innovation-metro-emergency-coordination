"""设备域工具包测试。

覆盖任务书自测清单：ALM-07 / NONE / null 三种告警码、设备编号缺失、整条记录
缺失、证据与区间保留、纯函数性（相同输入结果一致、输入不被修改）。
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolkit import evaluate  # noqa: E402

SNAPSHOT_AT = "2026-01-15T09:30:00+08:00"

RECORD = {
    "evidence_id": "EQ-01",
    "section_id": "SEC-01",
    "device_id": "DEV-07",
    "alarm_code": "ALM-07",
}


def call(record):
    return evaluate({"snapshot_at": SNAPSHOT_AT, "record": record})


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
    record = {**RECORD, "alarm_code": "NONE"}
    result = call(record)
    assert result["pair_complete"] is True
    assert result["has_alarm"] is False


def test_alarm_unknown_pairs_incomplete():
    record = {**RECORD, "alarm_code": None}
    result = call(record)
    assert result["pair_complete"] is False
    assert result["has_alarm"] is None
    assert result["evidence_id"] == "EQ-01"


def test_device_unknown_pairs_incomplete():
    record = {**RECORD, "device_id": None}
    result = call(record)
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
    record = copy.deepcopy(RECORD)
    first = call(record)
    second = call(record)
    assert first == second
    assert record == RECORD  # 输入未被修改


def test_extra_argument_keys_fail_validation():
    data = {"snapshot_at": SNAPSHOT_AT, "record": RECORD, "extra": 1}
    try:
        evaluate(data)
    except ValueError:
        pass
    else:
        raise AssertionError("缺少额外字段校验")


def test_missing_argument_key_fails_validation():
    try:
        evaluate({"record": None})
    except ValueError:
        pass
    else:
        raise AssertionError("缺少参数键校验")


def test_unknown_record_field_fails_validation():
    record = {**RECORD, "device_id_extra": "X"}
    try:
        call(record)
    except ValueError:
        pass
    else:
        raise AssertionError("record 额外字段应校验失败")


def test_conflict_sample_record_is_confirmed_as_is():
    """冲突样例中设备记录完整，应确认并原样保留 SEC-02。"""
    record = {**RECORD, "section_id": "SEC-02"}
    result = call(record)
    assert result["pair_complete"] is True
    assert result["has_alarm"] is True
    assert result["section_id"] == "SEC-02"
