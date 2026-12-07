# Magiali

**A Hebrew consumer-rights assistant: from a free-text story to a verdict under Israel's Consumer Protection Law.**

Course project, *LLMs and Agents*, Holon Institute of Technology (HIT).

**Team:** Agam Rahmani · Hila Paz Cagnart

## The problem

Consumers have clear, numeric rights (cancellation windows, fee caps, price rules), but they rarely know when those rights apply. A typical forum post never cites a law, and a single detail can flip the answer: website or store, day 14 or day 15, a standard product or a made-to-order one.

## The task

- **Input:** a consumer story in free Hebrew, with no legal terms.
- **Output:** a structured JSON with the situation (one of 29 classes), the decisive facts, a verdict (*the business broke the law* · *you're entitled* · *no right* · *missing info*), the missing facts, and the legal basis (rule ID and exact section).

## Approach (planned)

We compare two fine-tuned approaches on the same data:

- **A: Direct verdict.** One fine-tuned model reads the story and returns everything, including the verdict.
- **B: Extract + rules.** A classifier routes the story, a fine-tuned model extracts the facts, and a rule engine written from the law decides.
- **C: Off-the-shelf reference.** A commercial LLM with no training.

Training data is generated synthetically, label-first: rule table → sampled scenario → computed label → LLM-written story → quality control. Evaluation uses a standard test set, a contrast set (pairs that differ in one fact), and a small set of real public questions.

## Status (interim, week 9)

- Week 5: proposal slides in `slides/week5-proposal/`.
- Week 9 (in progress): label-first data generation pipeline, rule engine with unit tests, quality control, group-aware splits, EDA and baselines.

## How the data is generated (label-first)

1. **Sample a scenario** (`src/magiali/sampler.py`): the facts of one of the 11 situations, with extra weight on legal boundary values (day 14 vs 15, delay of 2h vs 2h10m), verdict-balanced per situation. In about a third of the cases one decisive fact is deleted on purpose, so the label is *missing info* and the deleted fact is the gold `missing_facts`.
2. **Compute the gold label** with the rule engine (`src/magiali/rules.py`, table in `docs/rules.md`). The LLM never decides the label.
3. **Write the story** with an LLM (`prompts/story_writer.txt`) from the facts plus a persona (age, channel, tone, noise, length).
4. **Quality control** (`src/magiali/qc.py`): length, label-leakage filter (legal terms, verdict words), near-duplicates, and an optional LLM judge that checks every fact is present and no deleted fact leaked.
5. **Split** (`src/magiali/split.py`): stories from the same fact set never cross train/val/test; contrast-set fact sets are removed from train.
6. **Contrast set**: pairs that differ in one fact and flip the verdict (Gardner et al., 2020).

## Output schema

```json
{
  "issue_type": "DISTANCE_CANCEL",
  "facts": {"days_since_receipt": 15, "price": 2400, "product_exception": "none", "business_response": "refused"},
  "verdict": "NOT_ENTITLED",
  "missing_facts": [],
  "legal_basis": {"rule_id": "DIST-14D", "section": "חוק הגנת הצרכן, ס' 14ג(ג)"},
  "remedy": "..."
}
```

## Reproduce

```bash
pip install -r requirements.txt
cp .env.example .env          # add GEMINI_API_KEY or OPENROUTER_API_KEY (never commit it)
python -m magiali.cost --in-price 0.10 --out-price 0.40   # estimate cost first (USD per 1M tokens)
python -m magiali.llm         # remaining OpenRouter credits
python -m pytest -q           # rule-engine unit tests
LIMIT=60 ./run_pipeline.sh    # small batch first, read the stories, then run without LIMIT
```

## Repository structure

```
slides/        proposal (week 5) and interim (week 9) decks, PPTX + PDF
src/magiali/   schema, rules, sampler, render, generate, llm, qc, split, eda, evaluate, baselines
prompts/       story writer, fact judge, zero-shot classifier prompts
docs/rules.md  rule table with sections and verification status
data/          raw (scenarios, stories) and processed (train/val/test/contrast)
results/       metrics JSON, predictions, QC and EDA reports
visuals/       EDA and result figures
tests/         rule-engine boundary tests
```

**Disclaimer:** an academic project, not legal advice.
