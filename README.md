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
- Week 9: label-first data generation pipeline, rule engine with unit tests, quality control, group-aware splits, EDA and baselines.

### Dataset

| Part | Stories | Use |
|---|---|---|
| train | 3,059 | training |
| val | 550 | tuning |
| test | 518 | final evaluation |
| contrast | 196 (98 pairs) | pairs that differ in one fact and flip the verdict |

The stories are synthetic, written by Gemini 3.8 Flash and checked by automatic filters and an LLM judge. Claude (an AI model) read 200 random stories against their labels and found no wrong label and a few awkward sentences. 6 of 4,476 stories were removed. To browse them, download and open `results/all_stories.html` (Hebrew).

### Baselines (test set, week 9)

Measured on the week-9 split, before the fact-level split of Dec 21. They are not language models and will be replaced by a language-model baseline.

| Model | Situation accuracy | Verdict macro-F1 | End-to-end accuracy | Contrast pairs fully correct |
|---|---|---|---|---|
| Majority class | 0.069 | 0.117 | 0.023 | 0.000 |
| Keywords | 0.546 | 0.220 | 0.197 | 0.092 |
| TF-IDF | 0.998 | 0.768 | 0.805 | 0.429 |

Situations are easy to tell apart by their vocabulary. The contrast pairs show the gap: a word-based model gets both stories right in only 43% of the pairs.

## How the data is generated (label-first)

1. **Sample a scenario** (`src/magiali/sampler.py`): the facts of one of the 12 situations, with extra weight on legal boundary values (day 14 vs 15, delay of 2h vs 2h10m), verdict-balanced per situation. In about a quarter of these cases one decisive fact is deleted on purpose, so the label is *missing info* and the deleted fact is the gold `missing_facts`.
2. **Compute the gold label** with the rule engine (`src/magiali/rules.py`, table in `docs/rules.md`). The LLM never decides the label.
3. **Write the story** with an LLM (`prompts/story_system.txt` for the fixed rules, `prompts/story_user.txt` for each story) from the facts plus a persona (age, channel, tone, noise, length).
4. **Quality control** (`src/magiali/qc.py`): length, label-leakage filter (legal terms, verdict words), near-duplicates, and an LLM judge (`prompts/fact_judge.txt`) that checks every fact is present and no deleted fact leaked.
5. **Split** (`src/magiali/split.py`): for situations with a verdict, all stories written from the same facts stay on one side of train/val/test, whatever the product or persona, so a test story is a case the model has not seen. Exception: 12 situation-verdict cells have fewer than 10 possible fact sets (for example three yes/no facts), so every fact set must also appear in training; there, stories with the same facts and the same product stay together. As a result, 126 of the 433 test stories with a verdict share their facts with a training story, all from those small cells (before Dec 21: 264 of 437). Referral and out-of-scope classes have a constant verdict and are split story by story. Training stories that share facts with the contrast set are removed (6 of 196 contrast stories still share facts, all in small cells).
6. **Contrast set**: pairs that differ in one fact and flip the verdict (Gardner et al., 2020).
7. **Human-style variants** (`src/magiali/variants.py`, `prompts/variant_system.txt`): real users of a chat type one-line messages with spelling mistakes, keyboard slips and no punctuation, while the stories above are written in clean Hebrew. About a third of the training stories, 150 validation stories and 150 test stories are rewritten in such styles (very short, short with typos, typos, fast chat, voice transcript), with the same facts and therefore the same label. Keyboard slips are added by code (never inside numbers). A variant stays on the same side of the split as its source story. After quality control 1,392 of 1,470 variants were kept: 971 train, 142 validation, 279 test (`data/processed/*_variants.jsonl`; the original files are unchanged). The test variants (150 stories x 2 styles, before quality control) are a robustness set: `python -m magiali.variants consistency` reports how often a model gives the same answer to a story and to its messy version.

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
python -m pytest -q           # unit tests
LIMIT=60 ./run_pipeline.sh    # small batch first, read the stories
JUDGE=gemini ./run_pipeline.sh   # full run; Gemini spending stops at MAGIALI_BUDGET (USD, default 19)
```

## Repository structure

```
slides/        week-5 proposal and week-9 interim decks, PPTX + PDF
src/magiali/   schema, rules, sampler, render, generate, llm, qc, split, eda, evaluate, baselines
prompts/       story writer, fact judge, zero-shot classifier prompts
docs/rules.md  rule table with sections and verification status
data/          raw (scenarios, stories) and processed (train/val/test/contrast)
results/       metrics JSON, predictions, QC and EDA reports
visuals/       EDA and result figures
tests/         rules, sampler, split, leakage and budget tests
```

**Disclaimer:** an academic project, not legal advice.
