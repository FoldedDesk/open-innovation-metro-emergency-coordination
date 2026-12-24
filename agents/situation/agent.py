"""态势与口径。汇总三域结论，解释演练分级，仅在允许起草时给出唯一口径候选。"""

from copy import deepcopy

_ORDER = ("operations", "passenger", "equipment")
_CN = {"operations": "行车", "passenger": "客运", "equipment": "设备"}

_SYSTEM = (
    "你是模拟区间停车事件的态势汇总员。只依据 domains 的三份域结论和 checks 的核对结果作答，"
    "不得新增、修改或补全任何事实。按判定顺序先检查已确认事件区间是否冲突，再检查是否有未确认域："
    "冲突时用 needs_consultation，有缺项时用 incomplete，两者的 response_level 与 draft 均为 null；"
    "否则用 ready 并按规则给出演练级别。"
    "只返回含 status、summary、rule_id、response_level、draft 的 JSON 对象，draft 只含 text 与 sources："
    "text 必须逐字照录 payload 中已按固定模板渲染的 draft_text（受影响区段按原顺序用顿号连接），"
    'sources 必须为 ["operations"]，不得修改任何字符，不得携带版本号。'
    "summary 用 1 至 300 字说明命中条件或待处理原因。"
    "不得写故障原因、恢复时间或疏散指令，不得控车、下达指令或对外广播。"
)


def _cn_join(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return "、".join(names[:-1]) + "和" + names[-1]


def _derive(data: dict) -> dict:
    """Independently recompute the toolkit's expected result from the raw conclusions."""
    pending = [name for name in _ORDER if data[name]["status"] != "confirmed"]
    sections = {
        name: data[name]["facts"]["section_id"]
        for name in _ORDER
        if data[name]["status"] == "confirmed"
    }
    if len(set(sections.values())) > 1:
        rule_id, level, fields = "R_CONFLICT", None, None
    elif pending:
        rule_id, level, fields = "R_INCOMPLETE", None, None
    else:
        ops, pax, eq = (data[name]["facts"] for name in _ORDER)
        if len(ops["affected_sections"]) >= 2 or pax["pressure"] == "high":
            rule_id, level = "R3", "DEMO_3"
        elif pax["pressure"] == "medium" or eq["alarm_code"] != "NONE":
            rule_id, level = "R2", "DEMO_2"
        else:
            rule_id, level = "R1", "DEMO_1"
        fields = {
            "section_id": ops["section_id"],
            "affected_sections": ops["affected_sections"].copy(),
        }
    return {
        "pending_domains": pending,
        "sections": sections,
        "rule_id": rule_id,
        "response_level": level,
        "draft_fields": fields,
    }


def _render(fields: dict) -> str:
    """Byte-identical with app.contracts.render_draft, rebuilt only from checked facts."""
    return (
        f"【演练草稿·待审核】列车在 {fields['section_id']} 区间停车，受影响区段为 "
        f"{'、'.join(fields['affected_sections'])}。后续信息以授权岗位发布为准。"
    )


def _blocked_summary(derived: dict) -> str:
    if derived["rule_id"] == "R_CONFLICT":
        groups: dict = {}
        for name, section in derived["sections"].items():
            groups.setdefault(section, []).append(_CN[name])
        detail = "，".join(f"{_cn_join(names)}记录关联 {sec}" for sec, names in groups.items())
        return f"{detail}，事件区间冲突，待会商。"
    pending = _cn_join([_CN[name] for name in derived["pending_domains"]])
    return f"{pending}待确认，暂缓分级和起草。"


def _ready_summary(data: dict, derived: dict) -> str:
    rule = derived["rule_id"]
    if rule == "R1":
        reason = "单区段、低压力且无告警"
    else:
        pax = data["passenger"]["facts"]
        reasons = []
        if rule == "R3" and len(data["operations"]["facts"]["affected_sections"]) >= 2:
            reasons.append("影响多个区段")
        if rule == "R3" and pax["pressure"] == "high":
            reasons.append("客运压力为高")
        if rule == "R2" and pax["pressure"] == "medium":
            reasons.append("客运压力为中")
        if rule == "R2" and data["equipment"]["facts"]["alarm_code"] != "NONE":
            reasons.append("设备有告警")
        reason = "且".join(reasons)
    return f"三域事件区间一致，{reason}，建议演练级别 {derived['response_level']}。"


def _blocked(derived: dict) -> dict:
    """Deterministic outcome for hard blockers; the model is not consulted."""
    status = "needs_consultation" if derived["rule_id"] == "R_CONFLICT" else "incomplete"
    return {
        "status": status,
        "summary": _blocked_summary(derived),
        "rule_id": derived["rule_id"],
        "response_level": None,
        "draft": None,
    }


def _review(candidate: object, data: dict, derived: dict) -> dict:
    """Verify the proposed decision, then render only contract-checked content."""
    if not isinstance(candidate, dict) or candidate.keys() != {
        "status",
        "summary",
        "rule_id",
        "response_level",
        "draft",
    }:
        raise ValueError("Invalid situation output fields")
    summary = candidate["summary"]
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 300:
        raise ValueError("Invalid situation summary")
    if candidate["rule_id"] != derived["rule_id"]:
        raise ValueError("Unverified situation rule")
    if candidate["response_level"] != derived["response_level"]:
        raise ValueError("Unverified situation level")
    status = (
        "ready"
        if derived["response_level"]
        else ("needs_consultation" if derived["rule_id"] == "R_CONFLICT" else "incomplete")
    )
    if candidate["status"] != status:
        raise ValueError("Unverified situation status")
    draft = candidate["draft"]
    if derived["draft_fields"] is not None:
        text = _render(derived["draft_fields"])
        if not isinstance(draft, dict) or draft.keys() != {"text", "sources"}:
            raise ValueError("Invalid situation draft fields")
        if draft["sources"] != ["operations"] or draft["text"] != text:
            raise ValueError("Unverified situation draft")
        # Free text is never trusted; rebuild the draft from the checked fields.
        draft = {"text": text, "sources": ["operations"]}
    elif draft is not None:
        raise ValueError("Blocked situation must not draft")
    return {
        "status": status,
        "summary": _ready_summary(data, derived),
        "rule_id": derived["rule_id"],
        "response_level": derived["response_level"],
        "draft": draft,
    }


async def run(task, *, tools, model) -> dict:
    """Assess one authorized situation task. The caller handles fault fallback."""
    context = task.context
    if context.domain != "situation":
        raise ValueError("Expected a situation task")
    data = context.data
    when = context.snapshot_at
    checks = tools.evaluate({"snapshot_at": when, "domains": deepcopy(data)})
    derived = _derive(data)
    # The toolkit is the sanctioned computation; a mismatch means tampering or a bug.
    if checks != derived:
        raise ValueError("Situation checks disagree with the source")
    if derived["draft_fields"] is None:
        return _blocked(derived)
    # Isolate the model from the evidence used to verify its response.
    payload = {
        "domain": "situation",
        "snapshot_at": when,
        "domains": deepcopy(data),
        "checks": deepcopy(derived),
        "draft_text": _render(derived["draft_fields"]),
    }
    try:
        candidate = await model.generate(system=_SYSTEM, payload=payload)
    except TimeoutError:
        raise
    except Exception as exc:
        raise ValueError("Situation model call failed") from exc
    return _review(candidate, data, derived)
