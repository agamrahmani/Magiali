"""Minimal LLM client (REST only, no SDK needed).

Providers: gemini | openai | anthropic. Keys come from environment variables
GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY (put them in a local .env,
which is git-ignored). Never commit a key.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_MODELS = {
    "gemini": "gemini-3.8-flash",  # check ai.google.dev/gemini-api/docs/models for current IDs
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-4-5",
}


def _load_dotenv(path=".env"):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k, v.strip().strip('"'))


def _post(url, headers, body, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


class LLM:
    def __init__(self, provider="gemini", model=None, temperature=0.9, max_tokens=800):
        _load_dotenv()
        self.provider = provider
        self.model = model or DEFAULT_MODELS[provider]
        self.temperature = temperature
        self.max_tokens = max_tokens
        env = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}[provider]
        self.key = os.environ.get(env)
        if not self.key:
            raise SystemExit(f"Missing {env}. Put it in .env (git-ignored) or export it.")

    def __call__(self, prompt: str, json_mode=False, retries=5) -> str:
        for attempt in range(retries):
            try:
                return self._call(prompt, json_mode)
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503) and attempt < retries - 1:
                    time.sleep(2 ** attempt * 3)
                    continue
                raise RuntimeError(f"{self.provider} HTTP {e.code}: {e.read()[:300]!r}")
        raise RuntimeError("unreachable")

    def _call(self, prompt, json_mode):
        if self.provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
            cfg = {"temperature": self.temperature, "maxOutputTokens": self.max_tokens}
            if json_mode:
                cfg["responseMimeType"] = "application/json"
            if "2.5" in self.model:
                cfg["thinkingConfig"] = {"thinkingBudget": 0}
            out = _post(url, {"x-goog-api-key": self.key},
                        {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": cfg})
            return out["candidates"][0]["content"]["parts"][0]["text"].strip()
        if self.provider == "openai":
            body = {"model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens,
                    "messages": [{"role": "user", "content": prompt}]}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            out = _post("https://api.openai.com/v1/chat/completions", {"Authorization": f"Bearer {self.key}"}, body)
            return out["choices"][0]["message"]["content"].strip()
        if self.provider == "anthropic":
            body = {"model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens,
                    "messages": [{"role": "user", "content": prompt}]}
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
