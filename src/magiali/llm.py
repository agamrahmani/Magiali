"""Minimal LLM client (REST only, no SDK needed).

Providers: gemini | openai | anthropic. Keys come from environment variables
GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY (put them in a local .env,
which is git-ignored). Never commit a key.
"""
from __future__ import annotations

import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request

DEFAULT_MODELS = {
    "gemini": "gemini-3.8-flash",  # check ai.google.dev/gemini-api/docs/models for current IDs
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-4-5",
    "openrouter": "google/gemini-2.5-flash-lite",  # any id from openrouter.ai/models
}
KEY_ENV = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY",
           "anthropic": "ANTHROPIC_API_KEY", "openrouter": "OPENROUTER_API_KEY"}


# Hard spending limit for paid Gemini calls, summed over every run (results/spend.json).
PRICES = {"gemini-3.8-flash": (0.75, 3.75)}  # USD per 1M tokens (input, output including thinking)
BUDGET = float(os.environ.get("MAGIALI_BUDGET", 19))
LEDGER = os.environ.get("MAGIALI_LEDGER", "results/spend.json")
_LOCK = threading.Lock()


class BudgetExceeded(SystemExit):
    """Not an Exception on purpose: no retry loop may swallow it."""


def spent():
    return json.load(open(LEDGER))["usd"] if os.path.exists(LEDGER) else 0.0


def _record(model, tin, tout):
    pin, pout = PRICES.get(model, (5, 25))  # unknown model: assume expensive
    with _LOCK:
        d = json.load(open(LEDGER)) if os.path.exists(LEDGER) else {"usd": 0.0, "calls": 0, "in": 0, "out": 0}
        d = {"usd": d["usd"] + (tin * pin + tout * pout) / 1e6, "calls": d["calls"] + 1, "in": d["in"] + tin, "out": d["out"] + tout}
        os.makedirs(os.path.dirname(LEDGER) or ".", exist_ok=True)
        with open(LEDGER + ".tmp", "w") as fh:
            json.dump(d, fh)
        os.replace(LEDGER + ".tmp", LEDGER)


def _check_budget():
    with _LOCK:
        if spent() >= BUDGET - 0.1:  # margin for calls already in flight
            raise BudgetExceeded(f"budget reached: {spent():.2f} of {BUDGET} USD. Stopped.")


def _load_dotenv(path=".env"):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k, v.strip().strip('"'))


def _ssl_context():
    try:  # macOS python.org builds often lack system CA certs
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


_CTX = _ssl_context()


def _post(url, headers, body, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        return json.loads(r.read())


class LLM:
    def __init__(self, provider="gemini", model=None, temperature=0.9, max_tokens=800):
        _load_dotenv()
        self.provider = provider
        self.model = model or DEFAULT_MODELS[provider]
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.usage = {"in": 0, "out": 0}
        env = KEY_ENV[provider]
        self.key = os.environ.get(env)
        if not self.key:
            raise SystemExit(f"Missing {env}. Put it in .env (git-ignored) or export it.")

    def __call__(self, prompt: str, json_mode=False, retries=5, system=None) -> str:
        for attempt in range(retries):
            try:
                return self._call(prompt, json_mode, system)
            except urllib.error.HTTPError as e:
                body = e.read()
                if e.code == 429 and b"PerDay" in body:
                    raise RuntimeError(f"{self.provider}: daily quota exhausted: {body[:200]!r}")
                if e.code in (429, 500, 502, 503) and attempt < retries - 1:
                    time.sleep(2 ** attempt * 3)
                    continue
                raise RuntimeError(f"{self.provider} HTTP {e.code}: {body[:300]!r}")
            except RuntimeError as e:
                if "truncated" in str(e) and attempt < retries - 1:
                    continue
                raise
        raise RuntimeError("unreachable")

    def _call(self, prompt, json_mode, system=None):
        if self.provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
            cfg = {"temperature": self.temperature, "maxOutputTokens": self.max_tokens}
            if json_mode:
                cfg["responseMimeType"] = "application/json"
            if "2.5" in self.model:
                cfg["thinkingConfig"] = {"thinkingBudget": 0}
            elif "gemini-3" in self.model:
                # Gemini 3 thinks by default; keep it low and leave room for the answer,
                # otherwise the story is cut off or contains English planning text.
                cfg["thinkingConfig"] = {"thinkingLevel": "low"}
                cfg["maxOutputTokens"] = max(self.max_tokens, 4096)
            body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": cfg}
            if system:
                body["systemInstruction"] = {"parts": [{"text": system}]}
            _check_budget()
            out = _post(url, {"x-goog-api-key": self.key}, body)
            u = out.get("usageMetadata") or {}
            _record(self.model, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0))
            self.usage["in"] += u.get("promptTokenCount", 0)
            self.usage["out"] += u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)
            cand = out["candidates"][0]
            if cand.get("finishReason") not in (None, "STOP"):
                raise RuntimeError(f"truncated output (finishReason={cand.get('finishReason')})")
            parts = [p["text"] for p in cand["content"]["parts"] if "text" in p and not p.get("thought")]
            return "".join(parts).strip()
        if self.provider in ("openai", "openrouter"):
            body = {"model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens,
                    "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            url = ("https://openrouter.ai/api/v1/chat/completions" if self.provider == "openrouter"
                   else "https://api.openai.com/v1/chat/completions")
            out = _post(url, {"Authorization": f"Bearer {self.key}"}, body)
            u = out.get("usage") or {}
            self.usage["in"] += u.get("prompt_tokens", 0)
            self.usage["out"] += u.get("completion_tokens", 0)
            return out["choices"][0]["message"]["content"].strip()
        if self.provider == "anthropic":
            body = {"model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens,
                    "messages": [{"role": "user", "content": prompt}], **({"system": system} if system else {})}
            out = _post("https://api.anthropic.com/v1/messages",
                        {"x-api-key": self.key, "anthropic-version": "2023-06-01"}, body)
            return out["content"][0]["text"].strip()
        raise ValueError(self.provider)


def parse_json(text: str):
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("{"):]
    s, e = t.find("{"), t.rfind("}")
    return json.loads(t[s:e + 1])


def openrouter_credits():
    """Remaining credits on the OpenRouter key (GET /api/v1/key)."""
    _load_dotenv()
    req = urllib.request.Request("https://openrouter.ai/api/v1/key",
                                 headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
    with urllib.request.urlopen(req, timeout=30, context=_CTX) as r:
        return json.loads(r.read())["data"]


if __name__ == "__main__":  # python -m magiali.llm  -> show OpenRouter credits
    print(json.dumps(openrouter_credits(), indent=2))
