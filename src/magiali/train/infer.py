"""Load the trained models for one story at a time (the demo).

  from magiali.train.infer import Router, LM
  router = Router("models/router__s1")
  issue, conf = router("קניתי מעיל ...")
  ext = LM("models/extractor_shared__s1")          # kind and adapters read from the folder
  facts = ext.facts(story, issue)                  # {fact: value or None}
  verdict = LM("models/decider_shared__s1").verdict(story, issue)

The prompt and answer format are those of magiali.train.data (prompt / parse), the same as in training.
"""
from __future__ import annotations

import json
from pathlib import Path

from .data import parse, prompt
from .lm import BASE, MAX_NEW, chat, generate


def _device():
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class Router:
    def __init__(self, path):
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(path).to(_device()).eval()

    def __call__(self, text):
        import torch
        enc = self.tok(text, truncation=True, max_length=256, return_tensors="pt").to(self.model.device)
        with torch.no_grad():
            p = torch.softmax(self.model(**enc).logits[0].float(), -1)
        i = int(p.argmax())
        return self.model.config.id2label[i], float(p[i])


class LM:
    """A trained DictaLM system folder (models/<name>/), shared or one adapter per situation."""

    def __init__(self, path, base=None):
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
        path = Path(path)
        name = path.name.split("__")[0]
        self.kind = next(k for k in ("one_model", "decider", "extractor") if name.startswith(k))
        self.per_topic = name.startswith(("decider_topic", "extractor_topic"))
        subs = sorted(p.parent for p in path.glob("*/adapter_config.json"))
        if (path / "adapter_config.json").exists():
            subs = [path] + subs
        cfg = json.loads((subs[0] / "adapter_config.json").read_text())
        base = base or cfg.get("base_model_name_or_path") or BASE
        dev = _device()
        dtype = torch.float16 if dev in ("cuda", "mps") else torch.float32
        self.tok = AutoTokenizer.from_pretrained(path)
        m = AutoModelForCausalLM.from_pretrained(base, torch_dtype=dtype).to(dev)
        names = ["default" if p == path else p.name for p in subs]
        self.model = PeftModel.from_pretrained(m, subs[0], adapter_name=names[0])
        for p, n in zip(subs[1:], names[1:]):
            self.model.load_adapter(p, adapter_name=n)
        self.model.eval()

    def _ask(self, story, issue=None):
        if self.per_topic:
            self.model.set_adapter(issue)
        out, _ = generate(self.model, self.tok, [chat(self.tok, prompt(self.kind, story, issue))], MAX_NEW[self.kind], 1)
        return parse(self.kind, out[0], issue), out[0]

    def facts(self, story, issue):
        assert self.kind == "extractor"
        return self._ask(story, issue)[0]["facts"]

    def verdict(self, story, issue=None):
        p = self._ask(story, issue)[0]
        return p if self.kind == "one_model" else {"verdict": p["verdict"], "missing_facts": p["missing_facts"]}
