"""客运域工具包测试。

覆盖任务书自测清单：有符号时差与 0 至 120 秒含两端的时间窗、人数与压力原样
取自样本、整条记录缺失、延迟与未来时间样例、纯函数性，以及编号、区段、时点
和人数压力的契约校验。
"""

from copy import deepcopy

import pytest

from skills.passenger.toolkit import evaluate

SNAPSHOT_AT = "2026-01-15T09:30:00+08:00"

RECORD = {
    "evidence_id": "PAX-01",
    "section_id": "SEC-01",
    "observed_at": "2026-01-15T09:29:30+08:00",
    "passenger_count": 320,
    "pressure": "medium",
}


def call(record, *, snapshot_at=SNAPSHOT_AT):
    return evaluate({"snapshot_at": snapshot_at, "record": record})


def test_normal_sample_is_within_window():
    """正常样例的观测时点比态势时点早 30 秒。"""
    result = call(RECORD)
    assert result == {
        "evidence_id": "PAX-01",
        "section_id": "SEC-01",
        "age_seconds": 30,
        "within_window": True,
        "passenger_count": 320,
        "pressure": "medium",
    }


def test_pressure_change_keeps_sample_count():
    """只改压力标签时人数保持样本值，不按人数推算压力。"""
    result = call({**RECORD, "pressure": "high"})
    assert result["pressure"] == "high"
    assert result["passenger_count"] == 320
    assert result["within_window"] is True


@pytest.mark.parametrize(
    ("observed_at", "expected_age", "expected_window"),
    [
        ("2026-01-15T09:30:00+08:00", 0, True),  # 与态势时点相同
        ("2026-01-15T09:28:00+08:00", 120, True),  # 恰好 120 秒，可确认
        ("2026-01-15T09:27:59+08:00", 121, False),  # 超出 1 秒
        ("2026-01-15T09:25:00+08:00", 300, False),  # 延迟样例
        ("2026-01-15T09:30:01+08:00", -1, False),  # 观测晚于态势时点
        ("2026-01-15T00:00:00+08:00", 34200, False),  # 同日早间样本
    ],
)
def test_age_seconds_is_signed_and_window_is_inclusive(observed_at, expected_age, expected_window):
    result = call({**RECORD, "observed_at": observed_at})
    assert result["age_seconds"] == expected_age
    assert result["within_window"] is expected_window


def test_age_is_not_absolute():
    """未来时间样本必须保留负号，不能取绝对值。"""
    assert call({**RECORD, "observed_at": "2026-01-15T09:30:01+08:00"})["age_seconds"] == -1


def test_missing_record_keeps_all_keys_null():
    result = call(None)
    assert set(result) == {
        "evidence_id",
        "section_id",
        "age_seconds",
        "within_window",
        "passenger_count",
        "pressure",
    }
    assert all(value is None for value in result.values())


def test_count_zero_is_valid_and_distinct_from_missing():
    """0 人是样本给出的事实，不能与整条记录缺失混为一谈。"""
    result = call({**RECORD, "passenger_count": 0})
    assert result["passenger_count"] == 0
    assert call(None)["passenger_count"] is None


def test_record_is_kept_intact_and_result_deterministic():
    record = deepcopy(RECORD)
    first = call(record)
    second = call(record)
    assert first == second
    assert record == RECORD  # 输入未被修改


def test_mutating_result_does_not_affect_input_or_next_call():
    """修改一次返回值后，原输入与下一次返回值都不得受影响。"""
    record = deepcopy(RECORD)
    result = call(record)
    result["evidence_id"] = "PAX-FORGED"
    result["section_id"] = "SEC-99"
    result["pressure"] = "high"
    assert record == RECORD  # 输入未被返回值修改波及
    assert call(record) == evaluate({"snapshot_at": SNAPSHOT_AT, "record": RECORD})


def test_section_ids_are_kept_verbatim():
    """不同于 SEC-01 的合法区间应原样保留，不改写、不校验业务含义。"""
    for section in ("SEC-02", "SEC-000001", "SEC-123456"):
        result = call({**RECORD, "section_id": section})
        assert result["section_id"] == section


def test_extra_argument_keys_fail_validation():
    with pytest.raises(ValueError):
        evaluate({"snapshot_at": SNAPSHOT_AT, "record": RECORD, "extra": 1})


def test_missing_argument_key_fails_validation():
    with pytest.raises(ValueError):
        evaluate({"record": None})


def test_non_dict_argument_fails_validation():
    with pytest.raises(ValueError):
        evaluate([SNAPSHOT_AT, RECORD])


def test_unknown_record_field_fails_validation():
    with pytest.raises(ValueError):
        call({**RECORD, "device_id": "DEV-07"})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("evidence_id", "a"),
        ("evidence_id", "pax-01"),
        ("evidence_id", "A" * 65),
        ("section_id", "SEC-1"),
        ("section_id", "sec-01"),
        ("section_id", "STATION-01"),
        ("passenger_count", -1),
        ("passenger_count", 320.0),
        ("passenger_count", "320"),
        ("passenger_count", True),
        ("pressure", "HIGH"),
        ("pressure", "severe"),
        ("pressure", None),
        ("pressure", ["medium"]),  # 不可哈希值不得抛 TypeError
        ("pressure", {"level": "high"}),
        ("pressure", {}),
        ("pressure", 3),
        ("pressure", True),
        ("observed_at", "2026-01-15T09:29:30Z"),
        ("observed_at", "not-a-date"),
        ("observed_at", None),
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
        "",
    ],
)
def test_rejects_invalid_snapshot_at(snapshot_at):
    with pytest.raises(ValueError):
        call(RECORD, snapshot_at=snapshot_at)


def test_conflict_sample_section_is_kept_as_is():
    """冲突样例中客运记录本身完整，应原样保留本域区间。"""
    result = call({**RECORD, "section_id": "SEC-01"})
    assert result["section_id"] == "SEC-01"
    assert result["within_window"] is True
