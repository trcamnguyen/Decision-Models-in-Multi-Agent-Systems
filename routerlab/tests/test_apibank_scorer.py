"""Offline controls for the non-official, audited next-call score."""
from copy import deepcopy
from pathlib import Path

import pytest

from routerlab.apibank.data import build, read, save, smoke
from routerlab.apibank.gate import require_validation
from routerlab.apibank.report import summarize
from routerlab.apibank.validated import (
    VERSION, Validated, cohort, convert, equivalent, gold_call, parse, render, signatures, typed,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "runs/apibank"


@pytest.mark.parametrize("text", [
    None, "[]", "[A(x='a', ignored)]", "[A(x='a', x='a')]", "[A('x')]",
    "[A(x=run())]", "[A(x=other.field)]", "[A(x={'a':1,'a':2})]", "[A(**kwargs)]",
    "[A(x='a')] [B()]", "[A(), B()]", "[A(x=1+2)]", "[A(x='a')]\nexplanation",
])
def test_parse_rejects_malformed_or_nonliteral(text):
    with pytest.raises(ValueError):
        parse(text)


def test_roundtrip_preserves_text_and_types():
    args = dict(text="Don't, change this (even here).", ids=["A", "B"], amount=-1.5)
    assert parse(render("Example", args)) == ("Example", args)
    assert typed("['a','b']", "list(str)") == ["a", "b"]
    assert typed("False", "bool") is False
    for v, kind in ((True, "int"), ("NaN", "float"), ("1.2", "int"), ("unknown", "bool"), ([3], "list(str)")):
        with pytest.raises(ValueError):
            typed(v, kind)
    with pytest.raises(ValueError):
        convert({"name": {"type": "str"}}, {"device_id": "123"})


def test_strict_fields_and_native_equivalences():
    assert equivalent("Calculator", {"formula": "5 + 2"}, {"formula": "5+2"})
    assert equivalent("QueryScene", {"name": " MORNING "}, {"name": "morning"})
    assert not equivalent("AddAgenda", {"token": "other"}, {"token": "actual"})
    assert not equivalent("RecordHealthData", {"health_data": [{"value": "80"}]},
                          {"health_data": [{"value": "81"}]})
    tool = dict(name="Lookup", input_parameters={"id": {"type": "int"}}, output_parameters={})
    assert signatures(tool) == signatures(dict(tool, description="edited"))
    assert signatures(tool) != signatures(dict(tool, input_parameters={"id": {"type": "str"}}))


def test_audit_fails_closed(tmp_path, monkeypatch):
    from types import SimpleNamespace

    batch = [SimpleNamespace(key="one", episode="test")]
    monkeypatch.setattr("routerlab.apibank.gate.fingerprint", lambda _: "current")
    report = dict(version=VERSION, fingerprint="current", retained_keys=["one"], retained_replay=1,
                  reordered_typed_pass=1, negative_tests={"wrong_name": 1}, failures=[], false_accepts=0)
    path = tmp_path / "validation/report.json"
    save(path, report)
    assert require_validation(tmp_path, batch) == "current"
    for changes in (dict(false_accepts=1), dict(fingerprint="old"), dict(retained_keys=["two"]),
                    dict(reordered_typed_pass=0), dict(failures=["error"])):
        save(path, dict(report, **changes))
        with pytest.raises(RuntimeError):
            require_validation(tmp_path, batch)


def test_pending_does_not_create_a_point_estimate():
    from types import SimpleNamespace

    batch = [SimpleNamespace(key=k, episode="e", level=1) for k in ("a", "b", "c")]
    records = {k: dict(level=1, episode="e", score=dict(correct=v, reason="case"), events=[], seconds=1,
                       prediction=dict(termination="STOP", drafts=[])) for k, v in (("a", True), ("b", None))}
    r = summarize(batch, records)
    assert r["strict_accuracy"] is None and r["possible_accuracy"] == [1/3, 1]
    assert r["pending_review"] == ["b"] and r["missing"] == 1 and r["scored"] == 1


@pytest.mark.skipif(not (DATA / "minilm/model.safetensors").exists(), reason="Requires pinned data and MiniLM")
def test_real_regressions():
    pytest.importorskip("sentence_transformers")
    from routerlab.apibank.native import native

    _, batch = build(DATA)
    kept = cohort(batch, read(ROOT / "configs/apibank/quarantine.json"))
    assert len(kept) == 347 and len({p.episode for p in kept}) == 123
    assert smoke(batch) == smoke(kept)
    cases = {p.key: p for p in batch}
    with native(DATA) as (catalog, _):
        score = Validated(catalog)
        for key in ("L1-000-002", "L1-001-010", "L1-006-008", "L1-035-010", "L1-062-013",
                    "L2-012-004", "L3-115-004", "L3-120-006"):
            p = cases[key]
            before = deepcopy(p)
            result = score(p, gold_call(p))
            assert result["correct"], (key, result)
            assert score(p, gold_call(p))["correct"]
            assert p == before
        for key in ("L1-007-002", "L3-110-007", "L2-073-002"):
            assert not score(cases[key], gold_call(cases[key]))["correct"]
        for key in ("L1-035-010", "L1-062-013"):
            p = deepcopy(cases[key])
            p.history.clear()
            assert not score(p, gold_call(p))["correct"]
        p = cases["L3-100-004"]
        args = p.target["param_dict"]
        assert score(p, render("EmailReminder", dict(args, recipient="wrong@example.org")))["correct"] is False
        for content in ("Meeting is cancelled", "Reminder for the client meeting in Room 1"):
            assert score(p, render("EmailReminder", dict(args, content=content)))["correct"] is None
        p = cases["L1-001-010"]
        altered = dict(p.target["param_dict"], health_data=[{"name": "heart_rate", "value": "999"}])
        assert score(p, render("RecordHealthData", altered))["correct"] is False
        p = deepcopy(cases["L3-115-004"])
        p.target["result"]["output"]["restaurants"].clear()
        assert score(p, gold_call(p))["reason"] == "output_mismatch"
        p = cases["L3-100-001"]
        assert score(p, "[ToolSearcher(keywords='meeting')]")["correct"]
        assert not score(p, "[ToolSearcher(keywords='email')]")["correct"]
