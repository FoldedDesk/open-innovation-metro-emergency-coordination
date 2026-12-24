"""DeepSeek wire format and four-Agent orchestration without network access."""

import asyncio
import json
from contextlib import closing
from copy import deepcopy

import httpx
import pytest
from dotenv import dotenv_values

from app.model import ROOT, ChatModel, load_model
from skills.audit import AuditStore
from skills.orchestration import assess

PRIVATE = "private-provider-detail"
V1_CONFIG = {
    "AGENT_MODE": "model",
    "LLM_BASE_URL": "https://api.deepseek.com/v1/",
    "LLM_MODEL": "deepseek-flash",
    "LLM_API_KEY": "test-only",
}
S07 = next(
    case
    for case in json.loads((ROOT / "docs/examples/replay.json").read_text(encoding="utf-8"))
    if case["input"]["run_id"] == "RUN-045-S07"
)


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
    assert load_model(V1_CONFIG).url == "https://api.deepseek.com/v1/chat/completions"


def test_json_retry_configuration_applies_only_to_deepseek():
    assert load_model(V1_CONFIG).json_retries == 1
    for value in ("0", "1"):
        assert load_model({**V1_CONFIG, "DEEPSEEK_JSON_RETRIES": value}).json_retries == int(value)
    for value in ("", "-1", "2", "true"):
        with pytest.raises(ValueError, match="DEEPSEEK_JSON_RETRIES"):
            load_model({**V1_CONFIG, "DEEPSEEK_JSON_RETRIES": value})
    generic = {**V1_CONFIG, "LLM_BASE_URL": "https://provider.invalid/v1"}
    assert load_model({**generic, "DEEPSEEK_JSON_RETRIES": "2"}).json_retries == 0


def example(kind):
    path = ROOT / "docs" / "examples" / f"normal.{kind}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def assess_case(case, expected, reply, **options):
    sent = []

    def provider(request):
        body = json.loads(request.content)
        domain = json.loads(body["messages"][1]["content"])["domain"]
        sent.append((domain, request, body))
        if domain == "situation":
            answer = deepcopy(expected["situation"])
            del answer["draft"]["version"]
        else:
            answer = deepcopy(expected["domains"][domain])
        return reply(domain, answer)

    model = ChatModel(
        "https://api.deepseek.com",
        "deepseek-flash",
        "test-only",
        transport=httpx.MockTransport(provider),
        **options,
    )
    with closing(AuditStore(":memory:")) as store:
        result = asyncio.run(assess(case, store=store, model=model))
        audit = store.audit(case["run_id"])
    log = json.dumps([result, audit])
    assert "test-only" not in log and PRIVATE not in log
    assert len(audit) == 9
    assert all(row["attempt_id"] == 1 and row["committed"] for row in audit)
    agents = {row["agent"]: row for row in audit if row["layer"] in {"domain", "situation"}}
    assert agents.keys() == {"operations", "passenger", "equipment", "situation"}
    assert all(row["implementation"] == "agent" for row in agents.values())
    assert result["mode"] == "model"
    domains = [domain for domain, *_ in sent]
    for domain, row in agents.items():
        assert len(row["model_calls"]) == domains.count(domain)
        for call in row["model_calls"]:
            assert call.keys() <= {"model", "elapsed_ms", "status", "error_type", "http_status"}
            assert call["model"] == "deepseek-flash" and call["elapsed_ms"] >= 0
    for _, request, body in sent:
        assert str(request.url) == "https://api.deepseek.com/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-only"
        assert body["model"] == "deepseek-flash"
        assert body["response_format"] == {"type": "json_object"}
        assert body["thinking"] == {"type": "disabled"}
        assert "JSON" in body["messages"][0]["content"]
    return result, agents, domains


def completion(content, finish="stop"):
    choice = {"message": {"content": content}, "finish_reason": finish}
    return httpx.Response(200, json={"choices": [choice]})


def run_case(*, unpaid=None, finish="stop", conflict=False):
    def reply(domain, answer):
        if domain == unpaid:
            return httpx.Response(402, json={"error": {"message": PRIVATE}})
        return completion(json.dumps(answer), finish if domain == "situation" else "stop")

    case = example("request")
    if conflict:
        case["inputs"]["equipment"]["section_id"] = "SEC-02"
    result, agents, domains = assess_case(case, example("response"), reply)
    assert domains == (
        ["operations"] if unpaid == "operations" or conflict else ["operations", "situation"]
    )
    if unpaid:
        [failed] = agents[unpaid]["model_calls"]
        assert failed["status"] == "error" and failed["http_status"] == 402
        assert agents[unpaid]["error_code"] == "MODEL_CALL_FAILED"
    if finish != "stop":
        assert agents["situation"]["error_type"] == "IncompleteCompletion"
        assert agents["situation"]["error_code"] == "MODEL_CALL_FAILED"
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


def run_s07(*, operations=(), situation=(), **options):
    faults = {"operations": iter(operations), "situation": iter(situation)}

    def reply(domain, answer):
        fault = next(faults[domain], None)
        if fault == "response":
            return httpx.Response(200, text=PRIVATE)
        if fault == "message":
            return completion(PRIVATE)
        if fault == "truncated":
            return completion(PRIVATE, finish="length")
        if fault == "array":
            return completion("[]")
        if fault == "timeout":
            raise httpx.ReadTimeout(PRIVATE)
        if fault == "extra":
            answer["broadcast"] = True
        if fault == "forged":
            answer["facts"]["affected_sections"].append("SEC-99")
        answer["summary"] = PRIVATE  # Even a recovered candidate must be reviewed and re-rendered.
        return completion(json.dumps(answer))

    return assess_case(S07["input"], S07["result"], reply, **options)


@pytest.mark.parametrize(
    ("fault", "error"), [("response", "InvalidResponseJSON"), ("message", "InvalidMessageJSON")]
)
def test_s07_json_retry_is_independent_for_each_agent(fault, error):
    result, agents, sent = run_s07(operations=[fault], situation=[fault])
    assert sent == ["operations", "operations", "situation", "situation"]
    assert result == {**S07["result"], "mode": "model"}
    for domain in ("operations", "situation"):
        assert agents[domain]["error_code"] is None
        failed, recovered = agents[domain]["model_calls"]
        assert failed["status"] == "error" and failed["error_type"] == error
        assert recovered["status"] == "ok" and "error_type" not in recovered


@pytest.mark.parametrize(
    ("domain", "rule"), [("operations", "R_INCOMPLETE"), ("situation", "R_ERROR")]
)
def test_s07_second_json_error_blocks_draft(domain, rule):
    result, agents, _ = run_s07(**{domain: ["response", "message"]})
    row = agents[domain]
    assert row["error_code"] == "MODEL_CALL_FAILED" and row["error_type"] == "InvalidMessageJSON"
    assert [(call["status"], call["error_type"]) for call in row["model_calls"]] == [
        ("error", "InvalidResponseJSON"),
        ("error", "InvalidMessageJSON"),
    ]
    assert result["situation"]["rule_id"] == rule
    assert result["situation"]["response_level"] is None
    assert result["situation"]["draft"] is None
    if domain == "operations":
        assert result["domains"]["operations"]["status"] == "pending_collection"
        assert result["domains"]["operations"]["facts"] is None
        assert agents["situation"]["model_calls"] == []


@pytest.mark.parametrize(
    ("faults", "options", "error_code"),
    [
        (["message"], {"json_retries": 0}, "MODEL_CALL_FAILED"),
        (["truncated"], {}, "MODEL_CALL_FAILED"),
        (["array"], {}, "MODEL_CALL_FAILED"),
        (["timeout"], {}, "TIMEOUT"),
        (["extra"], {}, "MODEL_OUTPUT_REJECTED"),
        (["forged"], {}, "MODEL_OUTPUT_REJECTED"),
        (["message", "forged"], {}, "MODEL_OUTPUT_REJECTED"),
    ],
)
def test_s07_no_further_retry_after_invalid_result(faults, options, error_code):
    result, agents, sent = run_s07(operations=faults, **options)
    assert sent == ["operations"] * len(faults)
    assert agents["operations"]["error_code"] == error_code
    assert result["domains"]["operations"]["facts"] is None
    assert result["situation"]["rule_id"] == "R_INCOMPLETE"
    assert result["situation"]["draft"] is None
