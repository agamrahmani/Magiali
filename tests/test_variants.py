import json
import random
from pathlib import Path

from magiali.variants import (STYLES, TEST_STYLES, consistency, keyboard_noise, neighbors, numbers_changed, plan,
                              problems)

DATA = Path(__file__).resolve().parents[1] / "data" / "processed"


def _parts():
    return {s: [json.loads(l) for l in open(DATA / f"{s}.jsonl", encoding="utf-8")] for s in ("train", "val", "test")}


def test_neighbors_are_keys_around():
    assert set(neighbors("י")) >= {"ע", "ח"}
    assert neighbors("5") == []


def test_keyboard_noise_never_touches_numbers():
    text = "קניתי מעיל ב-450 ש\"ח לפני 12 ימים והחנות רוצה 5% דמי ביטול " * 20
    noisy = keyboard_noise(text, random.Random(1), rate=0.5)
    assert noisy != text
    assert sorted(__import__("re").findall(r"\d+", noisy)) == sorted(__import__("re").findall(r"\d+", text))


def test_keyboard_noise_is_reproducible():
    t = "הזמנתי באתר ספה והיא הגיעה שבורה לגמרי ועכשיו הם לא עונים לטלפון"
    assert keyboard_noise(t, random.Random(3), 0.3) == keyboard_noise(t, random.Random(3), 0.3)


def test_variants_stay_on_the_side_of_their_source():
    parts = _parts()
    side = {r["scenario_id"]: s for s, rows in parts.items() for r in rows}
    rows = plan(parts)
    assert rows and all(side[v["variant_of"]] == v["split"] for v in rows)
    assert all(v["label"] == next(r for r in parts[v["split"]] if r["scenario_id"] == v["variant_of"])["label"]
               for v in rows[:200])
    assert {v["variant_style"] for v in rows if v["split"] == "test"} == set(TEST_STYLES)
    assert {v["variant_style"] for v in rows} == set(STYLES)


def test_short_message_passes_but_changed_number_fails():
    v = next(r for r in _parts()["test"] if r["facts"] and any(ch.isdigit() for ch in r["story"]))
    v = dict(v, source_story=v["story"])
    assert "numbers_changed" in problems(v, v["story"] + " 9999 שקל")
    assert problems(dict(v, facts={}, issue_type="OFF_TOPIC", deleted_fact=None, source_story="קניתי משהו נו"),
                    "קניתי משהו נו מה עושים??") == []


def test_dropped_fact_number_is_caught():
    v = next(r for r in _parts()["test"] if r["facts"] and any(ch.isdigit() for ch in r["story"]))
    v = dict(v, source_story=v["story"])
    assert numbers_changed(v, "רגע מה מגיע לי בכלל??")


def test_consistency_per_style():
    preds = {"a": "X", "a-Vchat": "X", "b": "Y", "b-Vchat": "Z", "a-Vshort_typos": "X"}
    c = consistency(preds)
    assert c["chat"] == 0.5 and c["short_typos"] == 1.0


def test_thousands_separator_is_the_same_number():
    from magiali.variants import numbers
    assert numbers("צמיד ב-5,600 ש\"ח") == numbers("צמיד ב 5600 שח") == {"5600"}
