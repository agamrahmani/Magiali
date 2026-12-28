"""Hebrew wording of the demo: one clarifying question per fact, and the answer layout."""
from __future__ import annotations

from ..schema import ALL_CLASSES, DEEP_CLASSES, VERDICT_HE

# The question the bot asks when a fact is missing. Short, plain, one fact at a time.
QUESTIONS = {
    "days_since_receipt": "כמה ימים עברו מאז שהמוצר הגיע?",
    "days_since_details_doc": "כמה ימים עברו מאז שקיבלת מהעסק את מסמך פרטי העסקה?",
    "days_since_purchase": "כמה ימים עברו מאז הקנייה?",
    "price": "כמה עלה המוצר, בשקלים?",
    "fee_amount": "כמה דמי ביטול גבו ממך, בשקלים?",
    "refund_days_waited": "כמה ימים את/ה כבר מחכה להחזר?",
    "had_phone_conversation": "העסקה נעשתה בשיחת טלפון עם נציג? (כן/לא)",
    "protected_consumer": "את/ה בן/בת 65 ומעלה, אדם עם מוגבלות או עולה חדש/ה? (כן/לא)",
    "packaging_unopened": "המוצר עדיין באריזה המקורית שלא נפתחה? (כן/לא)",
    "has_tag": "התווית עדיין על הבגד? (כן/לא)",
    "used_or_damaged": "השתמשת במוצר או שהוא נפגע? (כן/לא)",
    "product_category": "איזה סוג מוצר זה: בגד או נעליים, תכשיט, רהיט או מוצר חשמל, או משהו אחר?",
    "validity_months": "לכמה זמן השובר בתוקף?",
    "sale_restriction": "כתוב שהשובר לא תקף במבצעים או על מוצרים במבצע? (כן/לא)",
    "voucher_value": "על כמה כסף השובר?",
    "balance_left": "כמה כסף נשאר בשובר אחרי הקנייה?",
    "price_excludes_vat": "המחיר שהוצג היה בלי מע\"מ? (כן/לא)",
    "foreign_currency_only": "המחיר הוצג רק במטבע זר, למשל בדולרים, בלי מחיר בשקלים? (כן/לא)",
    "shelf_price": "מה המחיר שהיה כתוב על המוצר או על המדף?",
    "register_price": "כמה חייבו אותך בקופה?",
    "accepts_cards": "העסק מקבל כרטיסי אשראי בדרך כלל (למשל בקנייה גדולה יותר)? (כן/לא)",
    "days_since_request": "כמה ימים עברו מאז שביקשת לבטל?",
    "price_raised_first_30_days": "המחיר עלה כבר בחודש הראשון של ההארכה? (כן/לא)",
    "price_after_stated_in_advance": "בחוזה נכתב מראש כמה תשלם/י אחרי סוף התקופה? (כן/לא)",
    "notice_given": "העסק שלח לך הודעה לפני שהתקופה נגמרה? (כן/לא)",
    "delay_minutes": "בכמה זמן הטכנאי איחר מהשעה שנקבעה?",
    "delivery_kind": "המשלוח לא הגיע בתאריך שנקבע, או שחיכית בבית למשלוח שתואם לשעה מסוימת?",
    "days_late": "בכמה ימים המשלוח מאחר מהתאריך שנקבע בהזמנה?",
    "wait_minutes": "כמה זמן חיכית מעבר לשעה שתואמה למשלוח?",
}

UNIT = {  # how to read a bare number in the answer to each numeric question
    "delay_minutes": "minutes", "wait_minutes": "minutes", "validity_months": "months",
}

ASK_TOPIC = ("לא בטוח שהבנתי על מה מדובר. אפשר לספר עוד קצת? למשל איפה קנית (אתר, טלפון, חנות), "
             "מה קרה ומה העסק אמר.")
OFF_TOPIC = "אני עוזר רק בשאלות של זכויות צרכן מול עסקים בישראל, כמו ביטול עסקה, מחירים, מנויים, משלוחים וטכנאים. אפשר לשאול אותי על משהו כזה?"
NOT_SURE_SUFFIX = "לא בטוח? אפשר לכתוב \"לא יודע/ת\"."
DISCLAIMER = "זה מידע כללי לפי חוק הגנת הצרכן, לא ייעוץ משפטי."

PILL_CLASS = {"BUSINESS_VIOLATED": "v-bad", "ENTITLED": "v-good", "NOT_ENTITLED": "v-no", "MISSING_INFO": "v-unk", "REFER": "v-ref"}


def pill(verdict: str) -> str:
    label = VERDICT_HE.get(verdict, "הפניה")
    return f'<span class="pill {PILL_CLASS.get(verdict, "v-ref")}">{label}</span>'


def topic_he(topic: str) -> str:
    return ALL_CLASSES.get(topic, topic)


def question(fact: str, first: bool) -> str:
    q = QUESTIONS.get(fact, "אפשר לפרט עוד קצת?")
    return ("כדי לענות בדיוק חסר לי פרט אחד. " if first else "") + q


def answer(topic: str, d, branches=None) -> str:
    """d: rules.Decision. branches: optional (question, [(label, Decision)]) when the user did not know a yes/no fact."""
    if d.verdict == "REFER":
        head = f'{pill("REFER")} **{topic_he(topic)}**'
        body = "בנושא הזה אני לא נותן הכרעה, אבל זה מה שחשוב לדעת:"
        lines = [head, "", body, ""]
        if d.section:
            lines.append(f"- **החוק:** {d.section}")
        lines.append(f"- **לאן לפנות:** {d.remedy.split('. ', 1)[-1].replace('לפנות אל: ', '')}")
        return "\n".join(lines + ["", f"<small>{DISCLAIMER}</small>"])
    if branches:
        q, options = branches
        lines = [f'{pill("MISSING_INFO")} **{topic_he(topic)}**', "", f"התשובה תלויה בשאלה: {q}", ""]
        for label, b in options:
            lines.append(f"- **{label}:** {pill(b.verdict)} {b.remedy.rstrip('.')}.")
        lines += ["", f"<small>הבסיס בחוק: {options[0][1].section}</small>", f"<small>{DISCLAIMER}</small>"]
        return "\n".join(lines)
    if d.verdict == "MISSING_INFO":
        need = "\n".join(f"- {QUESTIONS.get(m, m).replace(' (כן/לא)', '')}" for m in d.missing_facts)
        lines = [f"{pill(d.verdict)} **{topic_he(topic)}**", "", "בלי הפרטים האלה אי אפשר לדעת מה החוק אומר במקרה שלך:", need,
                 "", "כשיהיו לך, אפשר לכתוב אותם כאן ואענה."]
        if d.section:
            lines += ["", f"<small>הבסיס בחוק: {d.section}</small>"]
        return "\n".join(lines + [f"<small>{DISCLAIMER}</small>"])
    lines = [f"{pill(d.verdict)} **{topic_he(topic)}**", "", d.remedy.rstrip(".") + "."]
    if d.section:
        lines += ["", f"<small>הבסיס בחוק: {d.section}</small>"]
    return "\n".join(lines + [f"<small>{DISCLAIMER}</small>"])


def facts_table(topic: str, facts: dict) -> str:
    """Side panel: what the system understood (for the class demo, shows the pipeline)."""
    from ..schema import FACTS
    if not topic:
        return "עוד לא התחלנו."
    rows = [f"**נושא:** {topic_he(topic)}", ""]
    schema = FACTS.get(topic, {})
    known = [(schema[k][2], v) for k, v in facts.items() if k in schema and v is not None]
    if schema:
        rows.append("**פרטים שהבנתי מהשיחה:**" if known else "עוד לא זוהו פרטים.")
        for desc, v in known:
            rows.append(f"- {desc}: **{_fmt(v)}**")
    return "\n".join(rows)


def _fmt(v):
    if v is True:
        return "כן"
    if v is False:
        return "לא"
    return str(v)
