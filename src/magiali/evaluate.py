"""Metrics shared by every model.

A prediction file is JSONL with: scenario_id, issue_type, verdict, missing_facts (optional).
"""
from __future__ import annotations

import random

from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

from .schema import DEEP_CLASSES, VERDICTS


def _f1(y, p, labels):
    return f1_score(y, p, labels=labels, average="macro", zero_division=0)


def bootstrap_ci(y, p, labels, n=1000, seed=0):
    rng = random.Random(seed)
    idx = list(range(len(y)))
    vals = []
    for _ in range(n):
        s = [rng.choice(idx) for _ in idx]
        vals.append(_f1([y[i] for i in s], [p[i] for i in s], labels))
    vals.sort()
    return vals[int(0.025 * n)], vals[int(0.975 * n)]


def score(gold_rows, preds: dict, contrast_rows=None, contrast_preds=None):
    g_issue = [r["issue_type"] for r in gold_rows]
    p_issue = [preds[r["scenario_id"]]["issue_type"] for r in gold_rows]
    classes = sorted(set(g_issue))
    deep = [r for r in gold_rows if r["issue_type"] in DEEP_CLASSES]
    gv = [r["label"]["verdict"] for r in deep]
    pv = [preds[r["scenario_id"]]["verdict"] for r in deep]
    lo, hi = bootstrap_ci(gv, pv, VERDICTS)
    e2e = [preds[r["scenario_id"]]["issue_type"] == r["issue_type"] and preds[r["scenario_id"]]["verdict"] == r["label"]["verdict"]
           for r in gold_rows]
    out = {
        "n": len(gold_rows),
        "issue_acc": accuracy_score(g_issue, p_issue),
        "issue_macro_f1": _f1(g_issue, p_issue, classes),
        "verdict_acc": accuracy_score(gv, pv),
        "verdict_macro_f1": _f1(gv, pv, VERDICTS),
        "verdict_macro_f1_ci95": [lo, hi],
        "violated_f1": f1_score(gv, pv, labels=["BUSINESS_VIOLATED"], average="macro", zero_division=0),
        "per_verdict_f1": dict(zip(VERDICTS, f1_score(gv, pv, labels=VERDICTS, average=None, zero_division=0).tolist())),
        "end_to_end_acc": sum(e2e) / len(e2e),
        "verdict_confusion": confusion_matrix(gv, pv, labels=VERDICTS).tolist(),
    }
    # missing-facts F1 on MISSING_INFO gold items, when the model returns names
    mf = [(set(r["label"]["missing_facts"]), set(preds[r["scenario_id"]].get("missing_facts") or [])) for r in deep
          if r["label"]["verdict"] == "MISSING_INFO" and "missing_facts" in preds[r["scenario_id"]]]
    if mf:
        tp = sum(len(g & p) for g, p in mf)
        prec = tp / max(1, sum(len(p) for _, p in mf))
        rec = tp / max(1, sum(len(g) for g, _ in mf))
        out["missing_facts_f1"] = 2 * prec * rec / max(1e-9, prec + rec)
    if contrast_rows and contrast_preds:
        ok = {r["scenario_id"]: contrast_preds[r["scenario_id"]]["verdict"] == r["label"]["verdict"] for r in contrast_rows
              if r["scenario_id"] in contrast_preds}
        pairs = {tuple(sorted([r["scenario_id"], r["contrast_pair"]])) for r in contrast_rows}
        pairs = [p for p in pairs if p[0] in ok and p[1] in ok]
        out["contrast_n_pairs"] = len(pairs)
        out["contrast_item_acc"] = sum(ok.values()) / max(1, len(ok))
        out["contrast_pair_acc"] = sum(ok[a] and ok[b] for a, b in pairs) / max(1, len(pairs))
    return out
