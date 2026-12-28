"""Training code for the Magiali models (run in Kaggle or Colab, see notebooks/).

  data.py    loading the splits, the prompts and the answer formats (no GPU needed)
  router.py  DictaBERT: frozen-embedding + logistic-regression baseline, fine-tuned router
  lm.py      DictaLM 3.0 1.7B + LoRA: the five decision systems and the untrained model
  jobs.py    runs a list of jobs, one per free GPU
"""
