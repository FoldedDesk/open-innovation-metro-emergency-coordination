# 前端开发与联调

[仓库首页](../README.md) · [启动与构建](../frontend/README.md) · [HTTP 契约](contract.md) · [场景验收](testing.md)

[张东泽](members/张东泽.md)统筹前端。使用独立分支 `frontend`，只改 [frontend/](../frontend/)。调度器在 `skill/orchestration` 提交，两个 PR 分开评审。

## 当前工程与后续目录

入口为 `src/main.ts`，根组件为 `src/App.vue`。目前仅展示标题。开发时从仓库根目录切换到前端分支，工作区应先保持干净。

```bash
git fetch origin
git switch frontend
git pull --ff-only origin frontend
cd frontend
npm ci
npm run dev
```

后续按需在 `frontend/src/` 增加以下目录，首版保持一个演练页面。

| 位置 | 约定 |
| --- | --- |
| `api/` | 统一封装提交研判、查询当前快照、按运行编号查询审计三个接口。使用相对路径 `/api/v1/…` |
| `types/` | 对齐[请求](schemas/request.schema.json)和[响应](schemas/response.schema.json)中的字段、枚举和可空值。错误响应单独处理 |
| `components/` | 按事件信息、三域结论、态势与草稿、审计轨迹拆分组件。状态在同一事件下共享 |

## 后端未完成时

将下面三组 JSON 作为静态测试输入，先验证页面展示。只在开发测试时读取副本，正式接口失败时不能自动拿样例充当结果。静态展示标注“本地样例”，不要把文件内的 `mode=replay` 当作后端已运行的证据。

| 载入哪份响应 | 应看到什么 |
| --- | --- |
| [正常](examples/normal.response.json) | 三域已确认，`DEMO_2`，一个草稿区域显示第 1 版和审核提示 |
| [不完整](examples/incomplete.response.json) | 待采集、待核实、待排查，展示原因，不显示旧级别或旧草稿 |
| [冲突](examples/conflict.response.json) | 三域各自确认但区间冲突，上层显示“待会商”，级别与草稿为空 |

## 接上后端后

1. 页面显示事件编号、态势时点、实际模式和三域证据。HTTP 200 也可能是待处理状态，依据 `situation.status` 展示结果。只在最新状态为 `ready` 且 `draft` 非空时展示一份“演练草稿，待授权岗位审核”。
2. 同一事件的新快照使用新 `run_id` 和递增的 `snapshot_at`。请求超时后原样重试保留原编号。两层研判各有 15 秒预算，客户端等待时间须覆盖两层及网络开销。
3. 切换事件、等待当前状态确认或发生错误时隐藏旧稿。重试后通过 `GET /api/v1/events/{event_id}/current` 核对当前版本，丢弃已切换事件的迟到响应。按[同事件六步测试](testing.md#同一事件的版本与重试)验证第 1 版不会覆盖第 2 版。
4. 对 409 显示冲突原因，重新取当前快照。422 显示错误字段与提示，503 提示服务暂不可用。找不到事件或运行时显示空状态。
5. 以文本插值呈现摘要和审计内容。页面不计算演练级别、不拼装口径、不管理模型密钥，不提供控车、发布或广播操作。

提交前运行 `npm run build`，附验证场景和脱敏截图。后端未完成时，只报告实际做过的静态展示检查。
