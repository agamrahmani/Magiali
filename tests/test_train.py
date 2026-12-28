"""Training code: formats always; a tiny end-to-end run on CPU when torch/transformers/peft are installed."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from magiali.schema import DEEP_CLASSES, FACTS
from magiali.train import data as D

ROOT = Path(__file__).resolve().parents[1]


def test_targets_round_trip_through_parse():
    rows = D.load("train")[:400]
    for r in rows:
        for kind in D.KINDS:
            if kind != "one_model" and r["issue_type"] not in DEEP_CLASSES:
                continue
            issue = r["issue_type"]
            p = D.parse(kind, D.target(kind, r), issue)
            if kind == "extractor":
                assert p["facts"] == {k: r["facts"].get(k) for k in FACTS[issue]}
            else:
                assert p["verdict"] == (r["label"]["verdict"] if issue in DEEP_CLASSES else "REFER")
            if kind == "one_model":
                assert p["issue_type"] == issue


def test_parse_is_forgiving():
    assert D.parse("decider", 'בטח: {"verdict": "ENTITLED", "missing_facts": []} סוף')["verdict"] == "ENTITLED"
    assert D.parse("decider", "לא יודע")["verdict"] == "INVALID"
    f = D.parse("extractor", '{"accepts_cards": "true", "minimum_amount": "40.0", "bogus": 1}', "CARD_MINIMUM")["facts"]
    assert f == {"accepts_cards": True, "minimum_amount": 40, "purchase_amount": None}
    f = D.parse("extractor", '{"product_category": "shoes"}', "STORE_CANCEL")["facts"]
    assert f["product_category"] is None


def test_prompts_name_every_fact_and_no_label():
    r = next(r for r in D.load("train") if r["issue_type"] == "DISTANCE_CANCEL")
    p = D.prompt("extractor", r["story"], r["issue_type"])
    assert all(k in p for k in FACTS["DISTANCE_CANCEL"])
    assert r["label"]["verdict"] not in p


def test_variants_switch():
    assert len(D.train_rows(False)) == len(D.load("train"))
    assert len(D.train_rows(True)) == len(D.load("train")) + len(D.load("train_variants"))
    ids = {r["scenario_id"] for r in D.eval_sets()["test"]}
    assert len(ids) == len(D.load("test")) + len(D.load("contrast")) + len(D.load("test_variants"))


def test_examples_deep_only_for_stage_two():
    tr = D.load("train")
    assert len(D.examples("decider", tr)) == sum(r["issue_type"] in DEEP_CLASSES for r in tr)
    assert len(D.examples("one_model", tr)) == len(tr)
    assert {json.loads(e["target"]) and True for e in D.examples("extractor", tr, topic="CARD_MINIMUM")} == {True}


# ---------------------------------------------------------------- tiny end-to-end run


def _tiny_models(tmp, rows):
    from tokenizers import Tokenizer, models, pre_tokenizers, trainers
    from transformers import (BertConfig, BertModel, PreTrainedTokenizerFast, Qwen3Config, Qwen3ForCausalLM)
    texts = [r["story"] for r in rows] + [D.prompt("extractor", rows[0]["story"], "CARD_MINIMUM")]
    tk = Tokenizer(models.BPE(unk_token="[UNK]"))
    tk.pre_tokenizer = pre_tokenizers.ByteLevel()
    tk.train_from_iterator(texts, trainers.BpeTrainer(vocab_size=3000, special_tokens=["[PAD]", "[UNK]", "<eos>", "[CLS]", "[SEP]"],
                                                     initial_alphabet=pre_tokenizers.ByteLevel.alphabet()))
    from tokenizers import decoders
    tk.decoder = decoders.ByteLevel()
    lm_tok = PreTrainedTokenizerFast(tokenizer_object=tk, pad_token="[PAD]", eos_token="<eos>", unk_token="[UNK]")
    lm_tok.chat_template = ("{% for m in messages %}<{{ m['role'] }}>{{ m['content'] }}{% if m['role']=='assistant' %}<eos>{% endif %}"
                            "{% endfor %}{% if add_generation_prompt %}<assistant>{% endif %}")
    cfg = Qwen3Config(vocab_size=len(lm_tok), hidden_size=32, intermediate_size=64, num_hidden_layers=2, num_attention_heads=2,
                      num_key_value_heads=1, head_dim=16, max_position_embeddings=4096, eos_token_id=lm_tok.eos_token_id,
                      pad_token_id=lm_tok.pad_token_id)
    Qwen3ForCausalLM(cfg).save_pretrained(tmp / "lm"); lm_tok.save_pretrained(tmp / "lm")
    bt = PreTrainedTokenizerFast(tokenizer_object=tk, pad_token="[PAD]", unk_token="[UNK]", cls_token="[CLS]", sep_token="[SEP]")
    bc = BertConfig(vocab_size=len(bt), hidden_size=32, num_hidden_layers=1, num_attention_heads=2, intermediate_size=64,
                    pad_token_id=bt.pad_token_id)
    BertModel(bc).save_pretrained(tmp / "bert"); bt.save_pretrained(tmp / "bert")


def test_tiny_end_to_end(tmp_path):
    for lib in ("torch", "transformers", "peft", "tokenizers"):  # the training libraries (requirements-train.txt)
        pytest.importorskip(lib)
    data = tmp_path / "data"
    data.mkdir()
    import random
    rng = random.Random(0)
    for name, n in [("train", 120), ("train_variants", 20), ("val", 40), ("val_variants", 10), ("test", 40),
                    ("contrast", 10), ("test_variants", 10)]:
        rows = D.load(name)
        rows = rng.sample(rows, min(n, len(rows)))
        (data / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    _tiny_models(tmp_path, D.load("train")[:300])
    env = {**os.environ, "MAGIALI_DATA": str(data), "PYTHONPATH": str(ROOT / "src")}
    out = tmp_path / "results"

    def run(*a):
        r = subprocess.run([sys.executable, "-m", *a], cwd=tmp_path, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]
    run("magiali.train.router", "baseline", "--out", str(out), "--model", str(tmp_path / "bert"))
    run("magiali.train.router", "router", "--out", str(out), "--model", str(tmp_path / "bert"), "--epochs", "1")
    router = str(out / "router" / "router__s1")
    for system, extra in [("extractor_shared", []), ("decider_topic", []), ("one_model", []), ("untrained_extractor", ["--shots", "1"]), ("decider_shared", ["--limit", "40", "--no-save"])]:
        run("magiali.train.lm", system, "--out", str(out), "--base", str(tmp_path / "lm"), "--router", router,
            "--epochs", "1", "--max-len", "2048", "--batch-gen", "8", *extra)
    preds = out / "predictions"
    names = sorted(p.stem for p in preds.glob("*.jsonl"))
    assert names == ["baseline_frozen_lr__s1", "check_decider_shared__s1", "decider_topic__s1", "extractor_shared__s1",
                     "one_model__s1", "untrained_extractor_1shot__s1"]
    n_test = sum(len(D.read_jsonl(data / f"{s}.jsonl")) for s in ("test", "contrast", "test_variants"))
    for p in preds.glob("*.jsonl"):
        if p.stem.startswith("check_"):
            continue
        rows = D.read_jsonl(p)
        assert len(rows) == n_test
        assert all("issue_type" in r and ("verdict" in r or "facts" in r) for r in rows)
    log = json.loads((out / "logs" / "extractor_shared__s1.json").read_text())
    assert log["curve"] and "val_loss" in log["curve"][-1]
    assert (tmp_path / "models" / "decider_topic__s1").exists()

    from magiali.train.infer import LM, Router
    r = Router(tmp_path / "models" / "router__s1")
    issue, conf = r("קניתי מעיל באתר והוא הגיע קטן")
    assert 0 <= conf <= 1
    lm = LM(tmp_path / "models" / "extractor_shared__s1", base=str(tmp_path / "lm"))
    assert set(lm.facts("קניתי באתר", "DISTANCE_CANCEL")) == set(FACTS["DISTANCE_CANCEL"])
    lm = LM(tmp_path / "models" / "decider_topic__s1", base=str(tmp_path / "lm"))
    assert "verdict" in lm.verdict("קניתי באתר", "CARD_MINIMUM")


def test_pick_settings(tmp_path):
    from magiali.train.lm import pick_settings, run_name
    for (lr, rk), f1 in {(2e-4, 16): 0.80, (1e-4, 16): 0.82, (4e-4, 16): 0.70, (2e-4, 8): 0.82}.items():
        n = run_name("extractor_shared", 1, lr=lr, rank=rk, train_frac=0.5)
        (tmp_path / f"{n}.json").write_text(json.dumps({"verdict_macro_f1": f1}))
    best = pick_settings(tmp_path)
    assert (best["lr"], best["rank"]) in {(1e-4, 16), (2e-4, 8)} and len(best["runs"]) == 4
    assert pick_settings(tmp_path / "none")["lr"] == 2e-4


def test_missing_facts_string_is_not_split():
    assert D.parse("decider", '{"verdict": "ENTITLED", "missing_facts": "לא צוין"}')["missing_facts"] == []
