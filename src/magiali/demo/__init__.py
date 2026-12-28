"""Live chat demo: a consumer writes in free Hebrew, Magiali answers or asks one short question.

Flow per message: topic (router) -> facts (extractor) -> rules.decide -> answer or clarifying question.
The router and the extractor sit behind the `Understander` interface (backends.py), so the
interim off-the-shelf model can be swapped for the trained models without touching the dialog.
"""
