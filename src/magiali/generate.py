"""Synthetic data generation CLI.

  python -m magiali.generate sample   --out data/raw/scenarios.jsonl
  python -m magiali.generate contrast --scenarios data/raw/scenarios.jsonl --out data/raw/contrast_scenarios.jsonl
  python -m magiali.generate write    --scenarios data/raw/scenarios.jsonl --out data/raw/stories.jsonl --provider gemini

`write` is resumable: scenarios already in --out are skipped.
"""
from __future__ import annotations

import argparse
import json
import random
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .render import forbidden, render
from .sampler import contrast_of, sample_dataset

ROOT = Path(__file__).resolve().parents[2]

# flash-lite sometimes drops Arabic, Cyrillic or Latin letters into Hebrew words ("הזמنت", "עצmi")
FOREIGN = re.compile(r"[\u0600-\u06FF\u0400-\u04FF]|[\u05D0-\u05EA][A-Za-z]|[A-Za-z][\u05D0-\u05EA]")
WRITER_TEMPERATURE = 0.7  # pilot: 0.95 -> 30% foreign-script stories, 0.7 -> 13%


def read_jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def write_jsonl(rows, p, mode="w"):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, mode, encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def build_prompt(scn) -> str:
    tpl = (ROOT / "prompts" / "story_writer.txt").read_text(encoding="utf-8")
    fb = forbidden(scn)
    fb_block = ("- אסור שהסיפור יזכיר או ירמוז על: " + "; ".join(fb)
                + ". לא במפורש ולא בעקיפין: בלי ביטויים כלליים שמסגירים אותו (כמו 'כבר שבועות', 'כמו תמיד בכרטיס', 'מעבר לתאריך'). "
                  "הקורא לא אמור להיות מסוגל לנחש את הפרט הזה.") if fb else ""
    if scn["issue_type"] == "OFF_TOPIC":
        fb_block += "\n- זו שאלה כללית שאין בה שום בעיה עם עסק, קנייה, החזרה או חיוב. אל תוסיף בעיה כזו."
    elif scn.get("seed"):
        fb_block += "\n- הסיפור עוסק רק בנושא שלמטה. אל תוסיף בעיה צרכנית אחרת (ביטול קנייה, מחיר, מנוי וכו')."
    p = scn["persona"]
    return tpl.format(forbidden_block=fb_block, facts="\n".join(f"- {x}" for x in render(scn)), **p)


def cmd_sample(a):
    rows = sample_dataset(a.per_class, a.per_other, seed=a.seed)
    write_jsonl(rows, a.out)
    print(f"wrote {len(rows)} scenarios -> {a.out}")


def cmd_contrast(a):
    rng = random.Random(a.seed)
    # fresh, independent scenarios (not copies of the main set), IDs prefixed with "C-"
    scn = [dict(s, scenario_id="C-" + s["scenario_id"]) for s in sample_dataset(120, 0, seed=a.seed + 1000)
           if s["label"]["verdict"] not in ("REFER", "MISSING_INFO")]
    rng.shuffle(scn)
    # Only fact sets that never occur in the main set: otherwise the split must drop every
    # main story of that group from training (pilot: DEFECT_CANCEL lost 185 of 228 stories).
    main_groups = {r["group_id"] for r in read_jsonl(a.scenarios)}
    pairs, per_class, cap = [], {}, max(1, a.n // 8)  # cap per class so a few classes don't dominate
    for s in scn:
        if s["group_id"] in main_groups or per_class.get(s["issue_type"], 0) >= cap:
            continue
        c = contrast_of(rng, s)
        if c and c["group_id"] not in main_groups:
            s2 = dict(s, contrast_pair=c["scenario_id"])
            c["contrast_pair"] = s["scenario_id"]
            pairs += [s2, c]
            per_class[s["issue_type"]] = per_class.get(s["issue_type"], 0) + 1
        if len(pairs) >= 2 * a.n:
            break
    write_jsonl(pairs, a.out)
    print(f"wrote {len(pairs)//2} pairs -> {a.out}")


class TemplateWriter:
    """Non-LLM writer: glues the fact lines into a story. Used to test the pipeline
    and as the 'template' arm of the generation comparison (expected: too easy)."""
    provider, model = "template", "v1"

    def __call__(self, prompt):
        facts = [l[2:] for l in prompt.split("חייב להופיע:")[1].splitlines() if l.startswith("- ")]
        facts = [f.split(" (")[0].replace("המצב: ", "") for f in facts]
        return "שלום, " + ". ".join(facts) + ". מה אני יכול/ה לעשות?"


def cmd_write(a):
    if a.provider == "template":
        llm = TemplateWriter()
    else:
        from .llm import LLM
        llm = LLM(a.provider, a.model, temperature=WRITER_TEMPERATURE)
    scn = read_jsonl(a.scenarios)
    done = {r["scenario_id"] for r in read_jsonl(a.out)} if Path(a.out).exists() else set()
    todo = [s for s in scn if s["scenario_id"] not in done]
    if a.limit:
        # Pilot batch: --limit N means N stories in --out in total (reruns top up).
        # Round-robin over (issue_type, verdict) so every cell is covered.
        a.limit = max(0, a.limit - len(done))
        rng = random.Random(0)
        cells = {}
        for s in todo:
            cells.setdefault((s["issue_type"], s["label"]["verdict"]), []).append(s)
        for v in cells.values():
            rng.shuffle(v)
        pick, i = [], 0
        while len(pick) < a.limit and any(cells.values()):
            for k in sorted(cells):
                if cells[k] and len(pick) < a.limit:
                    pick.append(cells[k].pop())
        todo = pick if a.limit else []
    print(f"{len(done)} done, writing {len(todo)} with {llm.provider}/{llm.model}")

    def work(s):
        prompt = build_prompt(s)
        story = llm(prompt)
        tries = 1
        while FOREIGN.search(story) and tries < 3:  # rewrite up to twice
            story, tries = llm(prompt), tries + 1
        return dict(s, story=story, writer=f"{llm.provider}/{llm.model}", attempts=tries)

    n = 0
    with ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(work, s) for s in todo]
        for fu in as_completed(futs):
            try:
                write_jsonl([fu.result()], a.out, mode="a")
                n += 1
                if n % 50 == 0:
                    print(n)
            except Exception as e:  # keep going; failed ones are retried on the next run
                print("error:", e)
                if "daily quota" in str(e):
                    print("daily quota exhausted: stopping. Rerun tomorrow or with another --model/--provider; it resumes.")
                    for f in futs:
                        f.cancel()
                    break
    print(f"done: {n}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--out", default="data/raw/scenarios.jsonl")
    s.add_argument("--per-class", type=int, default=300)
    s.add_argument("--per-other", type=int, default=40)
    s.add_argument("--seed", type=int, default=13)
    c = sub.add_parser("contrast")
    c.add_argument("--scenarios", default="data/raw/scenarios.jsonl")
    c.add_argument("--out", default="data/raw/contrast_scenarios.jsonl")
    c.add_argument("--n", type=int, default=100)
    c.add_argument("--seed", type=int, default=7)
    w = sub.add_parser("write")
    w.add_argument("--scenarios", default="data/raw/scenarios.jsonl")
    w.add_argument("--out", default="data/raw/stories.jsonl")
    w.add_argument("--provider", default="gemini")
    w.add_argument("--model", default=None)
    w.add_argument("--workers", type=int, default=4)
    w.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    {"sample": cmd_sample, "contrast": cmd_contrast, "write": cmd_write}[a.cmd](a)


if __name__ == "__main__":
    main()
