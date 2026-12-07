"""Quality control for generated stories.

Filters (cheap, always on):
  * empty / too short / too long
  * label leakage: legal terms or verdict phrases inside the story
  * near-duplicates (character 5-gram Jaccard within the same class)
Optional LLM judge (--judge PROVIDER): checks every required fact is present,
deleted facts are not revealed, and no extra decisive fact was invented.
The judge never assigns the label.

  python -m magiali.qc --inp data/raw/stories.jsonl --out data/processed/clean.jsonl [--judge gemini]
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from .generate import ROOT, read_jsonl, write_jsonl
from .render import forbidden, render

LEAK = re.compile(r"הגנת הצרכן|סעיף|תקנ(ה|ות)|עבר(ו)? על החוק|הפר(ו)? את החוק|לפי החוק|החוק קובע|זכאי לפי|BUSINESS_|ENTITLED|MISSING")


ARABIC = re.compile(r"[\u0600-\u06FF]")
MIXED_WORD = re.compile(r"[\u05D0-\u05EA][A-Za-z]|[A-Za-z][\u05D0-\u05EA]")  # "עצmi": Latin letters inside a Hebrew word
LATIN_WORDS = re.compile(r"[A-Za-z]{3,}")
ENDS_OK = re.compile(r"[.?!…)\"'״]\s*$|[\U0001F300-\U0001FAFF]\s*$")


def shingles(t, n=5):
    t = re.sub(r"\s+", " ", t)
    return {t[i:i + n] for i in range(max(1, len(t) - n + 1))}


def jaccard(a, b):
    return len(a & b) / max(1, len(a | b))


def run(rows, judge=None, dup_thr=0.75, judge_model=None):
    reasons = Counter()
    kept, by_class = [], {}
    for r in rows:
        st = (r.get("story") or "").strip()
        words = len(st.split())
        if words < 8 or words > 350:
            reasons["length"] += 1
            continue
        if ARABIC.search(st):  # writer glitch: Arabic letters inside Hebrew words
            reasons["foreign_script"] += 1
            continue
        if MIXED_WORD.search(st):
            reasons["foreign_script"] += 1
            continue
        if len(LATIN_WORDS.findall(st)) > 3:  # English planning notes ("Draft", "Sentence 4")
            reasons["english_planning_text"] += 1
            continue
        if not ENDS_OK.search(st):  # cut off mid-sentence
            reasons["truncated"] += 1
            continue
        if LEAK.search(st):
            reasons["leakage"] += 1
            continue
        sh = shingles(st)
        prev = by_class.setdefault(r["issue_type"], [])
        if any(jaccard(sh, p) > dup_thr for p in prev[-300:]):
            reasons["near_duplicate"] += 1
            continue
        prev.append(sh)
        kept.append(r)
    if judge:
        kept = judge_filter(kept, judge, reasons, judge_model)
    return kept, reasons


def judge_filter(rows, provider, reasons, model=None):
    from concurrent.futures import ThreadPoolExecutor
    from .llm import LLM, parse_json
    llm = LLM(provider, model=model, temperature=0.0, max_tokens=300)
    tpl = (ROOT / "prompts" / "fact_judge.txt").read_text(encoding="utf-8")

    def check(r):
        facts, fb = render(r), forbidden(r)
        try:
            j = parse_json(llm(tpl.format(story=r["story"], facts="\n".join(f"- {x}" for x in facts),
                                          forbidden="\n".join(f"- {x}" for x in fb) or "(אין)"), json_mode=True))
        except Exception:
            return r, "judge_error"
        if not all(j.get("present", [True])):
            return r, "judge_missing_fact"
        if any(j.get("forbidden_revealed", [])):
            return r, "judge_revealed_deleted_fact"
        if j.get("extra_decisive_fact"):
            return r, "judge_extra_fact"
        return r, None

    out = []
    with ThreadPoolExecutor(4) as ex:
        for r, why in ex.map(check, rows):
            if why:
                reasons[why] += 1
            else:
                out.append(r)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inp", default="data/raw/stories.jsonl")
    ap.add_argument("--out", default="data/processed/clean.jsonl")
    ap.add_argument("--judge", default=None)
    ap.add_argument("--judge-model", default=None)
    ap.add_argument("--dup-thr", type=float, default=0.75)
    a = ap.parse_args()
    rows = read_jsonl(a.inp)
    kept, reasons = run(rows, a.judge, a.dup_thr, a.judge_model)
    write_jsonl(kept, a.out)
    rep = {"input": len(rows), "kept": len(kept), "removed": dict(reasons)}
    Path("results").mkdir(exist_ok=True)
    Path("results/qc_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2))
    print(rep)


if __name__ == "__main__":
    main()
