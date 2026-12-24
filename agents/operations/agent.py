"""行车研判。任务标识和六项委托校验由调度器管理。"""

from copy import deepcopy

_SYSTEM = (
    "你是模拟区间停车事件的行车研判员。只核对 record 与 checks 的证据编号、"
    "停车区间、影响区段及清单是否包含停车区间。不得增加、删除、重排区段。"
    "只输出一个 JSON 对象，顶层严格限定四个字段，不要包装在 operations 中。"
    "若 record 与 checks 一致且 contains_stop 为 true，按以下结构确认。"
    '{"status":"confirmed","summary":"核对依据","evidence_ids":["原证据编号"],'
    '"facts":{"section_id":"原停车区间","affected_sections":["原影响区段"]}}。'
    "把示意值换成输入值。evidence_ids 必须等于 [record.evidence_id]。"
    "facts 只复制 record.section_id 和完整的 record.affected_sections 数组，"
    "不得在 facts 中输出 evidence_id 或 contains_stop。"
    "若证据不足，将 status 设为 pending_collection，facts 设为 null，保留原证据数组。"
    "两种状态下 summary 均用 1 至 300 字说明核对依据。"
    "不得推断原因、恢复时间、客流或设备情况，不得定级、控车或广播。"
)


class InvalidOperationsFields(ValueError):
    """The candidate has missing or extra fields."""


class InvalidOperationsSummary(ValueError):
    """The explanation is absent or out of bounds."""


class InvalidOperationsEvidence(ValueError):
    """The candidate does not cite the original record."""


class InvalidOperationsStatus(ValueError):
    """The candidate uses an unknown status or confirms facts while pending."""


class InvalidOperationsFacts(ValueError):
    """The section, affected list or list order differs from the input."""


def _pending(summary: str, evidence: list[str]) -> dict:
    return {
        "status": "pending_collection",
        "summary": summary,
        "evidence_ids": evidence,
        "facts": None,
    }


def _review(candidate: dict, record: dict) -> dict:
    """Verify the proposed decision, then render only checked domain facts."""
    if not isinstance(candidate, dict) or candidate.keys() != {
        "status",
        "summary",
        "evidence_ids",
        "facts",
    }:
        raise InvalidOperationsFields
    summary = candidate["summary"]
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 300:
        raise InvalidOperationsSummary
    evidence = [record["evidence_id"]]
    if candidate["evidence_ids"] != evidence:
        raise InvalidOperationsEvidence
    if candidate["status"] == "pending_collection":
        if candidate["facts"] is not None:
            raise InvalidOperationsStatus
        return _pending("本次研判未能确认影响范围，请补采行车记录。", evidence)
    if candidate["status"] != "confirmed":
        raise InvalidOperationsStatus

    section = record["section_id"]
    affected = record["affected_sections"].copy()
    facts = {"section_id": section, "affected_sections": affected}
    if candidate["facts"] != facts:
        raise InvalidOperationsFacts
    # Free text may contain unsupported claims even when structured fields match.
    return {
        "status": "confirmed",
        "summary": f"已确认 {section} 区间停车，影响范围为 {'、'.join(affected)}。",
        "evidence_ids": evidence,
        "facts": facts,
    }


async def run(task, *, tools, model) -> dict:
    """Assess one authorized operations task. The caller handles fault fallback."""
    context = task.context
    if context.domain != "operations":
        raise ValueError("Expected an operations task")
    record = context.data
    when = context.snapshot_at
    checks = tools.evaluate({"snapshot_at": when, "record": deepcopy(record)})
    if record is None:
        return _pending("缺少行车记录，影响区段待采集。", [])

    if not isinstance(checks, dict) or checks.keys() != {
        "section_id",
        "affected_sections",
        "evidence_id",
        "contains_stop",
    }:
        raise ValueError("Invalid operations checks")
    if {key: checks[key] for key in checks if key != "contains_stop"} != record:
        raise ValueError("Operations checks disagree with the source")
    if checks["contains_stop"] is not (record["section_id"] in record["affected_sections"]):
        raise ValueError("Inconsistent coverage check")
    if not checks["contains_stop"]:
        return _pending("影响清单未包含停车区间，请补采行车记录。", [record["evidence_id"]])

    # Isolate the model from the evidence used to verify its response.
    payload = {
        "domain": "operations",
        "snapshot_at": when,
        "record": deepcopy(record),
        "checks": deepcopy(checks),
    }
    try:
        candidate = await model.generate(system=_SYSTEM, payload=payload)
    except TimeoutError:
        raise
    except Exception as exc:
        raise ValueError("Operations model call failed") from exc
    return _review(candidate, record)
