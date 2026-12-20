# 行车研判工具包

[张东泽的任务书](../../docs/members/张东泽.md) · [Skill 规范](../../docs/skill-guide.md) · [请求契约](../../docs/schemas/request.schema.json)

分支 `skill/operations`。同步纯函数 `skills.operations.toolkit.evaluate(data)` 只核对一份模拟行车记录。调用时只传态势时点和本域记录，无需模型、数据库或网络。

## 从仓库根目录运行

```bash
python3 - <<'PY'
import json
from pathlib import Path
from skills.operations.toolkit import evaluate

request = json.loads(Path("docs/examples/normal.request.json").read_text(encoding="utf-8"))
data = {"snapshot_at": request["snapshot_at"], "record": request["inputs"]["operations"]}
print(json.dumps(evaluate(data), ensure_ascii=False))
PY
```

[正常样例](../../docs/examples/normal.request.json)的输出如下。

```json
{
  "evidence_id": "OPS-01",
  "section_id": "SEC-01",
  "affected_sections": ["SEC-01"],
  "contains_stop": true
}
```

## 输入与边界

- `snapshot_at` 是精确到秒的东八区时间字符串，例如 `2026-01-15T09:30:00+08:00`。工具从不读取系统时间。
- `record` 仅允许 `evidence_id`、`section_id`、`affected_sections`。证据编号须以大写字母开头，余下只允许大写字母、数字、下划线和连字符，最长 64 字符。区段编号为 `SEC-` 后接 2 至 6 位数字。影响清单包含 1 至 12 个不重复的区段。
- 工具保留区段顺序并复制清单。没有记录时仍要传 `record=None`，输出的四个值均为 `None`。有记录但停车区间未列入清单时，`contains_stop=False`，保留原记录供核对。
- 漏键、多键、类型错误、无效时点或编号、空清单、重复与超限区段均抛出 `ValueError`。调用方应按[专业域结论契约](../../docs/contract.md#专业域结论)处理，工具不确认结论、不定级、不生成口径。

## 测试

在已安装 pytest 的环境，从仓库根目录执行 `python3 -m pytest -q skills/operations/tests/`。项目依赖就绪后也可运行 `uv run pytest -q skills/operations/tests/`。用例覆盖正常和缺失输入、区段顺序、重复调用、清单隔离以及非法和跨域字段。
