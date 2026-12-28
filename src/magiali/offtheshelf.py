"""Off-the-shelf comparison: a commercial LLM with no training, through OpenRouter.

Three ways, same model, same stories, same measuring script:
  zero   task description only
  few    + solved examples from train (one per deep situation, two referrals)
  rules  + the rule table of rules.py, no examples

  python -m magiali.offtheshelf --split val --limit 20      # pilot: real cost and format
  python -m magiali.offtheshelf --split test                # test + contrast + human-style variants

Prompts may be changed only on the basis of val. Not Gemini: Gemini wrote the
stories. Needs OPENROUTER_API_KEY in .env. Answers are saved one by one, so a
stopped run continues where it stopped and never pays twice. Spending is the
cost OpenRouter reports, summed over all runs in results/offtheshelf_spend.json;
the run stops before MAGIALI_OTS_BUDGET (USD, default 3).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .llm import BudgetExceeded, _load_dotenv, _post, parse_json
from .rules import RULES
from .schema import ALL_CLASSES, DEEP_CLASSES, VERDICTS

ROOT = Path(__file__).resolve().parents[2]
MODEL = "openai/gpt-6-luna"
MODES = ("zero", "few", "rules")
BUDGET = float(os.environ.get("MAGIALI_OTS_BUDGET", 3))
MARGIN = 0.05  # calls already in flight
LEDGER = Path("results/offtheshelf_spend.json")
_LOCK = threading.Lock()


def read_jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


# ---------------------------------------------------------------- prompt
def pick_examples(train, seed=5):
    """One training story per deep situation with the verdicts as balanced as possible, and two referrals."""
    rng = random.Random(seed)
    rows = sorted(train, key=lambda r: r["scenario_id"])
    rng.shuffle(rows)
    used = {v: 0 for v in VERDICTS}
    out = []
    for issue in DEEP_CLASSES:
        have = [r for r in rows if r["issue_type"] == issue]
        v = min({r["label"]["verdict"] for r in have}, key=lambda x: (used[x], VERDICTS.index(x)))
        used[v] += 1
        out.append(next(r for r in have if r["label"]["verdict"] == v))
    out += [next(r for r in rows if r["issue_type"].startswith("REF_")), next(r for r in rows if r["issue_type"] == "OUT_OF_DOMAIN")]
    rng.shuffle(out)
    return out


def rule_text():
    lines = [f"- {title}" for rid, (title, _, _) in RULES.items() if rid != "REFER"]
    return "\nהחוקים:\n" + "\n".join(lines) + "\n"


def system_prompt(mode, train):
    classes = "\n".join(f"- {k}: {v}" for k, v in ALL_CLASSES.items())
    examples = ""
    if mode == "few":
        examples = "\nדוגמאות:\n" + "\n".join(
            f"פנייה: {r['story'].strip()}\nתשובה: "
            + json.dumps({"issue_type": r["issue_type"], "verdict": r["label"]["verdict"]}) + "\n" for r in pick_examples(train))
    tpl = (ROOT / "prompts" / "offtheshelf_system.txt").read_text(encoding="utf-8")
    return tpl.format(classes=classes, rules=rule_text() if mode == "rules" else "", examples=examples)


# ---------------------------------------------------------------- spending
def spent():
    return json.loads(LEDGER.read_text())["usd"] if LEDGER.exists() else 0.0


def record(cost, tin, tout):
    with _LOCK:
        d = json.loads(LEDGER.read_text()) if LEDGER.exists() else {"usd": 0.0, "calls": 0, "in": 0, "out": 0}
        d = {"usd": d["usd"] + cost, "calls": d["calls"] + 1, "in": d["in"] + tin, "out": d["out"] + tout}
        LEDGER.parent.mkdir(exist_ok=True)
        tmp = LEDGER.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(LEDGER)


def check_budget():
    with _LOCK:
        if spent() >= BUDGET - MARGIN:
            raise BudgetExceeded(f"budget reached: {spent():.2f} of {BUDGET} USD. Stopped.")


# ---------------------------------------------------------------- one call
def ask(key, model, system, story, effort, max_tokens=3000, retries=5):
    body = {"model": model, "max_tokens": max_tokens, "reasoning": {"effort": effort},
            "response_format": {"type": "json_object"}, "usage": {"include": True},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": f"פנייה:\n{story.strip()}"}]}
    for attempt in range(retries):
        check_budget()
        t = time.time()
        try:
            out = _post("https://openrouter.ai/api/v1/chat/completions", {"Authorization": f"Bearer {key}"}, body)
        except urllib.error.HTTPError as e:
            msg = e.read()[:300]
            if e.code in (408, 429, 500, 502, 503) and attempt < retries - 1:
                time.sleep(3 * 2 ** attempt)
                continue
            raise RuntimeError(f"HTTP {e.code}: {msg!r}")
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries - 1:
                raise
            time.sleep(3 * 2 ** attempt)
            continue
        ms = round((time.time() - t) * 1000)
        u = out.get("usage") or {}
        if "cost" not in u:
            raise RuntimeError("OpenRouter did not report the cost of the call, so the budget cannot be kept")
        record(u["cost"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
        if out.get("choices"):
            return out["choices"][0]["message"].get("content") or "", ms, u["cost"]
        if attempt == retries - 1:
            raise RuntimeError(f"no answer: {str(out)[:300]}")
    raise RuntimeError("unreachable")


def to_row(sid, text, ms, cost):
    """An unreadable answer is kept as INVALID and counts as an error."""
    try:
        j = parse_json(text)
    except ValueError:
        j = {}
    j = j if isinstance(j, dict) else {}
    return {"scenario_id": sid, "issue_type": j.get("issue_type") or "INVALID", "verdict": j.get("verdict") or "INVALID",
            "latency_ms": ms, "cost_usd": cost, "raw": text}


# ---------------------------------------------------------------- run
def rows_of(split, data):
    names = ("test", "contrast", "test_variants") if split == "test" else ("val",)
    return [r for n in names for r in read_jsonl(data / f"{n}.jsonl")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["val", "test"], required=True)
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--effort", default="low", help="reasoning effort, the same for every mode")
    ap.add_argument("--limit", type=int, default=0, help="random sample of this many stories (fixed seed)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--data", default="data/processed")
    ap.add_argument("--dry-run", action="store_true", help="print the prompts' sizes, no call")
    a = ap.parse_args()
    data = Path(a.data)
    train, rows = read_jsonl(data / "train.jsonl"), rows_of(a.split, data)
    if a.limit:
        rows = random.Random(0).sample(rows, a.limit)
    folder = Path("results/predictions" if a.split == "test" else "results/predictions_val")
    folder.mkdir(parents=True, exist_ok=True)
    _load_dotenv()
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key and not a.dry_run:
        raise SystemExit("Missing OPENROUTER_API_KEY in .env")
    for mode in a.modes.split(","):
        assert mode in MODES, mode
        system = system_prompt(mode, train)
        name = f"{a.model.split('/')[-1].replace('-', '')}_{mode}"
        if a.dry_run:
            print(name, "stories", len(rows), "system prompt characters", len(system))
            continue
        path = folder / f"{name}.jsonl"
        done = {r["scenario_id"] for r in read_jsonl(path)} if path.exists() else set()
        todo = [r for r in rows if r["scenario_id"] not in done]
        before, failed = spent(), []
        with open(path, "a", encoding="utf-8") as f, ThreadPoolExecutor(a.workers) as ex:
            def one(r):
                try:
                    row = to_row(r["scenario_id"], *ask(key, a.model, system, r["story"], a.effort))
                except (RuntimeError, OSError) as e:
                    failed.append(f"{r['scenario_id']}: {e}")
                    return
                with _LOCK:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
            futures = [ex.submit(one, r) for r in todo]
            try:
                for x in futures:
                    x.result()
            except BudgetExceeded:
                for x in futures:
                    x.cancel()
                raise
        gold = {r["scenario_id"]: r for r in rows}
        got = [r for r in read_jsonl(path) if r["scenario_id"] in gold]
        ok_i = sum(p["issue_type"] == gold[p["scenario_id"]]["issue_type"] for p in got)
        ok_v = sum(p["verdict"] == gold[p["scenario_id"]]["label"]["verdict"] for p in got)
        bad = sum(p["issue_type"] not in ALL_CLASSES or p["verdict"] == "INVALID" for p in got)
        print(f"{name}: {len(got)}/{len(rows)} answered, situation {ok_i}, verdict {ok_v}, unreadable {bad}, failed {len(failed)}, "
              f"this run ${spent() - before:.4f}, total ${spent():.4f} of {BUDGET}")
        for m in failed[:3]:
            print("  ", m)


if __name__ == "__main__":
    main()
