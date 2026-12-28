"""The off-the-shelf run without any network: prompts, budget stop, resume, unreadable answers."""
import json
import sys

import pytest

from magiali import offtheshelf as o
from magiali.llm import BudgetExceeded
from magiali.rules import RULES
from magiali.schema import DEEP_CLASSES

TRAIN = o.read_jsonl(o.ROOT / "data/processed/train.jsonl")


def test_prompts_differ_only_in_the_examples_and_never_contain_the_rules():
    zero, few = (o.system_prompt(m, TRAIN) for m in ("zero", "few"))
    assert few.startswith(zero.rstrip()) and "דוגמאות:" in few and "דוגמאות:" not in zero
    assert not any(title in p for title, _, _ in RULES.values() for p in (zero, few))


def test_examples_come_from_train_and_cover_the_situations():
    ex = o.pick_examples(TRAIN)
    assert {r["issue_type"] for r in ex} >= set(DEEP_CLASSES) and len(ex) == 14
    held = {r["story"] for n in ("val", "test", "contrast") for r in o.read_jsonl(o.ROOT / f"data/processed/{n}.jsonl")}
    assert not held & {r["story"] for r in ex}


def test_unreadable_answer_is_an_error_not_a_crash():
    assert o.to_row("x", "sorry", 5, 0)["verdict"] == "INVALID"
    assert o.to_row("x", "[1]", 5, 0)["issue_type"] == "INVALID"


def _run(monkeypatch, tmp_path, cost, calls):
    def fake(url, headers, body, timeout=120):
        calls.append(1)
        return {"usage": {"cost": cost, "prompt_tokens": 1, "completion_tokens": 1},
                "choices": [{"message": {"content": '{"issue_type": "OFF_TOPIC", "verdict": "REFER"}'}}]}
    monkeypatch.setattr(o, "_post", fake)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["x", "--split", "val", "--limit", "20", "--modes", "zero", "--workers", "2",
                                      "--data", str(o.ROOT / "data/processed")])
    o.main()


def test_resume_does_not_pay_twice(monkeypatch, tmp_path):
    calls = []
    _run(monkeypatch, tmp_path, 0.001, calls)
    _run(monkeypatch, tmp_path, 0.001, calls)
    assert len(calls) == 20
    assert json.loads((tmp_path / o.LEDGER).read_text())["calls"] == 20


def test_budget_stops_the_run(monkeypatch, tmp_path):
    calls = []
    with pytest.raises(BudgetExceeded):
        _run(monkeypatch, tmp_path, 0.5, calls)
    assert len(calls) <= 7
