# 审计日志器

[张东泽（组长）](../../docs/members/张东泽.md) · `skill/audit` · [审计字段](../../docs/platform.md#模型演示页面与审计) · [草稿版本规则](../../docs/contract.md#统一口径和版本)

编排层用 `AuditStore` 登记运行、按层记录决定，并在 SQLite 中保存每个模拟事件的最新研判和历史结果。只有服务端持有数据库连接。草稿始终待人工审核，模块没有控车或广播接口。

## 本地回放

运行时只用 Python 3.12 标准库。从仓库根目录执行以下示例，使用[正常请求](../../docs/examples/normal.request.json)和[已校验的示例响应](../../docs/examples/normal.response.json)演示一条行车记录与一条最终版本记录。

```bash
python - <<'PY'
import json
from pathlib import Path
from skills.audit import AuditStore

examples = Path("docs/examples")
request = json.loads((examples / "normal.request.json").read_text(encoding="utf-8"))
response = json.loads((examples / "normal.response.json").read_text(encoding="utf-8"))
db = AuditStore(":memory:")
try:
    result = db.begin(request)
    if result is None:
        try:
            db.append({
                **{k: request[k] for k in ("event_id", "snapshot_at", "run_id")},
                "mode": "replay",
                "agent": "operations",
                "layer": "domain",
                "decision": "核对停车区间",
                "input": request["inputs"]["operations"],
                "output": response["domains"]["operations"],
            })
            result = db.finish(request, response)
        except Exception:
            db.abort(request)
            raise

    assert db.begin(request) == result
    assert db.current(request["event_id"]) == result
    assert result["situation"]["draft"]["version"] == 1
    records = db.audit(request["run_id"])
    assert [r["layer"] for r in records] == ["domain", "version"]
    assert all(r["attempt_id"] == 1 and r["committed"] for r in records)
    print(records[-1]["decision"], records[-1]["draft_version"])
finally:
    db.close()
PY
```

预期打印 `保存待审核草稿 1`。使用 `AuditStore("data/audit.sqlite3")` 可以跨进程重启保留数据，父目录会自动创建。关闭内存库后数据随连接释放。

## 编排层接入

请求与响应均传入按[契约](../../docs/contract.md)校验后的 JSON 字典，时间固定为东八区、精确到秒。每次运行在同一个 `AuditStore` 实例上完成以下操作。

1. **登记**　`begin(request)` 返回 `None` 才开始研判。已完成的相同请求直接返回历史结果，跳过 Agent 和后续写入。请求指纹忽略对象键顺序。同一事件一次只允许一项运行，预留期为 120 秒，进程意外退出后其他连接可在到期后接手。
2. **分层留痕**　派发、各域结论与汇总各调用一次 `append(record)`。必填字段为示例中的三个公共标识及 `mode`、`agent`、`layer`、`decision`。按层补齐 `input`、`output`、`rule_ids`、`error_code`、`response_level`、`draft_version`。无值时规则数组默认为空，其他字段默认为 `null`。日志器生成 `recorded_at`，成功返回 `None`。
3. **提交快照**　`finish(request, response)` 返回可供接口使用的完整结果。事务内覆盖草稿临时版本、保存结果并追加 `version` 记录，任一步失败全部回滚。每个事件从 1 开始编号，只有 `ready` 产生新版本。待会商或信息缺失时当前草稿清空。再次恢复时延续历史编号。
4. **处理异常**　只有成功预留的调用方应在本次运行失败时执行 `abort(request)`。已写入的分层记录仍可查询。原请求可在时点有效时重试。服务停止时调用 `close()` 释放该实例的预留和连接。

若数据库暂时不可写，导致 `finish` 和 `abort` 先后失败，该实例会记住已结束的预留。在数据库恢复后原样重试即可，下一次写事务会先按运行编号、实例和请求指纹补做释放。事务回滚时保留待处理项。仅超时但尚未结束的本机任务仍不能被同一实例的同编号重试抢占。

## 如何区分重试与已提交结果

按 `run_id` 查询审计时，用 `attempt_id` 区分同一请求的各次尝试。每次成功预留从 1 开始递增，返回已有结果或拒绝请求不会增加次数。查询时，日志器根据已保存的结果标记每条记录的 `committed`，无需改写历史记录。

| 审计标志 | 含义 |
| --- | --- |
| `committed=true` | 本次尝试已提交。草稿版本以本次尝试的 `version` 记录为准 |
| `committed=false` | 本次尝试仍在处理或已失败。候选草稿仅供排查，不得作为当前草稿 |
| `attempt_id=null` | 升级前的记录无法准确还原尝试编号。旧 `version` 记录标为已提交，其他旧记录的 `committed` 为 `null` |

首次打开旧数据库会自动为 `runs` 增加计数字段，不重写已有结果或审计原文。旧运行如需重新预留，升级后的首次尝试从 1 开始。查看某事件的当前草稿始终使用 `current(event_id)`。

## 查询与异常

| 查询或异常 | 服务端处理 |
| --- | --- |
| `current(event_id)` | 读取最新已完成快照，包括草稿为空的快照。未知事件返回 `None`，接口映射为 404 |
| `audit(run_id)` | 按写入顺序返回该运行的所有记录。无记录返回 `[]`，接口映射为 404 |
| `ConflictError` | 运行编号对应不同内容、时点未递增、同事件在处理或预留失效，返回 409 |
| `StorageError` | 审计或版本保存失败等情况返回 503，禁止回传未提交的草稿 |

仅记录经筛选的模拟输入、结论与简短决定。审计写入时会递归遮盖常见凭据字段、提示词和推理字段，以及常见明文密钥格式。调用方应避免传入原始模型对话、密钥、个人信息或敏感异常文本。完整业务响应按契约原样持久化，仅替换草稿版本。

## 测试

```bash
uv run pytest -q skills/audit/tests/
```

分支单独开发时，已安装 pytest 的 Python 环境也可运行 `python -m pytest -q skills/audit/tests/`。测试覆盖[六步重试序列](../../docs/testing.md#同一事件的版本与重试)、数据库重开、并发预留、超时接手、审计脱敏和事务回滚。
