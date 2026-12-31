# 开源创新 · 城市轨交应急处置协同

**CASE 45 · 综合智能体系统 · 层级式编排** · [在线演示](https://fdnb666xpl9178.streamlit.app/)

**第 1 组项目报告**　[在线查看 PDF](docs/reports/第1组_城市轨交应急处置协同_项目报告.pdf) · [下载 PDF](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/raw/refs/heads/main/docs/reports/第1组_城市轨交应急处置协同_项目报告.pdf) · [下载 Word（DOCX）](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/raw/refs/heads/main/docs/reports/第1组_城市轨交应急处置协同_项目报告.docx)

**没有 API Key？** [只看本地样例](#本地样例)或[运行完整离线回放](#离线回放)都不需要密钥。也可以[配置自己的 DeepSeek 密钥](#真实模型)。[查看全部 33 组演练数据](#33-组演练数据)。

## 从这里开始

**点击自己的姓名打开任务书**，查看开发分支、文件路径、输入输出、验收用例和 PR 顺序。

| 成员任务书 | 负责模块 | 第一个开发分支 |
| --- | --- | --- |
| 组长 **[张东泽](docs/members/张东泽.md)** | 行车研判、三个基础 Skill、平台集成与前端 | `skill/contract` |
| 成员 A **[徐潘磊](docs/members/徐潘磊.md)** | 客运研判，核对客流和疏散压力 | `skill/passenger` |
| 成员 B **[俞章喆](docs/members/俞章喆.md)** | 设备研判，匹配设备与告警 | `skill/equipment` |
| 成员 C **[肖珺](docs/members/肖珺.md)** | 汇总三域结论，判定演练级别并起草统一口径 | `skill/situation` |

第一次参与请看[克隆、切换分支与提交 PR](CONTRIBUTING.md)。已经克隆过仓库的成员，请先[同步自己的工作分支](CONTRIBUTING.md#合并后如何同步全部分支)。

## 项目目标

列车在区间停车时，行车、客运和设备三个专业分别说明受影响区段、客流压力和设备告警。上层依据同一事件、同一时点的结论形成一份态势摘要，让指挥岗看到已确认事实、待核实事项和统一口径草稿。

```mermaid
flowchart LR
    A["事件快照"] --> B["委托校验与并行调度"]
    B --> O["行车研判"]
    B --> P["客运研判"]
    B --> E["设备研判"]
    O --> S["态势与口径"]
    P --> S
    E --> S
    S --> D["演练级别与唯一草稿，或待处理原因"]
```

- **专业边界**　各域只读取本域记录。客运压力取自样本标签，设备告警不能直接推断停车原因。
- **统一口径**　已确认的事件区间不一致时标记“待会商”。冲突或证据不足时，响应级别和草稿均为 `null`。
- **演练范围**　只使用模拟数据。系统不控车、不发送真实广播。行车指令和对外广播由授权岗位执行。

## 张东泽负责的模块

点击模块名可直接查看对应开发分支的 README、调用示例和测试方法。各分支单独向 `main` 提交 [PR](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/pulls)。

| 模块说明 | 分支 | 主要职责 |
| --- | --- | --- |
| [委托契约校验器](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/blob/skill/contract/skills/contract/README.md) | `skill/contract` | 校验公共模型、委托六项和域权限 |
| [行车研判工具包](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/blob/skill/operations/skills/operations/README.md) | `skill/operations` | 检查受影响区段是否包含停车区间 |
| [行车研判 Agent](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/blob/agent/operations/agents/operations/README.md) | `agent/operations` | 根据工具结果和证据确认影响范围或标记待采集 |
| [审计日志器](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/blob/skill/audit/skills/audit/README.md) | `skill/audit` | 用 SQLite 保存运行记录、历史结果和唯一当前草稿 |
| [编排调度器](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/blob/skill/orchestration/skills/orchestration/README.md) | `skill/orchestration` | 并行派发、汇合、失败降级、模型适配和 FastAPI 接口 |
| [Vue 演练页面](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/blob/frontend/frontend/README.md) | `frontend` | 预览本地样例、提交研判、核对当前快照、查询审计 |

## 本地启动

### 在本机运行 Streamlit 演示

在仓库根目录使用 Python 3.12 和 uv 执行以下命令，打开终端显示的本机地址。此入口在同一进程中调用 FastAPI，无需另启 Vue 或 Uvicorn。

```bash
AGENT_MODE=replay uv run --locked streamlit run streamlit_app.py
```

1. 在“本地样例”选择 33 组场景中的一组，核对请求和预存结果。
2. 切换到“后端联调”，点“提交研判”生成新报文。按“三域确认 → 区间冲突 → 三域确认”提交三次，后两次勾选“沿用当前事件”。依次核对 [V1](frontend/screenshots/streamlit-v1.jpg)、[待会商且无草稿](frontend/screenshots/streamlit-conflict.jpg)、[V2](frontend/screenshots/streamlit-v2.jpg)。
3. 点“原样重试”，确认当前版本仍为 V2。打开“审计轨迹”，按运行编号查看对应的 9 条记录。

上述命令使用离线回放，默认将演示记录写入系统临时目录的 `metro_streamlit.sqlite3`。可通过 `METRO_DB_PATH` 指定独立文件。只提交虚构数据。

首页的在线演示由[独立部署仓库](https://github.com/LtMouse8552/open-innovation-metro-emergency-coordination/blob/main/streamlit_app.py)提供，主仓库合并后不会自动更新该网站。复验本次提交请使用上面的本机命令。

### 用 Vue 工作台联调

| 运行方式 | 需要 API Key 吗 | 启动什么 | 能验证什么 |
| --- | --- | --- | --- |
| [本地样例](#本地样例) | 不需要 | 只启动 Vue 前端 | 浏览已保存的请求和结果，不执行研判、不写审计 |
| [离线回放](#离线回放) | 不需要 | 前端和后端，默认 `replay` | 运行四个 Agent、七个 Skill 和 SQLite 审计，用本地规则生成模型候选，不请求外部模型 |
| [真实模型](#真实模型) | 需要自己的密钥 | 前端和后端，设为 `model` | 向 DeepSeek 提交获准的模拟数据，复核模型结果并记录调用，可能产生费用 |

使用最新 `main`，下列终端均从仓库根目录开始。首次安装依赖需要联网。建议使用 Node.js 24.12 以上的 24.x 和 npm。后端另需 Python 3.12 和 uv。

### 本地样例

三种方式共用同一个前端。打开第一个终端，运行以下命令并保持终端开启。

```bash
cd frontend
npm ci
npm run dev
```

打开[演练页面](http://127.0.0.1:5173)，默认是“本地样例”。可以直接切换“三域确认”“数据缺失”“区间冲突”，也可以从“更多场景”选择新增案例。点击“查看报文”核对请求与静态结果。只想看页面时到这里就够了。

### 离线回放

**没有 DeepSeek API Key 也能跑完整流程。** 新克隆的仓库无需创建 `.env`。打开第二个终端，在仓库根目录启动后端。

```bash
uv sync --locked
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
```

1. 在页面切换到“后端联调”，点击“提交研判”，从“请求样例”选“三域确认”并提交。确认页面标为“离线回放”，草稿为 V1。
2. 再次提交时勾选“沿用当前事件”，依次提交“区间冲突”和“三域确认”。先看到待会商、无草稿，再看到 V2。
3. 打开“审计轨迹”，按运行编号查看派发、三域结论、汇总和版本记录。默认数据库为 `data/metro.sqlite3`。

已经配置过模型时，先确认后端环境与根目录 `.env` 中的 `AGENT_MODE` 为 `replay` 或未设置，再重启后端。系统环境变量优先于 `.env`。

### 真实模型

1. 在 [DeepSeek 开放平台](https://platform.deepseek.com/api_keys)创建自己的密钥并确认余额。停止上一步的后端，前端可以继续运行。
2. 在仓库根目录将 [`.env.example`](.env.example) 复制为 `.env`。已有文件请保留，只核对下面三项。密钥单独放在后端运行环境中。

```dotenv
AGENT_MODE=model
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
```

3. 在**后端终端**选择一种方式设置 `DEEPSEEK_API_KEY`。使用 zsh 时也可以按照[持久配置说明](docs/model.md#启用-deepseek)设置 `~/.zprofile`，随后打开新的登录终端。已配置的用户可跳过输入。

**macOS / Linux 的 zsh 或 Bash**　运行后直接输入密钥并按回车，输入时不回显。

```bash
read -rs DEEPSEEK_API_KEY && export DEEPSEEK_API_KEY
```

**Windows PowerShell 7.1 及以上**

```powershell
$env:DEEPSEEK_API_KEY = Read-Host "DeepSeek API Key" -MaskInput
```

4. 在同一终端执行[后端启动命令](#离线回放)。在“后端联调”用**新事件**提交“三域确认”。页面应显示“模型研判”。打开“审计轨迹”，检查行车和态势各自的 `model_calls` 最后一条记录均显示 `deepseek-flash` 和 `ok`，两层的 `error_code` 均为空。客运与设备按本域规则判断。
5. 缺少密钥时后端会拒绝启动，调用最终失败时按层降级。要恢复离线回放，把 `AGENT_MODE` 改回 `replay` 并重启后端。切换模式后请换新运行编号，以免读到历史结果。

DeepSeek 官方接口返回的 [JSON 无法解码](docs/model.md#json-解码失败时的重试)时，后端默认在该 Agent 的 15 秒总预算内最多重试一次，可能增加一次付费请求。可在后端设置 `DEEPSEEK_JSON_RETRIES=0` 并重启以关闭重试。

**只在后端使用自己的密钥。** 不要写进前端、`VITE_*`、配置模板、截图、Issue 或 Git。仓库不提供共享密钥。其他兼容服务的配置见[模型接入说明](docs/model.md#配置)。

### 33 组演练数据

保留 3 组基础样例，新增 [30 组虚构案例](docs/examples/replay.json)。本地预览与后端提交共用这批数据。切换到“后端联调”后，提交表单会沿用当前选中的场景。选择样例时自动生成运行编号和新时点，保留原客流观测时差。原样重试时保留原编号。

| 分组 | 数量 | 建议观察 |
| --- | ---: | --- |
| 基础样例 | 3 | 三域确认、数据缺失、区间冲突 |
| 行车影响 | 6 | 单区段与多区段、区段顺序、覆盖停车区间 |
| 客流时效 | 6 | 观测早 120 秒仍可确认，早 121 秒或晚 1 秒待核实 |
| 设备告警 | 6 | 明确无告警、告警与设备配对、设备或告警不明 |
| 数据缺失 | 6 | 单域和多域缺项，未确认事实不进入草稿 |
| 跨域冲突 | 6 | 已确认的区间不一致时优先待会商，暂缓分级和起草 |

自行调用 API 时，仅将选中案例的 `input` 发给 `POST /api/v1/assessments`。`result` 是该独立案例的回放预期。沿用事件时，草稿版本由后端按历史记录分配。详见[回放验收](docs/testing.md#离线回放验收)。

## 仓库与文档

| 位置 | 从哪里查 |
| --- | --- |
| [agents/](agents/) · 四个 Agent | [Agent 开发指南](docs/agent-guide.md) · [模型接入](docs/model.md) |
| [skills/](skills/) · 三个基础工具与四个专属工具 | [Skill 开发指南](docs/skill-guide.md) · [平台编排与模块接口](docs/platform.md) |
| [frontend/](frontend/) · 前端工程 | [启动与构建](frontend/README.md) · [页面与联调规范](docs/frontend.md) |
| [docs/](docs/) · 技术规范和验收材料 | [开发环境](docs/development.md) · [数据契约与分级规则](docs/contract.md) · [测试与验收](docs/testing.md) |
| 团队协作 | [5–6 天任务安排](docs/schedule.md) · [14 个分支与 PR 流程](CONTRIBUTING.md) · [提交 PR](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/compare) |

## 许可证

本项目采用 [Apache License 2.0](LICENSE)。
