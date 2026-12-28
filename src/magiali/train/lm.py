"""DictaLM 3.0 1.7B + LoRA (decks 1305, 1321): the five decision systems and the untrained model.

Every system uses the same base model, the same DictaBERT router and the same training settings:

  one_model         one LoRA, story -> situation + verdict (no router)
  decider_shared    router, then one LoRA: story + situation -> verdict
  decider_topic     router, then 12 LoRAs, one per situation -> verdict
  extractor_shared  router, then one LoRA: story + situation -> facts, rules.py decides   ("השולף")
  extractor_topic   router, then 12 LoRAs -> facts, rules.py decides                      ("השולף המתמחה")
  untrained_decider / untrained_extractor
                    the same base model with no training, zero-shot (--shots 0) or few-shot (--shots 3)

  python -m magiali.train.lm extractor_shared --seed 1 --router results/router/router__s1 [--no-variants]
         [--lr 2e-4 --rank 16 --epochs 2] [--val-only]

Writes
  results/predictions/<name>.jsonl      test + contrast + test_variants, for magiali.evaluate
  results/predictions_val/<name>.jsonl  val + val_variants (for tuning, `--split val`)
  results/logs/<name>.json              settings, train/val loss curve, time, GPU
  models/<name>/                        LoRA adapter(s) (one folder per situation for *_topic)
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import time
from pathlib import Path

from ..schema import DEEP_CLASSES, REFER
from .data import eval_sets, examples, parse, prompt, target, train_rows
from .router import set_seed, write_jsonl

BASE = "dicta-il/DictaLM-3.0-1.7B-Instruct"
SYSTEMS = {
    "one_model": ("one_model", "shared"),
    "decider_shared": ("decider", "shared"),
    "decider_topic": ("decider", "topic"),
    "extractor_shared": ("extractor", "shared"),
    "extractor_topic": ("extractor", "topic"),
    "untrained_decider": ("decider", "none"),
    "untrained_extractor": ("extractor", "none"),
}
DEFAULTS = {"lr": 2e-4, "rank": 16, "epochs": 2, "batch": 8, "micro_batch": 4, "max_len": 1024, "dropout": 0.05}
MAX_NEW = {"one_model": 80, "decider": 60, "extractor": 160}


def run_name(system, seed, with_variants=True, lr=None, rank=None, shots=0, train_frac=1.0):
    n = ("tune_" if train_frac < 1 else "") + system
    if system.startswith("untrained"):
        n += f"_{shots}shot"
    if not with_variants:
        n += "_novar"
    if lr is not None and lr != DEFAULTS["lr"]:
        n += f"_lr{lr:g}"
    if rank is not None and rank != DEFAULTS["rank"]:
        n += f"_r{rank}"
    return f"{n}__s{seed}"


# ---------------------------------------------------------------- model + text
def load_base(name=BASE, dtype="auto"):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    if dtype == "auto":
        # bf16 only on GPUs that do it in hardware (Ampere+). A T4 reports bf16 as "supported" but emulates it, very slowly.
        native_bf16 = torch.cuda.is_available() and torch.cuda.get_device_capability(0)[0] >= 8
        dtype = "bf16" if native_bf16 else ("fp16" if torch.cuda.is_available() else "fp32")
    td = {"bf16": torch.bfloat16, "fp16": torch.float16, "fp32": torch.float32}[dtype]
    tok = AutoTokenizer.from_pretrained(name)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(name, torch_dtype=td)
    if torch.cuda.is_available():
        model = model.to("cuda")
    return model, tok, dtype


def chat(tok, user, shots=()):
    """The prompt text, ready for the answer. `shots` = [(user, answer), ...] for few-shot."""
    msgs = []
    for u, a in shots:
        msgs += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
    msgs.append({"role": "user", "content": user})
    try:
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    except TypeError:  # older template without the thinking switch
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)


def end_text(tok):
    """What the chat template writes after an assistant answer (e.g. "<|im_end|>\n"), so the model learns to stop.
    tok.eos_token alone can be another token (<|endoftext|>) that the chat never uses."""
    mark = "XQXQX"
    try:
        full = tok.apply_chat_template([{"role": "user", "content": "a"}, {"role": "assistant", "content": mark}], tokenize=False)
        tail = full.split(mark, 1)[1]
        if tail.strip():
            return tail
    except Exception:
        pass
    return tok.eos_token or ""


def stop_ids(tok):
    """Token ids that end an answer: the tokenizer's eos and the chat's end-of-turn token."""
    ids = {tok.eos_token_id}
    first = tok(end_text(tok).strip(), add_special_tokens=False)["input_ids"]
    if len(first) == 1:
        ids.add(first[0])
    return [i for i in ids if i is not None]


def encode(tok, ex, max_len):
    """input_ids and labels; the loss is on the answer only."""
    p = tok(chat(tok, ex["prompt"]), add_special_tokens=False)["input_ids"]
    a = tok(ex["target"] + end_text(tok), add_special_tokens=False)["input_ids"]
    ids = (p + a)[:max_len]
    labels = ([-100] * len(p) + a)[:max_len]
    return ids, labels


# ---------------------------------------------------------------- training
def _batches(items, micro, rng):
    """Batches of similar length (less padding), in random order."""
    idx = sorted(range(len(items)), key=lambda i: len(items[i][0]) + rng.random())
    chunks = [idx[i:i + micro] for i in range(0, len(idx), micro)]
    rng.shuffle(chunks)
    return chunks


def _collate(items, pad_id, device):
    import torch
    L = max(len(i) for i, _ in items)
    ids = torch.full((len(items), L), pad_id, dtype=torch.long)
    lab = torch.full((len(items), L), -100, dtype=torch.long)
    att = torch.zeros((len(items), L), dtype=torch.long)
    for k, (i, l) in enumerate(items):
        ids[k, :len(i)] = torch.tensor(i); lab[k, :len(l)] = torch.tensor(l); att[k, :len(i)] = 1
    return ids.to(device), att.to(device), lab.to(device)


def _val_loss(model, data, tok, dtype, micro):
    import torch
    model.eval()
    tot = n = 0
    with torch.no_grad():
        for i in range(0, len(data), micro):
            ids, att, lab = _collate(data[i:i + micro], tok.pad_token_id, model.device)
            with torch.autocast("cuda", dtype=_amp(dtype), enabled=_use_amp(model, dtype)):
                loss = model(input_ids=ids, attention_mask=att, labels=lab).loss
            k = int((lab != -100).sum())
            tot += loss.item() * k; n += k
    model.train()
    return tot / max(1, n)


def _amp(dtype):
    import torch
    return torch.bfloat16 if dtype == "bf16" else torch.float16


def _use_amp(model, dtype):
    return model.device.type == "cuda" and dtype in ("bf16", "fp16")


def train_adapter(model, tok, dtype, train_ex, val_ex, cfg, seed, adapter, log):
    """Trains the LoRA adapter `adapter` (already added and active) in place. Appends to log."""
    import torch
    from transformers import get_cosine_schedule_with_warmup
    rng = random.Random(seed)
    full = lambda x: x[1][-1] != -100 and len(x[0]) < cfg["max_len"]  # answer not cut off
    tr = [x for x in (encode(tok, e, cfg["max_len"]) for e in train_ex) if full(x)]
    va = [x for x in (encode(tok, e, cfg["max_len"]) for e in val_ex) if full(x)]
    log.setdefault("too_long_dropped", {})[adapter] = len(train_ex) - len(tr)
    if not tr:
        print(f"WARNING: no training example for {adapter} fits max_len", flush=True)
        return 0
    for n, p in model.named_parameters():
        p.requires_grad = "lora_" in n and f".{adapter}." in n
    params = [p for p in model.parameters() if p.requires_grad]
    assert params, "no trainable LoRA parameters"
    opt = torch.optim.AdamW(params, lr=cfg["lr"], weight_decay=0.0)
    accum = max(1, cfg["batch"] // cfg["micro_batch"])
    per_epoch = math.ceil(len(tr) / cfg["micro_batch"])
    total = max(1, cfg["epochs"] * per_epoch // accum)
    sched = get_cosine_schedule_with_warmup(opt, max(1, int(0.05 * total)), total)
    scaler = torch.amp.GradScaler("cuda", enabled=dtype == "fp16" and model.device.type == "cuda")
    eval_every = max(1, total // 8)
    step, run = 0, []
    model.train()
    log.setdefault("curve", []).append({"adapter": adapter, "step": 0, "val_loss": _val_loss(model, va, tok, dtype, cfg["micro_batch"])})
    for ep in range(cfg["epochs"]):
        for k, b in enumerate(_batches(tr, cfg["micro_batch"], rng)):
            ids, att, lab = _collate([tr[i] for i in b], tok.pad_token_id, model.device)
            with torch.autocast("cuda", dtype=_amp(dtype), enabled=_use_amp(model, dtype)):
                loss = model(input_ids=ids, attention_mask=att, labels=lab).loss / accum
            if not torch.isfinite(loss):
                raise RuntimeError("loss is NaN/inf. Try --dtype fp32 or a lower --lr.")
            scaler.scale(loss).backward()
            run.append(loss.item() * accum)
            if (k + 1) % accum == 0 or k + 1 == per_epoch:
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                scaler.step(opt); scaler.update(); opt.zero_grad(set_to_none=True); sched.step()
                step += 1
                if step % eval_every == 0 or step == total:
                    log["curve"].append({"adapter": adapter, "step": step, "epoch": round(step / total * cfg["epochs"], 2),
                                         "train_loss": sum(run) / len(run),
                                         "val_loss": _val_loss(model, va, tok, dtype, cfg["micro_batch"])})
                    print(adapter, log["curve"][-1], flush=True)
                    run = []
    return step


# ---------------------------------------------------------------- generation
def generate(model, tok, texts, max_new, batch=24):
    """Greedy answers for chat texts. Returns (answers, seconds)."""
    import torch
    tok.padding_side = "left"
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    out = [None] * len(texts)
    t0 = time.time()
    model.eval()
    with torch.no_grad():
        for s in range(0, len(order), batch):
            idx = order[s:s + batch]
            enc = tok([texts[i] for i in idx], return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
            gen = model.generate(**enc, max_new_tokens=max_new, do_sample=False, pad_token_id=tok.pad_token_id,
                                 eos_token_id=stop_ids(tok))
            for j, i in enumerate(idx):
                out[i] = tok.decode(gen[j, enc["input_ids"].shape[1]:], skip_special_tokens=True)
    tok.padding_side = "right"
    return out, time.time() - t0


def answer(model, tok, kind, mode, items, shots_by_topic=None, batch=24):
    """items: [(row, topic)] with topic = the situation to use (None for one_model).
    Groups by situation when there is one adapter per situation. Returns {scenario_id: (text, ms)}."""
    groups = {}
    for r, t in items:
        groups.setdefault(t if mode == "topic" else "_all", []).append((r, t))
    res = {}
    for g, its in groups.items():
        if mode == "topic":
            model.set_adapter(g)
        texts = [chat(tok, prompt(kind, r["story"], t), (shots_by_topic or {}).get(t, ())) for r, t in its]
        outs, sec = generate(model, tok, texts, MAX_NEW[kind], batch)
        for (r, _), o in zip(its, outs):
            res[r["scenario_id"]] = (o, 1000 * sec / len(its))
    return res


def predict(model, tok, kind, mode, rows, router, shots_by_topic=None, batch=24):
    """Prediction rows in the format of magiali.evaluate."""
    if kind == "one_model":
        got = answer(model, tok, kind, mode, [(r, None) for r in rows], batch=batch)
        preds = []
        for r in rows:
            text, ms = got[r["scenario_id"]]
            p = parse(kind, text)
            preds.append({"scenario_id": r["scenario_id"], "issue_type": p["issue_type"], "verdict": p["verdict"],
                          "missing_facts": p["missing_facts"], "parse_ok": p["parse_ok"], "latency_ms": round(ms, 1),
                          "raw": text})
        return preds
    routed = {r["scenario_id"]: router[r["scenario_id"]] for r in rows}
    todo = [(r, routed[r["scenario_id"]]["issue_type"]) for r in rows if routed[r["scenario_id"]]["issue_type"] in DEEP_CLASSES]
    # stage 2 with the true situation, only where the router was wrong (elsewhere it is the same answer)
    gold_todo = [(r, r["issue_type"]) for r in rows
                 if r["issue_type"] in DEEP_CLASSES and routed[r["scenario_id"]]["issue_type"] != r["issue_type"]]
    got = answer(model, tok, kind, mode, todo, shots_by_topic, batch)
    got_gold = answer(model, tok, kind, mode, gold_todo, shots_by_topic, batch) if gold_todo else {}
    field = "facts" if kind == "extractor" else "verdict"
    preds = []
    for r in rows:
        sid, issue = r["scenario_id"], routed[r["scenario_id"]]["issue_type"]
        row = {"scenario_id": sid, "issue_type": issue, "router_confidence": routed[sid].get("confidence"),
               "latency_ms": routed[sid].get("latency_ms", 0.0)}
        if sid in got:
            text, ms = got[sid]
            p = parse(kind, text, issue)
            row[field] = p[field]
            if kind == "decider":
                row["missing_facts"] = p["missing_facts"]
            row["parse_ok"], row["raw"] = p["parse_ok"], text
            row["latency_ms"] = round(row["latency_ms"] + ms, 1)
        else:
            row["verdict"] = REFER
        if r["issue_type"] in DEEP_CLASSES:
            if sid in got_gold:
                row[f"{field}_gold_topic"] = parse(kind, got_gold[sid][0], r["issue_type"])[field]
            elif sid in got:
                row[f"{field}_gold_topic"] = row[field]
        preds.append(row)
    return preds


def load_router(prefix):
    """{scenario_id: router row} for val and test, from results/router/<tag>_{val,test}.jsonl."""
    out = {}
    for split in ("val", "test"):
        p = Path(f"{prefix}_{split}.jsonl")
        with open(p, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                out[r["scenario_id"]] = r
    return out


def few_shots(kind, train, k, seed):
    """k training examples per situation, as (prompt, answer) pairs."""
    rng = random.Random(seed)
    out = {}
    for t in DEEP_CLASSES:
        rows = [r for r in train if r["issue_type"] == t and "-V" not in r["scenario_id"]]
        out[t] = [(prompt(kind, r["story"], t), target(kind, r)) for r in rng.sample(rows, min(k, len(rows)))]
    return out


# ---------------------------------------------------------------- one run
def run(system, seed=1, router_prefix="results/router/router__s1", with_variants=True, out="results",
        base=BASE, dtype="auto", val_only=False, shots=0, save=True, batch_gen=24, limit=None,
        train_frac=1.0, **hp):
    import torch
    cfg = {**DEFAULTS, **{k: v for k, v in hp.items() if v is not None}}
    kind, mode = SYSTEMS[system]
    name = run_name(system, seed, with_variants, cfg["lr"], cfg["rank"], shots, train_frac)
    out = Path(out)
    set_seed(seed)
    model, tok, dtype = load_base(base, dtype)
    tr = train_rows(with_variants)
    sets = eval_sets()
    if train_frac < 1:  # tuning runs: a fixed part of train, the same part for every setting
        tr = random.Random(0).sample(tr, int(train_frac * len(tr)))
    if limit:  # quick check of the whole path, not a real run
        rng = random.Random(seed)
        tr = rng.sample(tr, min(limit, len(tr)))
        sets = {k: rng.sample(v, min(limit // 2, len(v))) for k, v in sets.items()}
        name = "check_" + name
    log = {"name": name, "system": system, "kind": kind, "mode": mode, "base": base, "seed": seed,
           "with_variants": with_variants, "router": router_prefix, "dtype": dtype, "train_n": None, **cfg,
           "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"}
    t0 = time.time()
    if mode != "none":
        from peft import LoraConfig, get_peft_model
        lc = lambda: LoraConfig(r=cfg["rank"], lora_alpha=2 * cfg["rank"], lora_dropout=cfg["dropout"], task_type="CAUSAL_LM",
                                target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()
        model.config.use_cache = False
        val_ex_all = examples(kind, sets["val"])
        if mode == "shared":
            model = get_peft_model(model, lc(), adapter_name="shared")
            ex = examples(kind, tr)
            log["train_n"] = len(ex)
            rng = random.Random(seed)
            train_adapter(model, tok, dtype, ex, rng.sample(val_ex_all, min(200, len(val_ex_all))), cfg, seed, "shared", log)
        else:
            log["train_n"] = {}
            topics = list(DEEP_CLASSES)
            model = get_peft_model(model, lc(), adapter_name=topics[0])
            for t in topics:
                if t != topics[0]:
                    model.add_adapter(t, lc())
                model.set_adapter(t)
                ex = examples(kind, tr, topic=t)
                vex = [e for e, r in zip(val_ex_all, [r for r in sets["val"] if r["issue_type"] in DEEP_CLASSES])
                       if r["issue_type"] == t][:40]
                log["train_n"][t] = len(ex)
                train_adapter(model, tok, dtype, ex, vex, cfg, seed, t, log)
        model.config.use_cache = True
        model.gradient_checkpointing_disable()
        if save:
            model.save_pretrained(Path("models") / name)
            tok.save_pretrained(Path("models") / name)
    log["train_seconds"] = round(time.time() - t0)
    shots_by_topic = few_shots(kind, tr, shots, seed) if mode == "none" and shots else None
    router = {} if kind == "one_model" else load_router(router_prefix)
    for split, rows in sets.items():
        if val_only and split == "test":
            continue
        t1 = time.time()
        preds = predict(model, tok, kind, mode, rows, router, shots_by_topic, batch_gen)
        log[f"predict_seconds_{split}"] = round(time.time() - t1)
        log[f"parse_fail_{split}"] = sum(1 for p in preds if p.get("parse_ok") is False)
        write_jsonl(out / ("predictions" if split == "test" else "predictions_val") / f"{name}.jsonl", preds)
        print(split, "done", log[f"predict_seconds_{split}"], "s", flush=True)
    log["total_seconds"] = round(time.time() - t0)
    (out / "logs").mkdir(parents=True, exist_ok=True)
    (out / "logs" / f"{name}.json").write_text(json.dumps(log, ensure_ascii=False, indent=1))
    return name


def pick_settings(metrics_val="results/metrics_val", system="extractor_shared", key="verdict_macro_f1"):
    """The tuning run with the best val score -> {"lr", "rank", "val": score, "runs": {...}}. Ties keep the default."""
    runs = {}
    for p in sorted(Path(metrics_val).glob(f"tune_{system}*.json")):
        m = json.loads(p.read_text())
        name = p.stem.split("__")[0]
        lr = re.search(r"_lr([0-9.e-]+)", name)
        rk = re.search(r"_r(\d+)", name)
        runs[p.stem] = {"lr": float(lr.group(1)) if lr else DEFAULTS["lr"], "rank": int(rk.group(1)) if rk else DEFAULTS["rank"],
                        key: m[key]}
    if not runs:
        return {"lr": DEFAULTS["lr"], "rank": DEFAULTS["rank"], "runs": {}, "note": "no tuning runs found: defaults"}
    best = max(runs.values(), key=lambda r: (round(r[key], 4), r["lr"] == DEFAULTS["lr"] and r["rank"] == DEFAULTS["rank"]))
    return {"lr": best["lr"], "rank": best["rank"], "chosen_by": f"val {key}", "runs": runs}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("system", choices=list(SYSTEMS))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--router", default="results/router/router__s1")
    ap.add_argument("--no-variants", action="store_true")
    ap.add_argument("--out", default="results")
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--dtype", default="auto", choices=["auto", "bf16", "fp16", "fp32"])
    ap.add_argument("--val-only", action="store_true", help="tuning runs: predict val only")
    ap.add_argument("--shots", type=int, default=0, help="untrained systems: examples per situation in the prompt")
    ap.add_argument("--lr", type=float)
    ap.add_argument("--rank", type=int)
    ap.add_argument("--epochs", type=int)
    ap.add_argument("--max-len", type=int, dest="max_len")
    ap.add_argument("--batch-gen", type=int, default=24)
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--train-frac", type=float, default=1.0, help="tuning: train on this part of train")
    ap.add_argument("--limit", type=int, help="quick check: train on N stories, predict N/2")
    a = ap.parse_args()
    run(a.system, a.seed, a.router, not a.no_variants, a.out, a.base, a.dtype, a.val_only, a.shots, not a.no_save,
        a.batch_gen, a.limit, a.train_frac, lr=a.lr, rank=a.rank, epochs=a.epochs, max_len=a.max_len)


if __name__ == "__main__":
    main()
