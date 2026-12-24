# 行车研判 Agent

[负责人张东泽](../../docs/members/张东泽.md) · [Agent 约定](../../docs/agent-guide.md) · [模型接口](../../docs/model.md) · [行车工具接口](../../docs/skill-guide.md#专业域返回值)

分支 `agent/operations`。异步入口 `agents.operations.agent.run(task, *, tools, model)` 判断模拟停车事件的影响范围。只返回 `domains.operations` 的内容。调度器保存事件编号、态势时点和运行编号，负责委托校验、超时、审计和异常降级。

## 如何调用

- `task.context.domain` 必须为 `operations`，`snapshot_at` 是 ISO 东八区时点字符串，`data` 是经过校验的 `inputs.operations` 字典或 `None`。调用方只注入行车记录和行车工具。
- `tools.evaluate(data)` 同步核对停车区间和影响清单。使用 `skill/operations` 分支的 `skills.operations.toolkit`。工具包未合入时，可先用单元测试中的替身验证 Agent。
- `await model.generate(system=..., payload=...)` 接收行车提示词以及 `domain`、`snapshot_at`、`record`、`checks` 四个字段。返回已解析的候选域结论字典。模型无权改写事实、推断故障原因或决定响应级别。

以下示例需要行车 Skill 和 Agent 均在当前检出中。从仓库根目录运行，无需密钥。示例用固定候选替代网络调用，仅演示模块间的数据传递。业务服务须通过委托契约校验后再调用 Agent。

```bash
python3 - <<'PY'
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from agents.operations.agent import run
from skills.operations import toolkit

root = Path("docs/examples")
source = json.loads((root / "normal.request.json").read_text(encoding="utf-8"))
expected = json.loads((root / "normal.response.json").read_text(encoding="utf-8"))
context = SimpleNamespace(
    domain="operations",
    snapshot_at=source["snapshot_at"],
    data=source["inputs"]["operations"],
)
task = SimpleNamespace(context=context)
model = SimpleNamespace(generate=AsyncMock(return_value=expected["domains"]["operations"]))
result = asyncio.run(run(task, tools=toolkit, model=model))
model.generate.assert_awaited_once()
print(json.dumps(result, ensure_ascii=False))
PY
```

预期输出与[正常响应](../../docs/examples/normal.response.json)中的行车结论一致。

```json
{
  "status": "confirmed",
  "summary": "已确认 SEC-01 区间停车，影响范围为 SEC-01。",
  "evidence_ids": ["OPS-01"],
  "facts": {"section_id": "SEC-01", "affected_sections": ["SEC-01"]}
}
```

## 确认与失败边界

| 证据或返回情况 | 处理 |
| --- | --- |
| 整条行车记录缺失 | 直接返回 `pending_collection`，`facts=null`，证据为 `[]`，跳过模型 |
| 影响清单未包含停车区间 | 直接返回待采集，保留证据编号，不补写区段，跳过模型 |
| 行车记录与检查一致 | 调用模型。确认时逐字段复核区间、清单顺序和证据编号。模型也可给出 `pending_collection`，此时必须保留证据且 `facts=null` |
| 异域任务、伪造证据、越权字段、格式错误、调用失败 | 抛出 `ValueError` 交编排层记录并降级。超时或取消向上传递，模块不自行重试 |

输出摘要由 Agent 依照复核后的事实或待处理原因生成，避免模型自由文本夹带未经确认的原因或恢复时间。此模块不发布对外口径、不操作车辆、不发送广播。

调用成功后仍需检查行车域的审计记录。复核拒收时，`error_type` 的 `InvalidOperationsFields`、`InvalidOperationsSummary`、`InvalidOperationsEvidence`、`InvalidOperationsStatus`、`InvalidOperationsFacts` 分别表示字段集合、摘要、证据、状态或事实不符合约定。这些异常均继承 `ValueError`，不携带模型原文。保留原始证据，排查后用新的运行编号重新研判。

## 测试

在已安装 pytest 的环境，从仓库根目录运行 `python3 -m pytest -q agents/operations/tests/`，或在项目依赖就绪后执行 `uv run pytest -q agents/operations/tests/`。单元测试使用注入的工具和模型替身，覆盖权限、状态、证据校验、顺序、异常与取消。实际模型接入按[联调验收](../../docs/testing.md)另行验证。
