# Agent 开发指南

[开发规范](README.md) · [Skill 接口](skill-guide.md) · [模型接入](model.md) · [测试与验收](testing.md)

先在自己的 `skill/<域名>` 分支完成工具包。工具包合入 `main` 后，按[协作流程](../CONTRIBUTING.md)同步到 `agent/<域名>`，再开发 Agent。按以下内部接口独立编写测试。联调时用[审计记录](testing.md#审计模型与页面复核)确认所属域执行了自己的代码。

## 入口和读写边界

在 `agents/<域名>/agent.py` 实现 `async def run(task, *, tools, model)`。调度器传入已通过[六项委托校验](platform.md#委托契约)的任务、专属工具包和模型适配器。每次调用只返回下表中的**一个对象**。

| 任务页 | 域名 | `task.context.data` 的值 | 调度器将返回值放入 |
| --- | --- | --- | --- |
| [张东泽](members/张东泽.md) | `operations` | `inputs.operations` | `domains.operations` |
| [徐潘磊](members/徐潘磊.md) | `passenger` | `inputs.passenger` | `domains.passenger` |
| [俞章喆](members/俞章喆.md) | `equipment` | `inputs.equipment` | `domains.equipment` |
| [肖珺](members/肖珺.md) | `situation` | `domains`，仅三域结论 | `situation`，服务端补齐草稿版本 |

`task.context` 还包含 `schema_version`、`event_id`、`snapshot_at`、`run_id` 和 `domain`。调度器在派发时保存任务与这些标识的对应关系，汇合前核对，防止旧任务或其他事件的结果混入。Agent 返回值不重复携带这些字段，也不包一层域名。

## 一次研判怎么写

1. **核对范围**　检查目标域和授权。专业 Agent 只读本域的记录或 `null`，态势 Agent 只能读三份结论。拒绝越权任务，不自行读数据库或调用其他 Agent。
2. **核实证据**　按 [Skill 输入约定](skill-guide.md)组装工具参数，调用同步方法 `tools.evaluate(data)`。使用委托的态势时点，避免回放时拿当前系统时间计算延迟。
3. **作出判断**　依据工具检查和原始证据决定是否能确认，说明依据或缺项。仅在需要辅助判断或组织摘要时使用 `await model.generate(system=..., payload=...)`。模型返回的 JSON 对象是待核对的建议。硬性条件不满足时直接降级，不能用模型补造证据。
4. **复核并返回**　对照[结论契约](contract.md)检查状态、引用与事实。提示词限定本域、允许的字段和失败行为，动态数据只放入授权的 `payload`。模型不得修改输入事实、推翻阻断规则、生成版本号或发出行车与广播指令。

## 返回与失败处理

专业域只返回 `status`、`summary`、`evidence_ids`、`facts`。已确认时 `facts` 逐字段复制本域记录并去掉 `evidence_id`，不要混入工具计算出的时差等辅助字段。未确认时 `facts` 为 `null`。有记录则引用本域证据编号，整条记录缺失则用 `[]`。

| 域 | 不能确认的例子 | 降级状态 |
| --- | --- | --- |
| 行车 | 无记录或影响清单遗漏停车区间 | `pending_collection` |
| 客运 | 无记录、观测时间在未来或样本延迟超过 120 秒 | `pending_verification` |
| 设备 | 无记录、缺设备编号或告警码 | `pending_investigation` |

例如，[延迟样例](examples/incomplete.request.json)里的客流记录距态势时点 300 秒。客运 Agent 应返回以下对象，即使模型认为压力标签可信也要保留待核实状态。

```json
{
  "status": "pending_verification",
  "summary": "样本延迟 300 秒，客流量级和疏散压力待核实。",
  "evidence_ids": ["PAX-01"],
  "facts": null
}
```

态势 Agent 返回 `status`、`summary`、`rule_id`、`response_level` 和 `draft`。先检查已确认区间冲突，再检查缺项。即使第三域缺失，前两域冲突仍按 `R_CONFLICT` 待会商。缺项且无冲突时按 `R_INCOMPLETE` 处理。两种情况的级别和草稿均为 `null`。只有 `ready` 可按[统一模板](contract.md#统一口径和版本)生成仅含 `text`、`sources` 的草稿候选。服务端复核后分配 `version`。

若调用超时、工具或模型出错、输出校验不通过，交给编排层记录原因并降级。单域使用上表的对应状态，保留其他域成功结论。上层失败时先执行冲突、缺项检查，三域均确认且一致时才使用 `R_ERROR`，级别和草稿同样为空。

## 提交前自测

在 `agents/<域名>/tests/` 用工具和模型替身验证[正常](examples/normal.response.json)、[缺失](examples/incomplete.response.json)与[冲突](examples/conflict.response.json)三种场景。专业域只比较自己的子对象。态势域比较前去掉预期草稿中的 `version`。另测一条模型篡改事实的返回值，确认错误内容不会进入结论或草稿。
