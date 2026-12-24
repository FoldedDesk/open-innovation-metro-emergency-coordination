# 平台设计与模块接口

[开发规范](README.md) · [输入与结论契约](contract.md)

首版采用 **Vue 3 + TypeScript + Vite 前端，FastAPI 单体后端和自研 asyncio 层级编排**。前端只请求后端，四个 Agent 在同一进程内通过 Python 函数协作。这样四位成员可以单独测试自己的函数，联调时无需分别启动四个服务。

## 一次研判如何执行

```mermaid
flowchart TD
    UI["Vue 演练页面"] -->|/api/v1/| API["FastAPI 校验输入并登记事件"]
    API --> P["编排调度器生成计划，逐份校验委托"]
    P --> O["张东泽 · 行车 Agent 与行车 Skill"]
    P --> A["徐潘磊 · 客运 Agent 与客运 Skill"]
    P --> B["俞章喆 · 设备 Agent 与设备 Skill"]
    O --> J["按事件、时点和运行编号汇合三份结论"]
    A --> J
    B --> J
    J --> C["肖珺 · 态势与口径 Agent 与汇总 Skill"]
    C --> V["校验事实、规则和草稿，按事件保存版本"]
    V --> R["展示态势与待审核草稿或待处理原因"]
```

1. **接收**　校验请求并登记运行。只把公共标识和本域的那份输入放进委托，不把完整请求或数据库连接交给 Agent。
2. **并发**　调度器先调用契约校验器，再用 `asyncio.gather` 等待三个独立任务。每个任务用 `asyncio.timeout` 单独限时，首版预算每域 15 秒。域内捕获超时、模型错误和校验失败，转换成该域的待处理结论，其他域照常完成。
3. **汇合**　调度器在派发时保存每个任务对应的域名、`event_id`、`snapshot_at` 和 `run_id`。完成时用这份上下文核对并归位，不按完成顺序赋值。Agent 仅返回本域业务对象，不在结论里重复写入标识。迟到或串号的结果不得替换本次结论。三份结论齐全后，再派发一次上层委托。
4. **汇总**　上层只读取三份结论，调用态势与口径工具包。上层同样限时 15 秒。失败时保留三域结论，按[分级和阻断规则](contract.md#分级和阻断规则)降级。
5. **保存**　由服务端复核事实、规则和草稿，分配版本，写入审计记录。只返回已持久化的结果。页面没有控车、下达指令、发布或真实广播入口。

## 文件与调用约定

现有分支和个人目录沿用[协作说明](../CONTRIBUTING.md)。共享文件由组长张东泽统筹。具体参数和返回值见 [Agent 指南](agent-guide.md)、[Skill 指南](skill-guide.md)和[模型适配器](model.md)。[各模块 README](../README.md#张东泽负责的模块)提供调用示例与测试命令。

| 位置 | 入口和责任 | 提交分支 |
| --- | --- | --- |
| `agents/<域名>/agent.py` | 每人实现 `async def run(task, *, tools, model)`，接收本域委托，返回下表指定的单个对象 | 各自的 `agent/<域名>` |
| `skills/<域名>/toolkit.py` | 各自实现同步纯函数 `evaluate(data)`。返回可核对的计算结果，不访问模型或其他专业域 | 各自的 `skill/<域名>` |
| `skills/contract/`、`app/contracts.py` | 张东泽维护 `validate_delegation(task)`、Pydantic 公共模型和字段校验 | `skill/contract` |
| `skills/orchestration/`、`app/main.py`、`app/model.py`、`app/replay.py` | 张东泽维护 `plan(request)`、`async def assess(request)`、HTTP 入口、模型适配器和离线回放。根目录依赖文件随此分支维护 | `skill/orchestration` |
| `skills/audit/` | 张东泽维护 `AuditStore`。调用 `begin` 预留运行，`append` 写入分层记录，`finish` 提交结果或 `abort` 释放预留。通过 `current` 和 `audit` 查询 | `skill/audit` |
| [frontend/](../frontend/) | 组长张东泽统筹[前端工程](frontend.md)。`src/main.ts` 挂载 `src/App.vue`，`vite.config.ts` 配置开发代理 | `frontend` |

各后端模块自测放在自己目录下的 `tests/`，组长在 `skill/orchestration` 分支维护 `tests/integration/`。按[开发环境](development.md#后端启动与自测)同步依赖、测试并启动后端。默认写入 `data/metro.sqlite3`。同一事件以最新已完成的快照为准，当前草稿允许为空，不能回退到最近一份非空草稿。

### 前端开发与联调

1. **独立启动**　在 [frontend/](../frontend/README.md) 执行 `npm ci` 和 `npm run dev`，访问 `http://127.0.0.1:5173`。“本地样例”直接读取三组模拟数据，无需启动服务。
2. **接入接口**　切换到“后端联调”，提交研判、查询快照或查看审计时按[接口契约](contract.md)使用 `/api/v1/…` 相对路径，保留 JSON 的 `snake_case` 字段。[Vite 开发代理](https://vite.dev/config/server-options#server-proxy)保留原路径，转发至 `127.0.0.1:8000`。模型配置和密钥只留在服务端。
3. **展示结果**　HTTP 200 也可能表示待会商。只在当前事件的最新结果为 `ready` 且 `draft` 非空时展示草稿。切换事件、状态未知或待处理时清空旧稿。重试后用 `GET /api/v1/events/{event_id}/current` 核对当前结果，忽略旧请求的迟到响应。
4. **构建演示**　在 `frontend/` 执行 `npm run build`，类型检查通过后输出到 `frontend/dist/`。再启动后端，由 [FastAPI 静态文件](https://fastapi.tiangolo.com/tutorial/static-files/)托管该目录。未知 API 路径应返回 404，不能回退为页面。构建产物不提交到 Git。

### 四个 Agent 与四个专属 Skill

| 域名 | 工具包的输入与确定性输出 | Agent 决定什么 | 返回位置 |
| --- | --- | --- | --- |
| `operations` | 读本域行车记录，检查停车区间是否在影响清单中，输出经核对的区段 | 证据能否确认影响范围，缺什么 | `domains.operations` |
| `passenger` | 读本域客流记录和事件时点，计算时差秒数，提取人数及模拟压力标签 | 数据是否仍可采信，是否需要复核 | `domains.passenger` |
| `equipment` | 读设备记录，核对设备编号与告警码是否成对，区分明确无告警和信息缺失 | 是否能确认告警归属，哪些情况仍需排查 | `domains.equipment` |
| `situation` | 读三域结论，列出冲突、缺项、匹配规则和允许放入模板的事实 | 如何解释综合态势，是否进入会商，如何给出符合规则的建议及草稿 | `situation`，其中草稿版本由服务端补全 |

Agent 负责判断证据是否充分、选择工具和说明结论依据。Skill 只做可复现的计算与检查。Agent 可以因证据不足保留判断，不能绕过硬性阻断条件。每个 Agent 的 `tools` 仅暴露自己的工具包。三个基础 Skill 由编排层调用。

### 委托契约

每次派发都校验以下六项，缺项、空值、跨域授权或输出类型不匹配均拒绝执行。下表以客运委托为例。

| 字段 | 示例或约束 |
| --- | --- |
| `goal` | 判断客流量级和疏散压力 |
| `context` | 包含 `schema_version`、`event_id`、`snapshot_at`、`run_id`、`domain` 和 `data`。客运的 `domain` 为 `passenger`，`data` 取自 `inputs.passenger`，允许显式为 `null` |
| `permissions` | 只读 `inputs.passenger`，只写 `domains.passenger`，只调用 `skills/passenger` |
| `expected_output` | [响应 Schema](schemas/response.schema.json) 的 `#/$defs/passenger` |
| `completion_criteria` | 若确认，需有匹配的证据编号、人数、观测时点、区间和压力 |
| `failure_behavior` | 输出 `pending_verification`，清空 `facts`，说明待核实原因并记录审计 |

权限由服务端固定映射，校验通过后只注入允许的字段和工具。上层委托的 `data` 仅包含 `domains`，不传三域原始记录。它返回的草稿候选只含 `text` 和 `sources`。服务端补齐 `version` 后再校验完整的 `#/$defs/situation`。

## 模型、演示页面与审计

- **离线回放**　`AGENT_MODE=replay` 为默认值。模型适配器在本地根据模拟事实生成候选结论。调度器按固定域名加载 Agent 和工具包。行车域必须使用实际模块。其余三个域若缺少配对的 Agent 或工具包，可在回放时用本地替身完成联调。已加载模块运行失败时执行降级。页面标出“离线回放”。
- **模型模式**　`AGENT_MODE=model`。后端按[服务配置](model.md#配置)读取 `LLM_BASE_URL`、`LLM_MODEL` 和对应密钥。DeepSeek 官方地址优先读取 `DEEPSEEK_API_KEY`，其他服务使用 `LLM_API_KEY`。演练数据仅传授权片段。模型结果必须解析成规定对象并通过事实校验。配置缺失时明确报错，调用失败按层降级，禁止悄悄切换回放。密钥不得进入前端、样例、日志或 Git。
- **演示页面**　显示当前模式、事件编号、态势时点、三域结论和依据、响应级别及命中规则。只显示一块当前草稿区域，标明“演练草稿，待授权岗位审核”。状态变化时按最新运行更新区域，草稿为 `null` 时清除旧文案并显示原因。
- **审计**　每次派发、域结论、汇总和版本更新均记一条记录。公共字段为 `event_id`、`snapshot_at`、`run_id`、`recorded_at`、`layer`、`agent`、`mode`。内容包括脱敏的 `input`、`output`、简短的 `decision`、`rule_ids`、`error_code`。汇总层另记 `response_level`、`draft_version`，没有取值时记 `null`。按 `run_id` 可还原本次输入、决定与结果，不记录模型内部思维过程。

复核时查看 `domain` 和 `situation` 记录的 `implementation`。实际模块标为 `agent`，本地替身标为 `replay_stand_in`，模块不可用等未执行的情况标为 `unavailable`。结合 `error_code`、`model_calls` 和 `skip_reason` 判断执行结果。汇总阶段只产生草稿候选，最终版本以事务提交的 `version` 记录为准。

同一运行的不同尝试由 `attempt_id` 区分。`committed=false` 表示该轮尚未提交或保存失败。旧库无法确定的尝试编号或提交状态为 `null`。只从 `current` 获取当前有效快照。
