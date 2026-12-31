"""Streamlit 演练页面 — 进程内直调 FastAPI，无需单独起 uvicorn。

复刻 frontend/ 的 Vue 演练页面：本地样例 / 后端联调 / 提交研判 / 审计轨迹。
"""

import asyncio
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parent

# ── 初始化 FastAPI app（进程内， lifespan 由 ASGITransport 管理）──────────────
# SQLite 路径：优先环境变量，否则用临时目录（Streamlit Cloud 只读文件系统）
_db = os.environ.get("METRO_DB_PATH") or str(Path(os.environ.get("TMPDIR", "/tmp")) / "metro_streamlit.sqlite3")
os.environ["METRO_DB_PATH"] = _db

from app.main import create_app  # noqa: E402

@st.cache_resource(show_spinner="初始化研判服务…")
def _init_app():
    """创建 FastAPI app 并在后台线程永久持有 lifespan（SQLite store 保持打开）。

    lifespan_context 退出时会执行 store.close()，所以必须用后台线程永久持有
    异步上下文，而不是 asyncio.run（run 结束即退出上下文）。
    """
    import asyncio
    import threading

    app = create_app(db_path=_db)
    loop = asyncio.new_event_loop()
    ready = threading.Event()

    def _hold():
        asyncio.set_event_loop(loop)
        async def _run():
            async with app.router.lifespan_context(app):
                ready.set()          # lifespan 已进入，store 已打开
                await asyncio.Event().wait()  # 永久阻塞直到进程结束
        loop.run_until_complete(_run())

    t = threading.Thread(target=_hold, daemon=True)
    t.start()
    ready.wait(timeout=10)
    return app

_fastapi_app = _init_app()

# ASGITransport 无网络开销；每个请求内新建 client 避免跨事件循环复用问题。
def _new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_fastapi_app), base_url="http://test", timeout=30
    )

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

def _load_example(name: str) -> dict:
    with open(EXAMPLES_DIR / name, encoding="utf-8") as f:
        return json.load(f)

SAMPLES = [
    {"label": "三域确认", "input": _load_example("normal.request.json"), "result": _load_example("normal.response.json")},
    {"label": "数据缺失", "input": _load_example("incomplete.request.json"), "result": _load_example("incomplete.response.json")},
    {"label": "区间冲突", "input": _load_example("conflict.request.json"), "result": _load_example("conflict.response.json")},
]

# ── 工具函数 ─────────────────────────────────────────────────────────────────
def valid_id(value: str) -> bool:
    return bool(ID_RE.match(value))

def iso8(dt: datetime) -> str:
    return dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S+08:00")

def now_plus8() -> datetime:
    return datetime.now(timezone(timedelta(hours=8)))

def prepare_body(sample_input: dict, current_result: dict | None) -> dict:
    """复刻 samples.ts::prepare — 生成新的 event_id / run_id / snapshot_at。"""
    body = json.loads(json.dumps(sample_input))  # deep clone
    now = now_plus8()
    if current_result:
        t = max(now, datetime.fromisoformat(current_result["snapshot_at"]) + timedelta(seconds=1))
    else:
        t = now
    pax = body.get("inputs", {}).get("passenger")
    if pax:
        age = (t - datetime.fromisoformat(pax["observed_at"].replace("+08:00", "+08:00"))).total_seconds()
        pax["observed_at"] = iso8(t - timedelta(seconds=age))
    body["event_id"] = current_result["event_id"] if current_result else "EVT-" + uuid.uuid4().hex[:16].upper()
    body["run_id"] = "RUN-" + uuid.uuid4().hex[:16].upper()
    body["snapshot_at"] = iso8(t)
    return body

# ── API 调用（同步包装异步；每次新建 client 避免跨事件循环复用） ──────────────
def api_submit(body: dict) -> dict:
    async def _do():
        async with _new_client() as c:
            resp = await c.post("/api/v1/assessments", json=body)
            resp.raise_for_status()
            return resp.json()
    return asyncio.run(_do())

def api_current(event_id: str) -> dict:
    async def _do():
        async with _new_client() as c:
            resp = await c.get(f"/api/v1/events/{event_id}/current")
            resp.raise_for_status()
            return resp.json()
    return asyncio.run(_do())

def api_audit(run_id: str) -> list:
    async def _do():
        async with _new_client() as c:
            resp = await c.get(f"/api/v1/runs/{run_id}/audit")
            resp.raise_for_status()
            return resp.json()
    return asyncio.run(_do())

# ── 页面渲染组件 ──────────────────────────────────────────────────────────────
def render_section_diagram(operations: dict):
    """复刻 SectionDiagram.vue — 用 Streamlit markdown 模拟区间示意。"""
    facts = operations.get("facts")
    if facts:
        sections = " · ".join(facts["affected_sections"])
        st.markdown(f"""
        <div style="background:linear-gradient(135deg,#1a3a4a,#0d2233);border-radius:12px;padding:20px;margin:8px 0;">
            <div style="color:#ffbd62;font-size:1.4em;font-weight:700;text-align:center;">
                🚇 {facts['section_id']} 区间停车
            </div>
            <div style="color:#b8d4e1;text-align:center;margin-top:8px;">
                受影响区间：{sections}
            </div>
            <div style="display:flex;justify-content:center;gap:6px;margin-top:12px;">
                {''.join(f'<span style="width:40px;height:6px;background:#ffbd62;border-radius:3px;display:inline-block;"></span>' for _ in facts["affected_sections"])}
            </div>
        </div>
        """, unsafe_allow_html=True)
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

    col1, col2 = st.columns(2)
    with col1:
        if status == "ready" and situation.get("response_level"):
            level = situation["response_level"]
            icon = LEVEL_ICON.get(level, "⬜")
            st.metric("建议响应级别", f"{icon} {level}")
        else:
            st.metric("建议响应级别", "暂缓分级")
    with col2:
        st.metric("命中规则", situation.get("rule_id", "—"))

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
        reason = "请先会商确认事件区间。" if status == "needs_consultation" else "请核实并补充研判所需的信息。"
        st.warning(f"🔒 暂无有效草稿\n\n{reason}")

def render_audit(records: list):
    """复刻 AuditTrail.vue — 用 expander 展示每条审计记录。"""
    agents = {"operations": "行车", "passenger": "客运", "equipment": "设备", "situation": "态势与口径", "audit": "审计"}
    layers = {"dispatch": "委托派发", "domain": "专业结论", "situation": "综合研判", "version": "版本登记"}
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

    # 初始化 session state
    for k, v in {"result": None, "notice": "", "error": "", "last_body": "", "mode": "本地样例"}.items():
        if k not in st.session_state:
            st.session_state[k] = v

    # ── 顶栏：数据来源切换 ──
    col_mode, col_spacer = st.columns([1, 4])
    with col_mode:
        mode = st.radio("数据来源", ["本地样例", "后端联调"], horizontal=True, key="mode_radio",
                         label_visibility="collapsed")
    st.session_state["mode"] = mode

    if mode == "本地样例":
        render_local_sample()
    else:
        render_backend_mode()

    # 页脚
    st.markdown("---")
    st.caption("🛡️ 仅供演练 · 行车指令与广播由授权岗位执行  |  `CASE 45`")

def render_local_sample():
    """本地样例模式：选择场景 → 查看预设结果。"""
    labels = [s["label"] for s in SAMPLES]
    idx = st.selectbox("演练场景", range(len(labels)), format_func=lambda i: labels[i], key="sample_idx")
    sample = SAMPLES[idx]

    st.markdown("---")
    st.markdown(f"**模式**：`{st.session_state['mode']}`")
    st.markdown(f"**事件编号** `{sample['result']['event_id']}`  |  **态势时点** `{sample['result']['snapshot_at'][:19].replace('T',' ')}`  |  **运行编号** `{sample['result']['run_id']}`")

    with st.expander("查看请求报文"):
        st.json(sample["input"])

    render_overview(sample["result"])

def render_backend_mode():
    """后端联调模式：查询 / 提交研判 / 审计轨迹。"""
    col1, col2, col3, col4 = st.columns([2, 1, 1, 1])

    with col1:
        event_input = st.text_input("事件编号", placeholder="输入事件编号（如 EVT-045-001）", key="event_input", label_visibility="collapsed")
    with col2:
        if st.button("🔍 查询", use_container_width=True):
            _do_query(event_input.strip())
    with col3:
        if st.button("📝 提交研判", use_container_width=True):
            _open_submit_panel()
    with col4:
        if st.button("📜 审计轨迹", use_container_width=True):
            _open_audit_panel()

    # 内嵌面板（提交研判 / 审计轨迹）
    if st.session_state.get("show_submit"):
        _render_submit_panel()
    if st.session_state.get("show_audit"):
        _render_audit_panel()

    # 错误 / 通知
    if st.session_state.get("error"):
        st.error(st.session_state["error"])
    if st.session_state.get("notice"):
        st.info(st.session_state["notice"])

    # 结果展示
    result = st.session_state.get("result")
    if result:
        mode_label = {"model": "模型研判", "replay": "离线回放"}.get(result.get("mode"), "后端联调")
        st.markdown(f"**模式**：`{mode_label}`  |  **事件编号** `{result['event_id']}`  |  **态势时点** `{result['snapshot_at'][:19].replace('T',' ')}`  |  **运行编号** `{result['run_id']}`")
        with st.expander("查看研判报文"):
            st.json(result)
        render_overview(result)
    else:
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

def _do_query(event_id: str):
    """查询当前快照。"""
    st.session_state["result"] = None
    st.session_state["error"] = ""
    st.session_state["notice"] = ""
    if not valid_id(event_id):
        st.session_state["error"] = "请使用大写字母开头的事件编号，如 EVT-045-001。"
        return
    try:
        data = api_current(event_id)
        st.session_state["result"] = data
        st.session_state["last_body"] = ""
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            st.session_state["error"] = "未找到对应的事件记录"
        else:
            st.session_state["error"] = f"HTTP {e.response.status_code} · {e.response.text}"
    except Exception as e:
        st.session_state["error"] = str(e)

def _open_submit_panel():
    st.session_state["show_submit"] = True
    st.session_state["show_audit"] = False
    # 打开面板时预生成一份报文
    if "dialog_body" not in st.session_state:
        current = st.session_state.get("result")
        idx = st.session_state.get("dialog_sample_idx", 0)
        st.session_state["dialog_body"] = json.dumps(
            prepare_body(SAMPLES[idx]["input"], current if st.session_state.get("dialog_same") else None),
            ensure_ascii=False, indent=2)

def _open_audit_panel():
    st.session_state["show_audit"] = True
    st.session_state["show_submit"] = False
    st.session_state["audit_run_id"] = (st.session_state.get("result") or {}).get("run_id", "")

# ── 内嵌面板（条件渲染，AppTest 可测；替代 st.dialog 模态框） ─────────────────

def _render_submit_panel():
    """提交研判内嵌面板：样例选择 + 沿用当前事件 + JSON 编辑 + 提交。"""
    st.markdown("### 📝 提交研判")
    current_result = st.session_state.get("result")

    c1, c2, c3 = st.columns([2, 2, 1])
    with c1:
        idx = st.selectbox("请求样例", range(len(SAMPLES)),
                           format_func=lambda i: SAMPLES[i]["label"], key="dialog_sample_idx")
    with c2:
        same = st.checkbox("沿用当前事件", value=bool(current_result),
                           disabled=not bool(current_result), key="dialog_same")
    with c3:
        if st.button("🔄 重新生成", key="dialog_regen", use_container_width=True):
            st.session_state["dialog_body"] = json.dumps(
                prepare_body(SAMPLES[idx]["input"], current_result if same else None),
                ensure_ascii=False, indent=2)

    st.caption("切换样例会重置编辑内容。仅可提交虚构数据，请勿填写真实运营信息。")
    body_text = st.text_area("研判请求 JSON", value=st.session_state.get("dialog_body", ""),
                             height=280, key="dialog_body_text")

    if st.button("✅ 提交研判", type="primary", key="dialog_submit"):
        try:
            body = json.loads(body_text)
        except json.JSONDecodeError:
            st.error("无法读取 JSON，请检查括号和引号。")
            return
        if not isinstance(body.get("event_id"), str) or not valid_id(body["event_id"]):
            st.error("请输入大写字母开头的事件编号。")
            return
        st.session_state["show_submit"] = False
        _do_submit(body)
        st.rerun()

def _render_audit_panel():
    """审计轨迹内嵌面板：运行编号输入 + 查询 + 记录列表。"""
    st.markdown("### 📜 审计轨迹")
    run_id = st.text_input("运行编号", value=st.session_state.get("audit_run_id", ""),
                           key="audit_run_input", placeholder="输入运行编号（如 RUN-001）")
    if st.button("查询审计", key="audit_query"):
        if not valid_id(run_id):
            st.error("请输入有效运行编号。")
            return
        try:
            records = api_audit(run_id)
            st.session_state["audit_records"] = records
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                st.session_state["audit_records"] = []
                st.warning("未找到对应运行记录")
            else:
                st.error(f"HTTP {e.response.status_code}")
        except Exception as e:
            st.error(str(e)
        )
    records = st.session_state.get("audit_records")
    if records is not None:
        render_audit(records)

def _do_submit(body: dict):
    """执行提交逻辑（复刻 workspace.ts::load）。"""
    st.session_state["result"] = None
    st.session_state["error"] = ""
    st.session_state["notice"] = ""
    st.session_state["last_body"] = json.dumps(body, ensure_ascii=False)

    event_id = body["event_id"]
    try:
        original = api_submit(body)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 409:
            st.session_state["notice"] = f"编号冲突、快照过期或该事件正在处理中（HTTP 409）。正在核对当前快照。"
        else:
            st.session_state["error"] = f"HTTP {e.response.status_code} · {e.response.text}"
            return
    except Exception as e:
        st.session_state["error"] = str(e)
        return

    # 409 后仍然查询当前快照
    try:
        current = api_current(event_id)
    except Exception as e:
        st.session_state["error"] = st.session_state["notice"] + str(e)
        st.session_state["notice"] = ""
        return

    if st.session_state["notice"]:
        st.session_state["notice"] = st.session_state["notice"].replace("正在核对当前快照。", "下方为当前已保存的快照。")

    if original and original.get("run_id") != current.get("run_id"):
        st.session_state["notice"] = f"本次返回 {original['run_id']}，下方显示当前运行 {current['run_id']} 的结果。"

    st.session_state["result"] = current

# ── 入口 ──────────────────────────────────────────────────────────────────────
main()