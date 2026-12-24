"""Exercise the real model adapter and scheduler against an in-process HTTP transport."""

import asyncio
import json
from collections import Counter
from types import SimpleNamespace

import httpx
import pytest

from app import model
from skills import orchestration
from skills.audit import AuditStore

CONFIG = {
    "AGENT_MODE": "model",
    "LLM_BASE_URL": "https://provider.invalid/v1/",
    "LLM_MODEL": "case45-test",
    "LLM_API_KEY": "dummy-credential-for-tests",
}
PRIVATE = "never-store-raw-provider-data"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Tests must not load .env, contact a network or switch to replay")

    monkeypatch.setattr(model, "dotenv_values", forbidden)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbidden)
    monkeypatch.setattr(model.ReplayModel, "generate", forbidden)
    monkeypatch.setattr(orchestration, "stand_in", forbidden)


@pytest.mark.parametrize("key", ["LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"])
def test_missing_configuration_fails_before_dispatch(key):
    with pytest.raises(ValueError, match=key) as error:
        model.load_model({**CONFIG, key: " "})
    assert CONFIG["LLM_API_KEY"] not in str(error.value)


@pytest.mark.parametrize(
    "url",
    [
        "http://provider.invalid/v1",
        "https://user:pass@provider.invalid",
        "https://provider.invalid/v1?token=secret",
        "https://provider.invalid/v1#fragment",
        "file:///tmp/test",
        "https:///v1",
    ],
)
def test_reject_unsafe_provider_url(url):
    with pytest.raises(ValueError, match="LLM_BASE_URL"):
        model.load_model({**CONFIG, "LLM_BASE_URL": url})


def test_unknown_mode_does_not_enable_replay():
    with pytest.raises(ValueError, match="AGENT_MODE"):
        model.load_model({**CONFIG, "AGENT_MODE": "typo"})


def example(kind):
    path = model.ROOT / "docs" / "examples" / f"normal.{kind}.json"
    return json.loads(path.read_text(encoding="utf-8"))


async def member(task, *, tools, model):
    """Simulate the other members' modules, using only their authorized context."""
    ctx = task.context
    field = "domains" if ctx.domain == "situation" else "record"
    return await model.generate(system=PRIVATE, payload={"domain": ctx.domain, field: ctx.data})


@pytest.fixture
def exercise(monkeypatch):
    real_import = orchestration.import_module
    real_spec = orchestration.find_spec

    def run(*, missing=None, fault=None):
        def find_spec(name):
            if ".operations." in name:
                return real_spec(name)
            return None if name == missing else object()

        def import_module(name):
            return real_import(name) if ".operations." in name else SimpleNamespace(run=member)

        monkeypatch.setattr(orchestration, "find_spec", find_spec)
        monkeypatch.setattr(orchestration, "import_module", import_module)
        sent = []

        def provider(request):
            messages = json.loads(request.content)["messages"]
            payload = json.loads(messages[1]["content"])
            domain = payload["domain"]
            sent.append((domain, request, payload))
            if domain == "situation":
                answer = example("response")["situation"]
                del answer["draft"]["version"]
                if any(item["facts"] is None for item in payload["domains"].values()):
                    answer = {
                        "rule_id": "R_INCOMPLETE",
                        "status": "incomplete",
                        "summary": "部分记录待核实。",
                        "response_level": None,
                        "draft": None,
                    }
            else:
                answer = example("response")["domains"][domain]
            if fault and domain == "operations":
                return fault(answer)
            return completion(answer)

        adapter = model.ChatModel(
            CONFIG["LLM_BASE_URL"],
            CONFIG["LLM_MODEL"],
            CONFIG["LLM_API_KEY"],
            transport=httpx.MockTransport(provider),
        )
        body = example("request")
        store = AuditStore(":memory:")
        try:
            result = asyncio.run(orchestration.assess(body, store=store, model=adapter))
            audit = store.audit(body["run_id"])
        finally:
            store.close()

        assert result["mode"] == "model"
        assert all(row["mode"] == "model" for row in audit)
        serialized = json.dumps([result, audit], ensure_ascii=False)
        for value in (PRIVATE, CONFIG["LLM_API_KEY"], "Bearer ", "Authorization"):
            assert value not in serialized
        decisions = {row["agent"]: row for row in audit if row["layer"] in {"domain", "situation"}}
        assert all(r["implementation"] != "replay_stand_in" for r in decisions.values())
        return result, decisions, sent

    return run


def completion(answer):
    message = {"content": json.dumps(answer, ensure_ascii=False), "reasoning": PRIVATE}
    return httpx.Response(200, json={"choices": [{"message": message}]})


def test_chat_requests_are_scoped_and_audited(exercise):
    result, decisions, sent = exercise()
    body = example("request")
    assert result["situation"] == example("response")["situation"]
    assert Counter(domain for domain, *_ in sent) == Counter([*body["inputs"], "situation"])
    assert sent[-1][0] == "situation"
    for domain, request, payload in sent:
        assert request.method == "POST"
        assert str(request.url) == CONFIG["LLM_BASE_URL"] + "chat/completions"
        assert request.headers["Authorization"] == f"Bearer {CONFIG['LLM_API_KEY']}"
        assert CONFIG["LLM_API_KEY"] not in request.content.decode()
        params = json.loads(request.content)
        assert params["model"] == CONFIG["LLM_MODEL"]
        assert "thinking" not in params
        assert params["response_format"] == {"type": "json_object"}
        assert [msg["role"] for msg in params["messages"]] == ["system", "user"]
        if domain == "situation":
            assert payload == {"domain": domain, "domains": result["domains"]}
        else:
            record = body["inputs"][domain]
            expected = {"domain": domain, "record": record}
            if domain == "operations":
                expected["snapshot_at"] = body["snapshot_at"]
                expected["checks"] = {**record, "contains_stop": True}
            assert payload == expected
        decision = decisions[domain]
        assert decision["error_code"] is None
        [trace] = decision["model_calls"]
        assert trace.keys() == {"model", "status", "elapsed_ms"}
        assert trace["model"] == CONFIG["LLM_MODEL"]
        assert trace["status"] == "ok" and trace["elapsed_ms"] >= 0


def timeout(_):
    raise httpx.ReadTimeout(PRIVATE)


def forged_facts(answer):
    answer["facts"]["affected_sections"].append("SEC-99")
    return completion(answer)


def non_json_message(_):
    return httpx.Response(200, json={"choices": [{"message": {"content": PRIVATE}}]})


@pytest.mark.parametrize(
    ("fault", "error_type"),
    [
        (lambda _: httpx.Response(200, text=PRIVATE), "JSONDecodeError"),
        (non_json_message, "JSONDecodeError"),
        (lambda _: httpx.Response(200, json={"choices": []}), "IndexError"),
        (lambda _: completion([PRIVATE]), "TypeError"),
        (lambda _: httpx.Response(503, text=PRIVATE), "HTTPStatusError"),
        (timeout, "ReadTimeout"),
        (forged_facts, None),
        (lambda answer: completion({**answer, "broadcast": True}), None),
    ],
    ids=[
        "non-json",
        "bad-content",
        "missing-choice",
        "array",
        "unavailable",
        "timeout",
        "forged",
        "extra",
    ],
)
def test_bad_provider_result_isolated_to_one_domain(exercise, fault, error_type):
    result, decisions, sent = exercise(fault=fault)
    assert [domain for domain, *_ in sent].count("operations") == 1
    assert result["domains"]["operations"]["status"] == "pending_collection"
    assert result["domains"]["operations"]["facts"] is None
    for other in ("passenger", "equipment"):
        assert result["domains"][other]["status"] == "confirmed"
    assert result["situation"]["rule_id"] == "R_INCOMPLETE"
    assert result["situation"]["draft"] is None
    decision = decisions["operations"]
    assert decision["error_code"]
    [trace] = decision["model_calls"]
    if error_type:
        assert trace["status"] == "error" and trace["error_type"] == error_type
        expected = "TIMEOUT" if error_type == "ReadTimeout" else "MODEL_CALL_FAILED"
        assert decision["error_code"] == expected
    else:
        # A successful HTTP response still has to pass the Agent's evidence checks.
        assert trace["status"] == "ok"
        assert decision["error_code"] == "MODEL_OUTPUT_REJECTED"


@pytest.mark.parametrize(
    ("missing", "domain", "rule"),
    [
        ("agents.passenger.agent", "passenger", "R_INCOMPLETE"),
        ("skills.equipment.toolkit", "equipment", "R_INCOMPLETE"),
        ("agents.situation.agent", "situation", "R_ERROR"),
    ],
)
def test_missing_module_never_falls_back_to_replay(exercise, missing, domain, rule):
    result, decisions, sent = exercise(missing=missing)
    assert domain not in [name for name, *_ in sent]
    assert decisions[domain]["error_code"] == "MODULE_UNAVAILABLE"
    assert decisions[domain]["model_calls"] == []
    assert result["situation"]["rule_id"] == rule
    assert result["situation"]["draft"] is None
