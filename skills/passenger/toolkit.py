"""客流记录的结构和样本时效检查。"""

import re
from datetime import datetime

_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+08:00")
_EVIDENCE = re.compile(r"[A-Z][A-Z0-9_-]{0,63}")
_SECTION = re.compile(r"SEC-[0-9]{2,6}")
_PRESSURE = {"low", "medium", "high"}
# 样本可采信的时间窗，含两端。
_WINDOW_SECONDS = 120


def _check_id(value: object, pattern: re.Pattern, field: str) -> None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"Invalid {field}")


def evaluate(data: dict) -> dict:
    """Validate one passenger snapshot and return timeliness checks without inferring a status."""
    if not isinstance(data, dict) or data.keys() != {"snapshot_at", "record"}:
        raise ValueError("Expected only snapshot_at and record")
    snapshot = data["snapshot_at"]
    if not isinstance(snapshot, str) or not _TIMESTAMP.fullmatch(snapshot):
        raise ValueError("Invalid snapshot_at")
    # The format alone does not rule out impossible dates such as February 30.
    snapshot_at = datetime.fromisoformat(snapshot)

    record = data["record"]
    if record is None:
        return {
            "evidence_id": None,
            "section_id": None,
            "age_seconds": None,
            "within_window": None,
            "passenger_count": None,
            "pressure": None,
        }
    if not isinstance(record, dict) or record.keys() != {
        "evidence_id",
        "section_id",
        "observed_at",
        "passenger_count",
        "pressure",
    }:
        raise ValueError("Invalid passenger record fields")

    _check_id(record["evidence_id"], _EVIDENCE, "evidence_id")
    _check_id(record["section_id"], _SECTION, "section_id")

    observed_at = record["observed_at"]
    if not isinstance(observed_at, str) or not _TIMESTAMP.fullmatch(observed_at):
        raise ValueError("Invalid observed_at")
    datetime.fromisoformat(observed_at)

    count = record["passenger_count"]
    # bool is a subclass of int, so it must be rejected explicitly.
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise ValueError("Invalid passenger_count")

    pressure = record["pressure"]
    # Check the type first: unhashable values like lists raise TypeError on set lookup.
    if not isinstance(pressure, str) or pressure not in _PRESSURE:
        raise ValueError("Invalid pressure")

    # Signed elapsed seconds: negative means the sample is newer than the snapshot.
    age_seconds = int((snapshot_at - datetime.fromisoformat(observed_at)).total_seconds())
    return {
        "evidence_id": record["evidence_id"],
        "section_id": record["section_id"],
        "age_seconds": age_seconds,
        "within_window": 0 <= age_seconds <= _WINDOW_SECONDS,
        "passenger_count": count,
        "pressure": pressure,
    }
