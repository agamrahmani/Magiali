#!/usr/bin/env bash
# Full interim pipeline. Needs GEMINI_API_KEY in .env (see .env.example).
# Generate in small batches first (guide: inspect before scaling): LIMIT=60 ./run_pipeline.sh
set -euo pipefail
export PYTHONPATH=src
PROVIDER=${PROVIDER:-gemini}
LIMIT=${LIMIT:-0}
python -m magiali.generate sample   --out data/raw/scenarios.jsonl
python -m magiali.generate contrast --scenarios data/raw/scenarios.jsonl --out data/raw/contrast_scenarios.jsonl --n 100
python -m magiali.generate write --scenarios data/raw/scenarios.jsonl --out data/raw/stories.jsonl --provider "$PROVIDER" --limit "$LIMIT"
python -m magiali.generate write --scenarios data/raw/contrast_scenarios.jsonl --out data/raw/contrast_stories.jsonl --provider "$PROVIDER" --limit "$LIMIT"
python -m magiali.qc --inp data/raw/stories.jsonl --out data/processed/clean.jsonl ${JUDGE:+--judge $JUDGE}
python -m magiali.qc --inp data/raw/contrast_stories.jsonl --out data/processed/contrast.jsonl --dup-thr 0.95
python -m magiali.split --inp data/processed/clean.jsonl --contrast data/processed/contrast.jsonl
python -m magiali.eda
python -m magiali.baselines --models majority,keywords,tfidf
