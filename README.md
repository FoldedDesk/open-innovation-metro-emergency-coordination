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

## 当前进度与启动

已提供 Vue 3、TypeScript、Vite 前端脚手架，以及接口契约和模拟样例。前端目前只显示项目标题。FastAPI 后端、业务页面、4 个 Agent 和 7 个自研 Skill 尚待实现。

安装 Node.js 24.12.0 或更高的 24.x 版本后，从仓库根目录启动前端。

```bash
cd frontend
npm ci
npm run dev
```

打开 [本地页面](http://127.0.0.1:5173)。无需密钥或后端。也可以直接对照[模拟请求](docs/examples/normal.request.json)和[预期响应](docs/examples/normal.response.json)开始开发。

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
