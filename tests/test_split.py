from magiali.schema import REFER
from magiali.split import fact_key, split


def _row(i, issue, verdict, group, facts=None, product="ספה"):
    return {"scenario_id": f"{issue}-{i}", "issue_type": issue, "group_id": group,
            "facts": facts if facts is not None else {"days": i // 4}, "deleted_fact": None,
            "setting": product, "label": {"verdict": verdict}}


def test_refer_class_with_one_group_reaches_every_side():
    parts = split([_row(i, "REF_SPAM", REFER, "g", facts={}) for i in range(40)])
    assert {k: len(v) for k, v in parts.items()} == {"train": 30, "val": 5, "test": 5}


def test_same_facts_never_cross_even_with_another_product():
    # two stories per fact set, each with a different product (and group_id)
    rows = [_row(i, "STORE_CANCEL", "ENTITLED", f"g{i}", facts={"days": i // 2}, product=f"p{i % 2}")
            for i in range(80)]
    parts = split(rows)
    keys = [{fact_key(r) for r in v} for v in parts.values()]
    assert all(keys)
    assert not (keys[0] & keys[1] or keys[0] & keys[2] or keys[1] & keys[2])


def test_contrast_facts_are_banned_from_train():
    rows = [_row(i, "STORE_CANCEL", "ENTITLED", f"g{i // 4}") for i in range(80)]
    banned = fact_key(next(iter(split(rows)["train"])))
    assert banned not in {fact_key(r) for r in split(rows, banned_facts={banned})["train"]}


def test_tiny_fact_space_keeps_every_side_filled():
    # two possible fact sets only (like three yes/no facts): fall back to group_id
    rows = [_row(i, "PRICE_DISPLAY", "BUSINESS_VIOLATED", f"g{i}", facts={"vat": i % 2 == 0}) for i in range(80)]
    parts = split(rows)
    assert all(len(v) > 0 for v in parts.values())
