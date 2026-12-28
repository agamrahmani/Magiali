"""EDA figures and numbers -> visuals/eda_*.png and results/eda.json

  python -m magiali.eda --data data/processed
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .generate import read_jsonl
from .schema import DEEP_CLASSES, VERDICTS
from .split import fact_key

BURG, BLUSH, INK = "#7D2638", "#E8C9CF", "#3B2329"
VCOL = {"BUSINESS_VIOLATED": "#7D2638", "ENTITLED": "#2E7D5B", "NOT_ENTITLED": "#8A8F98", "MISSING_INFO": "#C9A227"}


def style(ax, title):
    ax.set_title(title, color=INK, fontsize=12, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def words(r):
    return len(r["story"].split())


def length_stats(rs):
    ls = sorted(words(r) for r in rs)
    return {"n": len(ls), "min": ls[0], "median": ls[len(ls) // 2], "max": ls[-1], "mean": round(sum(ls) / len(ls), 1)}


def overlap(parts):
    """Leakage checks between train and the held-out parts."""
    from sklearn.feature_extraction.text import CountVectorizer
    from sklearn.preprocessing import normalize
    train = parts["train"]
    seen = {fact_key(r) for r in train}
    stories = Counter(r["story"].strip() for v in parts.values() for r in v)
    # share of common letter sequences; a text-similarity check, not a model
    vec = CountVectorizer(analyzer="char_wb", ngram_range=(3, 5), binary=True).fit([r["story"] for r in train])
    X = normalize(vec.transform([r["story"] for r in train]).astype(float))
    out = {"exact_duplicate_stories": sum(c - 1 for c in stories.values() if c > 1)}
    for name in ("val", "test"):
        deep = [r for r in parts[name] if r["issue_type"] in DEEP_CLASSES]
        sim = (normalize(vec.transform([r["story"] for r in parts[name]]).astype(float)) @ X.T).max(axis=1).toarray().ravel()
        out[name] = {
            "deep_stories": len(deep),
            "deep_sharing_facts_with_train": sum(fact_key(r) in seen for r in deep),
            "nearest_train_story_cosine": {"mean": round(float(sim.mean()), 3), "max": round(float(sim.max()), 3),
                                           "above_0.8": int((sim > 0.8).sum())},
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/processed")
    ap.add_argument("--out", default="visuals")
    a = ap.parse_args()
    parts = {k: read_jsonl(f"{a.data}/{k}.jsonl") for k in ("train", "val", "test")}
    rows = [r for v in parts.values() for r in v]
    Path(a.out).mkdir(exist_ok=True)

    # 1. class x verdict stacked bars (deep classes)
    fig, ax = plt.subplots(figsize=(9, 4.6))
    deep = list(DEEP_CLASSES)
    bottom = [0] * len(deep)
    c = Counter((r["issue_type"], r["label"]["verdict"]) for r in rows)
    for v in VERDICTS:
        vals = [c[(k, v)] for k in deep]
        ax.barh(deep, vals, left=bottom, color=VCOL[v], label=v)
        bottom = [b + x for b, x in zip(bottom, vals)]
    ax.invert_yaxis()
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="lower center", bbox_to_anchor=(0.5, -0.22))
    style(ax, "Stories per situation and verdict (12 deep situations)")
    fig.tight_layout(); fig.savefig(f"{a.out}/eda_class_verdict.png", dpi=200); plt.close(fig)

    # 2. story length
    fig, ax = plt.subplots(figsize=(6, 3.4))
    lens = [len(r["story"].split()) for r in rows]
    ax.hist(lens, bins=30, color=BURG)
    style(ax, f"Story length in words (median {sorted(lens)[len(lens)//2]})")
    fig.tight_layout(); fig.savefig(f"{a.out}/eda_length.png", dpi=200); plt.close(fig)

    # 3. group sizes: deep vs refer vs other
    grp = Counter("deep (verdict)" if r["issue_type"] in DEEP_CLASSES else
                  ("out of domain / off topic" if r["issue_type"] in ("OUT_OF_DOMAIN", "OFF_TOPIC") else "refer only")
                  for r in rows)
    fig, ax = plt.subplots(figsize=(5, 3))
    ax.bar(list(grp), list(grp.values()), color=[BURG, BLUSH, "#B07A86"])
    style(ax, "Stories per layer")
    fig.tight_layout(); fig.savefig(f"{a.out}/eda_layers.png", dpi=200); plt.close(fig)

    # 4. situations per split: every class on every side
    fig, ax = plt.subplots(figsize=(9, 6.4))
    cls = [k for k, _ in Counter(r["issue_type"] for r in rows).most_common()]
    left = [0] * len(cls)
    for name, col in (("train", BURG), ("val", "#B07A86"), ("test", BLUSH)):
        cc = Counter(r["issue_type"] for r in parts[name])
        vals = [cc[k] for k in cls]
        ax.barh(cls, vals, left=left, color=col, label=f"{name} ({len(parts[name])})")
        left = [b + x for b, x in zip(left, vals)]
    ax.invert_yaxis(); ax.tick_params(axis="y", labelsize=7); ax.set_xlabel("stories")
    ax.legend(frameon=False, fontsize=9)
    style(ax, "Stories per situation in train / val / test (29 situations)")
    fig.tight_layout(); fig.savefig(f"{a.out}/eda_splits.png", dpi=200); plt.close(fig)

    # 5. human-style variants: how much shorter than the stories they rewrite
    variants = {k: read_jsonl(f"{a.data}/{k}_variants.jsonl") for k in parts if Path(f"{a.data}/{k}_variants.jsonl").exists()}
    vrows = [r for v in variants.values() for r in v]
    if vrows:
        styles = sorted({r["variant_style"] for r in vrows})
        fig, ax = plt.subplots(figsize=(7, 3.6))
        data = [lens] + [[words(r) for r in vrows if r["variant_style"] == s] for s in styles]
        ax.boxplot(data, orientation="horizontal", showfliers=False, medianprops={"color": BURG})
        ax.set_yticks(range(1, len(data) + 1), ["original stories"] + styles)
        ax.set_xlabel("words")
        style(ax, "Length of human-style variants against the original stories")
        fig.tight_layout(); fig.savefig(f"{a.out}/eda_variants_length.png", dpi=200); plt.close(fig)

    persona = {k: Counter(r["persona"][k] for r in rows) for k in rows[0]["persona"]}
    stats = {
        "n_total": len(rows), "splits": {k: len(v) for k, v in parts.items()},
        "classes_per_split": {k: len({r["issue_type"] for r in v}) for k, v in parts.items()},
        "verdicts_per_split": {k: Counter(r["label"]["verdict"] for r in v) for k, v in parts.items()},
        "length_words_per_split": {k: length_stats(v) for k, v in parts.items()},
        "leakage": overlap(parts),
        "unique_fact_sets_deep": len({fact_key(r) for r in rows if r["issue_type"] in DEEP_CLASSES}),
        "top_openings": Counter(" ".join(r["story"].split()[:2]) for r in parts["train"]).most_common(10),
        "variants": {
            "n_total": len(vrows), "splits": {k: len(v) for k, v in variants.items()},
            "styles_per_split": {k: Counter(r["variant_style"] for r in v) for k, v in variants.items()},
            "length_words_per_style": {s: length_stats([r for r in vrows if r["variant_style"] == s])
                                       for s in sorted({r["variant_style"] for r in vrows})},
        } if vrows else None,
        "verdicts": Counter(r["label"]["verdict"] for r in rows),
        "issue_types": Counter(r["issue_type"] for r in rows),
        "length_words": {"min": min(lens), "median": sorted(lens)[len(lens) // 2], "max": max(lens),
                          "mean": round(sum(lens) / len(lens), 1)},
        "missing_by_fact": Counter(m for r in rows for m in r["label"]["missing_facts"]),
        "rules_used": Counter(r["label"]["rule_id"] for r in rows),
        "persona": persona,
        "unique_fact_sets": len({r["group_id"] for r in rows}),
    }
    Path("results").mkdir(exist_ok=True)
    Path("results/eda.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2))
    print(json.dumps({k: stats[k] for k in ("n_total", "splits", "verdicts", "length_words", "leakage", "variants")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
