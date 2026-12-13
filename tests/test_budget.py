import pytest

from magiali import llm


def test_spending_stops_at_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "LEDGER", str(tmp_path / "spend.json"))
    monkeypatch.setattr(llm, "BUDGET", 1.0)
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    calls = []

    def fake(url, headers, body, timeout=120):
        calls.append(1)
        return {"usageMetadata": {"promptTokenCount": 100_000, "candidatesTokenCount": 50_000, "thoughtsTokenCount": 50_000},
                "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "x"}]}}]}

    monkeypatch.setattr(llm, "_post", fake)
    m = llm.LLM("gemini", "gemini-3.8-flash")
    with pytest.raises(llm.BudgetExceeded):
        for _ in range(10):
            m("hi")
    assert len(calls) == 2 and abs(llm.spent() - 0.9) < 1e-9
