"""Baselines for the interim report.

  python -m magiali.baselines --models majority,keywords,tfidf [--llm gemini]

Writes results/baselines.json and results/preds_<model>.jsonl.
"""
from __future__ import annotations

import argparse
import os
import json
import re
from collections import Counter
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from .evaluate import score
from .generate import ROOT, read_jsonl, write_jsonl
from .schema import ALL_CLASSES, DEEP_CLASSES, REFER

D = os.environ.get("MAGIALI_DATA", "data/processed")


def _verdict_of(issue, v):
    return v if issue in DEEP_CLASSES else REFER


# ---------------------------------------------------------------- majority
def majority(train, rows):
    mi = Counter(r["issue_type"] for r in train).most_common(1)[0][0]
    mv = Counter(r["label"]["verdict"] for r in train if r["issue_type"] in DEEP_CLASSES).most_common(1)[0][0]
    return {r["scenario_id"]: {"issue_type": mi, "verdict": _verdict_of(mi, mv)} for r in rows}


# ---------------------------------------------------------------- keywords
KW = [
    ("TECHNICIAN_LATE", r"טכנאי|מתקין|איחר|הגיע ב-?\d"),
    ("CARD_MINIMUM", r"מינימום|אשראי רק|רק מעל"),
    ("SHELF_VS_REGISTER", r"בקופה|על המדף|מדבקה|מחיר אחר"),
    ("PRICE_DISPLAY", r"מע\"?מ|יורו|דולר|€|\$"),
    ("CREDIT_VOUCHER", r"שובר|זיכוי"),
    ("FIXED_TERM_RENEWAL", r"התחדש|חידוש|סוף התקופה|לשנה"),
    ("SUBSCRIPTION_CANCEL", r"מנוי|חיוב חודשי|הוראת קבע"),
    ("NO_RETURNS_SIGN", r"אין החזרות|שלט"),
    ("DEFECT_CANCEL", r"פגם|שבור|פגום|צבע אחר|לא מה שהזמנתי|דגם אחר"),
    ("STORE_CANCEL", r"בחנות|בסניף|קניתי ב"),
    ("DISTANCE_CANCEL", r"אתר|אונליין|הזמנתי|משלוח|באפליקציה"),
    ("OUT_OF_DOMAIN", r"טיסה|בנק|ביטוח|חשמל|שכירות|מעסיק|משכורת"),
]


def keyword_issue(t):
    for c, pat in KW:
        if re.search(pat, t):
            return c
    return "OFF_TOPIC"


def keyword_verdict(t):
    if re.search(r"סירב|לא מוכנ|גבו|חייבו|לא מחזיר|רק זיכוי", t):
        return "BUSINESS_VIOLATED"
    if re.search(r"לפני (חודש|חודשיים)|\b(2\d|[3-9]\d) ימים", t):
        return "NOT_ENTITLED"
    return "ENTITLED"


def keywords(train, rows):
    out = {}
    for r in rows:
        i = keyword_issue(r["story"])
        out[r["scenario_id"]] = {"issue_type": i, "verdict": _verdict_of(i, keyword_verdict(r["story"]))}
    return out


# ---------------------------------------------------------------- TF-IDF + LR
def tfidf(train, rows):
    def mk():
        return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True),
                             LogisticRegression(max_iter=3000, C=5, class_weight="balanced"))
    ci = mk().fit([r["story"] for r in train], [r["issue_type"] for r in train])
    deep = [r for r in train if r["issue_type"] in DEEP_CLASSES]
    cv = mk().fit([r["story"] for r in deep], [r["label"]["verdict"] for r in deep])
    X = [r["story"] for r in rows]
    pi, pv = ci.predict(X), cv.predict(X)
    return {r["scenario_id"]: {"issue_type": i, "verdict": _verdict_of(i, v)} for r, i, v in zip(rows, pi, pv)}


# ---------------------------------------------------------------- zero-shot LLM
def llm_zero_shot(provider, model=None):
    from concurrent.futures import ThreadPoolExecutor
    from .llm import LLM, parse_json
    llm = LLM(provider, model, temperature=0.0, max_tokens=400)
    tpl = (ROOT / "prompts" / "zero_shot_classifier.txt").read_text(encoding="utf-8")
    classes = "\n".join(f"  {k}: {v}" for k, v in ALL_CLASSES.items())

    def run(train, rows):
        def one(r):
            try:
                j = parse_json(llm(tpl.format(classes=classes, story=r["story"]), json_mode=True))
                i = j.get("issue_type") if j.get("issue_type") in ALL_CLASSES else "OFF_TOPIC"
                return r["scenario_id"], {"issue_type": i, "verdict": _verdict_of(i, j.get("verdict")),
                                          "missing_facts": j.get("missing_facts") or []}
            except Exception as e:
                print("llm error:", e)
                return r["scenario_id"], {"issue_type": "OFF_TOPIC", "verdict": REFER}
        with ThreadPoolExecutor(4) as ex:
            return dict(ex.map(one, rows))
    return run


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="majority,keywords,tfidf")
    ap.add_argument("--llm", default=None, help="provider for a zero-shot off-the-shelf baseline")
    ap.add_argument("--llm-model", default=None)
    a = ap.parse_args()
    train, test = read_jsonl(f"{D}/train.jsonl"), read_jsonl(f"{D}/test.jsonl")
    contrast = read_jsonl(f"{D}/contrast.jsonl") if Path(f"{D}/contrast.jsonl").exists() else []
    models = {"majority": majority, "keywords": keywords, "tfidf": tfidf}
    todo = {m: models[m] for m in a.models.split(",") if m}
    if a.llm:
        todo[f"zeroshot_{a.llm}"] = llm_zero_shot(a.llm, a.llm_model)
    resf = Path("results/baselines.json")
    results = json.loads(resf.read_text()) if resf.exists() else {}
    for name, fn in todo.items():
        preds = fn(train, test)
        cpreds = fn(train, contrast) if contrast else None
        results[name] = score(test, preds, contrast, cpreds)
        write_jsonl([{"scenario_id": k, **v} for k, v in {**preds, **(cpreds or {})}.items()], f"results/preds_{name}.jsonl")
        r = results[name]
        print(f"{name:18s} issue_acc={r['issue_acc']:.3f} verdict_mF1={r['verdict_macro_f1']:.3f} "
              f"violated_F1={r['violated_f1']:.3f} e2e={r['end_to_end_acc']:.3f} pair_acc={r.get('contrast_pair_acc', float('nan')):.3f}")
    resf.write_text(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
