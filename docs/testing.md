# CASE 45 联调与验收

[开发规范](README.md) · [模块接口](platform.md) · [输入与结论契约](contract.md) · [前端启动说明](../frontend/README.md)

先准备[集成环境](development.md#合并前在本地联调)，再分别验收离线回放、前端与模型接入。各域单测单独运行。所有演练仅用虚构数据。

## 四个人先各自验证什么

先运行[样例结构校验](README.md#在业务代码完成前校验-json)，预期输出六行 `OK`。拿[正常请求](examples/normal.request.json)和[正常响应](examples/normal.response.json)做对照。每人只取自己能读的字段，分别验证[工具的计算结果](skill-guide.md)和 [Agent 的判断](agent-guide.md)。

| 负责人 | 自测输入 | 通过条件 |
| --- | --- | --- |
| 组长 [张东泽](members/张东泽.md) | 行车记录完整、记录为 `null`、影响清单缺少停车区间 | 正常时保留区段顺序，后两项均为 `pending_collection`。另验三域并发、委托权限、降级和审计 |
| 成员 A [徐潘磊](members/徐潘磊.md) | 同一份客流记录分别比态势时点早 120 秒、早 121 秒、晚 1 秒 | 仅第一项可确认，后两项为 `pending_verification`。人数和压力取自样本 |
| 成员 B [俞章喆](members/俞章喆.md) | 设备明确时分别输入 `ALM-07`、`NONE`、`null`，另测设备编号缺失 | 前两项分别确认有告警、无告警。告警不明或设备不明为 `pending_investigation` |
| 成员 C [肖珺](members/肖珺.md) | 仅传入三份域结论，分别用正常、缺失、冲突样例 | 核对规则、级别、草稿候选。候选只有 `text` 和 `sources`，由服务端补版本。缺失或冲突时无级别、无草稿 |

专业域确认时，`facts` 应等于本域输入去掉 `evidence_id` 后的内容。待处理时 `facts` 为 `null`，有原记录仍保留本域证据编号。交叉复核时交换输入和预期结果，不要求自由文本摘要逐字相同。

## 离线回放验收

### 比较相邻的两份客流样本

按照[首页离线回放步骤](../README.md#离线回放)启动前后端。在“后端联调”中打开“提交研判”，从“请求样例”选择“客流时效”组中的“样本延迟120秒”，再换新事件提交“样本延迟121秒”。前一组客运已确认，后一组待核实，级别和草稿均为空。两份样本跨午夜，提交时应保留客流观测与态势时点的秒数差。

[扩展案例文件](examples/replay.json)的每一项包含 `group`、`label`、`input` 和 `result`。独立事件的预期草稿从 V1 起算。批量验证可在仓库根目录运行 `uv run --locked pytest -q tests/integration/test_replay_catalog.py`，使用独立内存数据库，不访问外部模型。

### 运行三个基础样例

在仓库根目录用第一个终端执行。集成环境应包含行车 Agent、行车工具包和三个基础 Skill。客运、设备或态势与口径模块未接齐时，回放可使用标明身份的本地替身。验收对应成员的实现时要检查审计记录，确认该域实际运行了成员模块。

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
AGENT_MODE=replay uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

第二个终端从根目录提交三组独立请求。对照[样例响应](README.md#联调样例)检查 `mode=replay`、三域状态、证据、规则和草稿。三次都应返回 HTTP 200，依次命中 `R2`、`R_INCOMPLETE`、`R_CONFLICT`。

```bash
for name in normal incomplete conflict; do
  curl -sS -w '\nHTTP %{http_code}\n' -H 'Content-Type: application/json' \
    --data-binary "@docs/examples/$name.request.json" \
    http://127.0.0.1:8000/api/v1/assessments
done
```

**原样重复提交可能直接返回历史结果。** 测试新代码、切换模型或改样例时，每个独立用例更换 `event_id` 和 `run_id`。同一事件继续研判时只换 `run_id`，并将 `snapshot_at` 推进到最新时点之后。保留客流记录时同步调整 `observed_at`，例如态势时点为 09:32:00，早 120 秒为 09:30:00，早 121 秒为 09:29:59。

### 分级、越权与失败降级

下表每行从正常样例重新开始，按[规则优先级](contract.md#分级和阻断规则)核对结果。工具、委托和模型故障通过测试替身模拟，不给公共 API 增加调试字段。

| 改动或操作 | 预期 |
| --- | --- |
| 单区段、压力 `low`、告警码 `NONE` | `R1 / DEMO_1` |
| 单区段，分别测试 `medium` 配 `NONE` 和 `low` 配 `ALM-07` | 两项均为 `R2 / DEMO_2` |
| 压力调至 `high`，或另一次仅将行车影响清单改为 `["SEC-01","SEC-02"]` | 两项均为 `R3 / DEMO_3`。第二项草稿区段应为“SEC-01、SEC-02”，三域停车区间仍一致 |
| 设备区间改为 `SEC-02`，客运记录置 `null` | 剩余两域结论冲突，优先 `R_CONFLICT`，状态为 `needs_consultation` |
| 请求中添加 `broadcast`，或在客运记录中加入 `device_id` | 422，检查 `error.path`，未调用任何 Agent |
| 委托缺少六项之一，或客运委托试图读取设备记录 | 校验器拒绝派发该任务。专业域只能收到公共标识、本域数据和自己的工具，上层仅接收业务结论 |
| 让客运超时、伪造证据编号或篡改人数 | 客运降级为待核实，保留行车和设备结论，命中 `R_INCOMPLETE`。迟到结果不得覆盖已保存结果 |
| 三域确认且一致，上层超时、草稿区间错误或添加恢复时间 | 命中 `R_ERROR`。若原本已满足冲突或缺失条件，上层失败仍优先使用相应阻断规则 |

三个阻断规则的 `response_level` 和 `draft` 均应为 `null`。对 `ready` 结果逐字核对[固定模板](contract.md#统一口径和版本)，确认来源只有 `operations`。

## 同一事件的版本与重试

[sequence.json](examples/sequence.json) 是测试清单，**不能直接 POST**。逐步复制同目录的 `base` 请求，覆盖清单的 `event_id`、步骤的 `run_id`、`snapshot_at` 和 `inputs.passenger.observed_at`。`expect` 仅供断言，其中 `current_*` 表示随后查询当前结果的预期值。

| 步骤 | 提交内容 | 本次返回 | 当前草稿 |
| --- | --- | --- | --- |
| 1–3 | 正常 → 冲突 → 恢复 | 三次 200 | 第 1 版 → 无 → 第 2 版 |
| 4 | 完整重发第 1 步 | 200，原始第 1 版 | 仍为第 2 版 |
| 5 | 沿用第 3 步运行编号，更改时点 | 409，编号冲突 | 仍为第 2 版 |
| 6 | 使用新运行编号，提交过期时点 | 409，快照过期 | 仍为第 2 版 |

离线服务运行时，从根目录执行以下检查。脚本每轮给事件和运行编号添加同一个随机后缀，保留轮内重试关系，可重复运行。第 4 步还会对比整份历史响应。

```bash
uv run python - <<'PY'
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

root = Path("docs/examples")
plan = json.loads((root / "sequence.json").read_text(encoding="utf-8"))
suffix = "-" + uuid4().hex[:12].upper()
event = plan["event_id"] + suffix
api = "http://127.0.0.1:8000/api/v1"
history = {}

def version(result):
    draft = result["situation"]["draft"]
    return None if draft is None else draft["version"]

for index, step in enumerate(plan["steps"], 1):
    expected = step["expect"]
    data = json.loads((root / step["base"]).read_text(encoding="utf-8"))
    run = step["run_id"] + suffix
    data.update(event_id=event, run_id=run, snapshot_at=step["snapshot_at"])
    data["inputs"]["passenger"]["observed_at"] = step["observed_at"]
    request = Request(api + "/assessments", data=json.dumps(data).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=45) as response:
            status, result = response.status, json.load(response)
    except HTTPError as error:
        status, result = error.code, json.load(error)
    assert status == expected["http_status"], (index, status, result)
    if status == 200:
        assert result["event_id"] == event and result["run_id"] == run, index
        assert result["mode"] == "replay" and result["snapshot_at"] == data["snapshot_at"], index
        for key in ("rule_id", "response_level"):
            assert result["situation"][key] == expected[key], (index, key)
        assert version(result) == expected["draft_version"], index
        if run in history:
            assert result == history[run], index
        history[run] = result
    with urlopen(f"{api}/events/{event}/current", timeout=10) as response:
        current = json.load(response)
    assert current == history[expected["current_run_id"] + suffix], index
    assert version(current) == expected["current_draft_version"], index
    print("OK", index, event, run, status, version(current))
PY
```

## 审计、模型与页面复核

1. **追溯一次运行**　用上面打印的成功运行编号请求 `GET /api/v1/runs/{run_id}/audit`。按记录顺序核对派发、各域判断、汇总和版本，检查事件、时点、运行编号、模式、证据、命中规则与降级原因。三域完成顺序可变，上层必须等三份结论归位。第 4 步重试不得新增草稿版本。用未登记的编号查运行或事件，应返回 404。
2. **切换模型**　回放无需密钥。真实演练按[模型接入说明](model.md#启用-deepseek)设置后端环境变量 `DEEPSEEK_API_KEY`，核对基础地址和模型名，把启动命令中的模式改为 `AGENT_MODE=model`。用新事件和运行编号复测，确认实际调用、响应与审计模式一致。配置缺失要明确报错，调用失败按层降级，不得转为回放。未接通时标注“未验证”。截图、日志和提交不得含密钥。
3. **检查页面**　按[前端说明](../frontend/README.md)启动、测试并构建。先查看三组本地样例，再切换到[后端联调](frontend.md#后端联调)，在页面按第 1–3 步提交同一事件的三份快照。核对三域依据、级别、模式和唯一草稿区域。冲突时旧稿应消失，恢复后只出现第 2 版。重试旧请求或切换事件时，界面不能用迟到响应覆盖当前结果。页面只供审核，没有控车或广播入口。

以下命令适用于本页首次提交的正常请求。若使用动态生成的运行编号，将 `RUN-001` 替换为实际编号。

```bash
curl -sS http://127.0.0.1:8000/api/v1/runs/RUN-001/audit | uv run python -m json.tool --no-ensure-ascii
```

查看 `domain` 和 `situation` 记录。成员实现应标记 `implementation=agent`，替身标记 `replay_stand_in`。结合 `mode` 和 `model_calls` 的模型名、耗时、状态确认调用结果。跳过调用时查看 `skip_reason`。最终草稿版本看 `layer=version` 记录的 `draft_version`。实际模型验证需要模型服务和有效凭据，不能仅凭离线替身或模拟 HTTP 测试判定通过。

### 模型和页面回归清单

| 场景 | 应核对的结果 |
| --- | --- |
| 实际四个 Agent、三域确认 | 行车与态势各自最后一次调用均为 `ok`，客运和设备按域内工具结果研判。三域和汇总记录的 `error_code` 均为空，最终规则与证据一致 |
| 模拟 DeepSeek [JSON 解码失败](model.md#json-解码失败时的重试) | 先返回无法解码的 JSON，再返回合规结果。默认同一层的 `model_calls` 依次记录 `error` 和 `ok`，`attempt_id` 不变。连续两次解码失败时按层降级。设为 `DEEPSEEK_JSON_RETRIES=0` 时只发一次请求 |
| 区间冲突、三域缺失样例 | 标准冲突样例仅调用行车模型，缺失样例没有模型调用。两者都没有级别或草稿。冲突与缺项同时出现时先核对已确认区间 |
| 模型回复中断或复核失败 | 在离线测试中模拟。查看[编排审计错误码](../skills/orchestration/README.md#模块接入与失败排查)，不得接受异常结束的回复。调用完成仍可能复核失败，不能只看 `model_calls.status` |
| 双窗口提交同一份冲突快照 | 先产生 V1，再在两个窗口提交相同的新运行。遇到处理中 409 的窗口应隐藏 V1，等新快照落库后自动显示待会商。另一个窗口停止等待后可沿用原请求重试 |
| 审计抽屉与字段校验 | 在研判完成前打开审计，完成后自动载入该运行。手工查询历史编号时不要覆盖输入。非法压力返回 422，修改原文时保留事件、运行编号和其他字段 |
| 存储暂不可写 | 仅在隔离测试库注入故障。恢复写入后同一实例原样重试，按 `attempt_id` 区分各轮，只有 `committed=true` 的最终版本生效。原样再读不递增版本。详见[审计说明](../skills/audit/README.md#如何区分重试与已提交结果) |

验收记录至少写明提交版本、测试模式、场景、事件及运行编号、预期与实际结果。失败时附脱敏的错误路径或审计记录，区分已通过、未通过和未执行的项目。
