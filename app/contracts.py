"""CASE 45 v1.0 transport models. Never coerce or silently drop input fields."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, revalidate_instances="always")


def timestamp(value: str) -> str:
    datetime.fromisoformat(value)
    return value


Id = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_-]{0,63}$")]
Section = Annotated[str, Field(pattern=r"^SEC-[0-9]{2,6}$")]
Stamp = Annotated[
    str,
    Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+08:00$"),
    AfterValidator(timestamp),
]
Text = Annotated[str, Field(pattern=r"\S", max_length=300)]
Domain = Literal["operations", "passenger", "equipment", "situation"]
PENDING = {
    "operations": "pending_collection",
    "passenger": "pending_verification",
    "equipment": "pending_investigation",
}


class Identity(Strict):
    schema_version: Literal["1.0"]
    event_id: Id
    snapshot_at: Stamp
    run_id: Id


class OperationsFacts(Strict):
    section_id: Section
    affected_sections: list[Section] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len(set(self.affected_sections)) != len(self.affected_sections):
            raise ValueError("影响区段不能重复")
        return self


class PassengerFacts(Strict):
    section_id: Section
    observed_at: Stamp
    passenger_count: int = Field(ge=0)
    pressure: Literal["low", "medium", "high"]


class EquipmentFacts(Strict):
    section_id: Section
    device_id: Id
    alarm_code: Id


class OperationsRecord(OperationsFacts):
    evidence_id: Id


class PassengerRecord(PassengerFacts):
    evidence_id: Id


class EquipmentRecord(Strict):
    evidence_id: Id
    section_id: Section
    device_id: Id | None
    alarm_code: Id | None


class Inputs(Strict):
    operations: OperationsRecord | None
    passenger: PassengerRecord | None
    equipment: EquipmentRecord | None

    @model_validator(mode="after")
    def distinct(self) -> Self:
        ids = [rec.evidence_id for rec in (self.operations, self.passenger, self.equipment) if rec]
        if len(ids) != len(set(ids)):
            raise ValueError("同一次运行的证据编号不能重复")
        return self


class AnalysisRequest(Identity):
    inputs: Inputs


class Conclusion(Strict):
    summary: Text
    evidence_ids: list[Id] = Field(max_length=1)

    @model_validator(mode="after")
    def complete(self) -> Self:
        if (self.status == "confirmed") != (self.facts is not None):
            raise ValueError("状态与事实不一致")
        if self.status == "confirmed" and not self.evidence_ids:
            raise ValueError("缺少证据")
        return self


class Operations(Conclusion):
    status: Literal["confirmed", "pending_collection"]
    facts: OperationsFacts | None


class Passenger(Conclusion):
    status: Literal["confirmed", "pending_verification"]
    facts: PassengerFacts | None


class Equipment(Conclusion):
    status: Literal["confirmed", "pending_investigation"]
    facts: EquipmentFacts | None


class Domains(Strict):
    operations: Operations
    passenger: Passenger
    equipment: Equipment


class DraftCandidate(Strict):
    text: Text
    sources: list[Literal["operations"]] = Field(min_length=1, max_length=1)


class Draft(DraftCandidate):
    version: int = Field(ge=1)


class SituationCandidate(Strict):
    status: Literal["ready", "needs_consultation", "incomplete"]
    summary: Text
    rule_id: Literal["R1", "R2", "R3", "R_ERROR", "R_INCOMPLETE", "R_CONFLICT"]
    response_level: Literal["DEMO_1", "DEMO_2", "DEMO_3"] | None
    draft: DraftCandidate | None

    @model_validator(mode="after")
    def consistency(self) -> Self:
        level = {"R1": "DEMO_1", "R2": "DEMO_2", "R3": "DEMO_3"}.get(self.rule_id)
        expected = (
            "ready"
            if level
            else ("needs_consultation" if self.rule_id == "R_CONFLICT" else "incomplete")
        )
        if (
            self.status != expected
            or self.response_level != level
            or bool(level) != bool(self.draft)
        ):
            raise ValueError("规则、状态、级别和草稿不匹配")
        return self


class Situation(SituationCandidate):
    draft: Draft | None


def rule_for(domains: Domains) -> str:
    """Independent check of the suggested rule, including conflict before missing data."""
    ops, pax, eq = domains.operations.facts, domains.passenger.facts, domains.equipment.facts
    if len({x.section_id for x in (ops, pax, eq) if x}) > 1:
        return "R_CONFLICT"
    if not (ops and pax and eq):
        return "R_INCOMPLETE"
    if len(ops.affected_sections) >= 2 or pax.pressure == "high":
        return "R3"
    if pax.pressure == "medium" or eq.alarm_code != "NONE":
        return "R2"
    return "R1"


def render_draft(facts: OperationsFacts) -> str:
    return (
        f"【演练草稿·待审核】列车在 {facts.section_id} 区间停车，受影响区段为 "
        f"{'、'.join(facts.affected_sections)}。后续信息以授权岗位发布为准。"
    )


class AnalysisResult(Identity):
    mode: Literal["replay", "model"]
    domains: Domains
    situation: Situation

    @model_validator(mode="after")
    def consistent(self) -> Self:
        expected = rule_for(self.domains)
        if self.situation.rule_id != expected and not (
            expected in ("R1", "R2", "R3") and self.situation.rule_id == "R_ERROR"
        ):
            raise ValueError("分级和域结论不一致")
        if self.situation.draft and self.situation.draft.text != render_draft(
            self.domains.operations.facts
        ):
            raise ValueError("草稿与已确认事实不一致")
        return self
