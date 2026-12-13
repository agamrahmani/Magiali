"""Audit of every scenario (main + contrast) before stories are written."""
import re
from argparse import Namespace
from collections import Counter

import pytest

from magiali.generate import cmd_contrast, read_jsonl, write_jsonl
from magiali.render import render
from magiali.rules import RULES, decide
from magiali.sampler import (NOT_DELETABLE, PLAN_CLASSES, PROTECTED_AGES, plausible,
                             sample_dataset)
from magiali.schema import DEEP_CLASSES


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    """The same two files that a real run writes."""
    d = tmp_path_factory.mktemp("audit")
    main = sample_dataset(300, 40, seed=13)
    write_jsonl(main, d / "s.jsonl")
    cmd_contrast(Namespace(seed=7, n=100, scenarios=d / "s.jsonl", out=d / "c.jsonl"))
    return main, read_jsonl(d / "c.jsonl")


def test_every_scenario(data):
    main, pairs = data
    bad = Counter()
    for s in main + pairs:
        it, f = s["issue_type"], s["facts"]
        txt = "\n".join(render(s))
        bad["label differs from the rules"] += decide(it, f).to_dict() != s["label"]
        if it not in DEEP_CLASSES:
            continue
        bad["implausible"] += not plausible(it, f)
        bad["two different 'today' dates"] += txt.count("והיום") > 1
        bad["unfilled text"] += bool(re.search(r"None|[{}]", txt))
        bad["deleted fact still present"] += bool(s["deleted_fact"]) and (f[s["deleted_fact"]] is not None or s["deleted_fact"] in NOT_DELETABLE)
        bad["missing verdict without a deleted fact"] += (s["label"]["verdict"] == "MISSING_INFO") != bool(s["deleted_fact"])
        bad["business agreed to everything"] += f.get("business_response") == "agreed"
        bad["plan in the wrong place"] += f.get("plan_in_days") is not None and (it not in PLAN_CLASSES or f["business_response"] != "not_asked_yet")
        bad["register not above shelf"] += None not in (f.get("shelf_price"), f.get("register_price")) and it == "SHELF_VS_REGISTER" and f["register_price"] <= f["shelf_price"]
        bad["grey day"] += f.get("days_since_receipt") in (121, 122, 123)
        bad["grey minute"] += f.get("delay_minutes") in (240, 300) or f.get("wait_minutes") in (240, 300)
        bad["persona contradicts age"] += f.get("protected_consumer") is not None and (s["persona"]["age"] in PROTECTED_AGES) != f["protected_consumer"]
        if it in ("STORE_CANCEL", "NO_RETURNS_SIGN") and f.get("product_category") == "jewelry" and (f.get("price") or 0) > 3000:
            bad["jewelry above 3000"] += s["label"]["verdict"] not in ("NOT_ENTITLED",) and s["label"]["rule_id"] != "SIGN"
    assert not +bad, dict(+bad)


def test_sale_never_changes_the_answer(data):
    main, pairs = data
    rows = [s for s in main + pairs if s["facts"].get("on_sale")]
    assert len(rows) > 100 and {s["issue_type"] for s in rows} == {"STORE_CANCEL", "NO_RETURNS_SIGN"}
    for s in rows:
        assert decide(s["issue_type"], dict(s["facts"], on_sale=None)).to_dict() == s["label"]
        assert sum("בסייל" in x for x in render(s)) == 1


def test_rule_coverage_and_balance(data):
    main, _ = data
    assert set(RULES) <= {s["label"]["rule_id"] for s in main}
    per = Counter((s["issue_type"], s["label"]["verdict"]) for s in main if s["issue_type"] in DEEP_CLASSES)
    assert min(per.values()) >= 75 and len(main) == 4280
