import json

from magiali.demo import backends
from magiali.demo.backends import Replay, Trained, clean_facts
from magiali.demo.dialog import Session, parse_bool, parse_number
from magiali.demo.texts import QUESTIONS
from magiali.schema import FACTS


def test_every_missing_fact_has_a_question():
    # every fact name the rule engine can report as missing must have a Hebrew question
    import inspect
    import re
    from magiali import rules
    src = inspect.getsource(rules)
    names = set(re.findall(r'missing=\[([^\]]*)\]', src))
    names = {n.strip().strip('"') for group in names for n in group.split(",")}
    names |= set(re.findall(r'\(\("(\w+)", \w+\), \("(\w+)"', src)[0]) if re.findall(r'\(\("(\w+)", \w+\), \("(\w+)"', src) else set()
    names = {n for n in names if n and n.isidentifier()}
    assert len(names) > 15
    assert not names - set(QUESTIONS)


def test_parse_short_answers():
    assert parse_bool("כן") is True and parse_bool("כנ!!") is True and parse_bool("לאא") is False
    assert parse_bool("לא יודעת") is None
    assert parse_number("שבועיים", "days") == 14
    assert parse_number("10 ימים", "days") == 10
    assert parse_number("שעה וחצי", "minutes") == 90
    assert parse_number("איחר 3", "minutes") == 180
    assert parse_number("1,200 שח") == 1200
    assert parse_number("שנה", "months") == 12


def test_clean_facts_drops_bad_values():
    f = clean_facts("CARD_MINIMUM", {"accepts_cards": "true", "minimum_amount": "50", "junk": 1})
    assert f == {"accepts_cards": True, "minimum_amount": 50, "purchase_amount": None}


class Fake:
    name = "fake"

    def __init__(self, topic, facts, conf=0.9):
        self.u = backends.Understanding(topic, facts, conf)
        self.calls = 0

    def understand(self, transcript, topic=None):
        self.calls += 1
        return self.u


def test_question_then_answer_without_model_call():
    b = Fake("CARD_MINIMUM", {"accepts_cards": None, "purchase_amount": 25})
    s = Session(b)
    r = s.step("לא הסכימו אשראי על 25 שח")
    assert r.kind == "question" and s.pending == "accepts_cards"
    r = s.step("כן")
    assert r.kind == "answer" and r.verdict == "BUSINESS_VIOLATED"
    assert b.calls == 1  # the yes/no answer was read without the model


def test_dont_know_gives_both_branches():
    s = Session(Fake("CARD_MINIMUM", {}))
    s.step("לא קיבלו אשראי")
    r = s.step("לא יודעת")
    assert "אם כן" in r.text and "אם לא" in r.text


def test_low_confidence_asks_for_topic():
    r = Session(Fake("STORE_CANCEL", {}, conf=0.2)).step("היי")
    assert r.kind == "ask_topic"


def test_refer_and_off_topic():
    assert Session(Fake("REF_GIFT_CARD", {})).step("גיפט קארד").kind == "refer"
    assert Session(Fake("OFF_TOPIC", {})).step("מתכון לעוגה").kind == "off_topic"


def test_trained_adapter():
    t = Trained(lambda text: ("SHELF_VS_REGISTER", 0.97),
                lambda text, topic: {"shelf_price": 9.9, "register_price": 17.9, "business_response": "not_asked_yet"})
    r = Session(t).step("על המדף 9.9 ובקופה 17.9")
    assert r.verdict == "ENTITLED"


def test_replay_examples(tmp_path):
    from magiali.demo import record
    rows = record.example_rows()
    path = tmp_path / "rec.json"
    json.dump({backends.normalize(r["story"]): {"topic": r["issue_type"], "facts": r["facts"]} for r in rows},
              open(path, "w", encoding="utf-8"), ensure_ascii=False)
    for r in rows:
        s = Session(Replay(str(path)))
        out = s.step(r["story"])
        want = r["label"]["verdict"]
        if want == "MISSING_INFO":
            assert out.kind == "question"
        elif want == "REFER":
            assert out.kind in ("refer", "off_topic")
        else:
            assert out.verdict == want, r["scenario_id"]
