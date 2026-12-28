"""Metrics shared by every model: one script, one test set, the same numbers for all.

  python -m magiali.evaluate --name NAME --preds results/predictions/NAME.jsonl
  python -m magiali.evaluate --name NAME --preds val_preds.jsonl --split val   # while tuning

Tune on val only (written to results/metrics_val/). The test set is for the final run.

A prediction file is JSONL, one row per story of test.jsonl (and, when the model
was also run on them, of contrast.jsonl and test_variants.jsonl):

  scenario_id        required
  issue_type         predicted situation (one of the 29 classes)
  verdict            predicted verdict. May be left out when `facts` is given:
                     the rule engine then decides from the extracted facts.
  facts              extracted facts (extractor systems only), null = not said
  missing_facts      optional list of fact names
  verdict_gold_topic / facts_gold_topic
                     optional: the stage-2 answer when the model was given the
                     true situation instead of the router's. Shows how much of
                     the error comes from the router.
  latency_ms         optional, time to answer one story

Runs of the same model with different seeds are named NAME__s1, NAME__s2, ...
Writes results/metrics/NAME.json and rebuilds results/metrics/summary.csv
(one row per run) and summary_by_model.csv (mean and std over seeds).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

from .rules import decide
from .schema import ALL_CLASSES, DEEP_CLASSES, FACTS, REFER, VERDICTS
from .split import fact_key

DECISIVE = {"BUSINESS_VIOLATED", "ENTITLED", "NOT_ENTITLED"}
INVALID = "INVALID"  # the model's output could not be read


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


# ---------------------------------------------------------------- facts -> verdict
def clean_facts(issue_type, facts):
    """Keep only the fields of the situation's schema; anything missing is null."""
    facts = facts if isinstance(facts, dict) else {}
    return {k: facts.get(k) for k in FACTS.get(issue_type, {})}


def verdict_from_facts(issue_type, facts):
    """The rule engine's verdict for extracted facts. REFER for situations without rules."""
    if issue_type not in DEEP_CLASSES:
        return REFER, []
    try:
        d = decide(issue_type, clean_facts(issue_type, facts))
        return d.verdict, list(d.missing_facts)
    except Exception:  # a value of the wrong type, e.g. a string where a number is expected
        return INVALID, []


def complete(pred):
    """Fill in the verdict of an extractor's prediction from its facts."""
    p = dict(pred)
    if p.get("issue_type") not in ALL_CLASSES:
        p["issue_type"] = INVALID
    if "verdict" not in p and "facts" in p:
        p["verdict"], p["missing_facts"] = verdict_from_facts(p["issue_type"], p["facts"])
    if "verdict_gold_topic" not in p and "facts_gold_topic" in p and p.get("_gold_issue"):
        p["verdict_gold_topic"], _ = verdict_from_facts(p["_gold_issue"], p["facts_gold_topic"])
    if p["issue_type"] not in DEEP_CLASSES and p["issue_type"] != INVALID:
        p["verdict"] = REFER
    p.setdefault("verdict", INVALID)
    return p


# ---------------------------------------------------------------- extraction
def _same(kind, gold, pred):
    if gold is None or pred is None:
        return gold is None and pred is None
    if kind in ("int", "float"):
        try:
            return abs(float(gold) - float(pred)) < 1e-6
        except (TypeError, ValueError):
            return False
    return gold == pred


def extraction_scores(pairs):
    """pairs: (issue_type, gold facts, predicted facts). Every field of the schema counts once."""
    n = ok = gold_set = pred_set = both_ok = gold_null = invented = null_hit = pred_null = num_n = num_ok = 0
    per_slot = defaultdict(lambda: [0, 0])
    for issue, gold, pred in pairs:
        pred = clean_facts(issue, pred)
        for name, (kind, _, _) in FACTS[issue].items():
            g, p = gold.get(name), pred[name]
            hit = _same(kind, g, p)
            n += 1; ok += hit
            per_slot[f"{issue}.{name}"][0] += hit; per_slot[f"{issue}.{name}"][1] += 1
            if g is not None:
                gold_set += 1
                if kind in ("int", "float"):
                    num_n += 1; num_ok += hit
            else:
                gold_null += 1; invented += p is not None; null_hit += p is None
            if p is not None:
                pred_set += 1; both_ok += hit and g is not None
            else:
                pred_null += 1
    prec, rec = both_ok / max(1, pred_set), both_ok / max(1, gold_set)
    nprec, nrec = null_hit / max(1, pred_null), null_hit / max(1, gold_null)
    return {
        "n_stories": len(pairs), "n_slots": n,
        "slot_acc": ok / max(1, n),
        "value_precision": prec, "value_recall": rec, "value_f1": 2 * prec * rec / max(1e-9, prec + rec),
        "invented_rate": invented / max(1, gold_null),       # said nothing, model wrote a value
        "missing_slot_f1": 2 * nprec * nrec / max(1e-9, nprec + nrec),
        "number_acc": num_ok / max(1, num_n),
        "per_slot_acc": {k: round(a / b, 3) for k, (a, b) in sorted(per_slot.items())},
    }


# ---------------------------------------------------------------- main score
def score(gold_rows, preds: dict, contrast_rows=None, contrast_preds=None, train_rows=None):
    P = {r["scenario_id"]: complete({**preds[r["scenario_id"]], "_gold_issue": r["issue_type"]}) for r in gold_rows}
    g_issue = [r["issue_type"] for r in gold_rows]
    p_issue = [P[r["scenario_id"]]["issue_type"] for r in gold_rows]
    classes = sorted(set(g_issue))
    deep = [r for r in gold_rows if r["issue_type"] in DEEP_CLASSES]
    gv = [r["label"]["verdict"] for r in deep]
    pv = [P[r["scenario_id"]]["verdict"] for r in deep]
    lo, hi = bootstrap_ci(gv, pv, VERDICTS)
    e2e = {r["scenario_id"]: P[r["scenario_id"]]["issue_type"] == r["issue_type"]
           and P[r["scenario_id"]]["verdict"] == r["label"]["verdict"] for r in gold_rows}
    out = {
        "n": len(gold_rows),
        "n_deep": len(deep),
        "issue_acc": accuracy_score(g_issue, p_issue),
        "issue_macro_f1": _f1(g_issue, p_issue, classes),
        "verdict_acc": accuracy_score(gv, pv),
        "verdict_macro_f1": _f1(gv, pv, VERDICTS),
        "verdict_macro_f1_ci95": [lo, hi],
        "violated_f1": f1_score(gv, pv, labels=["BUSINESS_VIOLATED"], average="macro", zero_division=0),
        "per_verdict_f1": dict(zip(VERDICTS, f1_score(gv, pv, labels=VERDICTS, average=None, zero_division=0).tolist())),
        "end_to_end_acc": sum(e2e.values()) / len(e2e),
        "verdict_confusion": confusion_matrix(gv, pv, labels=VERDICTS).tolist(),
        "invalid_outputs": sum(P[r["scenario_id"]]["verdict"] == INVALID or P[r["scenario_id"]]["issue_type"] == INVALID
                               for r in gold_rows),
    }

    # per situation: where does each model fail
    per = {}
    for c in DEEP_CLASSES:
        rs = [r for r in deep if r["issue_type"] == c]
        if rs:
            per[c] = {"n": len(rs),
                      "issue_acc": sum(P[r["scenario_id"]]["issue_type"] == c for r in rs) / len(rs),
                      "verdict_acc": sum(P[r["scenario_id"]]["verdict"] == r["label"]["verdict"] for r in rs) / len(rs),
                      "end_to_end_acc": sum(e2e[r["scenario_id"]] for r in rs) / len(rs)}
    out["per_issue"] = per

    # cases the model has not seen: facts that appear in no training story
    if train_rows is not None:
        seen = {fact_key(r) for r in train_rows}
        for name, rs in (("unseen_facts", [r for r in deep if fact_key(r) not in seen]),
                         ("seen_facts", [r for r in deep if fact_key(r) in seen])):
            if rs:
                y = [r["label"]["verdict"] for r in rs]
                p = [P[r["scenario_id"]]["verdict"] for r in rs]
                out[name] = {"n": len(rs), "verdict_acc": accuracy_score(y, p), "verdict_macro_f1": _f1(y, p, VERDICTS),
                             "end_to_end_acc": sum(e2e[r["scenario_id"]] for r in rs) / len(rs)}

    # dangerous answers: a firm verdict where the right answer was "missing info" or a referral,
    # or "you're entitled" swapped with "no right"
    over = flip = 0
    for r in gold_rows:
        g, p = r["label"]["verdict"], P[r["scenario_id"]]["verdict"]
        over += g in ("MISSING_INFO", REFER) and p in DECISIVE
        flip += {g, p} == {"ENTITLED", "NOT_ENTITLED"}
    out["dangerous"] = {"overconfident": over, "entitled_flipped": flip, "rate": (over + flip) / len(gold_rows)}

    # stage 2 with the true situation (no router error)
    if deep and all("verdict_gold_topic" in P[r["scenario_id"]] for r in deep):
        po = [P[r["scenario_id"]]["verdict_gold_topic"] for r in deep]
        out["gold_topic"] = {"verdict_acc": accuracy_score(gv, po), "verdict_macro_f1": _f1(gv, po, VERDICTS)}

    # fact extraction (extractor systems)
    key = "facts_gold_topic" if deep and all("facts_gold_topic" in P[r["scenario_id"]] for r in deep) else "facts"
    pairs = [(r["issue_type"], r["facts"], P[r["scenario_id"]][key]) for r in deep
             if key in P[r["scenario_id"]] and (key == "facts_gold_topic" or P[r["scenario_id"]]["issue_type"] == r["issue_type"])]
    if pairs:
        out["extraction"] = {"given": "true situation" if key == "facts_gold_topic" else "stories with the right situation only",
                             **extraction_scores(pairs)}

    # missing-facts F1 on MISSING_INFO gold items, when the model returns names
    mf = [(set(r["label"]["missing_facts"]), set(P[r["scenario_id"]].get("missing_facts") or [])) for r in deep
          if r["label"]["verdict"] == "MISSING_INFO" and "missing_facts" in P[r["scenario_id"]]]
    if mf:
        tp = sum(len(g & p) for g, p in mf)
        prec = tp / max(1, sum(len(p) for _, p in mf))
        rec = tp / max(1, sum(len(g) for g, _ in mf))
        out["missing_facts_f1"] = 2 * prec * rec / max(1e-9, prec + rec)

    lat = [P[r["scenario_id"]]["latency_ms"] for r in gold_rows if P[r["scenario_id"]].get("latency_ms") is not None]
    if lat:
        out["latency_ms"] = {"median": statistics.median(lat), "mean": statistics.fmean(lat)}

    if contrast_rows and contrast_preds:
        C = {r["scenario_id"]: complete(contrast_preds[r["scenario_id"]]) for r in contrast_rows if r["scenario_id"] in contrast_preds}
        ok = {r["scenario_id"]: C[r["scenario_id"]]["verdict"] == r["label"]["verdict"] for r in contrast_rows
              if r["scenario_id"] in C}
        pairs = {tuple(sorted([r["scenario_id"], r["contrast_pair"]])) for r in contrast_rows}
        pairs = [p for p in pairs if p[0] in ok and p[1] in ok]
        out["contrast_n_pairs"] = len(pairs)
        out["contrast_item_acc"] = sum(ok.values()) / max(1, len(ok))
        out["contrast_pair_acc"] = sum(ok[a] and ok[b] for a, b in pairs) / max(1, len(pairs))
    return out


def variant_scores(test_rows, variant_rows, preds):
    """Human-style rewrites of test stories (short, typos, chat): accuracy per style,
    and how often the answer stays the same as on the original story."""
    P = {k: complete(v) for k, v in preds.items()}
    gold = {r["scenario_id"]: r for r in test_rows}
    out = {}
    for style in sorted({r["variant_style"] for r in variant_rows}):
        rs = [r for r in variant_rows if r["variant_style"] == style and r["scenario_id"] in P and r["variant_of"] in P]
        if not rs:
            continue
        def right(sid, r):
            return P[sid]["issue_type"] == r["issue_type"] and P[sid]["verdict"] == r["label"]["verdict"]
        out[style] = {
            "n": len(rs),
            "end_to_end_acc": sum(right(r["scenario_id"], r) for r in rs) / len(rs),
            "end_to_end_acc_original": sum(right(r["variant_of"], gold[r["variant_of"]]) for r in rs) / len(rs),
            "same_answer": sum((P[r["scenario_id"]]["issue_type"], P[r["scenario_id"]]["verdict"]) ==
                               (P[r["variant_of"]]["issue_type"], P[r["variant_of"]]["verdict"]) for r in rs) / len(rs),
        }
    return out


# ---------------------------------------------------------------- summary tables
COLS = [("issue_macro_f1", "issue_macro_f1"), ("verdict_macro_f1", "verdict_macro_f1"),
        ("verdict_macro_f1_unseen_facts", "unseen_facts.verdict_macro_f1"), ("end_to_end_acc", "end_to_end_acc"),
        ("contrast_pair_acc", "contrast_pair_acc"), ("dangerous_rate", "dangerous.rate"),
        ("verdict_macro_f1_gold_topic", "gold_topic.verdict_macro_f1"), ("slot_acc", "extraction.slot_acc"),
        ("invented_rate", "extraction.invented_rate"), ("short_typos_acc", "variants.short_typos.end_to_end_acc"),
        ("chat_acc", "variants.chat.end_to_end_acc"), ("latency_ms_median", "latency_ms.median")]


def _get(d, path):
    for k in path.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d


def write_summary(folder="results/metrics"):
    folder = Path(folder)
    runs = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(folder.glob("*.json"))}
    with open(folder / "summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["run", "n"] + [c for c, _ in COLS])
        for name, m in runs.items():
            w.writerow([name, m["n"]] + ["" if _get(m, p) is None else round(_get(m, p), 4) for _, p in COLS])
    models = defaultdict(list)
    for name, m in runs.items():
        models[name.split("__")[0]].append(m)
    with open(folder / "summary_by_model.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["model", "runs"] + [x for c, _ in COLS for x in (c + "_mean", c + "_std")])
        for name, ms in models.items():
            row = [name, len(ms)]
            for _, p in COLS:
                v = [_get(m, p) for m in ms if _get(m, p) is not None]
                row += [round(statistics.fmean(v), 4) if v else "", round(statistics.stdev(v), 4) if len(v) > 1 else ""]
            w.writerow(row)


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="model name; add __s1, __s2 for seeds")
    ap.add_argument("--preds", required=True)
    ap.add_argument("--data", default="data/processed")
    ap.add_argument("--split", choices=["test", "val"], default="test")
    ap.add_argument("--out", default=None, help="default: results/metrics, or results/metrics_val for --split val")
    a = ap.parse_args()
    a.out = a.out or ("results/metrics" if a.split == "test" else "results/metrics_val")
    d = Path(a.data)
    preds = {r["scenario_id"]: r for r in read_jsonl(a.preds)}
    test, train = read_jsonl(d / f"{a.split}.jsonl"), read_jsonl(d / "train.jsonl")
    contrast = read_jsonl(d / "contrast.jsonl") if a.split == "test" and (d / "contrast.jsonl").exists() else []
    has_contrast = contrast and all(r["scenario_id"] in preds for r in contrast)
    m = score(test, preds, contrast if has_contrast else None, preds if has_contrast else None, train_rows=train)
    vf = d / f"{a.split}_variants.jsonl"
    if vf.exists():
        v = variant_scores(test, read_jsonl(vf), preds)
        if v:
            m["variants"] = v
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / f"{a.name}.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    write_summary(a.out)
    print(f"{a.name}: issue_mF1={m['issue_macro_f1']:.3f} verdict_mF1={m['verdict_macro_f1']:.3f} "
          f"e2e={m['end_to_end_acc']:.3f} dangerous={m['dangerous']['rate']:.3f} -> {a.out}/{a.name}.json")


if __name__ == "__main__":
    main()
