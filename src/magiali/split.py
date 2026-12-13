"""Stratified split per (situation, verdict).

Situations with a verdict: stories generated from the same fact set (group_id)
never appear on both sides, and groups are placed to keep the sizes balanced.
REFER classes have only a few fact sets and a constant verdict, so they are
split story by story; otherwise a whole class could land on one side.
Contrast-set groups are removed from train.

  python -m magiali.split --inp data/processed/clean.jsonl [--contrast data/processed/contrast_clean.jsonl]
"""
from __future__ import annotations

import argparse
import random
from collections import defaultdict

from .generate import read_jsonl, write_jsonl
from .schema import REFER


def split(rows, ratios=(0.75, 0.125, 0.125), seed=3, banned_groups=()):
    rng = random.Random(seed)
    cells = defaultdict(list)
    for r in rows:
        cells[(r["issue_type"], r["label"]["verdict"])].append(r)
    out = {"train": [], "val": [], "test": []}
    for (_, verdict), items in sorted(cells.items()):
        units = defaultdict(list)
        for r in items:
            units[r["scenario_id"] if verdict == REFER else r["group_id"]].append(r)
        keys = sorted(units)
        rng.shuffle(keys)
        keys.sort(key=lambda k: -len(units[k]))  # large groups first, then fill the gaps
        filled = dict.fromkeys(out, 0)
        for k in keys:
            side = max(zip(out, ratios), key=lambda t: t[1] * len(items) - filled[t[0]])[0]
            filled[side] += len(units[k])
            out[side] += units[k]
    held = {r["group_id"] for r in out["val"] + out["test"] if r["label"]["verdict"] != REFER} | set(banned_groups)
    out["train"] = [r for r in out["train"] if r["group_id"] not in held]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inp", default="data/processed/clean.jsonl")
    ap.add_argument("--contrast", default=None)
    ap.add_argument("--outdir", default="data/processed")
    a = ap.parse_args()
    banned = {r["group_id"] for r in read_jsonl(a.contrast)} if a.contrast else set()
    parts = split(read_jsonl(a.inp), banned_groups=banned)
    for k, v in parts.items():
        write_jsonl(v, f"{a.outdir}/{k}.jsonl")
        print(k, len(v))


if __name__ == "__main__":
    main()
