"""三域结论的冲突、缺项与演练分级检查。"""

import re
from datetime import datetime

_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+08:00")
_ID = re.compile(r"[A-Z][A-Z0-9_-]{0,63}")
_SECTION = re.compile(r"SEC-[0-9]{2,6}")
_ORDER = ("operations", "passenger", "equipment")
_PENDING = {
    "operations": "pending_collection",
    "passenger": "pending_verification",
    "equipment": "pending_investigation",
}
_FACT_KEYS = {
    "operations": {"section_id", "affected_sections"},
    "passenger": {"section_id", "observed_at", "passenger_count", "pressure"},
    "equipment": {"section_id", "device_id", "alarm_code"},
}


def _check_id(value: object, field: str) -> None:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"Invalid {field}")


def _check_section(value: object, field: str) -> None:
    if not isinstance(value, str) or not _SECTION.fullmatch(value):
        raise ValueError(f"Invalid {field}")


def _check_summary(value: object, domain: str) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 300:
        raise ValueError(f"Invalid {domain} summary")


def _check_facts(domain: str, facts: dict) -> dict:
    """Copy the confirmed facts this toolkit is allowed to read."""
    if not isinstance(facts, dict) or facts.keys() != _FACT_KEYS[domain]:
        raise ValueError(f"Invalid {domain} facts fields")
    _check_section(facts["section_id"], f"{domain} section_id")
    checked: dict = {"section_id": facts["section_id"]}
    if domain == "operations":
        sections = facts["affected_sections"]
        if not isinstance(sections, list) or not 1 <= len(sections) <= 12:
            raise ValueError("Expected 1 to 12 affected_sections")
        for section in sections:
            _check_section(section, "affected_sections item")
        if len(set(sections)) != len(sections):
            raise ValueError("Duplicate affected_sections")
        checked["affected_sections"] = sections.copy()
    elif domain == "passenger":
        observed = facts["observed_at"]
        if not isinstance(observed, str) or not _TIMESTAMP.fullmatch(observed):
            raise ValueError("Invalid passenger observed_at")
        datetime.fromisoformat(observed)
        count = facts["passenger_count"]
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValueError("Invalid passenger_count")
        if facts["pressure"] not in ("low", "medium", "high"):
            raise ValueError("Invalid pressure")
        checked.update(
            observed_at=observed, passenger_count=count, pressure=facts["pressure"]
        )
    else:
        _check_id(facts["device_id"], "device_id")
        _check_id(facts["alarm_code"], "alarm_code")
        checked.update(device_id=facts["device_id"], alarm_code=facts["alarm_code"])
    return checked


def _check_conclusion(domain: str, conclusion: object) -> dict | None:
    """Validate one domain conclusion and return its confirmed facts, or None."""
    if not isinstance(conclusion, dict) or conclusion.keys() != {
        "status",
        "summary",
        "evidence_ids",
        "facts",
    }:
        raise ValueError(f"Invalid {domain} conclusion fields")
    status = conclusion["status"]
    if status != "confirmed" and status != _PENDING[domain]:
        raise ValueError(f"Invalid {domain} status")
    _check_summary(conclusion["summary"], domain)
    ids = conclusion["evidence_ids"]
    if not isinstance(ids, list) or len(ids) > 1:
        raise ValueError(f"Invalid {domain} evidence_ids")
    for evidence in ids:
        _check_id(evidence, f"{domain} evidence_id")
    facts = conclusion["facts"]
    if status != "confirmed":
        if facts is not None:
            raise ValueError(f"Pending {domain} conclusion must have null facts")
        return None
    if not ids:
        raise ValueError(f"Confirmed {domain} conclusion lacks evidence")
    return _check_facts(domain, facts)


def evaluate(data: dict) -> dict:
    """Match conflict, missing data and grading rules in the contract order."""
    if not isinstance(data, dict) or data.keys() != {"snapshot_at", "domains"}:
        raise ValueError("Expected only snapshot_at and domains")
    snapshot = data["snapshot_at"]
    if not isinstance(snapshot, str) or not _TIMESTAMP.fullmatch(snapshot):
        raise ValueError("Invalid snapshot_at")
    # The format alone does not rule out impossible dates such as February 30.
    datetime.fromisoformat(snapshot)

    domains = data["domains"]
    if not isinstance(domains, dict) or domains.keys() != set(_ORDER):
        raise ValueError("Expected exactly operations, passenger and equipment")
    facts = {name: _check_conclusion(name, domains[name]) for name in _ORDER}

    pending = [name for name in _ORDER if facts[name] is None]
    sections = {name: item["section_id"] for name, item in facts.items() if item}
    # Contract order: conflict first, then missing data. R_ERROR stays with the orchestrator.
    if len(set(sections.values())) > 1:
        rule_id, response_level, draft_fields = "R_CONFLICT", None, None
    elif pending:
        rule_id, response_level, draft_fields = "R_INCOMPLETE", None, None
    else:
        if (
            len(facts["operations"]["affected_sections"]) >= 2
            or facts["passenger"]["pressure"] == "high"
        ):
            rule_id, response_level = "R3", "DEMO_3"
        elif (
            facts["passenger"]["pressure"] == "medium"
            or facts["equipment"]["alarm_code"] != "NONE"
        ):
            rule_id, response_level = "R2", "DEMO_2"
        else:
            rule_id, response_level = "R1", "DEMO_1"
        draft_fields = {
            "section_id": facts["operations"]["section_id"],
            "affected_sections": facts["operations"]["affected_sections"],
        }

    return {
        "pending_domains": pending,
        "sections": sections,
        "rule_id": rule_id,
        "response_level": response_level,
        "draft_fields": draft_fields,
    }
