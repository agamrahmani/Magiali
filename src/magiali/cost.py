"""Estimate tokens and cost BEFORE spending credits.

  python -m magiali.cost --in-price 0.10 --out-price 0.40      # USD per 1M tokens
"""
from __future__ import annotations

import argparse

from .generate import ROOT, build_prompt, read_jsonl, system_prompt
from .schema import ALL_CLASSES


def toks(text):  # rough: Hebrew ~2.3 chars per token, English ~4
    heb = sum(1 for c in text if "֐" <= c <= "׿")
    return int(heb / 2.3 + (len(text) - heb) / 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default="data/raw/scenarios.jsonl")
    ap.add_argument("--contrast", default="data/raw/contrast_scenarios.jsonl")
    ap.add_argument("--in-price", type=float, required=True)
    ap.add_argument("--out-price", type=float, required=True)
    ap.add_argument("--story-tokens", type=int, default=260)
    ap.add_argument("--test-items", type=int, default=800)
    a = ap.parse_args()
    rows = read_jsonl(a.scenarios) + read_jsonl(a.contrast)
    gin = sum(toks(system_prompt() + build_prompt(r)) for r in rows)
    gout = len(rows) * a.story_tokens
    judge_tpl = (ROOT / "prompts" / "fact_judge.txt").read_text(encoding="utf-8")
    jin = len(rows) * (toks(judge_tpl) + a.story_tokens + 150)
    jout = len(rows) * 40
    zs_tpl = (ROOT / "prompts" / "zero_shot_classifier.txt").read_text(encoding="utf-8")
    cls = "\n".join(f"  {k}: {v}" for k, v in ALL_CLASSES.items())
    ein = a.test_items * (toks(zs_tpl) + toks(cls) + a.story_tokens)
    eout = a.test_items * 80
    usd = lambda i, o: i / 1e6 * a.in_price + o / 1e6 * a.out_price
    for name, i, o in [("generate stories", gin, gout), ("LLM judge QC", jin, jout), ("zero-shot eval", ein, eout)]:
        print(f"{name:18s} in={i/1e6:.2f}M out={o/1e6:.2f}M  ~${usd(i, o):.2f}")


if __name__ == "__main__":
    main()
