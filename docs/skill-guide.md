# Skill 开发指南

[开发规范](README.md) · [Agent 接口](agent-guide.md) · [输入与结论契约](contract.md) · [测试与验收](testing.md)

本案例由四个专属工具包和三个基础 Skill 组成。专属工具包只做可复现的提取、比较和计算，Agent 判断证据是否充分并解释结论。以下字段用于 Python 内部协作，不增加 HTTP 契约字段。

## 四个专属工具包

在 `skill/<域名>` 分支的 `skills/<域名>/toolkit.py` 实现同步纯函数 `evaluate(data)`。输入相同就应得到相同结果。不得修改输入、读取当前时间、访问网络、读写数据库或调用模型。

- 行车、客运、设备使用 `{snapshot_at, record}`。两项分别取自 `task.context.snapshot_at` 和 `task.context.data`，后者仅含本域记录或 `null`。
- 态势与口径使用 `{snapshot_at, domains}`。`domains` 取自上层任务的 `task.context.data`，其中包含三份结论。
- 缺少参数键、类型错误或出现额外字段时向调用方报告校验失败。键存在且 `record` 为 `null` 表示整条记录缺失，按下表保留全部返回键并将值置为 `null`。

### 专业域返回值

三域各返回一个对象，均原样保留 `evidence_id`、`section_id`，再加下列本域字段。不要输出其他域的判断、最终状态、响应级别或草稿。

| 负责人和工具包 | 额外返回字段 | 检查规则 |
| --- | --- | --- |
| [张东泽](members/张东泽.md) · `operations` | `affected_sections`、`contains_stop` | 保留影响清单的原顺序。停车区间在清单内时标志为 `true`，不在时为 `false`，禁止自行补入区间 |
| [徐潘磊](members/徐潘磊.md) · `passenger` | `age_seconds`、`within_window`、`passenger_count`、`pressure` | 计算态势时点减观测时点的有符号总秒数。0 至 120 秒含两端为 `true`。人数和模拟压力直接取样本值，不用人数推算压力 |
| [俞章喆](members/俞章喆.md) · `equipment` | `device_id`、`alarm_code`、`pair_complete`、`has_alarm` | 设备与告警码均非空才成对。成对时 `"NONE"` 对应 `has_alarm=false`，其余告警码为 `true`。有记录但配对不完整时，`pair_complete=false` 且 `has_alarm=null` |

用[正常请求](examples/normal.request.json)的 `snapshot_at` 和 `inputs.passenger` 组成客运工具输入。观测时点比态势时点早 30 秒，预期返回以下对象。

```json
{
  "evidence_id": "PAX-01",
  "section_id": "SEC-01",
  "age_seconds": 30,
  "within_window": true,
  "passenger_count": 320,
  "pressure": "medium"
}
```

### 态势与口径返回值

[肖珺](members/肖珺.md)的 `situation` 工具包只从已确认的 `facts` 取值，不解析自由文本。返回一个含以下五个键的对象。

| 键 | 约定 |
| --- | --- |
| `pending_domains` | 按行车、客运、设备顺序列出未确认域名，全部确认时为 `[]` |
| `sections` | 已确认的域名到事件区间的映射。不同区间值至少两个即冲突 |
| `rule_id` | 按[规则表](contract.md#分级和阻断规则)依次匹配冲突、缺项、R3、R2、R1。上层运行失败的 `R_ERROR` 由编排层处理 |
| `response_level` | 匹配到的演练级别。冲突或缺项时为 `null` |
| `draft_fields` | 仅含已确认行车事实的 `section_id` 和 `affected_sections`。冲突或缺项时为 `null` |

例如，传入[冲突样例](examples/conflict.response.json)的时点和三份域结论，应得到下列检查结果。由 Agent 解释冲突并标记待会商，工具不分配口径版本。

```json
{
  "pending_domains": [],
  "sections": {"operations": "SEC-01", "passenger": "SEC-01", "equipment": "SEC-02"},
  "rule_id": "R_CONFLICT",
  "response_level": null,
  "draft_fields": null
}
```

## 三个基础 Skill

[张东泽](members/张东泽.md)负责以下入口，均由编排层调用。审计日志器承担持久化，四个专属工具包保持无副作用。

| 目录与入口 | 输入和输出 | 异常处理 |
| --- | --- | --- |
| `skills/orchestration/` · `plan(request)` | 已校验的请求生成计划对象。首版 `parallel` 为 `["operations", "passenger", "equipment"]`，`after_join` 为 `"situation"`，`timeout_seconds` 为每个任务的预算 15 | `assess(request)` 负责执行计划。某域失败只补该域的待处理结论，上层仍接收三份结论 |
| `skills/contract/` · `validate_delegation(task)` | 逐项核对[六项委托](platform.md#委托契约)。返回 `valid` 布尔值和 `errors` 数组，每项含 `field` 与 `message`。通过时数组为空 | 校验不通过时不调用目标 Agent，由编排层记录错误并降级 |
| `skills/audit/` · `append(record)` | 写入一条[脱敏记录](platform.md#模型演示页面与审计)，成功后返回 `None`。按 `run_id` 查询应能按写入顺序还原各层决定 | 写入失败向上报告，服务端不得把未持久化的草稿作为当前版本返回 |

## 提交前自测

测试放在 `skills/<域名>/tests/`。同一输入运行两次，断言返回值相同且原输入未变。再用[缺失样例](examples/incomplete.request.json)核对行车整条缺失、客运延迟 300 秒、设备配对不全。上层再测“行车与设备冲突且客运缺失”，仍应返回 `R_CONFLICT` 和空的级别、模板字段。
