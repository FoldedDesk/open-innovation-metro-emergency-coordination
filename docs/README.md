# CASE 45 开发规范 v1.0

四个人共用一个 Vue 前端、一套 Python 服务和一套 JSON 格式。首版面向 **5–6 天课程演练**，只使用虚构数据。前端脚手架已可独立启动，后端目前提供接口契约和样例，尚无可运行的研判服务。

| 我现在要做什么 | 先看哪里 |
| --- | --- |
| 确认自己的分支、目录和 PR 流程 | [仓库协作说明](../README.md) |
| 启动前端、检查类型或打包 | [frontend 使用说明](../frontend/README.md) |
| 开发 Agent、Skill，接入模型或联调页面 | [平台设计与模块接口](platform.md) |
| 确认字段、状态、演练分级、冲突和口径版本 | [输入与结论契约](contract.md) |
| 先用模拟数据联调 | [正常请求](examples/normal.request.json) → [完整响应](examples/normal.response.json) |

## 统一技术栈

| 层次 | 首版选型 | 约定 |
| --- | --- | --- |
| 后端环境 | Python 3.12、uv | 共用一个 Python 虚拟环境。实现阶段由组长维护根目录 `pyproject.toml` 和 `uv.lock`，组员用 `uv sync --locked` 同步依赖。 |
| Web 服务 | FastAPI + Uvicorn | 单进程、单 worker，开发时只监听 `127.0.0.1:8000`。后续演示部署由 FastAPI 同源托管前端构建产物。 |
| 前端 | [Vue 3 官方脚手架](https://vuejs.org/guide/quick-start.html) + TypeScript + Vite | 工程位于 [frontend/](../frontend/)，统一使用 npm 和 `package-lock.json`。建议 Node.js 24.12.0 以上的 24.x。开发端口为 5173，`/api/` 请求通过 Vite 转发到后端。 |
| 数据模型 | [Pydantic 2](https://docs.pydantic.dev/latest/concepts/models/) + [JSON Schema 2020-12](https://json-schema.org/draft/2020-12) | Python 内传递有类型的对象，HTTP 使用 UTF-8 JSON。统一拒绝额外字段，禁止字符串数字自动转为人数。 |
| 层级编排 | Python [asyncio](https://docs.python.org/3.12/library/asyncio-task.html) | 组长自研调度器。三个专业域并行，结果汇合后再交给态势与口径 Agent。四个 Agent、七个 Skill 均由组员编写。 |
| 模型接入 | [HTTPX AsyncClient](https://www.python-httpx.org/async/) + 兼容 [Chat Completions](https://developers.openai.com/api/reference/resources/chat) 的后端适配器 | 使用统一配置选择模型，支持无密钥的离线回放。一个 Agent 只看到被授权的数据。 |
| 记录与追溯 | Python 标准库 `sqlite3` | 本地 SQLite 事务保存运行结果、当前草稿指针、历史版本与审计记录。数据库和环境变量文件不提交。 |
| 测试与规范 | pytest、jsonschema 4、Ruff | 分别用于业务测试、JSON 契约校验、格式与静态检查。Python 文件名和字段统一用 `snake_case`。 |

## 四人如何独立开工

以下四个人可共用同一份[正常请求](examples/normal.request.json)和[正常响应](examples/normal.response.json)。测试时按下表取出对应片段，避免等待其他模块完成。公共事件标识随委托传递。

| 负责人 | 唯一可读的业务输入 | 要交付的结论 | 首个异常用例 |
| --- | --- | --- | --- |
| 组长 张东泽 | `inputs.operations` | `domains.operations`，写明影响区段 | 行车记录为 `null`，待采集 |
| 成员 A 徐潘磊 | `inputs.passenger` | `domains.passenger`，写明人数和压力 | 样本延迟 300 秒，待核实 |
| 成员 B 俞章喆 | `inputs.equipment` | `domains.equipment`，核对设备与告警 | 告警码为 `null`，待排查 |
| 成员 C 肖珺 | `domains` 三份结论 | `situation`，汇总、分级、生成唯一草稿 | 三域关联的事件区间不一致，待会商 |

## 联调样例

每行是一组独立的模拟事件，所有样例均为 `replay` 模式。先看预期输出，再逐项替换成自己模块的实际结果。

| 场景 | 输入 | 预期输出 | 核心断言 |
| --- | --- | --- | --- |
| 三域确认 | [请求](examples/normal.request.json) | [响应](examples/normal.response.json) | `R2`，`DEMO_2`，一份版本为 1 的草稿 |
| 行车缺失、客流延迟、告警不清 | [请求](examples/incomplete.request.json) | [响应](examples/incomplete.response.json) | 三个不同的待处理状态，`R_INCOMPLETE`，无级别、无草稿 |
| 跨域冲突 | [请求](examples/conflict.request.json) | [响应](examples/conflict.response.json) | 三域各自确认，事件区间存在分歧，`R_CONFLICT`，待会商 |

### 在业务代码完成前校验 JSON

从仓库根目录运行。校验器只需 [jsonschema](https://python-jsonschema.readthedocs.io/en/stable/validate/) 和日期格式检查依赖，无需模型密钥。首次运行 uv 可能需要下载依赖。

```bash
uv run --no-project --with 'jsonschema[format]>=4.18,<5' python - <<'PY'
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

for kind in ("request", "response"):
    schema = read(Path(f"docs/schemas/{kind}.schema.json"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    for case in ("normal", "incomplete", "conflict"):
        path = Path(f"docs/examples/{case}.{kind}.json")
        validator.validate(read(path))
        print("OK", path)
PY
```

预期打印六行 `OK`。这一步只验证结构和字段约束。跨域区间比较、证据匹配、草稿与事实一致性和版本递增要在后端另做测试，见[联调验收](contract.md#联调验收)。

## 建议进度

- **第 1 天**　统一接口和样例。组长提供公共模型与调度入口，四个人各自完成一组输入输出测试。
- **第 2–3 天**　各自实现 Agent 和专属 Skill，组长补齐三个基础 Skill。先跑离线回放，再接模型。
- **第 4 天**　联调接口与页面，逐项检查权限、异常、冲突和审计信息。
- **第 5–6 天**　演示三组场景，复测异常和版本切换，整理验收材料。

变更字段前先在 `docs` 分支提交规范、Schema 和样例，说明对其他模块的影响。团队确认后再改公共模型。删除字段、改变字段含义或状态枚举等不兼容变更需要新的主版本。
