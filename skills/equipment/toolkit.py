"""设备记录的结构和告警码配对检查。"""

import re
from datetime import datetime

_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+08:00")
_ID = re.compile(r"[A-Z][A-Z0-9_-]{0,63}")
_SECTION = re.compile(r"SEC-[0-9]{2,6}")


def _check_id(value: object, field: str, pattern: re.Pattern[str] = _ID) -> None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"Invalid {field}")


def _check_optional_id(value: object, field: str) -> None:
    if value is not None:
        _check_id(value, field)


def evaluate(data: dict) -> dict:
    """Validate one equipment snapshot and return pairing checks without inferring a status."""
    if not isinstance(data, dict) or data.keys() != {"snapshot_at", "record"}:
        raise ValueError("Expected only snapshot_at and record")
    snapshot = data["snapshot_at"]
    if not isinstance(snapshot, str) or not _TIMESTAMP.fullmatch(snapshot):
        raise ValueError("Invalid snapshot_at")
    # The format alone does not rule out impossible dates such as February 30.
    datetime.fromisoformat(snapshot)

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
    if not isinstance(record, dict) or record.keys() != {
        "evidence_id",
        "section_id",
        "device_id",
        "alarm_code",
    }:
        raise ValueError("Invalid equipment record fields")

    _check_id(record["evidence_id"], "evidence_id")
    _check_id(record["section_id"], "section_id", _SECTION)
    _check_optional_id(record["device_id"], "device_id")
    _check_optional_id(record["alarm_code"], "alarm_code")

    device_id = record["device_id"]
    alarm_code = record["alarm_code"]
    pair_complete = device_id is not None and alarm_code is not None
    return {
        "evidence_id": record["evidence_id"],
        "section_id": record["section_id"],
        "device_id": device_id,
        "alarm_code": alarm_code,
        "pair_complete": pair_complete,
        "has_alarm": alarm_code != "NONE" if pair_complete else None,
    }
