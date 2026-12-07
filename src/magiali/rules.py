"""Rule engine: (verdict, missing_facts, legal_basis, remedy) = R(issue_type, facts).

The engine is the single source of gold labels. Every rule has an id, the exact
section, and a `verified` flag: True only for sections already checked against
the law text (see docs/rules.md). Unverified sections must be checked before
the final submission.

Convention: a fact equal to None means "not said in the story".
Verdict precedence: BUSINESS_VIOLATED > ENTITLED > NOT_ENTITLED > MISSING_INFO.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

from .schema import DEEP_CLASSES, REFER, REFER_CLASSES

CPL = "חוק הגנת הצרכן, התשמ\"א-1981"
CANCEL_REGS = "תקנות הגנת הצרכן (ביטול עסקה), התשע\"א-2010"

RULES = {
    # id: (title, section, verified)  -- verified against the consolidated text on he.wikisource.org, 2026-12-07
    "DIST-14D": ("ביטול עסקת מכר מרחוק תוך 14 יום", f"{CPL}, ס' 14ג(ג)(1)", True),
    "DIST-FEE": ("תקרת דמי ביטול: 5% או 100 ש\"ח, הנמוך", f"{CPL}, ס' 14ה(ב)(1)", True),
    "DIST-4M": ("4 חודשים ל-65+, אנשים עם מוגבלות ועולים חדשים, אם הייתה שיחה", f"{CPL}, ס' 14ג1(ג)", True),
    "DIST-REFUND": ("החזר כספי תוך 14 יום מהודעת הביטול", f"{CPL}, ס' 14ה(א)(1)", True),
    "DIST-EXC": ("מוצרים שאין להם ביטול בקנייה מרחוק: פסידים, שיוצרו במיוחד, מדיה שנפתחה", f"{CPL}, ס' 14ג(ד)", True),
    "EXCEPTIONS": ("מוצרים שאין להם ביטול בקנייה בחנות", f"{CANCEL_REGS}, תקנה 6", True),
    "DEFECT-NOFEE": ("ביטול בשל פגם או אי-התאמה: אסור לגבות דמי ביטול", f"{CPL}, ס' 14ה(א)(1)", True),
    "STORE-14D": ("ביטול בחנות: רהיטים, חשמל ובית, 14 יום", f"{CANCEL_REGS}, תקנה 2(1) והתוספת", True),
    "STORE-PKG-14D": ("ביטול בחנות: מוצר באריזה מקורית שלא נפתחה, 14 יום", f"{CANCEL_REGS}, תקנה 2(1), התוספת פרט 4", True),
    "STORE-CLOTH-2D": ("ביטול בחנות: ביגוד והנעלה, יומיים שאינם ימי מנוחה, עם תווית", f"{CANCEL_REGS}, תקנה 2(2)", True),
    "STORE-50": ("אין זכות ביטול בחנות בעסקה עד 50 ש\"ח", f"{CANCEL_REGS}, תקנה 1", True),
    "STORE-OTHER": ("אין זכות ביטול בחנות למוצר אחר שאריזתו נפתחה", f"{CANCEL_REGS}, תקנה 2", True),
    "STORE-FEE": ("ביטול בחנות: דמי ביטול עד 5% או 100 ש\"ח", f"{CANCEL_REGS}, תקנה 5", True),
    "VOUCHER": ("שובר זיכוי: תוקף שנתיים לפחות, בלי הגבלה למבצעים", f"{CPL}, ס' 14ז", True),
    "PRICE-17D": ("המחיר המוצג כולל מע\"מ ובשקלים", f"{CPL}, ס' 17ד", True),
    "PRICE-17BD": ("מחיר על המוצר שונה מהקופה: משלמים את הנמוך", f"{CPL}, ס' 17ב(ד)", True),
    "CARD-MIN": ("אסור לדרוש סכום מינימום לתשלום באשראי", f"{CPL}, ס' 12א", True),
    "SUB-13D": ("ביטול עסקה מתמשכת: החוזה מסתיים תוך 3 ימי עסקים (6 בדואר רשום)", f"{CPL}, ס' 13ד(ג)", True),
    "TERM-13A": ("עסקה לתקופה קצובה: הודעה מראש ואיסור חידוש אוטומטי", f"{CPL}, ס' 13א", True),
    "TECH-18A": ("טכנאי: איחור של יותר משעתיים אסור; פיצוי 300/600 ש\"ח מעבר ל-4/5 שעות", f"{CPL}, ס' 18א", True),
    "SIGN": ("הודעה שאין ביטול חייבת לסייג שאינה חלה במקרים שקבע החוק", f"{CPL}, ס' 2(ב2)", True),
    "REFER": ("מצב להפניה בלבד", "", True),
}


@dataclass
class Decision:
    verdict: str
    missing_facts: list = field(default_factory=list)
    rule_id: str = ""
    section: str = ""
    remedy: str = ""

    def to_dict(self):
        return asdict(self)


def _d(verdict, rule_id, remedy="", missing=None):
    return Decision(verdict, missing or [], rule_id, RULES[rule_id][1], remedy)


def fee_cap(price):
    return min(0.05 * price, 100.0)


def _entitled_cancel_outcome(f, rule_id, refund_limit_days=None):
    """Shared logic once the consumer HAS a cancellation right."""
    resp = f.get("business_response") or "not_asked_yet"
    if resp == "refused":
        return _d("BUSINESS_VIOLATED", rule_id, "לדרוש ביטול בכתב; אם מסרבים, תביעה קטנה")
    if resp == "voucher_only":
        return _d("BUSINESS_VIOLATED", rule_id, "מגיע החזר כספי באמצעי התשלום המקורי, לא שובר")
    if resp == "charged_fee":
        fee = f.get("fee_amount")
        if fee is None:
            return _d("MISSING_INFO", "DIST-FEE", missing=["fee_amount"])
        if fee > 100:
            return _d("BUSINESS_VIOLATED", "DIST-FEE", "דמי ביטול מעל 100 ש\"ח אסורים; לדרוש את ההפרש")
        price = f.get("price")
        if price is None:
            return _d("MISSING_INFO", "DIST-FEE", missing=["price"])
        if fee > fee_cap(price) + 0.5:
            return _d("BUSINESS_VIOLATED", "DIST-FEE", "דמי הביטול מעל 5% מהמחיר; לדרוש את ההפרש")
        return _d("ENTITLED", rule_id, "הביטול תקין ודמי הביטול בתוך התקרה")
    if resp == "refund_delayed" and refund_limit_days:
        waited = f.get("refund_days_waited")
        if waited is None:
            return _d("MISSING_INFO", "DIST-REFUND", missing=["refund_days_waited"])
        if waited > refund_limit_days:
            return _d("BUSINESS_VIOLATED", "DIST-REFUND", "ההחזר באיחור; לדרוש אותו מיד בכתב")
        return _d("ENTITLED", "DIST-REFUND", "ההחזר עוד בתוך הזמן שהחוק נותן")
    return _d("ENTITLED", rule_id, "מותר לבטל; להודיע לעסק בכתב ולשמור אישור")


# 14ג(ד): only these product types are excluded from DISTANCE cancellation.
DISTANCE_EXCEPTIONS = {"custom_made", "perishable", "food", "opened_software_media"}


def r_distance(f):
    exc = f.get("product_exception") or "none"
    if exc in DISTANCE_EXCEPTIONS:
        return _d("NOT_ENTITLED", "DIST-EXC", "בקנייה מרחוק אין ביטול למוצר מהסוג הזה")
    days = f.get("days_since_receipt")
    if days is None:
        return _d("MISSING_INFO", "DIST-14D", missing=["days_since_receipt"])
    if days <= 14:
        return _entitled_cancel_outcome(f, "DIST-14D", refund_limit_days=14)
    if days <= 120 and f.get("protected_consumer") is True:
        conv = f.get("had_phone_conversation")
        if conv is None:
            return _d("MISSING_INFO", "DIST-4M", missing=["had_phone_conversation"])
        if conv:
            return _entitled_cancel_outcome(f, "DIST-4M", refund_limit_days=14)
    return _d("NOT_ENTITLED", "DIST-14D", "עברו יותר מ-14 יום; אפשר רק לבקש מהעסק לפנים משורת הדין")


def r_defect(f):
    resp = f.get("business_response") or "not_asked_yet"
    if resp in ("refused", "voucher_only"):
        return _d("BUSINESS_VIOLATED", "DEFECT-NOFEE", "מגיע ביטול והחזר מלא בגלל הפגם")
    if resp == "charged_fee":
        return _d("BUSINESS_VIOLATED", "DEFECT-NOFEE", "אסור לגבות דמי ביטול בפגם; לדרוש החזר מלא")
    return _d("ENTITLED", "DEFECT-NOFEE", "מגיע ביטול בלי דמי ביטול")


def _store_right(f, need_tag=True):
    """Returns None if a right exists, else a Decision explaining why not."""
    exc = f.get("product_exception") or "none"
    if exc != "none":
        return _d("NOT_ENTITLED", "EXCEPTIONS", "המוצר ברשימת המוצרים שאין להם ביטול")
    cat = f.get("product_category")
    if cat == "other":
        pkg = f.get("packaging_unopened")
        if pkg is None:
            return _d("MISSING_INFO", "STORE-PKG-14D", missing=["packaging_unopened"])
        if pkg is False:
            return _d("NOT_ENTITLED", "STORE-OTHER", "בחנות אין זכות לבטל מוצר כזה אחרי שהאריזה נפתחה")
    price = f.get("price")
    if price is None and cat == "clothing_footwear":
        return _d("MISSING_INFO", "STORE-50", missing=["price"])
    if price is not None and price <= 50:
        return _d("NOT_ENTITLED", "STORE-50", "עסקה עד 50 ש\"ח אינה ניתנת לביטול")
    if f.get("used_or_damaged") is True:
        return _d("NOT_ENTITLED", "STORE-14D", "המוצר היה בשימוש או נפגע")
    days = f.get("days_since_purchase")
    if days is None:
        return _d("MISSING_INFO", "STORE-14D", missing=["days_since_purchase"])
    if cat == "clothing_footwear":
        if days > 2:
            return _d("NOT_ENTITLED", "STORE-CLOTH-2D", "בביגוד הזכות היא עד סוף היום השני")
        if need_tag:
            tag = f.get("has_tag")
            if tag is None:
                return _d("MISSING_INFO", "STORE-CLOTH-2D", missing=["has_tag"])
            if tag is False:
                return _d("NOT_ENTITLED", "STORE-CLOTH-2D", "בגד בלי תווית אינו ניתן לביטול")
        return None
    if days > 14:
        return _d("NOT_ENTITLED", "STORE-PKG-14D" if cat == "other" else "STORE-14D", "עברו יותר מ-14 יום")
    return None


def r_store(f):
    no = _store_right(f)
    if no is not None:
        return no
    cat = f.get("product_category")
    rid = {"clothing_footwear": "STORE-CLOTH-2D", "other": "STORE-PKG-14D"}.get(cat, "STORE-14D")
    return _entitled_cancel_outcome(f, rid)


def r_voucher(f):
    v = f.get("validity_months")
    if v is not None and v < 24:
        return _d("BUSINESS_VIOLATED", "VOUCHER", "שובר זיכוי חייב להיות בתוקף שנתיים לפחות")
    if f.get("sale_restriction") is True:
        return _d("BUSINESS_VIOLATED", "VOUCHER", "אסור להגביל שובר זיכוי למוצרים שלא במבצע")
    if f.get("wants_cash_instead") is True:
        return _d("NOT_ENTITLED", "VOUCHER", "כשאין זכות להחזר כספי, שובר זיכוי הוא פתרון חוקי")
    if v is None and f.get("sale_restriction") is None:
        return _d("MISSING_INFO", "VOUCHER", missing=["validity_months", "sale_restriction"])
    return _d("ENTITLED", "VOUCHER", "אפשר להשתמש בשובר בכל עת בתוך התוקף, גם במבצעים")


def r_price_display(f):
    if f.get("sector_exception") is True:
        return _d("NOT_ENTITLED", "PRICE-17D", "בטיסות, נופש ודיוטי פרי מותר להציג מחיר אחר")
    vat, fx = f.get("price_excludes_vat"), f.get("foreign_currency_only")
    if vat is True or fx is True:
        return _d("BUSINESS_VIOLATED", "PRICE-17D", "המחיר המוצג חייב לכלול מע\"מ ולהיות בשקלים")
    if vat is None and fx is None:
        return _d("MISSING_INFO", "PRICE-17D", missing=["price_excludes_vat", "foreign_currency_only"])
    return _d("NOT_ENTITLED", "PRICE-17D", "הצגת המחיר תקינה")


def r_shelf(f):
    s, r = f.get("shelf_price"), f.get("register_price")
    miss = [k for k, v in (("shelf_price", s), ("register_price", r)) if v is None]
    if miss:
        return _d("MISSING_INFO", "PRICE-17BD", missing=miss)
    if r > s:
        if f.get("business_response") == "refused":
            return _d("BUSINESS_VIOLATED", "PRICE-17BD", "משלמים את המחיר שעל המוצר; לבקש מנהל ולתעד")
        return _d("ENTITLED", "PRICE-17BD", "מגיע לשלם את המחיר הנמוך שעל המוצר")
    return _d("NOT_ENTITLED", "PRICE-17BD", "המחיר בקופה לא גבוה מהמחיר על המוצר")


def r_card_min(f):
    acc = f.get("accepts_cards")
    if acc is None:
        return _d("MISSING_INFO", "CARD-MIN", missing=["accepts_cards"])
    if acc is False:
        return _d("NOT_ENTITLED", "CARD-MIN", "עסק רשאי לא לקבל אשראי בכלל")
    return _d("BUSINESS_VIOLATED", "CARD-MIN", "עסק שמקבל אשראי אסור לו לדרוש סכום מינימום")


def r_subscription(f):
    if f.get("wants_refund_before_request") is True:
        return _d("NOT_ENTITLED", "SUB-13D", "הביטול חל מרגע הבקשה, לא רטרואקטיבית")
    if f.get("business_demands_channel") is True:
        return _d("BUSINESS_VIOLATED", "SUB-13D", "מותר לבטל בכל ערוץ: טלפון, מייל, דואר רשום או באתר")
    if f.get("charged_after_request") is True:
        days = f.get("days_since_request")
        if days is None:
            return _d("MISSING_INFO", "SUB-13D", missing=["days_since_request"])
        limit = 6 if f.get("cancel_channel") == "registered_mail" else 3
        if days > limit:
            return _d("BUSINESS_VIOLATED", "SUB-13D", "חיוב אחרי שהחוזה הסתיים: מגיע החזר מלא")
        return _d("NOT_ENTITLED", "SUB-13D", "החיוב עוד בתוך הימים שהחוק נותן לעסק")
    return _d("ENTITLED", "SUB-13D", "מותר לבטל בכל רגע ובכל ערוץ")


def r_fixed_term(f):
    if f.get("auto_renewed") is True:
        exc = f.get("sector") in ("cellular", "gas")
        if not exc:
            pa = f.get("price_after_stated_in_advance")
            if pa is None:
                return _d("MISSING_INFO", "TERM-13A", missing=["price_after_stated_in_advance"])
            exc = pa
        if not exc:
            return _d("BUSINESS_VIOLATED", "TERM-13A", "אסור לחדש אוטומטית; לדרוש ביטול והחזר")
    n = f.get("notice_given")
    if n is None:
        return _d("MISSING_INFO", "TERM-13A", missing=["notice_given"])
    if n is False:
        return _d("BUSINESS_VIOLATED", "TERM-13A", "העסק חייב להודיע 60 עד 30 יום לפני סוף התקופה")
    return _d("NOT_ENTITLED", "TERM-13A", "החידוש מותר כי ניתנה הודעה כנדרש")


def r_technician(f):
    if f.get("cancelled_late_by_business") is True:
        return _d("BUSINESS_VIOLATED", "TECH-18A", "ביטול אחרי 20:00 בערב שלפני אסור")
    d = f.get("delay_minutes")
    if d is None:
        return _d("MISSING_INFO", "TECH-18A", missing=["delay_minutes"])
    if d <= 120:
        return _d("NOT_ENTITLED", "TECH-18A", "איחור של עד שעתיים מהשעה שתואמה מותר")
    if d > 300:
        return _d("BUSINESS_VIOLATED", "TECH-18A", "איחור של יותר מ-5 שעות: פיצוי של 600 ש\"ח בלי הוכחת נזק")
    if d > 240:
        return _d("BUSINESS_VIOLATED", "TECH-18A", "איחור של יותר מ-4 שעות: פיצוי של 300 ש\"ח בלי הוכחת נזק")
    return _d("BUSINESS_VIOLATED", "TECH-18A", "איחור של יותר משעתיים אסור, אבל אין פיצוי קבוע; אפשר לתבוע נזק")


def r_sign(f):
    if f.get("sign_mentions_legal_exceptions") is False:
        return _d("BUSINESS_VIOLATED", "SIGN", "שלט 'אין החזרות' בלי הסייג שהחוק קובע אסור, והזכות שבחוק עדיין קיימת")
    g = dict(f, product_exception="none", has_tag=True, packaging_unopened=f.get("packaging_unopened", False))
    no = _store_right(g, need_tag=False)
    if no is not None:
        return no
    if (f.get("business_response") or "not_asked_yet") == "refused":
        return _d("BUSINESS_VIOLATED", "STORE-14D", "השלט לא מבטל את הזכות שבחוק; לדרוש ביטול")
    return _d("ENTITLED", "STORE-14D", "למרות השלט, החוק נותן זכות ביטול")


ENGINE = {
    "DISTANCE_CANCEL": r_distance,
    "DEFECT_CANCEL": r_defect,
    "STORE_CANCEL": r_store,
    "CREDIT_VOUCHER": r_voucher,
    "PRICE_DISPLAY": r_price_display,
    "SHELF_VS_REGISTER": r_shelf,
    "CARD_MINIMUM": r_card_min,
    "SUBSCRIPTION_CANCEL": r_subscription,
    "FIXED_TERM_RENEWAL": r_fixed_term,
    "TECHNICIAN_LATE": r_technician,
    "NO_RETURNS_SIGN": r_sign,
}
assert set(ENGINE) == set(DEEP_CLASSES)


def decide(issue_type: str, facts: dict) -> Decision:
    if issue_type in ENGINE:
        return ENGINE[issue_type](facts or {})
    remedy = "מצב להפניה: " + REFER_CLASSES.get(issue_type, issue_type)
    return Decision(REFER, [], "REFER", "", remedy)
