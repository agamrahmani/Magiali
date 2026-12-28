"""Data, prompts and answer formats shared by every trained model. Pure Python, no GPU.

Splits:   train / val / test (+ contrast) from data/processed.
Variants: train_variants.jsonl is added to train only when `with_variants=True`
          (the improvement cycle: train without them, then with them).
          val_variants / test_variants are always kept as separate files.

Three kinds of language-model answers (all JSON, Hebrew-free keys):
  one_model  story              -> {"issue_type", "verdict", "missing_facts"}
  decider    story + situation  -> {"verdict", "missing_facts"}
  extractor  story + situation  -> {fact: value, ...}   (only facts that were said)
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ..schema import ALL_CLASSES, DEEP_CLASSES, FACTS, REFER, VERDICTS, VERDICT_HE

ROOT = Path(__file__).resolve().parents[3]
DATA = Path(os.environ.get("MAGIALI_DATA", ROOT / "data" / "processed"))

KINDS = ("one_model", "decider", "extractor")


# ---------------------------------------------------------------- loading
def read_jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load(name: str):
    p = DATA / f"{name}.jsonl"
    return read_jsonl(p) if p.exists() else []


def train_rows(with_variants: bool):
    rows = load("train")
    return rows + load("train_variants") if with_variants else rows


def eval_sets():
    """The sets every model is run on. `test` file of predictions = test + contrast + test_variants."""
    return {"val": load("val") + load("val_variants"),
            "test": load("test") + load("contrast") + load("test_variants")}


# ---------------------------------------------------------------- prompts
CLASS_LIST = "\n".join(f"- {k}: {v}" for k, v in ALL_CLASSES.items())
VERDICT_LIST = "\n".join(f"- {k}: {v}" for k, v in VERDICT_HE.items())


def _fact_lines(issue):
    out = []
    for name, (kind, allowed, desc) in FACTS[issue].items():
        t = {"int": "מספר שלם", "float": "מספר", "bool": "true/false"}.get(kind, "")
        if kind == "enum":
            t = "אחד מ: " + ", ".join(allowed)
        out.append(f"- {name} ({t}): {desc}")
    return "\n".join(out)


def prompt(kind: str, story: str, issue: str | None = None) -> str:
    """The user message. `issue` is the situation from the router (decider, extractor)."""
    story = story.strip()
    if kind == "one_model":
        return ("את/ה עוזר/ת זכויות צרכן לפי הדין הישראלי. קרא/י את הפנייה והחזר/י JSON בלבד.\n"
                f"issue_type: אחד מהמצבים:\n{CLASS_LIST}\n"
                f"verdict: אחד מ:\n{VERDICT_LIST}\n- {REFER}: למצב שאינו אחד מ-12 המצבים הראשונים\n"
                "missing_facts: שמות הפרטים שחסרים כדי להכריע (רשימה ריקה אם אין)\n\n"
                f"פנייה:\n{story}")
    assert issue in DEEP_CLASSES, issue
    head = f"מצב: {issue} ({ALL_CLASSES[issue]})\n"
    if kind == "decider":
        return (head + "קרא/י את הפנייה והחזר/י JSON בלבד.\n"
                f"verdict: אחד מ:\n{VERDICT_LIST}\n"
                "missing_facts: שמות הפרטים שחסרים כדי להכריע, מתוך: " + ", ".join(FACTS[issue]) + "\n\n"
                f"פנייה:\n{story}")
    if kind == "extractor":
        return (head + "חלץ/י מהפנייה את העובדות האלה והחזר/י JSON בלבד. כתוב/י רק עובדות שנאמרו בפנייה; "
                "עובדה שלא נאמרה לא נכתבת.\n" + _fact_lines(issue) + "\n\n"
                f"פנייה:\n{story}")
    raise ValueError(kind)


# ---------------------------------------------------------------- targets
def _dump(obj):
    return json.dumps(obj, ensure_ascii=False)


def target(kind: str, row: dict) -> str:
    lab = row["label"]
    if kind == "one_model":
        deep = row["issue_type"] in DEEP_CLASSES
        return _dump({"issue_type": row["issue_type"], "verdict": lab["verdict"] if deep else REFER,
                      "missing_facts": lab["missing_facts"] if deep else []})
    if kind == "decider":
        return _dump({"verdict": lab["verdict"], "missing_facts": lab["missing_facts"]})
    if kind == "extractor":
        return _dump({k: v for k, v in row["facts"].items() if v is not None and k in FACTS[row["issue_type"]]})
    raise ValueError(kind)


def examples(kind: str, rows, topic: str | None = None):
    """(prompt, target) pairs for training. Deciders and extractors see the 12 deep situations only,
    with the true situation (the router is trained on its own). `topic` keeps one situation (per-topic models)."""
    out = []
    for r in rows:
        if kind != "one_model" and r["issue_type"] not in DEEP_CLASSES:
            continue
        if topic and r["issue_type"] != topic:
            continue
        issue = None if kind == "one_model" else r["issue_type"]
        out.append({"scenario_id": r["scenario_id"], "prompt": prompt(kind, r["story"], issue),
                    "target": target(kind, r)})
    return out


# ---------------------------------------------------------------- parsing answers
def first_json(text: str):
    """The first {...} object in a model's answer, or None."""
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    s = m.group(0)
    for end in range(len(s), 0, -1):  # cut trailing junk after the object
        if s[end - 1] != "}":
            continue
        try:
            v = json.loads(s[:end])
            return v if isinstance(v, dict) else None
        except json.JSONDecodeError:
            continue
    return None


def _cast(kind, allowed, v):
    if v is None:
        return None
    try:
        if kind == "bool":
            if isinstance(v, bool):
                return v
            return {"true": True, "false": False}.get(str(v).strip().lower())
        if kind == "int":
            return int(round(float(v)))
        if kind == "float":
            return float(v)
        if kind == "enum":
            return v if v in allowed else None
    except (TypeError, ValueError):
        return None
    return v


def parse(kind: str, text: str, issue: str | None = None) -> dict:
    """A model answer -> the fields of a prediction row. Unreadable answers give verdict INVALID."""
    obj = first_json(text)
    if kind == "extractor":
        obj = obj or {}
        return {"facts": {k: _cast(t, allowed, obj.get(k)) for k, (t, allowed, _) in FACTS[issue].items()},
                "parse_ok": bool(obj) or text.strip() == "{}"}
    if obj is None:
        out = {"verdict": "INVALID", "missing_facts": [], "parse_ok": False}
        if kind == "one_model":
            out["issue_type"] = "INVALID"
        return out
    v = obj.get("verdict")
    mf = obj.get("missing_facts")
    mf = [m for m in mf if isinstance(m, str)] if isinstance(mf, list) else []
    out = {"verdict": v if v in VERDICTS or v == REFER else "INVALID", "missing_facts": mf, "parse_ok": True}
    if kind == "one_model":
        it = obj.get("issue_type")
        out["issue_type"] = it if it in ALL_CLASSES else "INVALID"
    return out
