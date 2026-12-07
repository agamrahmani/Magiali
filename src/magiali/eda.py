"""EDA figures for the interim report -> visuals/eda_*.png and results/eda.json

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

BURG, BLUSH, INK = "#7D2638", "#E8C9CF", "#3B2329"
VCOL = {"BUSINESS_VIOLATED": "#7D2638", "ENTITLED": "#2E7D5B", "NOT_ENTITLED": "#8A8F98", "MISSING_INFO": "#C9A227"}


def style(ax, title):
    ax.set_title(title, color=INK, fontsize=12, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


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
    style(ax, "Stories per situation and verdict (11 deep situations)")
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

    persona = {k: Counter(r["persona"][k] for r in rows) for k in rows[0]["persona"]}
    stats = {
        "n_total": len(rows), "splits": {k: len(v) for k, v in parts.items()},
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
    print(json.dumps({k: stats[k] for k in ("n_total", "splits", "verdicts", "length_words", "unique_fact_sets")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
