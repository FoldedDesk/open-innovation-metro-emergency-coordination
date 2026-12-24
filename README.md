# 开源创新 · 城市轨交应急处置协同

**CASE 45 · 综合智能体系统 · 层级式编排**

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

以上模块已合入时使用最新 `main`。**如果还有 PR 待合并**，先按[临时分支联调步骤](docs/development.md#合并前在本地联调)准备代码。以下两个终端都从仓库根目录开始。

**终端一 · 启动后端**　使用 Python 3.12 和 uv。默认 `AGENT_MODE=replay`，无需模型密钥。服务读取本地 `.env`，`METRO_DB_PATH` 默认值为 `data/metro.sqlite3`。

```bash
uv sync --locked
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**启用 [DeepSeek](docs/model.md#启用-deepseek)**　[配置模板](.env.example)已预填 `deepseek-flash`。在后端运行环境中设置 `DEEPSEEK_API_KEY`，把 `AGENT_MODE` 改为 `model` 并重启后端。用新事件提交研判后，可在[审计轨迹](docs/testing.md)核对实际调用。

**终端二 · 启动前端**　建议 Node.js 24.12.0 或更高的 24.x 版本。只看本地样例可单独运行这一步。

```bash
cd frontend
npm ci
npm run dev
```

打开[演练页面](http://127.0.0.1:5173)。在“本地样例”切换三种场景，或进入“后端联调”点击“提交研判”。先提交“三域确认”，再勾选“沿用当前事件”，依次提交“区间冲突”和“三域确认”。离线回放时应依次看到第 1 版草稿、待会商且无草稿、第 2 版草稿。点击“审计轨迹”可按运行编号回看每层决定。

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
