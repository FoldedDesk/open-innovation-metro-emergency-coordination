"""行车记录的结构和停车区间覆盖检查。"""

import re
from datetime import datetime

_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+08:00")
_EVIDENCE = re.compile(r"[A-Z][A-Z0-9_-]{0,63}")
_SECTION = re.compile(r"SEC-[0-9]{2,6}")


def _check_id(value: object, pattern: re.Pattern[str], field: str) -> None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"Invalid {field}")


def evaluate(data: dict) -> dict:
    """Validate one operations snapshot and return checks without inferring a status."""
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
            "affected_sections": None,
            "contains_stop": None,
        }
    if not isinstance(record, dict) or record.keys() != {
        "evidence_id",
        "section_id",
        "affected_sections",
    }:
        raise ValueError("Invalid operations record fields")

    _check_id(record["evidence_id"], _EVIDENCE, "evidence_id")
    _check_id(record["section_id"], _SECTION, "section_id")
    sections = record["affected_sections"]
    if not isinstance(sections, list) or not 1 <= len(sections) <= 12:
        raise ValueError("Expected 1 to 12 affected_sections")
    for section in sections:
        _check_id(section, _SECTION, "affected_sections item")
    if len(set(sections)) != len(sections):
        raise ValueError("Duplicate affected_sections")

    return {
        "evidence_id": record["evidence_id"],
        "section_id": record["section_id"],
        "affected_sections": sections.copy(),
        "contains_stop": record["section_id"] in sections,
    }
