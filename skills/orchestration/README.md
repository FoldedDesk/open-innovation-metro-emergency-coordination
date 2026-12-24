# 编排调度器与研判服务

[张东泽（组长）](../../docs/members/张东泽.md) · `skill/orchestration` · [平台设计](../../docs/platform.md) · [HTTP 契约](../../docs/contract.md) · [模型接入](../../docs/model.md)

调度器并行派发行车、客运、设备三份独立委托。三域全部返回或降级后才交给态势与口径 Agent。服务端核对证据、响应级别和模板，再在 SQLite 中保存唯一当前版本。全部输入均为模拟数据，服务只提供研判与待审核草稿。

## 评审时如何准备代码

此分支只提交编排、服务入口、模型适配、依赖与测试。集成运行需要 `skill/contract` 的公共模型与委托校验、`skill/audit` 的审计与存储、`skill/operations` 的行车工具和 `agent/operations` 的行车研判。

上述 PR 全部合入后使用最新 `main`。提前验证时，在干净工作区从仓库根目录创建临时本地分支。下面的分支仅供测试，无需推送。只验证后端时可以省略末尾的 `origin/frontend`。

```bash
git fetch origin
git switch --no-track -c local/case45-check origin/main
git merge --no-edit origin/skill/contract origin/skill/audit origin/skill/operations origin/agent/operations origin/skill/orchestration origin/frontend
uv sync --locked
uv run pytest -q skills/orchestration/tests tests/integration
```

使用 Python 3.12。每条命令成功后再执行下一条。重复联调时可选用其他未占用的本地分支名。

## 直接调用

下例在内存中执行完整调度，关闭连接后数据自动释放。

```bash
uv run python - <<'PY'
import asyncio
import json
from pathlib import Path
from app.model import ReplayModel
from skills.audit import AuditStore
from skills.orchestration import assess, plan

request = json.loads(Path("docs/examples/normal.request.json").read_text(encoding="utf-8"))
print(plan(request))
store = AuditStore(":memory:")
try:
    result = asyncio.run(assess(request, store=store, model=ReplayModel()))
    assert result["situation"]["rule_id"] == "R2"
    assert result["situation"]["draft"]["version"] == 1
    assert store.current(request["event_id"]) == result
    for row in store.audit(request["run_id"]):
        print(row["layer"], row["agent"], row["decision"])
finally:
    store.close()
PY
```

| 入口 | 约定 |
| --- | --- |
| `plan(request)` | 校验字典或 `AnalysisRequest`，返回 `parallel` 三域名单、`after_join="situation"` 和 `timeout_seconds=15` |
| `await assess(request)` | 读取本地配置，返回已持久化的完整响应字典。相同运行编号原样重试只读历史结果 |
| `await assess(request, store=..., model=...)` | 注入 `AuditStore` 与模型实例，调用方负责关闭存储。服务在启动时初始化，结束时释放 |

## 通过 HTTP 联调

在仓库根目录启动服务。默认数据库为 `data/metro.sqlite3`，可用 `METRO_DB_PATH` 指定演练专用文件。若要让同一服务托管网页，启动前在 [frontend/](../../frontend/README.md) 执行 `npm ci` 和 `npm run build`。

```bash
AGENT_MODE=replay uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

另开终端，从根目录提交[正常样例](../../docs/examples/normal.request.json)，读取当前状态和审计记录。

```bash
base=http://127.0.0.1:8000/api/v1
curl -sS -H 'Content-Type: application/json' --data-binary @docs/examples/normal.request.json "$base/assessments"
curl -sS "$base/events/EVT-045-001/current"
curl -sS "$base/runs/RUN-001/audit"
```

正常样例应为 `R2` 和 `DEMO_2`。[缺失](../../docs/examples/incomplete.request.json)命中 `R_INCOMPLETE`，[冲突](../../docs/examples/conflict.request.json)命中 `R_CONFLICT`，后两者均无级别和草稿。首次提交使用新事件或空库。用[同一事件的六步脚本](../../docs/testing.md#同一事件的版本与重试)检查清空、恢复、原样重试和过期拒绝。

## 模块接入与失败排查

按[模型接入说明](../../docs/model.md)配置后端。DeepSeek 官方地址可用环境变量 `DEEPSEEK_API_KEY`，其他服务使用 `LLM_API_KEY`。默认回放不联网。真实模式下，先核对 `model_calls`，再核对域结论的 `error_code`。

DeepSeek 的 HTTP 成功响应体无法解析时记录 `InvalidResponseJSON`，正常结束的消息正文无法解析时记录 `InvalidMessageJSON`。仅这两类错误允许在同一 Agent 的 15 秒预算内补试一次，可能额外计费。设置 `DEEPSEEK_JSON_RETRIES=0` 可关闭。两次请求按顺序记入同一条审计的 `model_calls`，不会增加运行轮次或草稿版本。即使第二次调用成功，候选内容仍须通过域内复核。

| 记录 | 排查方式 |
| --- | --- |
| `MODEL_CALL_FAILED` | 查看脱敏的异常类型和可用的 `http_status`。DeepSeek 返回非正常结束或缺少结束标记时，记录 `IncompleteCompletion`，即使内容是合法 JSON 也不采用 |
| `MODEL_OUTPUT_REJECTED` | 模型返回对象后，Agent 复核未通过。核对证据、分级和固定模板，不采信未经验证的字段 |
| `TIMEOUT` | 对照调用耗时与每层 15 秒预算。HTTP 超时和调度超时均走降级路径 |

- **模块发现**　按固定域名加载 `agents.<域名>.agent.run` 和 `skills.<域名>.toolkit.evaluate`。每次调用只传本域工具及委托副本。上层委托仅含已复核的三域结论。新增模块后重启服务，使用新运行编号复测。
- **回放边界**　行车必须装入真实模块。其余三组尚未配齐时，仅 `replay` 可用 [app/replay.py](../../app/replay.py) 中的联调替身。审计中 `implementation=agent` 表示成员模块，`replay_stand_in` 表示替身。已有模块加载或执行失败会触发降级。`model` 模式始终禁用替身，配置缺失时拒绝启动。真实服务只接收本域授权片段。
- **单域异常**　六项委托校验失败时阻止执行。任务超时、证据串号、上下文被改写、模型结果不合规时仅该域转为待处理。保留其原证据编号，清空 `facts`，其他两域照常汇合。
- **上层复核**　先查已确认区间冲突，再查缺项。三域齐全且一致时，上层失败、错误分级、私加版本或草稿不符模板均产生 `R_ERROR`。任何阻断都会清空当前草稿。重试历史请求后请重新读取 `current`。
- **审计与排查**　成功持久化的一次运行通常含 4 条 `dispatch`、3 条 `domain`、1 条 `situation` 和 1 条 `version`。查看 `error_code`、`error_type`、`model_calls` 和 `skip_reason` 确认异常阶段和实际调用。写入失败返回 503，禁止展示未保存的草稿。未知记录返回 404，编号冲突或旧时点返回 409，越权字段返回 422。
