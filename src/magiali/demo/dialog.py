"""One conversation: route once, extract facts on every message, ask at most a few questions, answer.

The verdict always comes from rules.decide, never from a model. A short reply to a question the
bot just asked ("כן", "לא", "10 ימים", "שעתיים") is read here without a model call, so the
typical clarification turn is instant and costs nothing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..rules import decide
from ..schema import DEEP_CLASSES, FACTS
from . import texts
from .backends import Understanding

MAX_QUESTIONS = 3
MIN_CONFIDENCE = 0.5

_YES = {"כן", "כנ", "כם", "קן", "בטח", "נכון", "אכן", "ברור", "כמובן", "yes", "ken", "y", "כן כן", "בדיוק", "אהה כן", "יפ", "יס"}
_NO = {"לא", "לו", "לאא", "לאאא", "ממש לא", "בכלל לא", "no", "lo", "n", "נו", "לא לא", "לא ממש", "אף פעם", "לה"}
_DONT_KNOW = ("לא יודע", "לא יודעת", "לאיודע", "לאיודעת", "לא זוכר", "לא זוכרת", "אין לי מושג", "לא בטוח", "לא בטוחה", "לא יודעים", "אולי")

_WORD_NUM = {"אחד": 1, "אחת": 1, "שתיים": 2, "שניים": 2, "שני": 2, "שתי": 2, "שלוש": 3, "שלושה": 3, "ארבע": 4, "ארבעה": 4,
             "חמש": 5, "חמישה": 5, "שש": 6, "שישה": 6, "שבע": 7, "שבעה": 7, "שמונה": 8, "תשע": 9, "תשעה": 9, "עשר": 10, "עשרה": 10,
             "חצי": 0.5}
# unit word -> (unit, count): "שבועיים" is two weeks
_UNITS = [("שעתיים", "h", 2), ("יומיים", "d", 2), ("שבועיים", "w", 2), ("חודשיים", "m", 2), ("שנתיים", "y", 2),
          ("שעות", "h", 1), ("שעה", "h", 1), ("דקות", "min", 1), ("דקה", "min", 1), ("ימים", "d", 1), ("יום", "d", 1),
          ("שבועות", "w", 1), ("שבוע", "w", 1), ("חודשים", "m", 1), ("חודש", "m", 1), ("שנים", "y", 1), ("שנה", "y", 1)]
_TO = {"minutes": {"min": 1, "h": 60, "d": 1440}, "days": {"d": 1, "w": 7, "m": 30, "y": 365, "h": 0},
       "months": {"m": 1, "y": 12, "w": 0.25, "d": 1 / 30}}


def parse_bool(text: str):
    t = re.sub(r"[^\w ]", " ", text).strip().lower()
    t = re.sub(r"\s+", " ", t)
    if any(p in t for p in _DONT_KNOW):
        return None
    first = t.split(" ")[0] if t else ""
    if t in _YES or first in _YES:
        return True
    if t in _NO or first in _NO:
        return False
    return None


def dont_know(text: str) -> bool:
    t = re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", text)).strip()
    return any(p in t for p in _DONT_KNOW) or t in ("לא יודע", "?", "")


def parse_number(text: str, unit: str = "plain"):
    """'10', '10 ימים', 'שבועיים', 'שעה וחצי', '2.5 שעות', '1,200 שח' -> number in the wanted unit."""
    t = text.replace(",", "").replace("₪", " ")
    num = None
    m = re.search(r"\d+(?:\.\d+)?", t)
    if m:
        num = float(m.group())
    found = None
    for word, u, count in _UNITS:
        if word in t:
            found = (u, count)
            break
    if num is None:
        for w, v in _WORD_NUM.items():
            if re.search(rf"(^|\s){w}(\s|$)", t):
                num = v
                break
    if found and num is None:
        num = found[1]
    if num is None:
        return None
    if "וחצי" in t:
        num += 0.5
    if unit == "plain" or not found:
        if unit == "minutes" and not found and num <= 12:
            return int(num * 60)  # "איחר 3" means hours, not minutes
        return int(num) if float(num).is_integer() else num
    factor = _TO[unit].get(found[0])
    return int(round(num * factor)) if factor else None


def parse_enum(fact: str, text: str):
    t = text
    if fact == "product_category":
        for words, v in ((("בגד", "חולצ", "מכנס", "נעל", "שמל", "ז'קט", "מעיל"), "clothing_footwear"),
                         (("תכשיט", "טבעת", "שרשר", "צמיד", "עגיל"), "jewelry"),
                         (("רהיט", "ספה", "מיטה", "שולחן", "חשמל", "מקרר", "מכונ", "מזגן", "טלוויז", "טלויז"), "furniture_electric_home"),
                         (("אחר", "משהו אחר"), "other")):
            if any(w in t for w in words):
                return v
    if fact == "delivery_kind":
        if any(w in t for w in ("שעה", "חיכיתי", "חכיתי", "בבית", "חלון")):
            return "timed_slot"
        if any(w in t for w in ("תאריך", "יום", "ימים", "לא הגיע", "לא היגיע")):
            return "late_date"
    return None


def parse_answer(topic: str, fact: str, text: str):
    kind = FACTS[topic][fact][0]
    if kind == "bool":
        return parse_bool(text)
    if kind in ("int", "float"):
        unit = texts.UNIT.get(fact, "days" if "days" in fact else "plain")
        return parse_number(text, unit)
    if kind == "enum":
        return parse_enum(fact, text)
    return None


@dataclass
class Reply:
    kind: str          # "answer" | "question" | "refer" | "off_topic" | "ask_topic"
    text: str
    verdict: str = ""


@dataclass
class Session:
    backend: object
    transcript: list = field(default_factory=list)
    topic: str | None = None
    facts: dict = field(default_factory=dict)
    pending: str | None = None          # fact the bot just asked about
    asked: list = field(default_factory=list)
    unknown: list = field(default_factory=list)  # facts the user said they don't know
    done: bool = False
    last: Understanding | None = None

    def _bot(self, reply: Reply) -> Reply:
        self.transcript.append(("bot", reply.text if reply.kind != "answer" else "(תשובה)"))
        return reply

    def step(self, text: str) -> Reply:
        text = text.strip()
        self.transcript.append(("user", text))
        if self.done:  # a new message after an answer: start the analysis again with the whole story
            self.done, self.pending = False, None

        handled = False
        if self.pending and self.topic in FACTS:
            v = parse_answer(self.topic, self.pending, text)
            if v is not None:
                self.facts[self.pending] = v
                handled = True
            elif dont_know(text):
                self.unknown.append(self.pending)
                handled = True
        if not handled:
            u = self.backend.understand(self.transcript, self.topic)
            self.last = u
            if self.topic is None:
                if u.topic is None or u.confidence < MIN_CONFIDENCE:
                    return self._bot(Reply("ask_topic", texts.ASK_TOPIC))
                self.topic = u.topic
            for k, v in (u.facts or {}).items():
                if v is not None:
                    self.facts[k] = v
        self.pending = None
        return self._bot(self._decide())

    def _decide(self) -> Reply:
        t = self.topic
        if t == "OFF_TOPIC":
            self.done = True
            return Reply("off_topic", texts.OFF_TOPIC, "REFER")
        if t not in DEEP_CLASSES:
            self.done = True
            return Reply("refer", texts.answer(t, decide(t, {})), "REFER")
        facts = {k: self.facts.get(k) for k in FACTS[t]}
        d = decide(t, facts)
        if d.verdict == "MISSING_INFO":
            todo = [m for m in d.missing_facts if m not in self.unknown]
            if todo and len(self.asked) < MAX_QUESTIONS:
                self.pending = todo[0]
                first = not self.asked
                self.asked.append(self.pending)
                return Reply("question", texts.question(self.pending, first) + "\n\n" + f"<small>{texts.NOT_SURE_SUFFIX}</small>")
            self.done = True
            return Reply("answer", texts.answer(t, d, self._branches(t, facts, d)), d.verdict)
        self.done = True
        return Reply("answer", texts.answer(t, d), d.verdict)

    def _branches(self, t, facts, d):
        """The user didn't know a yes/no fact: show both outcomes."""
        for m in d.missing_facts:
            if FACTS[t][m][0] == "bool":
                q = texts.QUESTIONS[m].replace(" (כן/לא)", "")
                return q, [("אם כן", decide(t, {**facts, m: True})), ("אם לא", decide(t, {**facts, m: False}))]
        return None
