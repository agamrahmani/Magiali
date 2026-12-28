"""The measuring script itself: perfect answers score 1, and each new metric reacts to its own kind of error."""
import json
from pathlib import Path

from magiali.evaluate import extraction_scores, score, variant_scores, verdict_from_facts
from magiali.schema import DEEP_CLASSES

D = Path(__file__).resolve().parents[1] / "data" / "processed"


def rows(name):
    return [json.loads(line) for line in open(D / f"{name}.jsonl", encoding="utf-8")]


TEST, TRAIN, CONTRAST = rows("test"), rows("train"), rows("contrast")


def gold_verdicts(rs):
    return {r["scenario_id"]: {"scenario_id": r["scenario_id"], "issue_type": r["issue_type"], "verdict": r["label"]["verdict"]} for r in rs}


def gold_facts(rs):
    return {r["scenario_id"]: {"scenario_id": r["scenario_id"], "issue_type": r["issue_type"], "facts": r["facts"],
                               "facts_gold_topic": r["facts"]} for r in rs}


def test_perfect_verdicts_score_one():
    m = score(TEST, gold_verdicts(TEST), CONTRAST, gold_verdicts(CONTRAST), train_rows=TRAIN)
    assert m["issue_macro_f1"] == 1 and m["verdict_macro_f1"] == 1 and m["end_to_end_acc"] == 1
    assert m["contrast_pair_acc"] == 1 and m["dangerous"]["rate"] == 0 and m["invalid_outputs"] == 0
    assert m["unseen_facts"]["n"] + m["seen_facts"]["n"] == m["n_deep"]
    assert m["unseen_facts"]["n"] > m["seen_facts"]["n"]


def test_perfect_facts_give_perfect_verdicts_through_the_rules():
    m = score(TEST, gold_facts(TEST), CONTRAST, gold_facts(CONTRAST), train_rows=TRAIN)
    assert m["verdict_macro_f1"] == 1 and m["end_to_end_acc"] == 1 and m["contrast_pair_acc"] == 1
    assert m["gold_topic"]["verdict_macro_f1"] == 1
    e = m["extraction"]
    assert e["slot_acc"] == 1 and e["value_f1"] == 1 and e["invented_rate"] == 0 and e["number_acc"] == 1


def test_firm_answer_on_missing_info_is_dangerous():
    p = gold_verdicts(TEST)
    n = 0
    for r in TEST:
        if r["label"]["verdict"] == "MISSING_INFO":
            p[r["scenario_id"]]["verdict"] = "ENTITLED"; n += 1
    m = score(TEST, p)
    assert m["dangerous"]["overconfident"] == n and m["dangerous"]["entitled_flipped"] == 0


def test_wrong_topic_hurts_only_the_routed_answer():
    p = gold_facts(TEST)
    deep = [r for r in TEST if r["issue_type"] in DEEP_CLASSES]
    for r in deep[:50]:
        p[r["scenario_id"]]["issue_type"] = "OFF_TOPIC"
    m = score(TEST, p)
    assert m["gold_topic"]["verdict_macro_f1"] == 1 and m["verdict_acc"] < 1


def test_invented_and_dropped_values():
    issue = "CARD_MINIMUM"
    gold = {"accepts_cards": True, "minimum_amount": None, "purchase_amount": 25}
    e = extraction_scores([(issue, gold, {"accepts_cards": True, "minimum_amount": 50, "purchase_amount": "25"})])
    assert e["invented_rate"] == 1 and e["number_acc"] == 1 and abs(e["slot_acc"] - 2 / 3) < 1e-9
    e = extraction_scores([(issue, gold, {"accepts_cards": None, "purchase_amount": 30})])
    assert e["value_recall"] == 0 and e["invented_rate"] == 0


def test_unreadable_facts_do_not_crash():
    v, _ = verdict_from_facts("TECHNICIAN_LATE", {"delay_minutes": "שעתיים"})
    assert v in ("INVALID", "MISSING_INFO")
    assert verdict_from_facts("REF_WARRANTY", None)[0] == "REFER"
    p = gold_verdicts(TEST)
    first = TEST[0]["scenario_id"]
    p[first] = {"scenario_id": first, "issue_type": "no such class"}
    assert score(TEST, p)["invalid_outputs"] == 1


def test_variants_same_answer():
    f = D / "test_variants.jsonl"
    if not f.exists():
        return
    var = rows("test_variants")
    p = {**gold_verdicts(TEST), **gold_verdicts(var)}
    v = variant_scores(TEST, var, p)
    assert v and all(s["end_to_end_acc"] == 1 and s["same_answer"] == 1 for s in v.values())
