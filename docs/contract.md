# 输入与结论契约 v1.0

[开发规范](README.md) · [平台设计](platform.md) · [请求 Schema](schemas/request.schema.json) · [响应 Schema](schemas/response.schema.json)

本契约只覆盖**模拟区间停车事件**。时间窗口、客流标签和分级条件仅用于课程测试，不代表实际运营标准。系统只提供研判和待审核草稿，行车指令及对外广播由授权岗位执行。

## HTTP 接口

| 方法和路径 | 用途 | 成功结果 |
| --- | --- | --- |
| `POST /api/v1/assessments` | 提交一次事件快照，等待三域研判和上层汇总 | HTTP 200，返回完整 [AnalysisResult](examples/normal.response.json)。待核实、待会商等也返回 200 |
| `GET /api/v1/events/{event_id}/current` | 读取该事件当前已完成的最新快照 | HTTP 200，沿用同一响应格式。未找到时返回 404 |
| `GET /api/v1/runs/{run_id}/audit` | 按运行编号回看各层记录 | HTTP 200，返回按写入顺序排列的[审计记录](platform.md#模型演示页面与审计)数组。未找到时返回 404 |

使用 `Content-Type: application/json` 和 UTF-8。结构错误或越权字段返回 422。运行编号与旧请求冲突、快照过期或同一事件仍在处理中返回 409。存储不可用返回 503。错误体格式见下例，不对应具体字段时 `path` 为 `null`。

```json
{
  "error": {
    "code": "INVALID_REQUEST",
    "message": "客流人数必须为非负整数",
    "path": "inputs.passenger.passenger_count"
  }
}
```

服务实现后，从仓库根目录可用以下请求联调。

```bash
curl -sS -H 'Content-Type: application/json' \
  --data-binary @docs/examples/normal.request.json \
  http://127.0.0.1:8000/api/v1/assessments
```

## 请求如何填写

先看[完整请求](examples/normal.request.json)。所有对象只接收契约声明的字段。下列四个公共字段随每次委托传递，响应原样回填。

| 字段 | 示例 | 约定 |
| --- | --- | --- |
| `schema_version` | `"1.0"` | 字符串，声明契约版本 |
| `event_id` | `EVT-045-001` | 同一事件多次更新保持不变 |
| `snapshot_at` | `2026-01-15T09:30:00+08:00` | 态势时点，精确到秒，固定东八区。与数据观测时间、程序运行时间分开 |
| `run_id` | `RUN-001` | 调用方生成的全局唯一运行编号。相同请求重试沿用，重新研判换新编号 |

`inputs` 必须同时包含 `operations`、`passenger`、`equipment` 三个键。缺整份记录时保留键并填 `null`。每个非空记录都要有本次运行内唯一的 `evidence_id`，以及该记录所关联的**停车事件区间** `section_id`。这里的区间不是设备安装地点或站点位置。

| 记录 | 额外必填字段 | 约定 |
| --- | --- | --- |
| `operations` | `affected_sections` | 非空、不重复的区段数组，最多 12 项。有效行车记录表示已确认区间停车，清单应包含停车区间 |
| `passenger` | `observed_at`、`passenger_count`、`pressure` | 观测时间与态势时点同格式。人数为非负整数，单位为人。模拟压力取 `low`、`medium`、`high`，由样本提供，不凭人数猜测 |
| `equipment` | `device_id`、`alarm_code` | 设备编号与告警码成对。明确无告警用 `"NONE"` 作为告警码。设备或告警无法辨认时相应值填 `null` |

通用编号以大写字母开头，只含大写字母、数字、下划线和连字符，最多 64 字符。区段统一为 `SEC-` 加 2 至 6 位数字。

## 专业域结论

[完整响应](examples/normal.response.json)在四个公共字段外包含后端实际使用的 `mode`、三域结论 `domains` 和上层结论 `situation`。各专业 Agent **只返回自己对应的对象**。例如，徐潘磊的 Agent 返回以下内容，由调度器放入 `domains.passenger`。

```json
{
  "status": "confirmed",
  "summary": "样本记录 320 人，模拟疏散压力为中。",
  "evidence_ids": ["PAX-01"],
  "facts": {
    "section_id": "SEC-01",
    "observed_at": "2026-01-15T09:29:30+08:00",
    "passenger_count": 320,
    "pressure": "medium"
  }
}
```

- `status` 只取 `confirmed` 或本域的待处理状态。禁止专业域输出响应级别、广播草稿或其他域的结论。
- `summary` 用 1–300 字说明已知事实或待处理原因，不用自由文本替代字段。摘要中的猜测不能作为分级或口径依据。
- `evidence_ids` 仅引用本域记录的 `evidence_id`。首版每域最多一条，有记录时填单元素数组，无记录时填 `[]`。
- `facts` 在确认时等于本域输入去掉 `evidence_id` 后的字段和值。未确认时整个对象为 `null`。未知人数不能填 0，未知告警不能填 `"NONE"`。

| 域 | 不满足确认条件的例子 | 返回状态 |
| --- | --- | --- |
| 行车 | 缺少记录，或停车区间不在影响清单内 | `pending_collection` 待采集 |
| 客运 | 缺少记录，或 `snapshot_at - observed_at` 小于 0 秒或大于 120 秒 | `pending_verification` 待核实 |
| 设备 | 缺少记录、设备编号不明或告警码不明 | `pending_investigation` 待排查 |

恰好 120 秒仍可采信。单域委托失败、超时或结果校验失败时，也返回该域的待处理状态，其他域继续保留已确认的结果。

## 分级和阻断规则

上层只用本次运行中 `confirmed` 的 `facts`，不得解析摘要来补齐缺失事实。按表中顺序匹配，命中一行即停止。演练级别从 `DEMO_1` 到 `DEMO_3` 递增。

| 顺序 | 条件 | `rule_id` | `status` | `response_level` | `draft` |
| --- | --- | --- | --- | --- | --- |
| 1 | 至少两份已确认结论的 `section_id` 不同，即使第三域缺失也优先会商 | `R_CONFLICT` | `needs_consultation` | `null` | `null` |
| 2 | 任一专业域未确认 | `R_INCOMPLETE` | `incomplete` | `null` | `null` |
| 3 | 三域已确认且一致，但上层超时、输出非法或事实复核失败 | `R_ERROR` | `incomplete` | `null` | `null` |
| 4 | 受影响区段至少两个，或模拟压力为 `high` | `R3` | `ready` | `DEMO_3` | 一份 |
| 5 | 模拟压力为 `medium`，或告警码不等于 `"NONE"` | `R2` | `ready` | `DEMO_2` | 一份 |
| 6 | 其余已确认且一致的情况 | `R1` | `ready` | `DEMO_1` | 一份 |

`situation` 还必须包含 `summary`，说明命中条件。上层失败时，编排层仍先执行两条确定性阻断检查，再决定是否使用 `R_ERROR`。例如[冲突样例](examples/conflict.response.json)中，行车和客运指向 `SEC-01`，设备记录指向 `SEC-02`。即使两票对一票也不能消除冲突，必须标记“待会商”。

## 统一口径和版本

仅 `ready` 允许生成一份 `draft` 对象。首版使用固定模板，仅引用已确认的行车事实，`sources` 固定为 `["operations"]`。将 `affected_sections` 按原顺序用顿号连接，服务端重建全文并逐字核对。

> 【演练草稿·待审核】列车在 {section_id} 区间停车，受影响区段为 {affected_sections}。后续信息以授权岗位发布为准。

禁止补写故障原因、恢复时间、疏散指令或任何未确认内容。页面只展示当前草稿，不能直接发布。

1. 同一 `run_id` 与相同请求内容重试，已完成时返回原结果，不增加草稿版本。相同编号换内容返回 409。
2. 同一事件串行处理。新运行的 `snapshot_at` 必须晚于该事件已完成的最新时点。写入事务内再次检查时点和运行编号，拒绝旧结果覆盖新结果。
3. 同一事件首次有草稿时 `version` 为 1。每次新快照生成有效草稿时取历史最高版本加 1。版本号由服务端分配，模型无权指定。
4. 最新快照为待处理或待会商时，当前草稿置空，旧版本只供审计。示例变化为 **第 1 版 → 待会商且无当前草稿 → 第 2 版**。

## 联调验收

先执行[样例结构校验](README.md#在业务代码完成前校验-json)。JSON Schema 检查必填项、类型、状态组合和草稿结构。服务实现后，按[联调与验收](testing.md)复核跨字段、跨请求条件。

**修改样例前先选择测试方式。** 独立用例每次从原始样例复制，换用新的 `event_id` 和全局唯一的 `run_id`。同一事件连续研判时保留 `event_id`，每次换新 `run_id` 并严格推进 `snapshot_at`。有客流样本时按目标延迟重算 `observed_at`。只有原样重试和专门验证 409 的用例才复用运行编号或旧时点。

| 测试 | 预期 |
| --- | --- |
| 复制[正常样例](examples/normal.request.json)，压力改为 `low`，告警码改为 `"NONE"`。另一独立用例在此基础上增加影响区段 `SEC-02`，保留三域的 `section_id` | 前者命中 `R1`，后者命中 `R3` |
| 客运数据分别延迟 120 秒和 121 秒 | 前者可确认，后者待核实。另两域结论保留，后者没有级别和草稿 |
| 设备区间与行车冲突，同时客运缺失 | 优先 `R_CONFLICT`，无草稿 |
| 在客运输入中添加 `device_id`，或给请求增加 `broadcast` | 在请求校验阶段返回 422，未调用 Agent |
| 伪造本域证据编号或改变已确认人数 | 本域结论拒收并降级，记录审计原因 |
| 三域正常但草稿引用了不同区间，或写入未经确认的恢复时间 | 输出校验失败，`R_ERROR`，无草稿 |
| 按[同事件测试清单](examples/sequence.json)依次提交正常、冲突、恢复，再原样重试首份请求，测试编号冲突和快照过期 | 当前草稿依次为 1、空、2。原样重试返回第 1 版，当前仍为第 2 版。最后两次均返回 409，当前结果不变 |
