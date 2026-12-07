"""Group-aware stratified split: stories generated from the same fact set
(group_id) never appear on both sides. Contrast-set groups are removed from train.

  python -m magiali.split --inp data/processed/clean.jsonl [--contrast data/processed/contrast_clean.jsonl]
"""
from __future__ import annotations

import argparse
import random
from collections import defaultdict

from .generate import read_jsonl, write_jsonl


def split(rows, ratios=(0.75, 0.125, 0.125), seed=3, banned_groups=()):
    rng = random.Random(seed)
    by_cls = defaultdict(lambda: defaultdict(list))
    for r in rows:
        by_cls[(r["issue_type"], r["label"]["verdict"])][r["group_id"]].append(r)
    out = {"train": [], "val": [], "test": []}
    for _, groups in sorted(by_cls.items()):
        gids = sorted(groups)
        rng.shuffle(gids)
        n = sum(len(groups[g]) for g in gids)
        acc = 0
        for g in gids:
            frac = acc / max(1, n)
            side = "train" if frac < ratios[0] else ("val" if frac < ratios[0] + ratios[1] else "test")
            if len(gids) < 3:  # too few groups: spread items instead (documented limitation)
                side = rng.choices(["train", "val", "test"], ratios)[0]
            out[side] += groups[g]
            acc += len(groups[g])
    held = {r["group_id"] for r in out["val"] + out["test"]} | set(banned_groups)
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
