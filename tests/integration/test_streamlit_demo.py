"""Exercise the public demo's controls against the in-process replay backend."""

import json
from datetime import datetime

import pytest
from streamlit.testing.v1 import AppTest

from app import main
from app.model import ROOT


def example(name):
    return json.loads((ROOT / "docs/examples" / name).read_text(encoding="utf-8"))


CASES = [
    {"input": example(f"{name}.request.json"), "result": example(f"{name}.response.json")}
    for name in ("normal", "incomplete", "conflict")
] + example("replay.json")


@pytest.fixture
def demo(monkeypatch, tmp_path):
    config = {"AGENT_MODE": "replay", "METRO_DB_PATH": str(tmp_path / "demo.sqlite3")}
    for key, value in config.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")
    monkeypatch.setattr(main, "settings", lambda: config.copy())
    return AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=10).run()


def click(demo, label):
    next(button for button in demo.button if button.label == label).click().run()
    assert not demo.exception


def backend(demo):
    demo.radio[0].set_value("后端联调").run()
    click(demo, "📝 提交研判")


def body(demo):
    return json.loads(demo.text_area[0].value)


def displayed_json(demo):
    return (json.loads(widget.value) for widget in demo.json)


def current(demo):
    return next(row for row in displayed_json(demo) if "situation" in row)


def audit_rows(demo):
    return [row for row in displayed_json(demo) if "layer" in row]


def lag(request):
    passenger = request["inputs"]["passenger"]
    if passenger:
        return datetime.fromisoformat(request["snapshot_at"]) - datetime.fromisoformat(
            passenger["observed_at"]
        )


def test_catalog_preview_and_transfer(demo):
    assert len(demo.selectbox[0].options) == len(CASES) == 33
    for index, case in enumerate(CASES):
        demo.selectbox[0].select_index(index).run()
        assert not demo.exception
        assert json.loads(demo.json[0].value) == case["input"]
        expected = case["result"]["situation"]
        assert demo.metric[1].value == expected["rule_id"]
        assert (expected["response_level"] or "暂缓分级") in demo.metric[0].value
        assert bool(demo.success) == bool(expected["draft"])
    backend(demo)
    assert demo.selectbox[0].value == len(CASES) - 1


def test_generated_requests_keep_observation_offsets(demo):
    backend(demo)
    assert len(demo.selectbox[0].options) == len(CASES)
    for index, case in enumerate(CASES):
        demo.selectbox[0].select_index(index).run()
        before, after = case["input"], body(demo)
        assert after["inputs"]["operations"] == before["inputs"]["operations"]
        assert after["inputs"]["equipment"] == before["inputs"]["equipment"]
        assert lag(after) == lag(before)
        assert after["run_id"] != before["run_id"]
    click(demo, "🔄 重新生成")
    assert body(demo)["run_id"] != after["run_id"]


def test_reopen_form_conflict_and_recovery(demo):
    backend(demo)
    first = body(demo)
    click(demo, "✅ 提交研判")
    assert demo.metric[1].value == "R2"
    assert current(demo)["situation"]["draft"]["version"] == 1
    click(demo, "📝 提交研判")
    assert demo.checkbox[0].value
    assert body(demo)["run_id"] != first["run_id"]
    demo.checkbox[0].uncheck().run()
    assert body(demo)["event_id"] != first["event_id"]
    demo.checkbox[0].check().run()
    demo.selectbox[0].select_index(2).run()
    conflict = body(demo)
    assert conflict["event_id"] == first["event_id"]
    assert conflict["snapshot_at"] > first["snapshot_at"]
    assert conflict["inputs"]["equipment"]["section_id"] == "SEC-02"
    click(demo, "✅ 提交研判")
    assert demo.metric[1].value == "R_CONFLICT"
    assert not demo.success and current(demo)["situation"]["draft"] is None
    click(demo, "📝 提交研判")
    demo.selectbox[0].select_index(0).run()
    click(demo, "✅ 提交研判")
    assert current(demo)["event_id"] == first["event_id"]
    assert current(demo)["situation"]["draft"]["version"] == 2


def test_history_retry_and_conflicts_show_current_snapshot(demo):
    sequence = example("sequence.json")
    demo.radio[0].set_value("后端联调").run()
    for step in sequence["steps"]:
        click(demo, "📝 提交研判")
        request = example(step["base"])
        request.update(
            event_id=sequence["event_id"], run_id=step["run_id"], snapshot_at=step["snapshot_at"]
        )
        request["inputs"]["passenger"]["observed_at"] = step["observed_at"]
        demo.text_area[0].set_value(json.dumps(request)).run()
        click(demo, "✅ 提交研判")
        expected = step["expect"]
        assert any("409" in item.value for item in demo.info) == (expected["http_status"] == 409)
        result = current(demo)
        assert result["run_id"] == expected["current_run_id"]
        draft = result["situation"]["draft"]
        assert (draft or {}).get("version") == expected["current_draft_version"]


def test_run_id_conflict_on_new_event_preserves_reason(demo):
    backend(demo)
    first = body(demo)
    click(demo, "✅ 提交研判")
    click(demo, "📝 提交研判")
    other_event = {**first, "event_id": "EVT-OTHER"}
    demo.text_area[0].set_value(json.dumps(other_event)).run()
    click(demo, "✅ 提交研判")
    notice = demo.info[0].value
    assert "409" in notice and "运行编号已用于另一份请求" in notice
    assert not demo.success and not demo.metric


@pytest.mark.parametrize("text", ["{", "[]", "null"])
def test_invalid_json_stays_editable(demo, text):
    backend(demo)
    demo.text_area[0].set_value(text).run()
    click(demo, "✅ 提交研判")
    assert demo.error and demo.text_area[0].value == text


def test_422_can_be_corrected_and_retried_without_creating_a_version(demo):
    backend(demo)
    request = body(demo)
    invalid = json.dumps({**request, "run_id": "bad"})
    demo.text_area[0].set_value(invalid).run()
    click(demo, "✅ 提交研判")
    assert "422" in demo.error[0].value and "run_id" in demo.error[0].value
    assert demo.text_area[0].value == invalid
    demo.text_area[0].set_value(json.dumps(request)).run()
    click(demo, "✅ 提交研判")
    result = current(demo)
    assert result["run_id"] == request["run_id"] and result["situation"]["draft"]["version"] == 1
    click(demo, "原样重试")
    assert not demo.error and current(demo) == result


def test_audit_does_not_outlive_query(demo):
    backend(demo)
    first = body(demo)
    click(demo, "✅ 提交研判")
    click(demo, "📝 提交研判")
    demo.checkbox[0].uncheck().run()
    click(demo, "✅ 提交研判")
    second = current(demo)
    assert second["event_id"] != first["event_id"]
    click(demo, "📜 审计轨迹")
    assert demo.text_input(key="audit_run_input").value == second["run_id"]
    demo.text_input(key="audit_run_input").set_value(first["run_id"]).run()
    click(demo, "查询审计")
    rows = audit_rows(demo)
    assert len(rows) == 9
    assert {row["run_id"] for row in rows} == {first["run_id"]}
    assert current(demo) == second
    demo.text_input(key="audit_run_input").set_value("RUN-UNKNOWN").run()
    assert not audit_rows(demo)
    demo.text_input(key="event_input").set_value(first["event_id"]).run()
    click(demo, "🔍 查询")
    assert current(demo)["run_id"] == first["run_id"] and not audit_rows(demo)
    click(demo, "📜 审计轨迹")
    click(demo, "查询审计")
    assert len(audit_rows(demo)) == 9
    demo.text_input(key="event_input").set_value("EVT-UNKNOWN").run()
    click(demo, "🔍 查询")
    assert demo.error and not audit_rows(demo) and not demo.success
