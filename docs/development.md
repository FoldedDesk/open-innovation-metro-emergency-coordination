# 开发环境与代码约定

[仓库首页](../README.md) · [分支与 PR](../CONTRIBUTING.md) · [任务安排](schedule.md)

## 首次参与

1. 从[首页](../README.md)点击自己的姓名，确认第一条分支、修改目录和验收任务。
2. 按[协作说明](../CONTRIBUTING.md#从开发到合并)克隆仓库。在仓库根目录执行任务书中的切换命令。分支已经建好，避免从旧的 `main` 重新创建同名分支。
3. 在[正常请求](examples/normal.request.json)和[正常响应](examples/normal.response.json)中找到自己的输入输出。先写一条成功测试、一条失败测试，再接其他人的模块。

## 哪些命令现在能跑

| 任务 | 环境 | 入口 |
| --- | --- | --- |
| 预览前端标题和检查构建 | Node.js 24.12.0 或更高的 24.x，npm | [前端启动说明](../frontend/README.md)，从 `frontend/` 运行 `npm ci`、`npm run dev` 或 `npm run build` |
| 校验请求和响应格式 | uv、Python | [六份 JSON 样例校验](README.md#在业务代码完成前校验-json)，不依赖后端或模型 |
| 启动研判服务或执行模块测试 | Python 3.12、uv | 后端依赖和入口合入后，按下文运行 |

文档中的多行命令使用 Bash 或 Zsh。Windows 可用 Git Bash。每个终端先确认当前路径，前端命令在 `frontend/`，Python 与 Git 示例默认从仓库根目录执行。

## 后端代码就绪后

[张东泽](members/张东泽.md)在 `skill/orchestration` 维护根目录 `pyproject.toml`、`uv.lock` 和服务入口。公共模型先在 `skill/contract` 对齐。使用公共模型前先同步已合入的依赖和契约，不要在每个域复制一份定义。

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

最后一条命令启动服务。只开发单个模块时，使用个人任务页中的测试路径即可。默认采用离线回放，无需模型密钥。需要真实模型时看[模型配置](model.md)。

## 文件和提交边界

- Python 文件与 JSON 字段使用 `snake_case`。专属工具放在 `skills/<域名>/toolkit.py`，Agent 放在 `agents/<域名>/agent.py`。测试放在同一模块的 `tests/test_*.py`。不同域的测试文件名应包含域名，便于集中运行和定位。
- Vue 组件用 `PascalCase.vue`，HTTP 字段沿用契约的 `snake_case`。前端依赖变更同时提交 `package.json` 和 `package-lock.json`。
- 一次 PR 对应一个可独立验证的改动。修改共享字段时先提文档、Schema 和样例变更，再更新模型和调用方。PR 写明依赖与未运行的检查，参见[模板](../.github/pull_request_template.md)。
- 演练仅使用虚构记录。提交前核对暂存文件和差异，排除密钥、真实运营数据、本地数据库、运行日志和构建产物。
