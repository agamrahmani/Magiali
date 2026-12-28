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
import time
from collections import Counter
from pathlib import Path

from .generate import BAD_WORDS, BRANDS, FOREIGN, LEAK, ROOT, read_jsonl, write_jsonl
from .render import forbidden, render, reveals_time, time_checks
from .schema import DEEP_CLASSES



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
        if FOREIGN.search(st):  # writer glitch: Arabic/Cyrillic/Latin letters inside Hebrew text
            reasons["foreign_script"] += 1
            continue
        if BAD_WORDS.search(st):
            reasons["bad_word"] += 1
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
        if r["issue_type"] != "OFF_TOPIC" and BRANDS.search(st):
            reasons["real_brand"] += 1
            continue
        if reveals_time(r, st):
            reasons["time_revealed"] += 1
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


JUDGE_REASONS = ["contradicts", "time_wrong", "forbidden_revealed", "extra", "bad_hebrew"]


def judge_prompt(r, extra=""):
    tpl = (ROOT / "prompts" / "fact_judge.txt").read_text(encoding="utf-8")
    bullets = lambda xs: "\n".join(f"- {x}" for x in xs) or "(אין)"
    scope = ("" if r["issue_type"] in DEEP_CLASSES else
             "ההודעה הזו משמשת רק לזיהוי הנושא, ואין לה תשובה משפטית. תגובה של העסק, סכומים וזמנים שנוספו מותרים. "
             "extra=true רק אם הבעיה המרכזית בהודעה כבר אינה הנושא שברשימה.")
    return tpl.format(scope=(scope + " " + extra).strip(), story=r["story"], facts="\n".join(f"{i}. {x}" for i, x in enumerate(render(r), 1)),
                      times=bullets(time_checks(r)), forbidden=bullets(forbidden(r)))


def judge_one(llm, r, extra=""):
    """Returns (reasons, explanation); an empty list of reasons means the story passed."""
    from .llm import parse_json
    for attempt in range(3):  # 503 overload or broken JSON: retry
        try:
            j = parse_json(llm(judge_prompt(r, extra), json_mode=True))
            break
        except Exception:
            if attempt == 2:
                return ["error"], ""
            time.sleep(5 * (attempt + 1))
    why = ["missing_fact"] if j.get("missing") else []
    return why + [k for k in JUDGE_REASONS if j.get(k)], f"{j.get('missing') or ''} {j.get('reason', '')}".strip()


def judge_filter(rows, provider, reasons, model=None):
    from concurrent.futures import ThreadPoolExecutor
    from .llm import LLM
    llm = LLM(provider, model=model, temperature=0.0, max_tokens=300)

    def check(r):
        why, _ = judge_one(llm, r)
        return r, "judge_" + why[0] if why else None

    out = []
    with ThreadPoolExecutor(16) as ex:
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
