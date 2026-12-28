"""Build the offline backup of the demo (demo/recordings.json).

  python -m magiali.demo.record gold          # no network: gold topic+facts of the example messages
  python -m magiali.demo.record live --provider gemini   # run the examples through a live backend and save

`gold` is what a perfect router + extractor would return for those messages (they come from the
test split, human-style variants). It lets the chat run with no key, e.g. if the network fails in class.
"""
from __future__ import annotations

import argparse
import json
import os

from .backends import PromptedLLM, Recorder, normalize

EXAMPLES = [  # scenario ids from data/processed/test_variants.jsonl
    "DISTAN-a1e73033-Vshort_typos",   # missing: days since the parcel came -> question
    "CARD_M-c394e240-Vchat",          # missing: does the place take cards at all -> yes/no
    "SHELF_-1ed38a51-Vshort_typos",   # entitled
    "DEFECT-29612f2e-Vshort_typos",   # business violated
    "TECHNI-636a6ced-Vshort_typos",   # not entitled
    "DELIVE-b3be86ed-Vshort_typos",   # missing: days late
    "REF_GI",                         # gift card: referral
    "OUT_OF",                         # bank: out of domain
    "OFF_TO",                         # off topic
]
SRC = "data/processed/test_variants.jsonl"
OUT = "demo/recordings.json"


def example_rows(path=SRC):
    rows = [json.loads(l) for l in open(path, encoding="utf-8")]
    out = []
    for ex in EXAMPLES:
        hits = [r for r in rows if r["scenario_id"].startswith(ex)]
        out.append(min(hits, key=lambda r: len(r["story"])) if "-" not in ex else hits[0])
    return out


def example_messages(path=SRC):
    return [r["story"] for r in example_rows(path)] if os.path.exists(path) else []


def cmd_gold(a):
    table = {}
    for r in example_rows():
        table[normalize(r["story"])] = {"topic": r["issue_type"], "facts": {k: v for k, v in r["facts"].items()}, "confidence": 1.0}
    os.makedirs("demo", exist_ok=True)
    json.dump(table, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(table)} recordings -> {OUT}")


def cmd_live(a):
    rec = Recorder(PromptedLLM(a.provider, a.model), OUT)
    for m in example_messages():
        u = rec.understand([("user", m)])
        print(u.topic, {k: v for k, v in u.facts.items() if v is not None}, "|", m[:60])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    g = sub.add_parser("gold"); g.set_defaults(fn=cmd_gold)
    l = sub.add_parser("live"); l.add_argument("--provider", default="gemini"); l.add_argument("--model"); l.set_defaults(fn=cmd_live)
    a = ap.parse_args()
    a.fn(a)
