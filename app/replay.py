"""Offline candidates for teaching scenarios. Never used in model mode."""

from datetime import datetime

from app.contracts import PENDING, Domains, render_draft, rule_for


def blocked(domains, *, failed=False):
    """Hard blockers take precedence even when the situation task failed."""
    rule = rule_for(domains)
    if rule == "R_CONFLICT":
        status, reason = "needs_consultation", "已确认的事件区间不一致，待会商。"
    elif rule == "R_INCOMPLETE":
        status, reason = "incomplete", "仍有专业域待确认，暂缓分级和起草。"
    elif failed:
        rule, status, reason = "R_ERROR", "incomplete", "上层研判未通过复核，暂缓分级和起草。"
    else:
        return None
    return {
        "status": status,
        "summary": reason,
        "rule_id": rule,
        "response_level": None,
        "draft": None,
    }


def _situation(data):
    domains = Domains.model_validate(data)
    if stop := blocked(domains):
        return stop
    rule = rule_for(domains)
    level = "DEMO_" + rule[-1]
    reason = {
        "R1": "单区段、低压力且无告警",
        "R2": "模拟压力为中或存在设备告警",
        "R3": "影响多个区段或模拟压力为高",
    }[rule]
    return {
        "status": "ready",
        "summary": f"三域事件区间一致，{reason}，建议演练级别 {level}。",
        "rule_id": rule,
        "response_level": level,
        "draft": {"text": render_draft(domains.operations.facts), "sources": ["operations"]},
    }


def candidate(payload):
    domain = payload["domain"]
    if domain == "situation":
        return _situation(payload["domains"])
    rec = payload["record"]
    ids = [rec["evidence_id"]] if rec else []

    def pending(reason):
        return {"status": PENDING[domain], "summary": reason, "evidence_ids": ids, "facts": None}

    if not rec:
        return pending("缺少本域记录，待补全。")
    if domain == "operations":
        if rec["section_id"] not in rec["affected_sections"]:
            return pending("影响清单不含停车区间。")
        summary = "影响清单包含停车区间。"
    elif domain == "passenger":
        age = int(
            (
                datetime.fromisoformat(payload["snapshot_at"])
                - datetime.fromisoformat(rec["observed_at"])
            ).total_seconds()
        )
        if age < 0:
            return pending("观测时间晚于态势时点，客流样本待核实。")
        if age > 120:
            return pending(f"样本延迟 {age} 秒，客流量级和疏散压力待核实。")
        label = {"low": "低", "medium": "中", "high": "高"}[rec["pressure"]]
        summary = f"样本记录 {rec['passenger_count']} 人，模拟疏散压力为{label}。"
    elif domain == "equipment":
        device, alarm = rec["device_id"], rec["alarm_code"]
        if not device or not alarm:
            return pending("设备编号或告警码缺失，设备情况待排查。")
        summary = (
            f"{device} 明确无告警。"
            if alarm == "NONE"
            else f"{device} 收到 {alarm} 告警，故障原因尚未确认。"
        )
    else:
        raise ValueError("未知回放域")
    facts = {k: v for k, v in rec.items() if k != "evidence_id"}
    return {"status": "confirmed", "summary": summary, "evidence_ids": ids, "facts": facts}


async def stand_in(task, *, tools, model):
    """Only used for an absent teammate module pair in local replay."""
    ctx = task.context
    key = "domains" if ctx.domain == "situation" else "record"
    return await model.generate(
        system="离线联调替身",
        payload={"domain": ctx.domain, "snapshot_at": ctx.snapshot_at, key: ctx.data},
    )
