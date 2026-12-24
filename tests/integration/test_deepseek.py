"""DeepSeek wire format and four-Agent orchestration without network access."""

import asyncio
import json
from contextlib import closing

import httpx
import pytest
from dotenv import dotenv_values

from app.model import ROOT, ChatModel, load_model
from skills.audit import AuditStore
from skills.orchestration import assess


def test_template_requires_explicit_activation_and_a_key():
    config = dotenv_values(ROOT / ".env.example", interpolate=False)
    assert load_model(config).mode == "replay"
    config["AGENT_MODE"] = "model"
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY 或 LLM_API_KEY"):
        load_model(config)
    model = load_model({**config, "DEEPSEEK_API_KEY": "test-only"})
    assert model.name == "deepseek-flash"
    assert model.url == "https://api.deepseek.com/chat/completions"


def test_deepseek_key_is_not_used_for_other_providers():
    config = {
        "AGENT_MODE": "model",
        "LLM_BASE_URL": "https://api.deepseek.com.example.org",
        "LLM_MODEL": "deepseek-flash",
        "DEEPSEEK_API_KEY": "test-only",
    }
    with pytest.raises(ValueError, match="LLM_API_KEY"):
        load_model(config)


def test_explicit_generic_config_still_works_for_versioned_base():
    config = {
        "AGENT_MODE": "model",
        "LLM_BASE_URL": "https://api.deepseek.com/v1/",
        "LLM_MODEL": "deepseek-flash",
        "LLM_API_KEY": "test-only",
    }
    assert load_model(config).url == "https://api.deepseek.com/v1/chat/completions"


def example(kind):
    path = ROOT / "docs" / "examples" / f"normal.{kind}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def run_case(*, unpaid=None, finish="stop", conflict=False):
    sent = []

    def provider(request):
        body = json.loads(request.content)
        domain = json.loads(body["messages"][1]["content"])["domain"]
        sent.append((domain, request, body))
        if domain == unpaid:
            return httpx.Response(402, json={"error": {"message": "private-provider-detail"}})
        expected = example("response")
        if domain == "situation":
            answer = expected["situation"]
            del answer["draft"]["version"]
        else:
            answer = expected["domains"][domain]
        message = {"content": json.dumps(answer, ensure_ascii=False)}
        choice = {"message": message, "finish_reason": finish if domain == "situation" else "stop"}
        return httpx.Response(200, json={"choices": [choice]})

    model = ChatModel(
        "https://api.deepseek.com",
        "deepseek-flash",
        "test-only",
        transport=httpx.MockTransport(provider),
    )
    case = example("request")
    if conflict:
        case["inputs"]["equipment"]["section_id"] = "SEC-02"
    with closing(AuditStore(":memory:")) as store:
        result = asyncio.run(assess(case, store=store, model=model))
        audit = store.audit(case["run_id"])
    log = json.dumps([result, audit])
    assert "test-only" not in log and "private-provider-detail" not in log
    agents = {row["agent"]: row for row in audit if row["layer"] in {"domain", "situation"}}
    assert agents.keys() == {"operations", "passenger", "equipment", "situation"}
    assert all(row["implementation"] == "agent" for row in agents.values())
    if unpaid:
        [failed] = agents[unpaid]["model_calls"]
        assert failed["status"] == "error" and failed["http_status"] == 402
        assert agents[unpaid]["error_code"] == "MODEL_CALL_FAILED"
    if finish != "stop":
        assert agents["situation"]["error_type"] == "IncompleteCompletion"
        assert agents["situation"]["error_code"] == "MODEL_CALL_FAILED"
    assert result["mode"] == "model"
    assert [domain for domain, *_ in sent] == (
        ["operations"] if unpaid == "operations" or conflict else ["operations", "situation"]
    )
    for _, request, body in sent:
        assert str(request.url) == "https://api.deepseek.com/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-only"
        assert body["model"] == "deepseek-flash"
        assert body["response_format"] == {"type": "json_object"}
        assert body["thinking"] == {"type": "disabled"}
        assert "JSON" in body["messages"][0]["content"]
    return result


def test_deepseek_normal_draft():
    result = run_case()
    assert result["situation"] == example("response")["situation"]


def test_conflict_skips_situation_call():
    result = run_case(conflict=True)
    assert result["situation"]["rule_id"] == "R_CONFLICT"
    assert result["situation"]["draft"] is None


@pytest.mark.parametrize("finish", ["length", "content_filter", "tool_calls", None])
def test_unfinished_completion_blocks_even_valid_draft(finish):
    result = run_case(finish=finish)
    assert result["situation"]["rule_id"] == "R_ERROR"
    assert result["situation"]["draft"] is None
    assert result["situation"]["response_level"] is None


@pytest.mark.parametrize(
    ("domain", "rule"), [("operations", "R_INCOMPLETE"), ("situation", "R_ERROR")]
)
def test_deepseek_402_blocks_draft_without_retry(domain, rule):
    result = run_case(unpaid=domain)
    assert result["situation"]["rule_id"] == rule
    assert result["situation"]["draft"] is None
    assert result["situation"]["response_level"] is None
