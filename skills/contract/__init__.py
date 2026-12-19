"""Six-field delegation contract and evidence checks."""

from datetime import datetime
from typing import Any, Self

from pydantic import ValidationError, model_validator

from app.contracts import (
    PENDING,
    Domain,
    Domains,
    Equipment,
    EquipmentRecord,
    Identity,
    Operations,
    OperationsRecord,
    Passenger,
    PassengerRecord,
    Strict,
    Text,
)

RECORDS = {
    "operations": OperationsRecord,
    "passenger": PassengerRecord,
    "equipment": EquipmentRecord,
}
RESULTS = {"operations": Operations, "passenger": Passenger, "equipment": Equipment}
GOALS = {
    "operations": "核对区间停车及影响范围",
    "passenger": "核对客流人数、时效与模拟压力",
    "equipment": "核对设备与告警归属",
    "situation": "核对三域结论并提出唯一演练口径",
}
CRITERIA = {
    "operations": "核对影响清单和停车区间",
    "passenger": "核对观测时点、人数和压力",
    "equipment": "核对设备编号与告警码",
    "situation": "核对分级、事实来源及草稿阻断规则",
}


class Context(Identity):
    domain: Domain
    data: dict[str, Any] | None

    @model_validator(mode="after")
    def scope(self) -> Self:
        if self.domain == "situation":
            Domains.model_validate(self.data)
        elif self.data is not None:
            RECORDS[self.domain].model_validate(self.data)
        return self


class Permissions(Strict):
    read: Text
    write: Text
    tool: Text


def grants(domain):
    upper = domain == "situation"
    return Permissions(
        read="domains" if upper else f"inputs.{domain}",
        write="situation" if upper else f"domains.{domain}",
        tool=f"skills/{domain}",
    )


class Delegation(Strict):
    goal: Text
    context: Context
    permissions: Permissions
    expected_output: Text
    completion_criteria: Text
    failure_behavior: Text

    @model_validator(mode="after")
    def enforce(self) -> Self:
        domain = self.context.domain
        if self.permissions != grants(domain):
            raise ValueError("permissions")
        if self.expected_output != f"#/$defs/{domain}":
            raise ValueError("expected_output")
        if self.failure_behavior != PENDING.get(domain, "block_draft"):
            raise ValueError("failure_behavior")
        return self


def delegate(identity, domain, data):
    return Delegation(
        goal=GOALS[domain],
        context=Context(**identity, domain=domain, data=data),
        permissions=grants(domain),
        expected_output=f"#/$defs/{domain}",
        completion_criteria=CRITERIA[domain],
        failure_behavior=PENDING.get(domain, "block_draft"),
    )


def validate_delegation(task):
    try:
        Delegation.model_validate(task)
    except ValidationError as exc:
        errors = []
        for e in exc.errors(include_input=False):
            field = ".".join(map(str, e["loc"]))
            if not field:
                field = (
                    e["msg"].removeprefix("Value error, ") if e["type"] == "value_error" else "task"
                )
            errors.append(
                {
                    "field": field,
                    "message": "缺失必填项"
                    if e["type"] == "missing"
                    else "字段、数据范围或授权不符合委托约定",
                }
            )
        return {"valid": False, "errors": errors}
    return {"valid": True, "errors": []}


def check_evidence(domain, result, record, snapshot_at):
    """Recheck the returned object against the original record, never a model's copy."""
    checked = RESULTS[domain].model_validate(result)
    if checked.evidence_ids != ([record["evidence_id"]] if record else []):
        raise ValueError("证据编号不匹配")
    if checked.status == "confirmed":
        if not record or checked.facts.model_dump() != {
            k: v for k, v in record.items() if k != "evidence_id"
        }:
            raise ValueError("事实不匹配")
        if domain == "operations" and record["section_id"] not in record["affected_sections"]:
            raise ValueError("停车区间不在影响清单")
        if domain == "passenger":
            age = (
                datetime.fromisoformat(snapshot_at) - datetime.fromisoformat(record["observed_at"])
            ).total_seconds()
            if not 0 <= age <= 120:
                raise ValueError("客流记录超出采信窗口")
    return checked.model_dump()
