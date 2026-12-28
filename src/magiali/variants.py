"""Human-style variants of existing stories: very short, typos, chat, voice transcript.

Real users type fast: one or two lines, spelling mistakes, keyboard slips, no
punctuation. The main stories are written in clean Hebrew, so some of them are
rewritten here in such styles. The facts stay the same, so the label is copied
from the source story (augmentation from the label, deck 1221: "adding noise").

A variant stays on the same side of the split as its source story: a test story
and its variant are both test. The test variants form a robustness set: the
model should give the same answer to a story and to its messy version.

  python -m magiali.variants plan                      # which stories get which style
  python -m magiali.variants write --provider gemini   # resumable, --limit N for a pilot
  python -m magiali.variants qc --judge gemini         # filters + fact judge -> data/processed/*_variants.jsonl
  python -m magiali.variants consistency --pred preds.jsonl   # same answer on story and variant?

`--provider template` skips the LLM and only adds keyboard slips (offline test).
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .generate import BRANDS, FOREIGN, LEAK, ROOT, read_jsonl, write_jsonl
from .render import forbidden, render, reveals_time

# ------------------------------------------------------------------ styles
_TYPO_KINDS = ("החלפת א/ע, ט/ת, כ/ח, ק/כ, ס/ש, ב/ו, ו' או י' חסרה או עודפת (\"מחזרים\", \"אניי\", \"עיכשיו\"), "
               "מילים מחוברות (\"מזתומרת\", \"לאיודעת\") או מפורדות")
# name -> (instruction for the writer, add keyboard slips by code afterwards)
STYLES = {
    "short": ("קצרצר: משפט אחד או שניים, כמו שמקלידים מהר בטלפון. בלי ברכה, בלי רקע ובלי פרט צדדי. "
              "כל עובדה נשארת, במילים הכי קצרות. מותר לקצר (שח, ש\"ח, כמו \"החזירו לי\" במקום \"החזירו לי את הכסף\"). "
              "כתיב תקין. דוגמה לאורך בלבד, אל תעתיק ממנה פרטים: \"קניתי נעליים ב-300 שח לפני 3 ימים ולא מחזירים לי כסף רק זיכוי, מותר??\"", False),
    "short_typos": ("קצרצר עם שגיאות: משפט אחד או שניים, בלי ברכה ובלי רקע, כל עובדה נשארת. "
                    "יש בהודעה 2-3 שגיאות כתיב של אדם שלא מקפיד על כתיב, למשל " + _TYPO_KINDS + ". פיסוק מועט.", True),
    "typos": ("שגיאות כתיב: שמור בערך על האורך והתוכן, אבל כתוב כמו אדם שלא מקפיד על כתיב. 3-5 שגיאות טבעיות, למשל "
              "החלפת א/ע, ט/ת, כ/ח, ק/כ, ס/ש, ב/ו, ו' או י' חסרה או עודפת (\"מחזרים\", \"אניי\", \"עיכשיו\"), "
              "מילים מחוברות (\"מזתומרת\", \"לאיודעת\") או מפורדות, ופיסוק חסר.", True),
    "chat": ("צ'אט מהיר: שורה רצופה אחת או שתיים, כמעט בלי פסיקים ונקודות, אותיות כפולות להדגשה (\"למההה\", \"דחוףף\"), "
             "קיצורים ומילים של דיבור (\"בקיצור\", \"נו\", \"וואלה\", \"תכלס\"), ובסוף \"??\" או \"?!\". השמט רגשות ופרטים צדדיים.", True),
    "voice": ("הודעה קולית שתומללה אוטומטית: בלי סימני פיסוק בכלל, עם מילות מילוי (\"אממ\", \"כאילו\", \"רגע\", \"בקיצור\"), "
              "חזרה קטנה על מילה, ומשפטים שנמשכים אחד לתוך השני. מספרים בספרות ובדיוק כמו במקור.", False),
}
# how often each style is used in train; the test robustness set uses two clearly different ones
TRAIN_MIX = {"short": 0.3, "short_typos": 0.25, "typos": 0.2, "chat": 0.15, "voice": 0.1}
TEST_STYLES = ("short_typos", "chat")
TRAIN_FRACTION = 1 / 3
VAL_N, TEST_N = 150, 150
SLIP_RATE = 0.03  # keyboard slips per word, on top of the writer's spelling mistakes

# ------------------------------------------------------------------ keyboard slips
# Israeli keyboard (SI-1452), by key position; None = a key that is not a Hebrew letter
_ROWS = ["/'קראטוןםפ", "שדגכעיחלךף", "זסבהנמצתץ"]
_POS = {ch: (r, c) for r, row in enumerate(_ROWS) for c, ch in enumerate(row) if "\u05D0" <= ch <= "\u05EA"}


def neighbors(ch):
    """Letters on the keys around ch (same row, and the rows above and below)."""
    if ch not in _POS:
        return []
    r, c = _POS[ch]
    out = []
    for dr, dc in ((0, -1), (0, 1), (-1, 0), (-1, 1), (1, 0), (1, -1)):
        rr, cc = r + dr, c + dc
        if 0 <= rr < len(_ROWS) and 0 <= cc < len(_ROWS[rr]) and _ROWS[rr][cc] in _POS:
            out.append(_ROWS[rr][cc])
    return out


_WORD = re.compile(r"^[\u05D0-\u05EA]{3,}$")


def slip(word, rng):
    """One keyboard slip inside a Hebrew word: neighbor key, dropped, doubled or swapped letter."""
    i = rng.randrange(1, len(word))  # the first letter is rarely wrong
    op = rng.choice(("neighbor", "drop", "double", "swap"))
    if op == "neighbor" and neighbors(word[i]):
        return word[:i] + rng.choice(neighbors(word[i])) + word[i + 1:]
    if op == "drop":
        return word[:i] + word[i + 1:]
    if op == "swap" and i < len(word) - 1:
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    return word[:i] + word[i] + word[i:]


def keyboard_noise(text, rng, rate=SLIP_RATE):
    """Typing slips by code. Numbers, prices and words with digits are never touched;
    sometimes two words are typed without the space between them."""
    tokens = re.split(r"(\s+)", text)
    for k in range(0, len(tokens), 2):
        w = tokens[k]
        if _WORD.match(w) and rng.random() < rate:
            tokens[k] = slip(w, rng)
        elif k + 2 < len(tokens) and _WORD.match(w) and _WORD.match(tokens[k + 2]) and rng.random() < rate / 4:
            tokens[k + 1] = ""  # missing space
    return "".join(tokens)


def numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3})", "", text)))  # 5,600 = 5600


def numbers_changed(v, text):
    """A new number, or a number of the facts that was in the source story and is gone.
    Numbers of side details (an age, say) may be dropped with the detail."""
    src, new = numbers(v["source_story"]), numbers(text)
    needed = numbers(" ".join(render(v))) & src
    return bool(new - src or needed - new)


# ------------------------------------------------------------------ plan
def _stratified(rows, n, rng):
    """n stories spread over (topic, verdict) cells, round-robin."""
    cells = defaultdict(list)
    for r in rows:
        cells[(r["issue_type"], r["label"]["verdict"])].append(r)
    for v in cells.values():
        rng.shuffle(v)
    pick = []
    while len(pick) < n and any(cells.values()):
        for k in sorted(cells):
            if cells[k] and len(pick) < n:
                pick.append(cells[k].pop())
    return pick


def variant(r, style, split_name):
    return dict(r, scenario_id=f"{r['scenario_id']}-V{style}", variant_of=r["scenario_id"], variant_style=style,
                split=split_name, source_story=r["story"], story=None)


def plan(parts, seed=11, train_fraction=TRAIN_FRACTION, val_n=VAL_N, test_n=TEST_N):
    rng = random.Random(seed)
    out = []
    train = _stratified(parts["train"], round(len(parts["train"]) * train_fraction), rng)
    styles = [s for s, w in TRAIN_MIX.items() for _ in range(round(w * len(train)) + 1)]
    rng.shuffle(styles)
    out += [variant(r, styles[i], "train") for i, r in enumerate(train)]
    val_styles = list(TRAIN_MIX)
    out += [variant(r, val_styles[i % len(val_styles)], "val") for i, r in enumerate(_stratified(parts["val"], val_n, rng))]
    out += [variant(r, s, "test") for r in _stratified(parts["test"], test_n, rng) for s in TEST_STYLES]
    return out


# ------------------------------------------------------------------ write
def build_prompt(v):
    facts = "\n".join(f"* {x}" for x in render(v))
    notes = ""
    if forbidden(v):
        notes = "\nאסור לכתוב או לרמוז: " + "; ".join(forbidden(v)) + "\n"
    if not v["facts"]:
        notes += "\nכאן נמסר רק נושא. שמור על אותו נושא ועל הפרטים שבהודעה המקורית.\n"
    return (f"הסגנון המבוקש:\n{STYLES[v['variant_style']][0]}\n\n"
            f"מגדר הכותב: {'זכר' if _male(v) else 'נקבה'} (כתוב בגוף ראשון)\n\n"
            f"העובדות שחייבות להישאר:\n{facts}\n{notes}\n"
            f"ההודעה המקורית:\n\"\"\"{v['source_story']}\"\"\"\n\nהחזר רק את ההודעה החדשה.")


def _male(v):
    from .sampler import gender
    return gender(v["persona"]["age"]) == "זכר"


class TemplateRewriter:
    """No LLM: keeps the source story and only adds keyboard slips (to test the pipeline)."""
    provider, model = "template", "slips"

    def __call__(self, prompt, system=None):
        return prompt.split('ההודעה המקורית:\n"""')[1].split('"""')[0]


def finish(v, text, seed=0):
    text = text.strip().strip('"').strip()
    if STYLES[v["variant_style"]][1]:
        text = keyboard_noise(text, random.Random(f"{seed}-{v['scenario_id']}"))
    return text


def cmd_write(a):
    if a.provider == "template":
        llm = TemplateRewriter()
    else:
        from .llm import LLM
        llm = LLM(a.provider, a.model, temperature=0.8)
    system = (ROOT / "prompts" / "variant_system.txt").read_text(encoding="utf-8")
    todo_all = read_jsonl(a.plan)
    done = {r["scenario_id"] for r in read_jsonl(a.out)} if Path(a.out).exists() else set()
    todo = [v for v in todo_all if v["scenario_id"] not in done]
    if a.limit:  # pilot: N in total, spread over styles and splits
        by = defaultdict(list)
        for v in todo:
            by[(v["split"], v["variant_style"])].append(v)
        todo, keys = [], sorted(by)
        while len(todo) < max(0, a.limit - len(done)) and any(by.values()):
            for k in keys:
                if by[k] and len(todo) < a.limit - len(done):
                    todo.append(by[k].pop(0))
    print(f"{len(done)} done, writing {len(todo)} with {llm.provider}/{llm.model}")

    def work(v):
        text, tries = None, 0
        while tries < 3:
            tries += 1
            text = finish(v, llm(build_prompt(v), system=system), seed=tries)
            if not broken(v, text):
                break
        return dict(v, story=text, writer=f"{llm.provider}/{llm.model}", attempts=tries)

    n = 0
    with ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(work, v) for v in todo]
        for fu in as_completed(futs):
            try:
                write_jsonl([fu.result()], a.out, mode="a")
                n += 1
                if n % 50 == 0:
                    print(n)
            except Exception as e:  # retried on the next run
                print("error:", e)
                if "daily quota" in str(e):
                    for f in futs:
                        f.cancel()
                    break
    print(f"done: {n}")


# ------------------------------------------------------------------ qc
def problems(v, text):
    """Checks the code can do by itself. Short and unpunctuated is fine here."""
    out = []
    if not text or len(text.split()) < 4:
        out.append("length")
    elif len(text.split()) > 1.3 * len(v["source_story"].split()) + 10:
        out.append("longer_than_source")
    if text and FOREIGN.search(text):
        out.append("foreign_script")
    if text and LEAK.search(text) and not LEAK.search(v["source_story"]):
        out.append("leakage")
    if text and v["issue_type"] != "OFF_TOPIC" and BRANDS.search(text):
        out.append("real_brand")
    if text and reveals_time(v, text):
        out.append("time_revealed")
    if text and numbers_changed(v, text):
        out.append("numbers_changed")
    return out


def broken(v, text):
    return bool(problems(v, text))


JUDGE_NOTE = ("ההודעה נכתבה בכוונה כמו הודעה מהירה בצ'אט: קצרה, עם שגיאות כתיב והקלדה, בלי פיסוק או עם מילות מילוי. "
              "זה תקין. bad_hebrew=true רק אם בגלל שגיאה אי אפשר להבין עובדה, מספר או זמן, או שמילה הפכה למילה עם משמעות אחרת.")


def cmd_qc(a):
    from .qc import judge_one
    rows = read_jsonl(a.inp)
    reasons, kept = Counter(), []
    for v in rows:
        p = problems(v, v.get("story"))
        if p:
            reasons[p[0]] += 1
        else:
            kept.append(v)
    if a.judge:
        from .llm import LLM
        llm = LLM(a.judge, model=a.judge_model, temperature=0.0, max_tokens=300)
        with ThreadPoolExecutor(16) as ex:
            res = list(ex.map(lambda v: (v, judge_one(llm, v, extra=JUDGE_NOTE)), kept))
        kept = []
        for v, (why, expl) in res:
            if why:
                reasons["judge_" + why[0]] += 1
            else:
                kept.append(v)
    by = defaultdict(list)
    for v in kept:
        by[v["split"]].append(v)
    for s in ("train", "val", "test"):
        write_jsonl(by[s], f"{a.outdir}/{s}_variants.jsonl")
    rep = {"input": len(rows), "kept": len(kept), "removed": dict(reasons), "by_split": {s: len(by[s]) for s in by},
           "by_style": dict(Counter(v["variant_style"] for v in kept)), "judge": a.judge}
    Path("results").mkdir(exist_ok=True)
    Path("results/variants_qc.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2))
    print(rep)


# ------------------------------------------------------------------ robustness
def consistency(preds):
    """preds: scenario_id -> predicted verdict (or any answer), for test stories and their variants.
    Returns, per style, how often the variant got the same answer as its source story."""
    same, total = Counter(), Counter()
    for sid, p in preds.items():
        if "-V" not in sid:
            continue
        src, style = sid.rsplit("-V", 1)
        if src in preds:
            total[style] += 1
            same[style] += preds[src] == p
    return {s: round(same[s] / total[s], 3) for s in sorted(total)} | {"n": dict(total)}


def cmd_consistency(a):
    preds = {r["scenario_id"]: r[a.field] for r in read_jsonl(a.pred)}
    print(json.dumps(consistency(preds), ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--indir", default="data/processed")
    p.add_argument("--out", default="data/raw/variant_plan.jsonl")
    p.add_argument("--seed", type=int, default=11)
    w = sub.add_parser("write")
    w.add_argument("--plan", default="data/raw/variant_plan.jsonl")
    w.add_argument("--out", default="data/raw/variant_stories.jsonl")
    w.add_argument("--provider", default="gemini")
    w.add_argument("--model", default=None)
    w.add_argument("--workers", type=int, default=8)
    w.add_argument("--limit", type=int, default=0)
    q = sub.add_parser("qc")
    q.add_argument("--inp", default="data/raw/variant_stories.jsonl")
    q.add_argument("--outdir", default="data/processed")
    q.add_argument("--judge", default=None)
    q.add_argument("--judge-model", default=None)
    c = sub.add_parser("consistency")
    c.add_argument("--pred", required=True)
    c.add_argument("--field", default="pred")
    a = ap.parse_args()
    if a.cmd == "plan":
        parts = {s: read_jsonl(f"{a.indir}/{s}.jsonl") for s in ("train", "val", "test")}
        rows = plan(parts, seed=a.seed)
        write_jsonl(rows, a.out)
        print(f"wrote {len(rows)} variants to write -> {a.out}", dict(Counter((r["split"], r["variant_style"]) for r in rows)))
    else:
        {"write": cmd_write, "qc": cmd_qc, "consistency": cmd_consistency}[a.cmd](a)


if __name__ == "__main__":
    main()
