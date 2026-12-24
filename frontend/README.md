# 城市轨交应急处置协同 · 前端

[张东泽](../docs/members/张东泽.md)负责 `frontend` 分支。演练工作台基于 [Vue 3](https://vuejs.org/guide/quick-start.html)、TypeScript 和 Vite，展示区间停车的行车影响范围、三域研判、响应级别、唯一待审核草稿及分层审计。线路示意图仅用于演练。页面不接入真实运营数据，不提供控车、发布或广播操作。

[前端联调](../docs/frontend.md) · [请求与响应契约](../docs/contract.md) · [验收清单](../docs/testing.md)

查看模拟数据截图　[三域确认与待审核草稿](screenshots/normal.png) · [跨域冲突与草稿清空](screenshots/conflict.png)

## 选择演练场景

前端提供 3 个基础快捷入口和 [30 组扩展案例](../docs/examples/replay.json)。“更多场景”按行车影响、客流时效、设备告警、数据缺失和跨域冲突分组。可先预览“样本延迟120秒”，再切换到“样本延迟121秒”，比较客运状态和草稿的变化。

切到“后端联调”后，“提交研判”沿用预览的案例，也可以直接在“请求样例”里选任一场景。实际提交只取输入，编号和时间动态生成，静态结果不发给后端。无需密钥时请按[离线回放](../README.md#离线回放)启动，真实模型模式可能产生费用。

[桌面预览 · 延迟 120 秒](screenshots/catalog.png) · [手机预览 · 延迟 121 秒](screenshots/catalog-mobile.png)

## 本地启动

建议使用 Node.js 24.12+ 和 npm。在仓库根目录执行以下命令，保留同级的 `docs/examples/` 样例目录。

```bash
cd frontend
npm ci
npm run dev
```

打开 [http://127.0.0.1:5173](http://127.0.0.1:5173)。默认进入**本地样例**，无需服务或密钥。“查看报文”可对照原始请求和结果。切换样例只读静态文件，不提交研判，也不产生审计记录。

| 选项 | 检查重点 |
| --- | --- |
| [三域确认](../docs/examples/normal.response.json) | 区间 SEC-01，规则 R2，级别 DEMO_2，草稿 V1，待授权岗位审核 |
| [数据缺失](../docs/examples/incomplete.response.json) | 行车待采集、客运待核实、设备待排查，显示各域原因。级别和草稿清空 |
| [区间冲突](../docs/examples/conflict.response.json) | 三域各自确认，上层因 SEC-01 与 SEC-02 冲突而待会商。级别和草稿清空 |

## 连接后端

需要另行运行[研判服务](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/blob/skill/orchestration/skills/orchestration/README.md)。开发代理把 `/api/` 转发到 `http://127.0.0.1:8000`。模型模式和密钥只在后端配置。首次联调建议使用 `AGENT_MODE=replay`。

1. **提交模拟快照**　选择“后端联调 → 准备模拟快照”，选“三域确认”，检查 JSON，点击“提交研判”。工作台按后端返回值标出“离线回放”或“模型研判”。记录事件编号与运行编号。
2. **检查版本**　再次点击“提交研判”，保留“沿用当前事件”，依次改用“区间冲突”和“三域确认”。每次生成新的运行编号并推进态势时点，客运观测时差保持不变。预期依次看到 V1、无草稿、V2。切换样例或重新生成会覆盖编辑区内容。仅填写虚构数据。
3. **查看当前结果**　在搜索框输入事件编号，点击“查询”。页面只显示查询时已保存的最新结果。切换事件、等待确认或失败时清空旧稿，忽略被替换请求的迟到响应。查看其他人提交的新快照时需重新查询。
4. **核对审计**　点击“审计轨迹”，使用当前或历史运行编号查询。研判期间打开抽屉，完成后会自动加载当前运行的记录。手动输入其他编号后，当前抽屉保留你的查询。逐项展开分层记录，核对实际模块、输入、输出、决定、命中规则、降级原因和草稿版本。

### 重试与异常

| 请求或返回 | 页面行为 |
| --- | --- |
| `POST /api/v1/assessments` | 超时预算 45 秒。成功后用 `GET /api/v1/events/{event_id}/current` 核对当前版本，防止重试历史请求覆盖新结果 |
| 两个 GET | 查询当前结果或 `GET /api/v1/runs/{run_id}/audit` 最多等待 12 秒 |
| 连接失败、超时或停止等待 | 可点击“原样重试”，沿用原报文与运行编号。“停止等待”只中止浏览器等待，后端可能仍在执行 |
| 409 处理中 | 隐藏旧稿，立即查询当前结果，此后每隔 2 秒再查一次，最多 18 次、总计不超过 35 秒。只展示目标运行或态势时点更晚的结果。等待期间允许暂时查不到记录。超出时限仍隐藏草稿，支持原样重试 |
| 404 / 其他 409 | 普通查询无记录时显示空状态。编号冲突、快照过期时显示原因并查询一次当前结果 |
| 422 / 503 | 422 显示错误字段。点击“修改后提交”可修正原文并保留编号。503 提示服务暂不可用 |
| `R_ERROR` | 三域已确认，综合研判失败。查看审计后用新运行编号重新研判。缺少专业结论时仍按 `R_INCOMPLETE` 提示补充资料 |

## 自测与构建

在 `frontend/` 下执行。新增依赖时同时维护 `package.json` 和 `package-lock.json`，提交范围不包含 `node_modules/`、`dist/` 或本地环境文件。

| 命令 | 用途 |
| --- | --- |
| `npm test` | 运行 Node 内置测试，模拟 HTTP 响应，覆盖样例生成、[同一事件六步测试](../docs/testing.md#同一事件的版本与重试)、迟到响应、重试、错误与审计。实际联调需另外执行 |
| `npm run type-check` | 用 vue-tsc 检查类型 |
| `npm run build` | 先检查类型，再生成 `dist/` 供 FastAPI 托管 |
| `npm run preview` | 本地预览构建产物，地址以终端输出为准 |

界面入口为 [src/App.vue](src/App.vue)，区间示意、结论与审计在 [src/components/](src/components/)。[samples.ts](src/samples.ts) 读取样例并生成模拟请求，[workspace.ts](src/workspace.ts) 处理请求时序，[api/index.ts](src/api/index.ts) 封装三个接口，[types/contract.ts](src/types/contract.ts) 声明字段类型。分级、草稿生成与版本分配均由后端完成。
