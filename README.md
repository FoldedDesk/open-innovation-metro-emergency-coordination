# 开源创新 · 城市轨交应急处置协同

**CASE 45 · 综合智能体系统 · 层级式编排**

列车在区间停车时，指挥岗需要同时掌握行车影响、客流压力和设备告警。三个专业域各自研判，态势与口径 Agent 汇总同一事件的结论，协调跨域分歧，提出响应级别建议，并形成一份供授权岗位审核的对外口径草稿。

> 当前仅完成仓库、目录和分支初始化。下表说明后续开发分工，尚未实现 Agent 或 Skill。

## 分支与分工

[全部 13 个分支](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/branches/all)中，四名组员各负责一个 Agent 和对应的专属 Skill。组长张东泽另负责编排调度、契约校验和审计日志三个基础 Skill。

| 公共分支 | 用途 |
| --- | --- |
| `main` | 默认分支，汇集团队评审通过的代码和文档。 |
| `docs` | 在 [docs/](docs/) 维护验收材料，计划包括专业域职责边界表、响应级别判定规则、对外口径模板和跨域结论冲突用例。 |

### Agent 分支

每个 Agent 在自己的权限范围内推理并作出判断。行车、客运和设备 Agent 只写本域结论，不替其他专业作判断。

| 负责人 | 分支 | 目录 | 只读输入与研判职责 | 异常处理 |
| --- | --- | --- | --- | --- |
| 组长 张东泽 | `agent/operations` | [agents/operations/](agents/operations/) | 读取行车数据，明确受影响区段 | 数据缺失时标记「待采集」 |
| 成员 A 徐潘磊 | `agent/passenger` | [agents/passenger/](agents/passenger/) | 读取客流数据，注明客流量级并研判疏散压力 | 数据延迟时标记「待核实」 |
| 成员 B 俞章喆 | `agent/equipment` | [agents/equipment/](agents/equipment/) | 读取设备告警，核对告警与设备的对应关系并研判故障 | 告警不清时标记「待排查」 |
| 成员 C 肖珺 | `agent/situation` | [agents/situation/](agents/situation/) | 仅读取三域结论，汇总态势、建议响应级别并起草统一口径 | 结论冲突时标记「待会商」，草稿不引用争议内容 |

### Skill 分支

Skill 为 Agent 提供确定性能力。组员分别在以下分支开发并维护对应工具。

| 负责人 | 分支 | 目录 | 用途 |
| --- | --- | --- | --- |
| 组长 张东泽 | `skill/orchestration` | [skills/orchestration/](skills/orchestration/) | 编排调度器将任务转为执行计划，安排三域独立研判、上层汇总和失败降级。 |
| 组长 张东泽 | `skill/contract` | [skills/contract/](skills/contract/) | 委托契约校验器逐项检查目标、上下文、权限、预期输出、完成标准和失败行为。 |
| 组长 张东泽 | `skill/audit` | [skills/audit/](skills/audit/) | 审计日志器按层记录每个 Agent 的输入、输出、决定和命中规则。 |
| 组长 张东泽 | `skill/operations` | [skills/operations/](skills/operations/) | 行车研判工具包根据行车数据提取受影响区段。 |
| 成员 A 徐潘磊 | `skill/passenger` | [skills/passenger/](skills/passenger/) | 客运研判工具包统计客流量级，计算疏散压力指标。 |
| 成员 B 俞章喆 | `skill/equipment` | [skills/equipment/](skills/equipment/) | 设备研判工具包匹配告警与设备，整理故障信息。 |
| 成员 C 肖珺 | `skill/situation` | [skills/situation/](skills/situation/) | 态势与口径工具包汇整三域结论，匹配分级规则，用已确认事实填充草稿模板。 |

## 协作与治理

- **分支协作**　建议在各自分支修改表中对应的目录，通过 Pull Request 向 `main` 提交评审。例如，成员 A 徐潘磊在 `agent/passenger` 开发研判逻辑，在 `skill/passenger` 开发客运工具。
- **统一口径**　同一事件只保留一个当前有效的对外口径版本，草稿只写已确认事实。系统不直接控车、不发送真实广播，行车指令和广播均由授权岗位执行。
- **事件追溯**　按事件编号和态势时点关联各层记录，保留专业域结论、响应级别和口径版本。
