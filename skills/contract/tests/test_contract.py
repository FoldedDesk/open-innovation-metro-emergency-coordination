import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.contracts import AnalysisRequest, AnalysisResult
from skills.contract import check_evidence, delegate, validate_delegation


def example(suffix="request", case="normal"):
    return json.loads(
        (Path(__file__).parents[3] / "docs" / "examples" / f"{case}.{suffix}.json").read_text(
            encoding="utf-8"
        )
    )


def task():
    data = example()
    inputs = data.pop("inputs")
    return delegate(data, "passenger", inputs["passenger"]).model_dump()


@pytest.mark.parametrize("case", ["normal", "incomplete", "conflict"])
def test_examples(case):
    req = example(case=case)
    result = example("response", case)
    assert AnalysisRequest.model_validate(req).model_dump() == req
    assert AnalysisResult.model_validate(result).model_dump() == result
    inputs = req.pop("inputs")
    for domain, record in inputs.items():
        assert validate_delegation(delegate(req, domain, record)) == {"valid": True, "errors": []}
        check_evidence(domain, result["domains"][domain], record, req["snapshot_at"])
    assert validate_delegation(delegate(req, "situation", result["domains"]))["valid"]


@pytest.mark.parametrize("key", list(task()))
def test_six_fields(key):
    data = task()
    del data[key]
    verdict = validate_delegation(data)
    assert not verdict["valid"] and verdict["errors"][0]["field"] == key


@pytest.mark.parametrize(
    "path,value",
    [
        ("goal", "  "),
        ("context.data", {"other_domain": None}),
        ("permissions.read", "inputs.equipment"),
        ("permissions.write", "situation"),
        ("permissions.tool", "skills/situation"),
        ("expected_output", "#/$defs/equipment"),
        ("failure_behavior", "confirmed"),
        ("broadcast", True),
    ],
)
def test_scope(path, value):
    data = task()
    obj = data
    for key in path.split(".")[:-1]:
        obj = obj[key]
    obj[path.split(".")[-1]] = value
    assert not validate_delegation(data)["valid"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("passenger_count", "320"),
        ("passenger_count", True),
        ("device_id", "D-02"),
        ("observed_at", "2026-02-30T00:00:00+08:00"),
        ("evidence_id", "OPS-01"),
    ],
)
def test_strict_request(field, value):
    data = example()
    data["inputs"]["passenger"][field] = value
    with pytest.raises(ValidationError):
        AnalysisRequest.model_validate(data)


def test_evidence_and_fact_binding():
    for key in ["evidence", "count", "future"]:
        req = example()
        pax = example("response")["domains"]["passenger"]
        if key == "evidence":
            pax["evidence_ids"] = ["EQ-01"]
        if key == "count":
            pax["facts"]["passenger_count"] = 10
        if key == "future":
            req["snapshot_at"] = "2026-01-15T09:29:00+08:00"
        with pytest.raises(ValueError):
            check_evidence("passenger", pax, req["inputs"]["passenger"], req["snapshot_at"])


def test_wrong_draft_or_conflict():
    for case in ["normal", "conflict"]:
        result = example("response", case)
        result["situation"] = example("response")["situation"]
        if case == "normal":
            result["situation"]["draft"]["text"] += "预计十分钟恢复。"
        with pytest.raises(ValidationError):
            AnalysisResult.model_validate(result)
