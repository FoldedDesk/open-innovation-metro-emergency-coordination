"""城市轨交应急处置协同的 Streamlit 演练入口，进程内调用同一 FastAPI 服务。"""

import asyncio
import json
import os
import re
import tempfile
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import streamlit as st

from app.main import create_app
from skills.audit import StorageError

ROOT = Path(__file__).resolve().parent
# ── 常量 ────────────────────────────────────────────────────────────────────
ID_RE = re.compile(r"^[A-Z][A-Z0-9_-]{0,63}$")

DOMAIN_NAMES = {"operations": "行车", "passenger": "客运", "equipment": "设备"}
STATUS_ZH = {
    "confirmed": "已确认",
    "pending_collection": "待采集",
    "pending_verification": "待核实",
    "pending_investigation": "待排查",
    "ready": "已研判",
    "incomplete": "待补充",
    "needs_consultation": "待会商",
}
LEVEL_ICON = {"DEMO_1": "🟩", "DEMO_2": "🟨", "DEMO_3": "🟥"}

EXAMPLES_DIR = ROOT / "docs" / "examples"


def _load_example(name: str) -> dict | list:
    with open(EXAMPLES_DIR / name, encoding="utf-8") as f:
        return json.load(f)


BASICS = [
    {
        "label": "三域确认",
        "input": _load_example("normal.request.json"),
        "result": _load_example("normal.response.json"),
    },
    {
        "label": "数据缺失",
        "input": _load_example("incomplete.request.json"),
        "result": _load_example("incomplete.response.json"),
    },
    {
        "label": "区间冲突",
        "input": _load_example("conflict.request.json"),
        "result": _load_example("conflict.response.json"),
    },
]

SAMPLES = BASICS + _load_example("replay.json")


def sample_label(i):
    row = SAMPLES[i]
    if i < len(BASICS):
        return row["label"]
    code = row["input"]["event_id"].rsplit("-", 1)[-1]
    return f"{code} · {row['group']} · {row['label']}"


def valid_id(value):
    return isinstance(value, str) and ID_RE.fullmatch(value) is not None


def iso8(dt):
    return dt.astimezone(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def prepare_body(sample_input, current_result):
    """整体平移快照，保留客流证据的相对时差，包括未来样本。"""
    body = deepcopy(sample_input)
    t = datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    if current_result:
        previous = datetime.fromisoformat(current_result["snapshot_at"])
        t = max(t, previous + timedelta(seconds=1))
    pax = body["inputs"]["passenger"]
    if pax is not None:
        age = datetime.fromisoformat(body["snapshot_at"]) - datetime.fromisoformat(
            pax["observed_at"]
        )
        pax["observed_at"] = iso8(t - age)
    body["event_id"] = (
        current_result["event_id"] if current_result else "EVT-" + uuid.uuid4().hex[:16].upper()
    )
    body["run_id"] = "RUN-" + uuid.uuid4().hex[:16].upper()
    body["snapshot_at"] = iso8(t)
    return body


# 同一交互在一个事件循环中完成。生命周期退出时关闭数据库，静态预览无需启动服务。
async def request(path, body=None):
    db = os.getenv("METRO_DB_PATH") or Path(tempfile.gettempdir()) / "metro_streamlit.sqlite3"
    app = create_app(db_path=db)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        if body is None:
            response = await client.get(path)
            response.raise_for_status()
            return response.json()
        return await submit_and_read(client, path, body)


async def submit_and_read(client, path, body):
    """历史提交和 409 都要回查当前快照，不能用提交响应覆盖最新草稿。"""
    response = await client.post(path, json=body)
    notice = ""
    original = None
    pending = False
    if response.status_code == 409:
        reason = response.json()["error"]["message"]
        notice = f"HTTP 409 · {reason}。"
        pending = reason in {"该事件仍在处理中", "该运行仍在处理中"}
    else:
        response.raise_for_status()
        original = response.json()

    for attempt in range(18 if pending else 1):
        if attempt:
            await asyncio.sleep(2)
        response = await client.get(f"/api/v1/events/{body['event_id']}/current")
        if pending and response.status_code == 404:
            continue
        if notice and response.status_code == 404:
            return None, notice + "该事件暂无已保存的快照。"
        response.raise_for_status()
        current = response.json()
        if (
            pending
            and current["run_id"] != body["run_id"]
            and current["snapshot_at"] <= body["snapshot_at"]
        ):
            continue
        if original and original["run_id"] != current["run_id"]:
            notice = f"本次返回 {original['run_id']}，下方显示当前运行 {current['run_id']} 的结果。"
        elif notice:
            notice += "下方为当前已保存的快照。"
        return current, notice
    return None, notice + "尚未查到本次运行或更新的快照，草稿已隐藏，请稍后原样重试。"


SERVICE_ERRORS = (httpx.HTTPError, StorageError, ValueError, TimeoutError)


def explain(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code == 404:
            return "未找到对应的事件记录"
        error = exc.response.json()["error"]
        path = error.get("path") or ""
        return f"HTTP {exc.response.status_code} · {path} {error['message']}"
    return "研判服务暂不可用，请检查服务端配置或稍后重试。"


# ── 页面渲染组件 ──────────────────────────────────────────────────────────────
def render_section_diagram(operations: dict):
    """复刻 SectionDiagram.vue — 用 Streamlit markdown 模拟区间示意。"""
    facts = operations.get("facts")
    if facts:
        sections = " · ".join(facts["affected_sections"])
        st.markdown(
            f"""
        <div style="background:linear-gradient(135deg,#1a3a4a,#0d2233);border-radius:12px;padding:20px;margin:8px 0;">
            <div style="color:#ffbd62;font-size:1.4em;font-weight:700;text-align:center;">
                🚇 {facts["section_id"]} 区间停车
            </div>
            <div style="color:#b8d4e1;text-align:center;margin-top:8px;">
                受影响区间：{sections}
            </div>
            <div style="display:flex;justify-content:center;gap:6px;margin-top:12px;">
                {"".join('<span style="width:40px;height:6px;background:#ffbd62;border-radius:3px;display:inline-block;"></span>' for _ in facts["affected_sections"])}
            </div>
        </div>
        """,
            unsafe_allow_html=True,
        )
    else:
        st.info("⏳ 等待行车记录…")


def render_domain_card(key: str, domain: dict):
    """复刻 Overview.vue 的专业域卡片。"""
    status = domain["status"]
    zh = STATUS_ZH.get(status, status)
    warn = status != "confirmed"
    badge = f":{'red' if warn else 'green'}[{zh}]"
    evidence = " · ".join(domain.get("evidence_ids") or []) or "—"
    with st.container(border=True):
        col1, col2 = st.columns([3, 1])
        with col1:
            st.markdown(f"**{DOMAIN_NAMES[key]}研判** {badge}")
        with col2:
            st.caption(f"证据 `{evidence}`")
        st.markdown(domain["summary"])
        if domain.get("facts"):
            with st.expander("查看事实数据"):
                st.json(domain["facts"])


def render_situation(situation: dict, result: dict):
    """复刻 Overview.vue 的综合态势 + 草稿区域。"""
    status = situation["status"]
    zh = STATUS_ZH.get(status, status)
    warn = status != "ready"

    st.markdown(f"### 综合态势  :{'red' if warn else 'green'}[{zh}]")

    # 指标按内容宽度自动换行，避免窄窗口丢失 DEMO 级别或规则后缀。
    with st.container(horizontal=True, wrap=True, gap="large"):
        if status == "ready" and situation.get("response_level"):
            level = situation["response_level"]
            icon = LEVEL_ICON.get(level, "⬜")
            st.metric("建议响应级别", f"{icon} {level}", width="content")
        else:
            st.metric("建议响应级别", "暂缓分级", width="content")
        st.metric("命中规则", situation.get("rule_id", "—"), width="content")

    st.markdown(situation["summary"])

    # 草稿区域
    st.markdown("---")
    if status == "ready" and situation.get("draft"):
        draft = situation["draft"]
        version = draft.get("version", "?")
        st.markdown(f"**对外口径草稿**  `V{version}`")
        st.success(draft["text"])
        ops_evidence = " · ".join(result["domains"]["operations"].get("evidence_ids") or [])
        st.caption(f"事实来源：行车研判 · {ops_evidence}")
        st.caption("🔒 演练草稿，待授权岗位审核")
    else:
        reason = (
            "请先会商确认事件区间。"
            if status == "needs_consultation"
            else "请核实并补充研判所需的信息。"
        )
        st.warning(f"🔒 暂无有效草稿\n\n{reason}")


def render_audit(records: list):
    """复刻 AuditTrail.vue — 用 expander 展示每条审计记录。"""
    agents = {
        "operations": "行车",
        "passenger": "客运",
        "equipment": "设备",
        "situation": "态势与口径",
        "audit": "审计",
    }
    layers = {
        "dispatch": "委托派发",
        "domain": "专业结论",
        "situation": "综合研判",
        "version": "版本登记",
    }
    source = {"agent": "实际模块", "replay_stand_in": "回放替身", "unavailable": "模块未执行"}

    if not records:
        st.info("暂无审计记录")
        return

    for i, item in enumerate(records, 1):
        agent_zh = agents.get(item.get("agent", ""), item.get("agent", "?"))
        layer_zh = layers.get(item.get("layer", ""), item.get("layer", "?"))
        impl = source.get(item.get("implementation", ""), "")
        err = item.get("error_code")
        label = f"`{str(i).zfill(2)}` **{agent_zh} · {layer_zh}**"
        if impl:
            label += f" · {impl}"
        if err:
            label += f"  :red[{err}]"
        with st.expander(label):
            st.markdown(item.get("decision", ""))
            st.json(item)


# ── 主页面逻辑 ────────────────────────────────────────────────────────────────
def main():
    st.set_page_config(page_title="城市轨交应急处置协同", page_icon="🚇", layout="wide")
    st.title("🚇 区间停车 演练")
    st.caption("CASE 45 · 综合智能体系统 · 层级式编排 — 仅供演练，行车指令与广播由授权岗位执行")

    state = st.session_state
    for name, default in {
        "result": None,
        "notice": "",
        "error": "",
        "last_body": None,
        "selected": 0,
        "panel": None,
    }.items():
        state.setdefault(name, default)

    mode = st.radio(
        "数据来源",
        ["本地样例", "后端联调"],
        horizontal=True,
        key="mode_radio",
        on_change=close_panel,
    )
    if mode == "本地样例":
        render_local_sample()
    else:
        render_backend_mode()
    st.markdown("---")
    st.caption("🛡️ 仅供演练 · 行车指令与广播由授权岗位执行 |  `CASE 45`")


def render_local_sample():
    state = st.session_state
    idx = st.selectbox(
        "演练场景",
        range(len(SAMPLES)),
        index=state.selected,
        format_func=sample_label,
        key="sample_idx",
    )
    state.selected = idx
    sample = SAMPLES[idx]
    st.caption(f"共 {len(SAMPLES)} 组预存样例。仅预览，不提交研判、不写入审计。")
    st.markdown("---")
    show_identity(sample["result"], "本地样例")
    with st.expander("查看请求报文"):
        st.json(sample["input"])
    with st.expander("查看预存结果"):
        st.json(sample["result"])
    render_overview(sample["result"])


def show_identity(result, mode):
    moment = result["snapshot_at"][:19].replace("T", " ")
    st.markdown(
        f"**模式**：`{mode}`  |  **事件编号** `{result['event_id']}`  |  "
        f"**态势时点** `{moment}`  |  **运行编号** `{result['run_id']}`"
    )


def render_backend_mode():
    state = st.session_state
    col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
    col1.text_input(
        "事件编号",
        placeholder="输入事件编号（如 EVT-045-001）",
        key="event_input",
        label_visibility="collapsed",
    )
    col2.button("🔍 查询", on_click=query_event, width="stretch")
    col3.button("📝 提交研判", on_click=open_submit, width="stretch")
    col4.button("📜 审计轨迹", on_click=open_audit, width="stretch")

    if state.panel == "submit":
        render_submit_panel()
    elif state.panel == "audit":
        render_audit_panel()

    if state.error:
        st.error(state.error)
    if state.notice:
        st.info(state.notice)
    if state.last_body and state.panel != "submit":
        st.button("原样重试", on_click=retry, help="沿用上次提交的运行编号与完整报文。")
    # 编辑新报文或提交失败时，旧快照的草稿不能被当作这次研判结果。
    if state.panel == "submit":
        return
    result = state.result
    if result:
        show_identity(result, {"model": "模型研判", "replay": "离线回放"}[result["mode"]])
        with st.expander("查看研判报文"):
            st.json(result)
        render_overview(result)
    elif not state.error and not state.notice and not state.panel:
        st.info("可提交一份模拟快照，或用已有事件编号查询后端最新结果。")


def render_overview(result: dict):
    """复刻 Overview.vue 的完整布局。"""
    # 左列：区间示意 + 专业域
    left, right = st.columns([1, 1])

    with left:
        render_section_diagram(result["domains"]["operations"])
        confirmed = sum(1 for d in result["domains"].values() if d["status"] == "confirmed")
        st.markdown(f"**专业域研判**  {confirmed} / 3 已确认")
        for key in ["operations", "passenger", "equipment"]:
            render_domain_card(key, result["domains"][key])

    with right:
        render_situation(result["situation"], result)


def clear_audit():
    st.session_state.audit_records = None
    st.session_state.audit_error = ""


def close_panel():
    st.session_state.panel = None
    clear_audit()


def query_event():
    close_panel()
    state = st.session_state
    state.result = state.last_body = None
    state.notice = state.error = ""
    event_id = state.event_input.strip()
    if not valid_id(event_id):
        state.error = "请使用大写字母开头的事件编号，如 EVT-045-001。"
        return
    try:
        state.result = asyncio.run(request(f"/api/v1/events/{event_id}/current"))
    except SERVICE_ERRORS as exc:
        state.error = explain(exc)


def open_submit():
    state = st.session_state
    if state.panel == "submit":
        return
    clear_audit()
    state.panel = "submit"
    state.dialog_sample_idx = state.selected
    state.dialog_same = bool(state.result)
    regenerate()


def regenerate():
    # 回调在控件渲染前执行，直接更新编辑框绑定的值，避免上次运行的报文残留。
    state = st.session_state
    state.selected = state.dialog_sample_idx
    current = state.result if state.dialog_same else None
    body = prepare_body(SAMPLES[state.selected]["input"], current)
    state.dialog_body_text = json.dumps(body, ensure_ascii=False, indent=2)
    state.error = state.notice = ""


def render_submit_panel():
    st.markdown("### 📝 提交研判")
    c1, c2, c3 = st.columns([2, 2, 1])
    c1.selectbox(
        "请求样例",
        range(len(SAMPLES)),
        format_func=sample_label,
        key="dialog_sample_idx",
        on_change=regenerate,
    )
    c2.checkbox(
        "沿用当前事件",
        disabled=not st.session_state.result,
        key="dialog_same",
        on_change=regenerate,
    )
    c3.button("🔄 重新生成", key="dialog_regen", on_click=regenerate, width="stretch")
    st.caption("切换样例或更改沿用选项会重新生成报文。仅可提交虚构数据，请勿填写真实运营信息。")
    st.text_area("研判请求 JSON", height=280, key="dialog_body_text")
    st.button("✅ 提交研判", type="primary", key="dialog_submit", on_click=submit)


def submit():
    state = st.session_state
    state.notice = state.error = ""
    state.last_body = None
    try:
        body = json.loads(state.dialog_body_text)
        if not isinstance(body, dict):
            state.error = "研判请求应为一个 JSON 对象。"
            return
        json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError):
        state.error = "研判请求应为一个合法的 JSON 对象，请检查输入。"
        return
    if not valid_id(body.get("event_id")):
        state.error = "请输入大写字母开头的事件编号。"
        return
    state.last_body = body
    retry()


def retry():
    state = st.session_state
    body = state.last_body
    state.result = None
    state.notice = state.error = ""
    state.event_input = body["event_id"]
    close_panel()
    try:
        state.result, state.notice = asyncio.run(request("/api/v1/assessments", body))
    except SERVICE_ERRORS as exc:
        state.error = explain(exc)
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 422:
            state.last_body = None
            state.panel = "submit"
            state.dialog_same = False


def open_audit():
    clear_audit()
    state = st.session_state
    state.panel = "audit"
    state.audit_run_input = (state.result or {}).get("run_id", "")


def query_audit():
    clear_audit()
    state = st.session_state
    run_id = state.audit_run_input.strip()
    if not valid_id(run_id):
        state.audit_error = "请输入有效运行编号。"
        return
    try:
        state.audit_records = asyncio.run(request(f"/api/v1/runs/{run_id}/audit"))
    except SERVICE_ERRORS as exc:
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
            state.audit_error = "未找到对应运行记录"
        else:
            state.audit_error = explain(exc)


def render_audit_panel():
    st.markdown("### 📜 审计轨迹")
    st.text_input(
        "运行编号",
        key="audit_run_input",
        on_change=clear_audit,
        placeholder="输入运行编号（如 RUN-001）",
    )
    st.button("查询审计", key="audit_query", on_click=query_audit)
    if st.session_state.audit_error:
        st.warning(st.session_state.audit_error)
    if st.session_state.audit_records is not None:
        render_audit(st.session_state.audit_records)


main()
