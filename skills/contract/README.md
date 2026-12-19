# 委托契约校验器

张东泽 · `skill/contract` · [六项委托](../../docs/platform.md#委托契约) · [HTTP 契约](../../docs/contract.md)

在仓库根目录使用 Python 3.12 和 Pydantic 2。单独检查此 PR 时运行
`uv run --no-project --python 3.12 --with 'pydantic>=2.10,<3' --with pytest python -m pytest -q skills/contract/tests`。
集成后使用 `uv run pytest -q skills/contract/tests`。

## 从客运样例创建委托

```python
import json
from pathlib import Path
from app.contracts import AnalysisRequest
from skills.contract import delegate, validate_delegation

data = json.loads(Path("docs/examples/normal.request.json").read_text(encoding="utf-8"))
req = AnalysisRequest.model_validate(data)
task = delegate(req.model_dump(exclude={"inputs"}), "passenger", data["inputs"]["passenger"])
assert validate_delegation(task) == {"valid": True, "errors": []}
bad = task.model_dump()
bad["permissions"]["read"] = "inputs.equipment"
assert validate_delegation(bad)["errors"][0]["field"] == "permissions"
```

- `delegate(identity, domain, data)` 由调度器使用固定授权构造目标、上下文、权限、预期输出、完成标准与失败行为。专业域只传本域记录，整条缺失传 `None`。上层只传三域结论。禁止把整份 HTTP 请求当作上下文。
- `validate_delegation(task)` 接受字典或已构造的委托，返回 `valid` 和 `errors`，每个错误包含 `field` 和 `message`。拒绝时停止派发并按本域降级。
- `check_evidence(domain, result, record, snapshot_at)` 返回校验后的域结论字典。证据串号、事实篡改、样本过期仍确认等情况抛出 `ValueError`。对照的原记录由调度器保留。
- 公共模型在 [app/contracts.py](../../app/contracts.py)。`SituationCandidate` 拒绝 Agent 指定版本，`AnalysisResult` 校验分级、级别与唯一模板。持久化层负责分配版本和防重放。
