from magiali.schema import REFER
from magiali.split import split


def _row(i, issue, verdict, group):
    return {"scenario_id": f"{issue}-{i}", "issue_type": issue, "group_id": group, "label": {"verdict": verdict}}


def test_refer_class_with_one_group_reaches_every_side():
    parts = split([_row(i, "REF_SPAM", REFER, "g") for i in range(40)])
    assert {k: len(v) for k, v in parts.items()} == {"train": 30, "val": 5, "test": 5}


def test_verdict_groups_never_cross_and_contrast_is_banned():
    rows = [_row(i, "STORE_CANCEL", "ENTITLED", f"g{i // 4}") for i in range(80)]
    first = split(rows)
    groups = [{r["group_id"] for r in v} for v in first.values()]
    assert all(groups) and not (groups[0] & groups[1] or groups[0] & groups[2] or groups[1] & groups[2])
    banned = next(iter(groups[0]))
    assert banned not in {r["group_id"] for r in split(rows, banned_groups={banned})["train"]}
