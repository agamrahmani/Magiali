"""Magiali chat demo (Gradio). Hebrew, right-to-left.

  python -m magiali.demo.app                       # off-the-shelf model, key from .env (default gemini)
  python -m magiali.demo.app --backend replay      # offline backup, recorded answers only
  python -m magiali.demo.app --backend trained --router models/router__s1 --extractor models/extractor_shared__s1
  python -m magiali.demo.app --share               # public link (e.g. when running in Colab/Kaggle)
"""
from __future__ import annotations

import argparse

import gradio as gr

from . import texts
from .backends import PromptedLLM, Replay, Trained
from .dialog import Session
from .record import example_messages

BURGUNDY, INK, BLUSH = "#7D2638", "#3B2329", "#F7EFF0"

CSS = f"""
.gradio-container {{direction: rtl; font-family: Arial, 'Segoe UI', sans-serif; background: #FFFDFD; max-width: 1100px !important; margin: auto;}}
#title h1 {{color: {INK}; margin-bottom: 0;}}
#title p {{color: {BURGUNDY}; margin-top: 4px;}}
#chat {{background: #fff; border: 1px solid #EAD9DC; border-radius: 14px;}}
#chat .message, #chat .bot, #chat .user {{direction: rtl; text-align: right; font-size: 16px;}}
#chat .user {{background: {BLUSH} !important; border-color: #EAD9DC !important;}}
#side {{background: {BLUSH}; border-radius: 14px; padding: 14px; direction: rtl; text-align: right;}}
#side * {{direction: rtl; text-align: right;}}
textarea {{direction: rtl; text-align: right; font-size: 16px !important;}}
button.primary {{background: {BURGUNDY} !important; border-color: {BURGUNDY} !important; color: #fff !important;}}
.pill {{display: inline-block; padding: 2px 12px; border-radius: 999px; font-weight: bold; font-size: 14px; margin-left: 6px;}}
.v-bad {{background: #F6D5DA; color: {BURGUNDY};}}
.v-good {{background: #DCEFE1; color: #24553A;}}
.v-no {{background: #ECE7E8; color: #4A3A3E;}}
.v-unk {{background: #FBEBD2; color: #7A4B12;}}
.v-ref {{background: #E3E6F3; color: #2E3A6B;}}
small {{color: #7A6A6E;}}
#examples button {{direction: rtl; text-align: right; white-space: normal;}}
"""

INTRO = "כותבים מה קרה, במילים שלך, כמו בווטסאפ. מגיע לי יגיד אם העסק עבר על החוק, ואם חסר פרט ישאל עליו שאלה אחת קצרה."


def build(backend, examples=None):
    examples = examples if examples is not None else example_messages()
    offline = getattr(backend, "name", "") == "replay"

    def new_state():
        return Session(backend)

    def on_send(msg, history, sess):
        msg = (msg or "").strip()
        if not msg:
            return gr.update(), history, sess, gr.update()
        if sess is None or (sess.done and sess.topic in (None, "OFF_TOPIC")):
            sess = new_state()
        try:
            r = sess.step(msg)
            text = r.text
            if offline and r.kind == "ask_topic":
                text += "\n\n<small>מצב גיבוי: אפשר לנסות רק את הדוגמאות שלמטה.</small>"
        except Exception as e:  # never crash on stage
            text = f"משהו השתבש אצלי ({type(e).__name__}). אפשר לנסות שוב?"
        history = (history or []) + [{"role": "user", "content": msg}, {"role": "assistant", "content": text}]
        return "", history, sess, texts.facts_table(sess.topic, sess.facts)

    def on_new():
        return [], new_state(), texts.facts_table(None, {}), ""

    with gr.Blocks(title="מגיע לי") as demo:
        gr.Markdown(f"# מגיע לי · Magiali\n{INTRO}", elem_id="title")
        sess = gr.State(None)
        with gr.Row():
            with gr.Column(scale=3):
                chat = gr.Chatbot(elem_id="chat", height=480, rtl=True, show_label=False, sanitize_html=False,
                                  placeholder="למשל: הזמנתי נעליים באתר ואני רוצה להחזיר, מותר?")
                with gr.Row():
                    box = gr.Textbox(placeholder="מה קרה?", show_label=False, scale=5, lines=1, max_lines=5, rtl=True, autofocus=True)
                    send = gr.Button("שליחה", variant="primary", scale=1)
                new = gr.Button("שאלה חדשה")
            with gr.Column(scale=2, elem_id="side"):
                gr.Markdown("### מה הבנתי")
                side = gr.Markdown(texts.facts_table(None, {}))
                gr.Markdown(f"<small>המערכת: נושא ← פרטים ← כללי החוק ← תשובה. מודל ההבנה: {backend.name}. "
                            "ההכרעה עצמה מגיעה תמיד מטבלת הכללים, לא מהמודל.</small>")
        if examples:
            with gr.Accordion("דוגמאות של פניות אמיתיות-בסגנון (עם שגיאות כתיב)", open=offline, elem_id="examples"):
                for ex in examples:
                    b = gr.Button(ex, size="sm")
                    b.click(lambda e=ex: e, None, box)
        send.click(on_send, [box, chat, sess], [box, chat, sess, side])
        box.submit(on_send, [box, chat, sess], [box, chat, sess, side])
        new.click(on_new, None, [chat, sess, side, box])
    return demo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="llm", choices=["llm", "replay", "trained"])
    ap.add_argument("--router", default="models/router__s1")
    ap.add_argument("--extractor", default="models/extractor_shared__s1")
    ap.add_argument("--provider", default="gemini")
    ap.add_argument("--model")
    ap.add_argument("--share", action="store_true")
    ap.add_argument("--port", type=int, default=7860)
    a = ap.parse_args()
    if a.backend == "replay":
        backend = Replay()
    elif a.backend == "trained":
        backend = Trained.from_folders(a.router, a.extractor)
    else:
        backend = PromptedLLM(a.provider, a.model)
    build(backend).launch(share=a.share, server_port=a.port, css=CSS, theme=gr.themes.Soft(primary_hue="rose"))


if __name__ == "__main__":
    main()
