"""客运研判 Agent：核对客流样本能否用于本次研判。

只读本域记录（``task.context.data``，允许为 ``null``），通过专属工具包
``tools.evaluate`` 检查样本时效，返回 ``domains.passenger`` 对象。不读取其他域
数据、不定级、不起草口径。时间窗是硬性条件，不满足时直接降级，不用模型补造证据。
"""

from __future__ import annotations

_DOMAIN = "passenger"

_PRESSURE_LABEL = {"low": "低", "medium": "中", "high": "高"}


class DomainError(Exception):
    """任务域与客运域不符时抛出，由编排层记录并降级。"""


def _pending(summary: str, evidence: list[str]) -> dict:
    return {
        "status": "pending_verification",
        "summary": summary,
        "evidence_ids": evidence,
        "facts": None,
    }


def _summary(result: dict) -> str:
    if not result["within_window"]:
        age = result["age_seconds"]
        if age < 0:
            return "观测时间晚于态势时点，客流样本待核实。"
        return f"样本延迟 {age} 秒，客流量级和疏散压力待核实。"
    label = _PRESSURE_LABEL[result["pressure"]]
    return f"样本记录 {result['passenger_count']} 人，模拟疏散压力为{label}。"


async def run(task, *, tools, model) -> dict:
    """执行一次客运域研判。

    每次调用只返回 ``status``、``summary``、``evidence_ids``、``facts`` 四个
    键的对象。确认时 ``facts`` 等于本域记录去掉 ``evidence_id`` 的内容，不混入
    工具计算出的时差等辅助字段；待核实时 ``facts`` 为 ``null``，有记录仍保留
    本域证据编号，整条记录缺失时用空数组。
    """
    context = task.context
    if context.domain != _DOMAIN:
        raise DomainError(f"客运 Agent 只接受 passenger 任务，收到 {context.domain!r}")

    data = context.data
    result = tools.evaluate({"snapshot_at": context.snapshot_at, "record": data})

    if data is None:
        return _pending("缺少客流记录，客流量级和疏散压力待核实。", [])

    evidence_ids = [data["evidence_id"]]
    if not result["within_window"]:
        # 硬性时间窗不满足时直接降级，模型无权推翻。
        return _pending(_summary(result), evidence_ids)

    # 确认时逐字段复制记录并去掉 evidence_id，不混入工具的辅助字段。
    return {
        "status": "confirmed",
        "summary": _summary(result),
        "evidence_ids": evidence_ids,
        "facts": {
            "section_id": result["section_id"],
            "observed_at": data["observed_at"],
            "passenger_count": data["passenger_count"],
            "pressure": data["pressure"],
        },
    }
