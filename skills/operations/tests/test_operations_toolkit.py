from copy import deepcopy

import pytest

from skills.operations.toolkit import evaluate

AT = "2026-01-15T09:30:00+08:00"
RECORD = {
    "evidence_id": "OPS-01",
    "section_id": "SEC-01",
    "affected_sections": ["SEC-02", "SEC-01"],
}


def test_order_and_input_isolation():
    data = {"snapshot_at": AT, "record": deepcopy(RECORD)}
    result = evaluate(data)
    assert result == evaluate(data) == {**RECORD, "contains_stop": True}
    result["affected_sections"].reverse()
    assert data == {"snapshot_at": AT, "record": RECORD}


def test_unlisted_stop_is_not_added():
    record = {**RECORD, "section_id": "SEC-03"}
    assert evaluate({"snapshot_at": AT, "record": record}) == {**record, "contains_stop": False}


def test_null_is_not_false():
    assert evaluate({"snapshot_at": AT, "record": None}) == {
        "evidence_id": None,
        "section_id": None,
        "affected_sections": None,
        "contains_stop": None,
    }


def test_valid_upper_bounds():
    record = {
        "evidence_id": "X" * 64,
        "section_id": "SEC-000011",
        "affected_sections": [f"SEC-{i:06d}" for i in range(12)],
    }
    assert evaluate({"record": record, "snapshot_at": AT})["contains_stop"] is True


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {},
        {"snapshot_at": AT},
        {"record": RECORD},
        {"snapshot_at": AT, "record": RECORD, "passenger": {}},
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
def test_reject_bad_timestamp(at):
    with pytest.raises(ValueError):
        evaluate({"snapshot_at": at, "record": None})


@pytest.mark.parametrize(
    "record",
    [
        [],
        {"section_id": "SEC-01"},
        {**RECORD, "device_id": "DEV-07"},
        {**RECORD, "evidence_id": "A" * 65},
        {**RECORD, "evidence_id": "ops"},
        {**RECORD, "section_id": "SEC-1"},
        {**RECORD, "section_id": "SEC-０１"},
        {**RECORD, "section_id": "SEC-01\n"},
        {**RECORD, "section_id": "SEC-0000001"},
        {**RECORD, "affected_sections": []},
        {**RECORD, "affected_sections": ["SEC-01", "SEC-01"]},
        {**RECORD, "affected_sections": ["SEC-01", {}]},
        {**RECORD, "affected_sections": "SEC-01"},
        {**RECORD, "affected_sections": [f"SEC-{i:02d}" for i in range(13)]},
    ],
)
def test_reject_bad_record(record):
    with pytest.raises(ValueError):
        evaluate({"snapshot_at": AT, "record": record})
