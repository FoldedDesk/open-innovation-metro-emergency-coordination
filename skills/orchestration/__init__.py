"""Hierarchical assessment. Only the coordinator owns run identity and persistence."""

import asyncio
from copy import deepcopy
from importlib import import_module
from importlib.util import find_spec

from app.contracts import (
    PENDING,
    AnalysisRequest,
    AnalysisResult,
    Domains,
    SituationCandidate,
    render_draft,
    rule_for,
)
from app.model import ROOT, TracedModel, load_model, settings
from app.replay import blocked, stand_in
from skills.audit import AuditStore
from skills.contract import check_evidence, delegate, validate_delegation


def plan(request):
    AnalysisRequest.model_validate(request)
    return {
        "parallel": ["operations", "passenger", "equipment"],
        "after_join": "situation",
        "timeout_seconds": 15,
    }


def resolve(domain, mode):
    """Resolve only fixed plan names. Never mask an import error in an installed pair."""
    agent = f"agents.{domain}.agent"
    toolkit = f"skills.{domain}.toolkit"
    if find_spec(agent) is None or find_spec(toolkit) is None:
        if mode == "replay" and domain != "operations":
            return stand_in, None
        raise ModuleNotFoundError(domain)
    return import_module(agent).run, import_module(toolkit)


def _review(domain, result, data, snapshot_at):
    if domain != "situation":
        return check_evidence(domain, result, data, snapshot_at)
    candidate = SituationCandidate.model_validate(result)
    domains = Domains.model_validate(data)
    if candidate.rule_id != rule_for(domains):
        raise ValueError("规则不匹配")
    if candidate.draft and candidate.draft.text != render_draft(domains.operations.facts):
        raise ValueError("草稿不符合模板")
    return candidate.model_dump()


def _fallback(domain, data):
    if domain == "situation":
        return blocked(Domains.model_validate(data), failed=True)
    return {
        "status": PENDING[domain],
        "summary": {
            "operations": "行车研判未完成，影响区段待采集。",
            "passenger": "客运研判未完成，客流和压力待核实。",
            "equipment": "设备研判未完成，设备告警待排查。",
        }[domain],
        "evidence_ids": [data["evidence_id"]] if data else [],
        "facts": None,
    }


async def _dispatch(identity, domain, data, *, model, store, timeout):
    trace = {**identity, "agent": domain, "mode": model.mode}
    source, error, error_type = "unavailable", None, None
    task = None
    try:
        task = delegate(identity, domain, deepcopy(data))
        if not validate_delegation(task)["valid"]:
            raise ValueError("委托不合规")
        initial = task.model_dump()
    except (ValueError, TypeError, KeyError) as exc:
        error, error_type = "INVALID_DELEGATION", type(exc).__name__

    store.append(
        {
            **trace,
            "layer": "dispatch",
            "input": data,
            "output": None if error else task.permissions.model_dump(),
            "decision": "拒绝派发" if error else "委托校验通过，按域派发",
            "rule_ids": ["DELEGATION"],
            "error_code": error,
        }
    )
    deadline = asyncio.get_running_loop().time() + timeout
    adapter = TracedModel(model, deadline=deadline)
    if not error:
        phase = "MODULE_UNAVAILABLE"
        try:
            async with asyncio.timeout_at(deadline) as budget:
                run, tools = resolve(domain, model.mode)
                source = "replay_stand_in" if run is stand_in else "agent"
                phase = "AGENT_FAILED"
                candidate = await run(task, tools=tools, model=adapter)
                phase = "INVALID_OUTPUT"
                if task.model_dump() != initial:
                    raise ValueError("委托上下文改变")
                result = _review(domain, candidate, data, identity["snapshot_at"])
                # asyncio is cooperative. Reject a result even if an Agent
                # swallowed cancellation or blocked the event loop past its deadline.
                if budget.expired() or asyncio.get_running_loop().time() >= budget.when():
                    raise TimeoutError
        except TimeoutError as exc:
            error, error_type = "TIMEOUT", type(exc).__name__
        except Exception as exc:  # noqa: BLE001 - isolate any Agent failure from sibling tasks
            error, error_type = phase, type(exc).__name__
            if phase == "AGENT_FAILED" and model.mode == "model" and adapter.calls:
                last_call = adapter.calls[-1]
                if last_call["status"] == "error":
                    error, error_type = "MODEL_CALL_FAILED", last_call["error_type"]
                elif isinstance(exc, ValueError):
                    error = "MODEL_OUTPUT_REJECTED"
    if error:
        result = _fallback(domain, data)
        if domain != "situation" and error in {
            "MODEL_CALL_FAILED",
            "MODEL_OUTPUT_REJECTED",
            "TIMEOUT",
        }:
            reason = {
                "MODEL_CALL_FAILED": "模型调用失败",
                "MODEL_OUTPUT_REJECTED": "模型结果未通过复核",
                "TIMEOUT": "研判超时",
            }[error]
            result["summary"] = f"{reason}。{result['summary']}请查看审计轨迹。"

    upper = domain == "situation"
    store.append(
        {
            **trace,
            "layer": "situation" if upper else "domain",
            "implementation": source,
            "input": data,
            "output": result,
            "decision": result["summary"],
            "rule_ids": [result.get("rule_id", result["status"])],
            "response_level": result.get("response_level"),
            "error_code": error,
            "error_type": error_type,
            "model_calls": adapter.calls,
            "skip_reason": None if adapter.calls else (error or "本域根据证据和工具直接判断"),
        }
    )
    return result


async def _execute(req, schedule, store, model):
    identity = req.model_dump(exclude={"inputs"})
    inputs = req.inputs.model_dump()
    options = {"model": model, "store": store, "timeout": schedule["timeout_seconds"]}
    names = schedule["parallel"]
    # Wait for all writers before releasing a lease on a storage failure.
    results = await asyncio.gather(
        *(_dispatch(identity, name, inputs[name], **options) for name in names),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, BaseException):
            raise result
    domains = dict(zip(names, results, strict=True))
    situation = await _dispatch(identity, schedule["after_join"], domains, **options)
    if situation["draft"]:
        # Validate the entire response before writing. SQLite assigns the
        # actual version in the transaction, never the Agent or the client.
        situation["draft"]["version"] = 1
    return AnalysisResult(
        **identity, mode=model.mode, domains=domains, situation=situation
    ).model_dump()


def open_store(config):
    return AuditStore(config.get("METRO_DB_PATH") or ROOT / "data" / "metro.sqlite3")


async def assess(request, *, store=None, model=None):
    """Assess a dict or AnalysisRequest. Optional dependencies live for the caller's lifetime."""
    req = AnalysisRequest.model_validate(request)
    schedule = plan(req)
    body = req.model_dump()
    config = settings() if model is None or store is None else {}
    if model is None:
        model = load_model(config)
    owns_store = store is None
    if owns_store:
        store = open_store(config)
    try:
        previous = store.begin(body)
        if previous is not None:
            return previous
        try:
            response = await _execute(req, schedule, store, model)
            return store.finish(body, response)
        except BaseException:
            store.abort(body)
            raise
    finally:
        if owns_store:
            store.close()
