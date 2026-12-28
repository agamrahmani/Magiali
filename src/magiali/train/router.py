"""DictaBERT models (deck 1201 / 1324).

  baseline  frozen DictaBERT, mean of the last layer -> logistic regression.
            One LR for the situation (29 classes), one for the verdict (12 deep situations).
            This is the "pretrained model with minimal modification" baseline of deck 1023.
  router    DictaBERT fine-tuned to pick the situation (29 classes). Every decision system uses it.

  python -m magiali.train.router baseline --out results
  python -m magiali.train.router router --seed 1 --out results [--no-variants]

Writes
  results/predictions/baseline_frozen_lr__s1.jsonl (+ results/predictions_val/...)   for magiali.evaluate
  results/router/router__s<seed>_{val,test}.jsonl   {scenario_id, issue_type, confidence, top3}
  results/router/router__s<seed>.json               accuracy, macro-F1, time, train loss per epoch
  models/router__s<seed>/                           the fine-tuned model (for the demo)
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import numpy as np

from ..schema import ALL_CLASSES, DEEP_CLASSES, REFER
from .data import eval_sets, train_rows

BERT = "dicta-il/dictabert"
LABELS = list(ALL_CLASSES)


def _torch():
    import torch
    return torch


def set_seed(seed):
    torch = _torch()
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed); torch.cuda.manual_seed_all(seed)


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _device():
    torch = _torch()
    return "cuda" if torch.cuda.is_available() else "cpu"


# ---------------------------------------------------------------- frozen baseline
def embed(texts, model_name=BERT, batch=32, max_len=256):
    torch = _torch()
    from transformers import AutoModel, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(model_name)
    model = AutoModel.from_pretrained(model_name).to(_device()).eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), batch):
            enc = tok(texts[i:i + batch], padding=True, truncation=True, max_length=max_len, return_tensors="pt").to(_device())
            h = model(**enc).last_hidden_state
            m = enc["attention_mask"].unsqueeze(-1).float()
            out.append(((h * m).sum(1) / m.sum(1)).float().cpu().numpy())
    return np.concatenate(out)


def baseline(out_dir, with_variants=True, model_name=BERT, seed=1):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    tr = train_rows(with_variants)
    sets = eval_sets()
    t0 = time.time()
    X = embed([r["story"] for r in tr], model_name)
    lr = lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.5, random_state=seed))
    issue_clf = lr().fit(X, [r["issue_type"] for r in tr])
    deep = [i for i, r in enumerate(tr) if r["issue_type"] in DEEP_CLASSES]
    verdict_clf = lr().fit(X[deep], [tr[i]["label"]["verdict"] for i in deep])
    train_s = time.time() - t0
    for split, rows in sets.items():
        t1 = time.time()
        E = embed([r["story"] for r in rows], model_name)
        pi, pv = issue_clf.predict(E), verdict_clf.predict(E)
        ms = 1000 * (time.time() - t1) / max(1, len(rows))
        preds = [{"scenario_id": r["scenario_id"], "issue_type": i, "verdict": v if i in DEEP_CLASSES else REFER,
                  "latency_ms": round(ms, 1)} for r, i, v in zip(rows, pi, pv)]
        sub = "predictions" if split == "test" else "predictions_val"
        name = f"baseline_frozen_lr{'' if with_variants else '_novar'}__s{seed}"
        write_jsonl(Path(out_dir) / sub / f"{name}.jsonl", preds)
    print(f"baseline done in {train_s:.0f}s")


# ---------------------------------------------------------------- fine-tuned router
def _scores(rows, pred):
    from sklearn.metrics import accuracy_score, f1_score
    g = [r["issue_type"] for r in rows]
    return {"n": len(rows), "acc": accuracy_score(g, pred), "macro_f1": f1_score(g, pred, average="macro", zero_division=0)}


def predict_router(model, tok, rows, batch=64, max_len=256):
    torch = _torch()
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(rows), batch):
            enc = tok([r["story"] for r in rows[i:i + batch]], padding=True, truncation=True, max_length=max_len,
                      return_tensors="pt").to(model.device)
            with torch.autocast("cuda", enabled=model.device.type == "cuda"):
                p = torch.softmax(model(**enc).logits.float(), -1).cpu().numpy()
            for r, row in zip(rows[i:i + batch], p):
                top = np.argsort(-row)[:3]
                out.append({"scenario_id": r["scenario_id"], "issue_type": LABELS[top[0]],
                            "confidence": round(float(row[top[0]]), 4),
                            "top3": [[LABELS[j], round(float(row[j]), 4)] for j in top]})
    return out


def router(out_dir, seed=1, with_variants=True, epochs=4, lr=3e-5, batch=16, max_len=256, model_name=BERT,
           save_model=True):
    torch = _torch()
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup
    set_seed(seed)
    out_dir = Path(out_dir)
    tag = f"router{'' if with_variants else '_novar'}__s{seed}"
    tr = train_rows(with_variants)
    sets = eval_sets()
    tok = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_name, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)),
        label2id={l: i for i, l in enumerate(LABELS)}).to(_device())
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    steps = epochs * ((len(tr) + batch - 1) // batch)
    sched = get_linear_schedule_with_warmup(opt, int(0.06 * steps), steps)
    scaler = torch.amp.GradScaler("cuda", enabled=_device() == "cuda")
    y = {l: i for i, l in enumerate(LABELS)}
    log, best, best_state = [], -1, None
    t0 = time.time()
    for ep in range(epochs):
        model.train()
        idx = list(range(len(tr)))
        random.shuffle(idx)
        tot = 0.0
        for i in range(0, len(idx), batch):
            b = [tr[j] for j in idx[i:i + batch]]
            enc = tok([r["story"] for r in b], padding=True, truncation=True, max_length=max_len, return_tensors="pt").to(model.device)
            labels = torch.tensor([y[r["issue_type"]] for r in b], device=model.device)
            with torch.autocast("cuda", enabled=model.device.type == "cuda"):
                loss = model(**enc, labels=labels).loss
            opt.zero_grad()
            scaler.scale(loss).backward()
            scaler.step(opt); scaler.update(); sched.step()
            tot += loss.item() * len(b)
        val = predict_router(model, tok, sets["val"])
        s = _scores(sets["val"], [p["issue_type"] for p in val])
        log.append({"epoch": ep + 1, "train_loss": tot / len(tr), "val_acc": s["acc"], "val_macro_f1": s["macro_f1"]})
        print(log[-1])
        if s["macro_f1"] > best:
            best = s["macro_f1"]
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    train_s = time.time() - t0
    model.load_state_dict(best_state)
    report = {"model": model_name, "seed": seed, "with_variants": with_variants, "epochs": epochs, "lr": lr,
              "batch": batch, "train_n": len(tr), "train_seconds": round(train_s), "log": log}
    for split, rows in sets.items():
        t1 = time.time()
        preds = predict_router(model, tok, rows)
        report[f"latency_ms_{split}"] = round(1000 * (time.time() - t1) / max(1, len(rows)), 2)
        write_jsonl(out_dir / "router" / f"{tag}_{split}.jsonl", preds)
        by = {}
        for r, p in zip(rows, preds):
            part = "variants" if "-V" in r["scenario_id"] else ("contrast" if "contrast_pair" in r else "main")
            by.setdefault(part, ([], []))
            by[part][0].append(r); by[part][1].append(p["issue_type"])
        report[split] = {part: _scores(rs, ps) for part, (rs, ps) in by.items()}
    (out_dir / "router").mkdir(parents=True, exist_ok=True)
    (out_dir / "router" / f"{tag}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({k: report[k] for k in ("val", "test")}, indent=1))
    if save_model:
        p = Path("models") / tag
        model.save_pretrained(p); tok.save_pretrained(p)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["baseline", "router"])
    ap.add_argument("--out", default="results")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--no-variants", action="store_true")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--model", default=BERT)
    a = ap.parse_args()
    if a.what == "baseline":
        baseline(a.out, not a.no_variants, a.model, a.seed)
    else:
        router(a.out, a.seed, not a.no_variants, a.epochs, model_name=a.model)


if __name__ == "__main__":
    main()
