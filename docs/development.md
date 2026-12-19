# 开发环境与代码约定

[仓库首页](../README.md) · [分支与 PR](../CONTRIBUTING.md) · [任务安排](schedule.md)

## 首次参与

1. 从[首页](../README.md)点击自己的姓名，确认第一条分支、修改目录和验收任务。
2. 按[协作说明](../CONTRIBUTING.md#从开发到合并)克隆仓库。在仓库根目录执行任务书中的切换命令。分支已经建好，避免从旧的 `main` 重新创建同名分支。
3. 在[正常请求](examples/normal.request.json)和[正常响应](examples/normal.response.json)中找到自己的输入输出。先写一条成功测试、一条失败测试，再接其他人的模块。

## 选择开发环境

| 任务 | 环境 | 入口 |
| --- | --- | --- |
| 预览演练页面、测试和构建 | Node.js 24.12.0 或更高的 24.x，npm | [前端启动说明](../frontend/README.md)，从 `frontend/` 运行 `npm ci`，再按需运行 `npm run dev`、`npm test` 或 `npm run build` |
| 校验请求和响应格式 | uv、Python | [六份 JSON 样例校验](README.md#在业务代码完成前校验-json)，不依赖后端或模型 |
| 启动研判服务或执行模块测试 | Python 3.12、uv | [后端启动与自测](#后端启动与自测)，集成运行需要行车 Agent、行车工具包和三个基础 Skill |

文档中的多行命令使用 Bash 或 Zsh。Windows 可用 Git Bash。每个终端先确认当前路径，前端命令在 `frontend/`，Python 与 Git 示例默认从仓库根目录执行。

## 合并前在本地联调

先看[各模块 PR](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/pulls)。如果组长负责的六个模块已全部合入，直接用最新的 `main`。单独评审某个模块时，按[模块 README](../README.md#张东泽负责的模块)自测即可。

多个 PR 仍在评审时，可以从 `origin/main` 新建**仅供本地测试的临时分支**。先确认 `git status` 显示工作区干净。每次联调用一个未使用过的分支名，记住原分支名，方便测试后切回。

```bash
git status
git fetch origin
git switch --no-track -c local/case45-preview origin/main
git merge --no-edit origin/skill/contract origin/skill/operations origin/skill/audit origin/agent/operations origin/skill/orchestration origin/frontend
```

每条命令成功后再执行下一条。若合并失败，用 `git status` 核对状态，仍在合并中可用 `git merge --abort` 取消。临时分支仅用于运行下文的测试与服务，**不要推送、提 PR 或合回个人工作分支**。测试后执行 `git switch -` 切回原分支。日常开发仍按[合并后同步流程](../CONTRIBUTING.md#合并后如何同步全部分支)引入已评审的代码。

## 后端启动与自测

[张东泽](members/张东泽.md)在 `skill/orchestration` 维护根目录 `pyproject.toml`、`uv.lock` 和服务入口。公共模型先在 `skill/contract` 对齐。使用公共模型前先同步已合入的依赖和契约，不要在每个域复制一份定义。

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

最后一条命令在 `127.0.0.1:8000` 启动服务。另开终端执行[离线回放验收](testing.md#离线回放验收)中的请求，或启动[前端开发服务器](frontend.md)。只开发单个模块时，使用个人任务页中的测试路径即可。

服务读取根目录下的本地 `.env`。默认 `AGENT_MODE=replay` 无需模型密钥。[模型配置](model.md)说明如何切换到外部模型。SQLite 文件由 `METRO_DB_PATH` 指定，默认 `data/metro.sqlite3`。同一运行编号和同一请求会返回已保存的历史结果。要隔离一次演示，可在启动命令前指定独立的数据库文件。

```bash
AGENT_MODE=replay METRO_DB_PATH=data/demo.sqlite3 uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

需要由后端同时提供页面时，先在 `frontend/` 执行 `npm ci` 和 `npm run build`，再回到根目录启动或重启后端，访问 [http://127.0.0.1:8000/](http://127.0.0.1:8000/)。不要提交 `.env`、SQLite 文件或 `frontend/dist/`。

## 文件和提交边界

- Python 文件与 JSON 字段使用 `snake_case`。专属工具放在 `skills/<域名>/toolkit.py`，Agent 放在 `agents/<域名>/agent.py`。测试放在同一模块的 `tests/test_*.py`。不同域的测试文件名应包含域名，便于集中运行和定位。
- Vue 组件用 `PascalCase.vue`，HTTP 字段沿用契约的 `snake_case`。前端依赖变更同时提交 `package.json` 和 `package-lock.json`。
- 一次 PR 对应一个可独立验证的改动。修改共享字段时先提文档、Schema 和样例变更，再更新模型和调用方。PR 写明依赖与未运行的检查，参见[模板](../.github/pull_request_template.md)。
- 演练仅使用虚构记录。提交前核对暂存文件和差异，排除密钥、真实运营数据、本地数据库、运行日志和构建产物。
