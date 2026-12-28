"""Swappable "understanding" backends for the demo: transcript -> (topic, facts).

Every backend implements `understand(transcript, topic=None) -> Understanding`, where
`transcript` is the list of (role, text) turns so far ("user" / "bot") and `topic` is the
topic already chosen in this conversation (None on the first message).

Backends:
  * PromptedLLM  - interim off-the-shelf model (llm.py providers), two calls: route, then extract.
  * Trained      - the fine-tuned router + extractor; any two callables (see `Trained` docstring).
  * Replay       - recorded understandings, no network: the backup for the live presentation.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field

from ..schema import ALL_CLASSES, FACTS


@dataclass
class Understanding:
    topic: str | None               # one of the 29 classes, or None if unclear
    facts: dict = field(default_factory=dict)
    confidence: float = 1.0         # router confidence in [0, 1]

    def to_dict(self):
        return {"topic": self.topic, "facts": self.facts, "confidence": self.confidence}


def render_transcript(transcript) -> str:
    who = {"user": "צרכן", "bot": "מגיע לי"}
    return "\n".join(f"{who.get(r, r)}: {t}" for r, t in transcript)


def user_text(transcript) -> str:
    return "\n".join(t for r, t in transcript if r == "user")


# ------------------------------------------------------------------ cleaning
def _coerce(kind, allowed, v):
    if v is None:
        return None
    if kind == "bool":
        if isinstance(v, bool):
            return v
        if isinstance(v, str) and v.lower() in ("true", "false"):
            return v.lower() == "true"
        return None
    if kind in ("int", "float"):
        if isinstance(v, bool):
            return None
        try:
            x = float(str(v).replace(",", ""))
        except ValueError:
            return None
        return int(round(x)) if kind == "int" else x
    if kind == "enum":
        return v if v in (allowed or []) else None
    return v


def clean_facts(topic: str, facts: dict) -> dict:
    """Keep schema fields only, with the right types; anything unreadable becomes None (= not said)."""
    schema = FACTS.get(topic, {})
    return {k: _coerce(kind, allowed, (facts or {}).get(k)) for k, (kind, allowed, _) in schema.items()}


# ------------------------------------------------------------------ off-the-shelf
_CLASS_LIST = "\n".join(f"- {k}: {v}" for k, v in ALL_CLASSES.items())

ROUTE_PROMPT = """אתה מסווג פניות של צרכנים בישראל. ההודעות נכתבות כמו בצ'אט: קצרות, עם שגיאות כתיב והקלדה.
בחר את הנושא המתאים ביותר מהרשימה (המזהה באנגלית):
{classes}

אם אי אפשר לדעת על מה מדובר, החזר "UNCLEAR".
החזר JSON בלבד: {{"issue_type": "...", "confidence": מספר בין 0 ל-1}}

השיחה:
\"\"\"{text}\"\"\""""

EXTRACT_PROMPT = """אתה שולף עובדות מתוך שיחה עם צרכן בנושא: {topic_he}.
ההודעות כתובות כמו בצ'אט, עם שגיאות כתיב. החזר JSON בלבד עם בדיוק השדות האלה:
{schema}

כללים:
- null אם הפרט לא נאמר בשיחה. אל תנחש ואל תשלים פרטים שלא נאמרו.
- false רק אם נאמר במפורש שלא.
- מספרים כמספר בלבד (בלי יחידות). ימים: "שבוע" = 7, "שבועיים" = 14, "חודש" = 30. דקות: "שעתיים" = 120.
- תשובות קצרות של הצרכן (כמו "כן", "לא", "10 ימים") הן תשובה לשאלה האחרונה של מגיע לי.

השיחה:
\"\"\"{text}\"\"\""""


def schema_text(topic: str) -> str:
    out = []
    for k, (kind, allowed, desc) in FACTS[topic].items():
        t = {"int": "מספר שלם", "float": "מספר", "bool": "true/false"}.get(kind, "אחד מ: " + ", ".join(allowed or []))
        out.append(f'- "{k}" ({t}): {desc}')
    return "\n".join(out)


class PromptedLLM:
    """Interim backend: an off-the-shelf model, prompted twice (route, then extract).

    Spending is capped separately from data generation: MAGIALI_DEMO_BUDGET (USD, default 1)
    in results/demo_spend.json. The key stays in the local .env.
    """

    name = "off-the-shelf"

    def __init__(self, provider="gemini", model=None):
        os.environ.setdefault("MAGIALI_LEDGER", "results/demo_spend.json")
        os.environ.setdefault("MAGIALI_BUDGET", os.environ.get("MAGIALI_DEMO_BUDGET", "1"))
        from .. import llm  # read env above at import time
        self._parse = llm.parse_json
        self.llm = llm.LLM(provider, model=model, temperature=0.0, max_tokens=600)
        self.name = f"{provider}:{self.llm.model}"

    def route(self, transcript):
        out = self._parse(self.llm(ROUTE_PROMPT.format(classes=_CLASS_LIST, text=user_text(transcript)), json_mode=True))
        t = out.get("issue_type")
        return (t if t in ALL_CLASSES else None), float(out.get("confidence") or 0.0)

    def extract(self, transcript, topic):
        if topic not in FACTS:
            return {}
        p = EXTRACT_PROMPT.format(topic_he=ALL_CLASSES[topic], schema=schema_text(topic), text=render_transcript(transcript))
        return clean_facts(topic, self._parse(self.llm(p, json_mode=True)))

    def understand(self, transcript, topic=None):
        conf = 1.0
        if topic is None:
            topic, conf = self.route(transcript)
        facts = self.extract(transcript, topic) if topic else {}
        return Understanding(topic, facts, conf)


class Trained:
    """The fine-tuned models, behind the same interface.

    router(text) -> (issue_type, confidence)          e.g. DictaBERT, softmax max as confidence
    extractor(text, issue_type) -> dict of facts       e.g. DictaLM 3.0 1.7B + LoRA, JSON output

    `text` is the conversation as one string (render_transcript), so a trained extractor sees
    the bot's last question and the user's short answer. Load the models in a notebook or a
    local script and pass the two functions here; nothing in the dialog changes.
    """

    def __init__(self, router, extractor, name="trained"):
        self.router, self.extractor, self.name = router, extractor, name

    def understand(self, transcript, topic=None):
        conf = 1.0
        if topic is None:
            topic, conf = self.router(user_text(transcript))
            topic = topic if topic in ALL_CLASSES else None
        facts = clean_facts(topic, self.extractor(render_transcript(transcript), topic)) if topic in FACTS else {}
        return Understanding(topic, facts, conf)


# ------------------------------------------------------------------ replay
def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    return re.sub(r"[^\w]+", " ", t).strip().lower()


class Replay:
    """Recorded answers keyed by the normalized user text. No network, no cost."""

    name = "replay"

    def __init__(self, path="demo/recordings.json"):
        self.path = path
        self.table = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}

    def understand(self, transcript, topic=None):
        key = normalize(user_text(transcript))
        hit = self.table.get(key)
        if hit is None:
            return Understanding(topic, {}, 0.0) if topic else Understanding(None, {}, 0.0)
        return Understanding(hit["topic"], dict(hit["facts"]), hit.get("confidence", 1.0))


class Recorder:
    """Wraps a live backend and saves every understanding, to build the replay file."""

    def __init__(self, inner, path="demo/recordings.json"):
        self.inner, self.path, self.name = inner, path, inner.name + " (recording)"
        self.table = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}

    def understand(self, transcript, topic=None):
        u = self.inner.understand(transcript, topic)
        self.table[normalize(user_text(transcript))] = u.to_dict()
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        json.dump(self.table, open(self.path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return u
