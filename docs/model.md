# 模型接入与离线回放

[开发规范](README.md) · [Agent 接口](agent-guide.md) · [联调验收](testing.md)

无需模型密钥即可[启动离线回放](development.md#后端启动与自测)。前端“本地样例”直接展示文件内容。要验证后端适配器，请切换到“后端联调”并提交新运行。

## 谁负责什么

[张东泽](members/张东泽.md)在 `skill/orchestration` 分支的 `app/model.py` 维护统一适配器。每个 Agent 只使用调度器注入的 `await model.generate(system=..., payload=...)`，得到待校验的 JSON 对象。专属 Skill 不访问模型。组员自行维护本域提示词和测试替身。

| 模式 | 行为 | 验收依据 |
| --- | --- | --- |
| `replay`（默认） | `app/replay.py` 按输入事实生成候选结论，不向外发起模型请求。行车使用实际模块。客运、设备和态势与口径若缺少配套模块，可用本地替身 | 对照审计中的 `implementation` 区分成员模块和替身，复核状态、证据、级别与草稿 |
| `model` | 后端通过 HTTPX 调用支持 Chat Completions 的模型服务。记录实际使用的模型标识、耗时与调用结果 | 通过脱敏调用记录确认实际调用，不能只凭页面上的模式标签 |

模型供应商和具体型号由演示环境决定。`model` 模式中缺少任何域的 Agent 或工具包都会按该层规则降级，审计记录 `MODULE_UNAVAILABLE`。遇到明确缺失、越权或已命中阻断条件时，Agent 可以直接按规则处理，审计中注明跳过模型调用的原因。

## 启用 DeepSeek

[环境变量模板](../.env.example)已预填 [DeepSeek 官方接口和模型名](https://api-docs.deepseek.com/zh-cn/)，分别为 `LLM_BASE_URL=https://api.deepseek.com` 和 `LLM_MODEL=deepseek-flash`。保留 `AGENT_MODE=replay` 即可离线演练，即使已填密钥也不会调用付费接口。

1. 仓库根目录没有 `.env` 时执行 `cp -n .env.example .env`。已有文件时保留原文件，核对上述两项配置。
2. 在[DeepSeek 开放平台](https://platform.deepseek.com/api_keys)创建密钥。使用 zsh 时，在仅自己可读写的 `~/.zprofile` 中添加 `export DEEPSEEK_API_KEY='替换为自己的密钥'`，再打开新的登录终端。充值后将项目 `.env` 中的 `AGENT_MODE` 改为 `model`。不要把密钥发到聊天或提交到仓库。
3. 按[本地启动](../README.md#本地启动)同步依赖并重启后端。前端选择“后端联调”，用新事件提交“三域确认”。进入“审计轨迹”，展开“行车 · 专业结论”和“态势与口径 · 综合研判”。两层的 `model_calls` 最后一条记录都应为 `model=deepseek-flash`、`status=ok`，且两层的 `error_code` 均为空。客运和设备使用本域规则，遇到区间冲突时上层也会跳过模型。

为适应每个 Agent 的 15 秒时限，适配器仅对 DeepSeek 官方接口关闭[思考模式](https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/)。遇到 HTTP 错误时，可在审计的 `model_calls` 中查看 `http_status`，根据 [DeepSeek 错误码](https://api-docs.deepseek.com/zh-cn/quick_start/error_codes/)排查，`401` 请检查密钥，`402` 请检查余额。要恢复离线演练，将模式改回 `replay` 并重启后端。

### JSON 解码失败时的重试

仅当 `LLM_BASE_URL` 为 `https://api.deepseek.com` 或 `https://api.deepseek.com/v1` 时，后端默认对以下两类错误最多重试一次。重试占用该 Agent 原有的 15 秒总预算，可能增加一次付费请求。

- `InvalidResponseJSON` 表示 HTTP 请求成功，但响应体无法解码为 JSON。
- `InvalidMessageJSON` 表示模型以 `finish_reason=stop` 正常结束，但 `message.content` 无法解码为 JSON。

HTTP 错误、超时、模型异常结束、解码结果不是对象、结构或事实校验失败均不重试。其他模型服务和离线回放不受此配置影响。

每次请求都在同一层的 `model_calls` 中保留独立的脱敏记录，研判的 `attempt_id` 不变。重试成功时可看到先 `error` 后 `ok`，候选结果仍须通过事实、级别和草稿等校验。重试后仍失败或预算耗尽时按层降级。

## 配置

根目录的[环境变量模板](../.env.example)不含凭据。在本地 `.env` 填写配置，或给后端进程设置环境变量。环境变量优先于 `.env`。修改后重启服务，使用新的事件和运行编号，避免读到其他模式下保存的历史响应。

| 变量 | 约定 |
| --- | --- |
| `AGENT_MODE` | 仅允许 `replay` 和 `model`。未设置时用 `replay` |
| `LLM_BASE_URL` | 模型 API 基础地址，包含服务商所需版本前缀。使用 HTTPS 或本机 HTTP，不得含凭据、查询参数或片段。适配器统一追加 `/chat/completions` |
| `LLM_MODEL` | 该服务实际可用的模型标识 |
| `DEEPSEEK_API_KEY` | 仅当基础地址为 `https://api.deepseek.com` 或其 `/v1` 路径时优先使用 |
| `DEEPSEEK_JSON_RETRIES` | 仅用于 DeepSeek 官方接口。默认 `1`，设为 `0` 可关闭 [JSON 解码重试](#json-解码失败时的重试)。使用官方接口时，其他值会导致后端拒绝启动 |
| `LLM_API_KEY` | 通用密钥，适用于其他服务或未设置 DeepSeek 专属密钥时 |

`model` 模式启动时校验地址、模型名和对应的密钥。密钥仅供后端使用，禁止写进提示词、前端配置、Git、日志、截图或审计原文。所选服务应支持 Chat Completions 的 `response_format={"type":"json_object"}`。缺少配置时只指出缺少的变量名，不输出变量值，也不切换为回放。

## 一次调用的边界

1. **准备数据**　`system` 由本域维护，写清职责、可用字段、输出格式、不能确认时的处理。`payload` 只含该次判断所需的授权事实与工具检查。上层只收到三域结论。禁止将完整事件、数据库或其他域的原始数据交给模型。
2. **获取建议**　只接受一个 JSON 对象。模型不得自行调用外部工具、改写事实、分配草稿版本、控车或广播。调用方按[契约字段](contract.md)和原始证据复核。输出中出现多余字段、越权结论、伪造依据或错误模板均拒收。
3. **控制超时**　一次 Agent 任务总预算 15 秒，工具、模型请求（含重试）和校验共用这段时间。调用最终失败按域降级。上层失败时优先检查冲突和缺项。完整业务请求的幂等重试另见[版本约定](contract.md#统一口径和版本)。
4. **记录依据**　保留状态、证据编号、规则编号和简短决定，异常记录类型与失败阶段。不得保存密钥、原始授权头或模型内部思维过程。

## 最小自测

用模型替身分别测试正常对象、非 JSON、超时、篡改事实四种结果。检查第一种仍需校验，其余三种不能成为已确认事实。另用模拟 HTTP 响应验证[重试成功、耗尽和关闭](testing.md#模型和页面回归清单)。真实模型验证使用新事件编号和运行编号，未运行的项目在 PR 中标为“未验证”。
