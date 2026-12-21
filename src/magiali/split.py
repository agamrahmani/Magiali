"""Stratified split per (situation, verdict).

Situations with a verdict: all stories written from the same facts (same
situation, same fact values, same deleted fact) stay on one side, whatever the
product or persona. Otherwise a test story can repeat a training case with only
the product changed, and the test measures memory instead of understanding.
Fact sets are placed to keep the sizes balanced. Exception: a cell with fewer
than MIN_FACT_SETS fact sets (e.g. three yes/no facts) cannot hold whole fact
sets out of training, so there only stories with the same facts and the same
product (group_id) are kept together, as before.
REFER classes have only a few fact sets and a constant verdict, so they are
split story by story; otherwise a whole class could land on one side.
Stories that share facts (or, in small cells, facts + product) with the contrast
set are removed from train.

  python -m magiali.split --inp data/processed/clean.jsonl [--contrast data/processed/contrast_clean.jsonl]
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict

from .generate import read_jsonl, write_jsonl
from .schema import REFER


def fact_key(r):
    """The facts a story was written from, without product, setting or persona."""
    return json.dumps([r["issue_type"], r["facts"], r.get("deleted_fact")], sort_keys=True, ensure_ascii=False)


MIN_FACT_SETS = 10  # below this a cell's fact space is too small to hold out whole fact sets


def split(rows, ratios=(0.75, 0.125, 0.125), seed=3, banned_facts=(), banned_groups=()):
    rng = random.Random(seed)
    cells = defaultdict(list)
    for r in rows:
        cells[(r["issue_type"], r["label"]["verdict"])].append(r)
    out = {"train": [], "val": [], "test": []}
    held, fact_cells = set(), set()
    for cell, items in sorted(cells.items()):
        verdict = cell[1]
        if verdict == REFER:
            unit = lambda r: ("story", r["scenario_id"])
        elif len({fact_key(r) for r in items}) >= MIN_FACT_SETS:
            unit = lambda r: ("facts", fact_key(r))
            fact_cells.add(cell)
        else:  # e.g. three yes/no facts: every fact set must appear in train, so keep same facts + same product together
            unit = lambda r: ("group", r["group_id"])
        units = defaultdict(list)
        for r in items:
            units[unit(r)].append(r)
        keys = sorted(units)
        rng.shuffle(keys)
        keys.sort(key=lambda k: -len(units[k]))  # large units first, then fill the gaps
        filled = dict.fromkeys(out, 0)
        for k in keys:
            side = max(zip(out, ratios), key=lambda t: t[1] * len(items) - filled[t[0]])[0]
            filled[side] += len(units[k])
            out[side] += units[k]
            if side != "train" and k[0] != "story":
                held.add(k)
    held |= {("facts", f) for f in banned_facts} | {("group", g) for g in banned_groups}
    def keep(r):
        if ("group", r["group_id"]) in held:
            return False
        in_fact_cell = (r["issue_type"], r["label"]["verdict"]) in fact_cells
        return not (in_fact_cell and ("facts", fact_key(r)) in held)
    out["train"] = [r for r in out["train"] if keep(r)]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inp", default="data/processed/clean.jsonl")
    ap.add_argument("--contrast", default=None)
    ap.add_argument("--outdir", default="data/processed")
    a = ap.parse_args()
    contrast = read_jsonl(a.contrast) if a.contrast else []
    parts = split(read_jsonl(a.inp), banned_facts={fact_key(r) for r in contrast},
                  banned_groups={r["group_id"] for r in contrast})
    for k, v in parts.items():
        write_jsonl(v, f"{a.outdir}/{k}.jsonl")
        print(k, len(v))


if __name__ == "__main__":
    main()
