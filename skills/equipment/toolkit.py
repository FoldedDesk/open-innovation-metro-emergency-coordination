"""设备域专属工具包：校验设备编号与告警码的对应关系。

输入为 ``{"snapshot_at": ..., "record": ...}``，其中 ``snapshot_at`` 取自委托
时点，``record`` 取自请求的 ``inputs.equipment``（允许为 ``null``）。本工具包
是同步纯函数：相同输入得到相同输出，不修改输入、不读取当前时间、不访问网络
或模型。
"""

from __future__ import annotations

_RECORD_KEYS = ("evidence_id", "section_id", "device_id", "alarm_code")
_RESULT_KEYS = _RECORD_KEYS + ("pair_complete", "has_alarm")
_NO_ALARM = "NONE"


def _fail(message: str) -> None:
    raise ValueError(f"equipment toolkit 输入校验失败：{message}")


def _check_id_field(record: dict, key: str) -> None:
    value = record[key]
    if value is None:
        _fail(f"{key} 不能为空")
    if not isinstance(value, str) or not value:
        _fail(f"{key} 必须是非空字符串")


def _check_optional_id_field(record: dict, key: str) -> None:
    value = record[key]
    if value is None:
        return
    if not isinstance(value, str) or not value:
        _fail(f"{key} 缺失时填 null，不能是空字符串或其他类型")


def _check_record(record: dict) -> None:
    if not isinstance(record, dict):
        _fail("record 必须是对象或 null")
    if set(record) != set(_RECORD_KEYS):
        _fail("record 字段必须且只能是 evidence_id、section_id、device_id、alarm_code")
    _check_id_field(record, "evidence_id")
    _check_id_field(record, "section_id")
    _check_optional_id_field(record, "device_id")
    _check_optional_id_field(record, "alarm_code")


def _from_record(record: dict | None) -> dict:
    """从记录构造返回值的基础字段；记录缺失时全部为 null。"""
    if record is None:
        return {key: None for key in _RESULT_KEYS}
    return {
        "evidence_id": record["evidence_id"],
        "section_id": record["section_id"],
        "device_id": record["device_id"],
        "alarm_code": record["alarm_code"],
    }


def evaluate(data: dict) -> dict:
    """检查 ``device_id`` 与 ``alarm_code`` 是否成对，保留事件区间。

    - 设备编号与告警码均非空才算成对（``pair_complete=True``）。
    - 成对时 ``alarm_code`` 为 ``"NONE"`` 表示明确无告警（``has_alarm=False``），
      其余告警码表示确有告警（``has_alarm=True``）。
    - 有记录但配对不完整时 ``pair_complete=False`` 且 ``has_alarm=None``。
    - 整条记录缺失时保留全部返回键，值均为 ``null``。
    """
    if not isinstance(data, dict):
        _fail("data 必须是对象")
    if set(data) != {"snapshot_at", "record"}:
        _fail("data 必须且只能包含 snapshot_at 和 record 两个键")
    if not isinstance(data["snapshot_at"], str) or not data["snapshot_at"]:
        _fail("snapshot_at 必须是非空字符串")
    record = data["record"]
    if record is not None:
        _check_record(record)

    result = _from_record(record)
    if record is None:
        return result

    device_id = record["device_id"]
    alarm_code = record["alarm_code"]
    pair_complete = device_id is not None and device_id != "" and alarm_code is not None and alarm_code != ""
    result["pair_complete"] = pair_complete
    if pair_complete:
        result["has_alarm"] = alarm_code != _NO_ALARM
    else:
        result["has_alarm"] = None
    return result
