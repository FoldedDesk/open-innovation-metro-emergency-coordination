# 分支、提交与合并

[返回首页](README.md) · [开发规范](docs/README.md) · [验收清单](docs/testing.md) · [全部分支](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/branches/all)

## 每个人在哪个分支、哪个目录开发

每人负责一个 Agent 和对应的专属 Skill。**写 Agent 时切到 `agent/…` 分支，文件放在 `agents/…/` 目录。写 Skill 时切到 `skill/…` 分支，文件放在 `skills/…/` 目录。** 两项工作分别提交 PR。

| 负责人 | Agent 分支 | Agent 开发目录 | Skill 分支 | Skill 开发目录 |
| --- | --- | --- | --- | --- |
| 组长 [张东泽](docs/members/张东泽.md) · 行车研判 | `agent/operations` | [agents/operations/](agents/operations/) | `skill/operations` | [skills/operations/](skills/operations/) |
| 成员 A [徐潘磊](docs/members/徐潘磊.md) · 客运研判 | `agent/passenger` | [agents/passenger/](agents/passenger/) | `skill/passenger` | [skills/passenger/](skills/passenger/) |
| 成员 B [俞章喆](docs/members/俞章喆.md) · 设备研判 | `agent/equipment` | [agents/equipment/](agents/equipment/) | `skill/equipment` | [skills/equipment/](skills/equipment/) |
| 成员 C [肖珺](docs/members/肖珺.md) · 态势与口径 | `agent/situation` | [agents/situation/](agents/situation/) | `skill/situation` | [skills/situation/](skills/situation/) |

### 基础 Skill 和公共分支

| 负责人 | 分支 | 目录或文件 | 用途 |
| --- | --- | --- | --- |
| 组长 张东泽 | `skill/orchestration` | [skills/orchestration/](skills/orchestration/)、`app/main.py`、`app/model.py`、`tests/integration/` | 层级调度、服务入口和集成测试。根目录 `pyproject.toml`、`uv.lock` 随此分支维护。 |
| 组长 张东泽 | `frontend` | [frontend/](frontend/) | Vue 页面、接口适配和前端依赖，包含 `frontend/README.md`。 |
| 组长 张东泽 | `skill/contract` | [skills/contract/](skills/contract/)、`app/contracts.py` | 委托契约校验器检查目标、上下文、权限、预期输出、完成标准和失败行为。 |
| 组长 张东泽 | `skill/audit` | [skills/audit/](skills/audit/) | 审计日志器按层记录每个 Agent 的输入、输出、决定和命中规则。 |
| 全组协作 | `docs` | [docs/](docs/)、根目录 `README.md` | 维护任务书、协作说明、技术规范、专业域职责边界、演练分级规则、口径模板和冲突用例。 |
| 全组共用 | `main` | 全仓库 | 默认分支，接收评审通过的代码和文档。日常开发请使用上表对应的分支。 |

### 合并时文件会放在哪里

Git 按文件路径合并改动，分支名不会限制可编辑的目录，也不会自动移动文件。例如，徐潘磊提交的 `agents/passenger/agent.py` 和俞章喆提交的 `agents/equipment/agent.py` 会在 `main` 中各自保留。两人若都在根目录新建 `agent.py`，就可能产生冲突。

- 每个分支都能看到整个仓库。只修改本次任务对应的目录，保留其他人的文件和目录。
- 改根目录 `README.md`、`CONTRIBUTING.md`、团队模板或验收材料时用 `docs` 分支。前端改动和前端使用说明在 `frontend` 分支提交。修改共享配置或跨模块接口前，先和相关负责人确认范围。
- 仓库公开。提交前检查文件清单，避免上传密钥、`.env`、真实运营数据或本地环境文件。

### 先做 Skill，再接 Agent

1. 在任务书指定的 Skill 分支做工具和单测，单独向 `main` 提 PR。Agent 可以先用样例和替身测试，避免依赖未评审的代码。
2. Skill 合入 `main` 后，按[同步步骤](#合并后如何同步全部分支)更新对应的 Agent 分支，接入真实工具再提第二个 PR。不要将其他成员的开发分支直接合进自己的分支。
3. 同一工作分支的后续推送会更新未合并的 PR。共享分支如 `docs` 开工前先看已有 PR，约好修改范围。前端使用独立的 `frontend` 分支，保持调度器 PR 只包含后端改动。

## 从开发到合并

下面以**徐潘磊开发客运研判 Agent** 为例。其他人按表替换分支名和目录。执行命令前先确认所在分支，任何一步报错都先停下排查。

### 1. 获取仓库并切换到自己的分支

首次参与时运行以下命令。已经克隆过的成员直接进入本地仓库即可。推送到团队分支需要仓库写入权限。

```bash
git clone https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination.git
cd open-innovation-metro-emergency-coordination
```

每次开工先运行 `git status`。若有未提交的修改，先在原分支提交，或用 `git stash push -u` 临时保存，回到原分支后用 `git stash pop` 恢复。工作区干净后再切换分支并拉取最新提交。

```bash
git fetch origin
git switch agent/passenger
git pull --ff-only origin agent/passenger
```

首次切换时，Git 通常会自动跟踪同名远端分支。如果本地尚无该分支且未自动跟踪，可用 `git switch --track origin/agent/passenger`。

### 2. 检查改动，提交并推送

在 `agents/passenger/` 内完成修改和自测后，从仓库根目录运行以下命令。检查暂存区里每个文件的路径和内容，确认没有夹带其他改动。

```bash
git status -sb
git add -- agents/passenger/
git diff --cached --name-only
git diff --cached
```

确认当前分支为 `agent/passenger`，再提交并推送。提交说明按实际改动填写。

```bash
git commit -m "补充客流量级判断和延迟数据标记"
git push origin agent/passenger
```

### 3. 提交 Pull Request，合并到 main

1. 打开仓库的 [Pull requests](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/pulls)，点击 **New pull request**，也可以在推送后点击 **Compare & pull request**。
2. 确认合并方向为 **`agent/passenger` → `main`**。目标分支 **base** 选 `main`，来源分支 **compare** 选 `agent/passenger`。可以直接打开[客运 Agent 对比页](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/compare/main...agent/passenger)检查差异。
3. 核对文件清单，点击 **Create pull request**。标题概括改动，正文写明修改范围、自测方法与结果、依赖的其他 PR 和待确认事项。提交后在 **Files changed** 再核对一次。
4. 请组长张东泽审核。组长自己的 PR 建议请另一位成员复核。需要修改时继续向原分支推送，已有 PR 会更新。
5. 评审通过、检查完成且无冲突后，由有合并权限的成员点击 **Merge pull request** 并确认。建议选择 **Create a merge commit**，保留原有提交记录。团队会继续使用这些分支，合并后请保留分支。

GitHub 操作参考 [创建拉取请求](https://docs.github.com/zh/pull-requests/how-tos/create-pull-requests/creating-a-pull-request) 和 [合并拉取请求](https://docs.github.com/zh/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request)。

## 合并后如何同步全部分支

**PR 合入 `main` 后，其他分支不会自动更新。** 建议每位成员同步自己负责的 Agent 和专属 Skill，组长张东泽再同步三个基础 Skill、`frontend` 和 `docs`。这样覆盖 [全部 14 个分支](https://github.com/FoldedDesk/open-innovation-metro-emergency-coordination/branches/all)中的 13 个工作分支，包括刚刚提 PR 的分支。

### 1. 将最新 main 合入工作分支

先确认工作区干净，该分支的本地提交都可以推送。按下例逐个同步，每次把命令里的 `agent/passenger` 都换成目标分支名，`origin/main` 保持不变。

```bash
git fetch origin
git switch agent/passenger
git merge --ff-only origin/agent/passenger
git merge --no-edit origin/main
```

检查合并结果，完成必要的自测，再推送到同一个工作分支。

```bash
git push origin agent/passenger
```

- **分支已有开发提交**　合并 `origin/main` 会保留分支自己的提交，无需把未完成的功能提前合入 `main`。
- **快进失败或推送被拒绝**　先用 `git fetch origin` 获取新记录，与分支负责人核对差异。不要强制推送或重置分支。
- **合并冲突**　用 `git status` 找到冲突文件，与相关负责人确认内容，解决后用 `git add -- 文件路径` 标记已解决，再执行 `git merge --continue`，检查后推送。若需取消正在进行的合并，执行 `git merge --abort`。
- **远端已由其他人同步**　在本地切到对应分支，执行 `git pull --ff-only` 即可。要更新本地 `main`，切到 `main` 后运行 `git pull --ff-only origin main`。

### 2. 核对是否全部同步

组长在各分支推送完成后运行以下命令。

```bash
git fetch origin
git branch -r --contains origin/main
```

结果应包含 `origin/main`、`origin/docs`、`origin/frontend`、4 个 `origin/agent/…` 和 7 个 `origin/skill/…`。忽略 `origin/HEAD` 这一别名。缺少哪个分支，就请对应负责人补同步。各分支可以有额外的开发提交，只要都包含最新的 `main` 即可。
