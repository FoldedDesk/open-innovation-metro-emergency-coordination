"""设备研判 Agent：核实告警证据能否确认设备故障。

只读本域记录（``task.context.data``，允许为 ``null``），通过专属工具包
``tools.evaluate`` 检查设备编号与告警码是否成对，返回 ``domains.equipment``
对象。不读取其他域数据、不推断停车原因、不定级、不起草口径。
"""

from __future__ import annotations

_DOMAIN = "equipment"


class DomainError(Exception):
    """任务域与设备域不符时抛出，由编排层记录并降级。"""


def _summary(result: dict) -> str:
    if result["pair_complete"]:
        if result["has_alarm"]:
            return (
                f"{result['device_id']} 收到 {result['alarm_code']} 告警，"
                "故障原因尚未确认。"
            )
        return f"{result['device_id']} 无告警，设备情况正常。"
    if result["device_id"] is None:
        return "设备编号不明，告警与设备的对应关系待排查。"
    if result["alarm_code"] is None:
        return f"{result['device_id']} 的告警码缺失，设备情况待排查。"
    return "设备编号与告警码不完整，设备情况待排查。"


async def run(task, *, tools, model) -> dict:
    """执行一次设备域研判。

    每次调用只返回 ``status``、``summary``、``evidence_ids``、``facts`` 四个
    键的对象。确认时 ``facts`` 等于本域记录去掉 ``evidence_id`` 的内容；待
    排查时 ``facts`` 为 ``null``，有记录仍保留本域证据编号。
    """
    context = task.context
    if context.domain != _DOMAIN:
        raise DomainError(f"设备 Agent 只接受 equipment 任务，收到 {context.domain!r}")

    data = context.data
    result = tools.evaluate({"snapshot_at": context.snapshot_at, "record": data})

    if data is None:
        return {
            "status": "pending_investigation",
            "summary": "缺少设备记录，设备情况待排查。",
            "evidence_ids": [],
            "facts": None,
        }

    evidence_ids = [data["evidence_id"]]
    if not result["pair_complete"]:
        return {
            "status": "pending_investigation",
            "summary": _summary(result),
            "evidence_ids": evidence_ids,
            "facts": None,
        }

    # 确认时逐字段复制记录并去掉 evidence_id，不混入工具的辅助字段。
    return {
        "status": "confirmed",
        "summary": _summary(result),
        "evidence_ids": evidence_ids,
        "facts": {
            "section_id": result["section_id"],
            "device_id": result["device_id"],
            "alarm_code": result["alarm_code"],
        },
    }
