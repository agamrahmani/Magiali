import random

import pytest

from magiali.generate import FOREIGN, build_prompt
from magiali.phrasing import ago
from magiali.rules import decide
from magiali.sampler import contrast_of, plausible, sample_dataset, sample_scenario
from magiali.schema import DEEP_CLASSES


def test_vague_time_never_crosses_14_days():
    rng = random.Random(0)
    for n in range(0, 131):
        for _ in range(20):
            t = ago(rng, n)
            if "שבועיים" in t:
                assert (n < 14) == ("פחות" in t)
                assert (n > 14) == any(w in t for w in ("וקצת", "יותר", "שבועיים ו"))


def test_every_scenario_is_plausible_and_has_a_prompt():
    for s in sample_dataset(40, 5, seed=3):
        if s["issue_type"] in DEEP_CLASSES:
            assert plausible(s["issue_type"], s["facts"])
            assert s["facts"].get("business_response") != "agreed"
        assert s["label"] == decide(s["issue_type"], s["facts"]).to_dict()
        p = build_prompt(s)
        assert "{" not in p and "None" not in p


def test_missing_fact_is_hidden_from_the_prompt():
    rng = random.Random(1)
    for it in DEEP_CLASSES:
        for i in range(200):
            s = sample_scenario(rng, it, i, p_missing=1)
            if s["deleted_fact"]:
                assert s["label"]["verdict"] == "MISSING_INFO"
                assert s["deleted_fact"] not in s["phrases"]


@pytest.mark.parametrize("it", list(DEEP_CLASSES))
def test_contrast_is_plausible(it):
    rng = random.Random(2)
    for i in range(100):
        c = contrast_of(rng, sample_scenario(rng, it, i, p_missing=0))
        if c:
            assert plausible(it, c["facts"])


def test_only_hebrew_letters():
    assert not FOREIGN.search("שילמתי 150 ש\"ח, וזהו! 🙂")
    for bad in ("הזמنתי", "ไทย", "ελ", "עצmi", "한"):
        assert FOREIGN.search(bad)


def test_missing_voucher_value_still_matters():
    rng = random.Random(4)
    for i in range(2000):
        s = sample_scenario(rng, "CREDIT_VOUCHER", i, p_missing=1)
        if s["deleted_fact"] == "voucher_value":
            assert s["facts"]["balance_left"] <= 100


def test_approved_cancellation_only_hides_the_waiting_time():
    rng = random.Random(6)
    for it in ("DISTANCE_CANCEL", "STORE_CANCEL", "DELIVERY_DELAY"):
        for i in range(1500):
            s = sample_scenario(rng, it, i, p_missing=1)
            if s["deleted_fact"] and s["facts"].get("business_response") == "refund_delayed":
                assert s["deleted_fact"] == "refund_days_waited"


def _store(days, plan, **kw):
    return dict({"product_category": "clothing_footwear", "days_since_purchase": days, "price": 300, "used_or_damaged": False,
                 "has_tag": True, "product_exception": "none", "business_response": "not_asked_yet", "plan_in_days": plan}, **kw)


def test_plan_changes_the_advice_and_not_the_verdict():
    late, ok = decide("STORE_CANCEL", _store(2, 1)), decide("STORE_CANCEL", _store(1, 1))
    assert late.verdict == ok.verdict == "ENTITLED"
    assert "היום האחרון" in late.remedy and "לא לחכות" in late.remedy
    assert "מחר הוא היום האחרון" in ok.remedy and "בתוך הזמן" in ok.remedy
    assert decide("STORE_CANCEL", _store(3, 1)).verdict == "NOT_ENTITLED"


def test_plan_only_before_contacting_and_never_flips_a_label():
    n = {}
    for s in sample_dataset(120, 1, seed=8):
        f = s["facts"]
        if f.get("plan_in_days") is None:
            assert "מתכנן/ת לפנות" not in build_prompt(s)
            continue
        assert f["business_response"] == "not_asked_yet" and "מתכנן/ת לפנות לעסק" in build_prompt(s)
        assert decide(s["issue_type"], dict(f, plan_in_days=None)).verdict == s["label"]["verdict"]
        n[s["label"]["verdict"]] = n.get(s["label"]["verdict"], 0) + 1
    assert len(n) >= 3  # a plan must not hint at one answer


def test_question_fits_the_situation_and_the_writer():
    for s in sample_dataset(120, 10, seed=9):
        p, f, prompt = s["persona"], s["facts"], build_prompt(s)
        male = " בן " in " " + p["age"]
        assert f"מגדר: {'זכר' if male else 'נקבה'}" in prompt
        assert "|" not in prompt
        if s["issue_type"] == "OFF_TOPIC":
            assert p["question"] is None and "כיוון השאלה" not in prompt
        if f.get("business_response") == "not_asked_yet":
            assert p["question"] != "מי צודק"
        if p["closer"]:
            assert not (male and any(w in p["closer"] for w in ("צודקת", "יכולה", "צריכה")))
        if p["noise"] == "בלי פרטים מיותרים":
            assert "ארוך" not in p["length"]
