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

from .schema import DEEP_CLASSES, OTHER_CLASSES, REFER, REFER_CLASSES

CPL = "חוק הגנת הצרכן, התשמ\"א-1981"
CANCEL_REGS = "תקנות הגנת הצרכן (ביטול עסקה), התשע\"א-2010"

RULES = {
    # id: (title, section, verified)  -- verified against the consolidated text on he.wikisource.org, 2026-12-07
    "DIST-14D": ("ביטול עסקת מכר מרחוק תוך 14 יום", f"{CPL}, ס' 14ג(ג)(1)", True),
    "DIST-FEE": ("תקרת דמי ביטול: 5% או 100 ש\"ח, הנמוך", f"{CPL}, ס' 14ה(ב)(1)", True),
    "DIST-4M": ("4 חודשים ל-65+, אנשים עם מוגבלות ועולים חדשים, אם הייתה שיחה", f"{CPL}, ס' 14ג1(ג)", True),
    "DIST-REFUND": ("החזר כספי תוך 14 יום מהודעת הביטול", f"{CPL}, ס' 14ה(א)(1)", True),
    "DIST-DOC": ("14 הימים נספרים מקבלת המוצר או מקבלת מסמך הפרטים, המאוחר מביניהם", f"{CPL}, ס' 14ג(ג)(1)", True),
    "DIST-EXC": ("מוצרים שאין להם ביטול בקנייה מרחוק: פסידים, שיוצרו במיוחד, מדיה שנפתחה", f"{CPL}, ס' 14ג(ד)", True),
    "EXCEPTIONS": ("מוצרים שאין להם ביטול בקנייה בחנות", f"{CANCEL_REGS}, תקנה 6", True),
    "DEFECT-NOFEE": ("ביטול בשל פגם או אי-התאמה: אסור לגבות דמי ביטול", f"{CPL}, ס' 14ה(א)(1)", True),
    "STORE-14D": ("ביטול בחנות: רהיטים, חשמל ובית, 14 יום", f"{CANCEL_REGS}, תקנה 2(1) והתוספת", True),
    "STORE-PKG-14D": ("ביטול בחנות: מוצר באריזה מקורית שלא נפתחה, 14 יום", f"{CANCEL_REGS}, תקנה 2(1), התוספת פרט 4", True),
    "STORE-CLOTH-2D": ("ביטול בחנות: ביגוד והנעלה, יומיים שאינם ימי מנוחה, עם תווית", f"{CANCEL_REGS}, תקנה 2(2)", True),
    "STORE-50": ("אין זכות ביטול בחנות בעסקה עד 50 ש\"ח", f"{CANCEL_REGS}, תקנה 1", True),
    "STORE-OTHER": ("אין זכות ביטול בחנות למוצר אחר שאריזתו נפתחה", f"{CANCEL_REGS}, תקנה 2", True),
    "STORE-JEWEL-2D": ("ביטול בחנות: תכשיט עד 3,000 ש\"ח, יומיים שאינם ימי מנוחה", f"{CANCEL_REGS}, תקנה 2(7)", True),
    "STORE-REFUND": ("ביטול בחנות: החזר כספי תוך 7 ימי עסקים, באמצעי התשלום המקורי", f"{CANCEL_REGS}, תקנה 4(א)", True),
    "STORE-FEE": ("ביטול בחנות: דמי ביטול עד 5% או 100 ש\"ח", f"{CANCEL_REGS}, תקנה 5", True),
    "VOUCHER": ("שובר זיכוי: תוקף שנתיים לפחות, בלי הגבלה למבצעים", f"{CPL}, ס' 14ז", True),
    "VOUCHER-FACE": ("שובר זיכוי: בסכום ששולם, בלי חובה להציג חשבונית", f"{CPL}, ס' 14ז", True),
    "VOUCHER-CHANGE": ("שובר זיכוי: יתרה עד 5% מהשובר או 100 ש\"ח (הנמוך) מוחזרת במזומן", f"{CPL}, ס' 14ז(ג)", True),
    "PRICE-17D": ("המחיר המוצג כולל מע\"מ ובשקלים", f"{CPL}, ס' 17ד", True),
    "PRICE-17BD": ("מחיר על המוצר שונה מהקופה: משלמים את הנמוך", f"{CPL}, ס' 17ב(ד)", True),
    "CARD-MIN": ("אסור לדרוש סכום מינימום לתשלום באשראי", f"{CPL}, ס' 12א", True),
    "SUB-13D": ("ביטול עסקה מתמשכת: החוזה מסתיים תוך 3 ימי עסקים (6 בדואר רשום)", f"{CPL}, ס' 13ד(ג)", True),
    "TERM-13A": ("עסקה לתקופה קצובה: הודעה מראש ואיסור חידוש אוטומטי", f"{CPL}, ס' 13א", True),
    "TERM-EXT-30D": ("הארכה שסוכמה אחרי מועד ההודעה: אסור להעלות מחיר ב-30 הימים הראשונים", f"{CPL}, ס' 13א(ג)(2)", True),
    "TECH-HOURS": ("ביקור טכנאי רק בין 08:00 ל-19:00 (שישי וערב חג עד 13:00)", f"{CPL}, ס' 18א(ג)(1א)", True),
    "TECH-18A": ("טכנאי: איחור של יותר משעתיים אסור; פיצוי 300/600 ש\"ח מעבר ל-4/5 שעות", f"{CPL}, ס' 18א", True),
    "SIGN": ("הודעה שאין ביטול חייבת לסייג שאינה חלה במקרים שקבע החוק", f"{CPL}, ס' 2(ב2)", True),
    "DELIV-NOFEE": ("מוצר שלא סופק במועד שנקבע: מותר לבטל בלי דמי ביטול, החזר תוך 14 יום", f"{CPL}, ס' 14ה(א)", True),
    "DELIV-WAIT": ("משלוח שתואם לשעה: המתנה של יותר משעתיים אסורה; פיצוי 300/600 ש\"ח מעבר ל-4/5 שעות", f"{CPL}, ס' 18א(ג)(1)(ה) ו-(2)", True),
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


def _entitled_cancel_outcome(f, rule_id, refund_limit_days=None, fee_rule="DIST-FEE", refund_rule="DIST-REFUND"):
    """Shared logic once the consumer HAS a cancellation right."""
    resp = f.get("business_response") or "not_asked_yet"
    if resp == "refused":
        return _d("BUSINESS_VIOLATED", rule_id, "לדרוש ביטול בכתב; אם מסרבים, תביעה קטנה")
    if resp == "voucher_only":
        return _d("BUSINESS_VIOLATED", rule_id, "מגיע החזר כספי באמצעי התשלום המקורי, לא שובר")
    if resp == "charged_fee":
        fee = f.get("fee_amount")
        if fee is None:
            return _d("MISSING_INFO", fee_rule, missing=["fee_amount"])
        if fee > 100:
            return _d("BUSINESS_VIOLATED", fee_rule, "דמי ביטול מעל 100 ש\"ח אסורים; לדרוש את ההפרש")
        price = f.get("price")
        if price is None:
            return _d("MISSING_INFO", fee_rule, missing=["price"])
        if fee > fee_cap(price) + 0.5:
            return _d("BUSINESS_VIOLATED", fee_rule, "דמי הביטול מעל 5% מהמחיר; לדרוש את ההפרש")
        return _d("ENTITLED", rule_id, "הביטול תקין ודמי הביטול בתוך התקרה")
    if resp == "refund_delayed" and refund_limit_days:
        waited = f.get("refund_days_waited")
        if waited is None:
            return _d("MISSING_INFO", refund_rule, missing=["refund_days_waited"])
        if waited > refund_limit_days:
            return _d("BUSINESS_VIOLATED", refund_rule, "ההחזר באיחור; לדרוש אותו מיד בכתב")
        return _d("ENTITLED", refund_rule, "ההחזר עוד בתוך הזמן שהחוק נותן")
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
    doc = f.get("days_since_details_doc")  # None: the details came with the product
    if doc is not None and doc <= 14:
        return _entitled_cancel_outcome(f, "DIST-DOC", refund_limit_days=14)
    # 14ג1(ג): 4 months from the later of receipt and the details document
    since = days if doc is None else min(days, doc)
    if since <= 120 and f.get("protected_consumer") is True:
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


STORE_RULE = {"clothing_footwear": "STORE-CLOTH-2D", "other": "STORE-PKG-14D", "jewelry": "STORE-JEWEL-2D"}


def _store_rule(f):
    """The regulation that fits the product kind."""
    return STORE_RULE.get(f.get("product_category"), "STORE-14D")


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
    if cat == "jewelry":
        if price is None:
            return _d("MISSING_INFO", "STORE-JEWEL-2D", missing=["price"])
        if price > 3000:
            return _d("NOT_ENTITLED", "EXCEPTIONS", "תכשיט מעל 3,000 ש\"ח אינו ניתן לביטול בחנות")
    if price is None and cat == "clothing_footwear":
        return _d("MISSING_INFO", "STORE-50", missing=["price"])
    if price is not None and price <= 50:
        return _d("NOT_ENTITLED", "STORE-50", "עסקה עד 50 ש\"ח אינה ניתנת לביטול")
    if f.get("used_or_damaged") is True:
        return _d("NOT_ENTITLED", _store_rule(f), "המוצר היה בשימוש או נפגע")
    days = f.get("days_since_purchase")
    if days is None:
        return _d("MISSING_INFO", _store_rule(f), missing=["days_since_purchase"])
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
    if cat == "jewelry":
        if days > 2:
            return _d("NOT_ENTITLED", "STORE-JEWEL-2D", "בתכשיט הזכות היא עד סוף היום השני")
        return None
    if days > 14:
        return _d("NOT_ENTITLED", _store_rule(f), "עברו יותר מ-14 יום")
    return None


def r_store(f):
    no = _store_right(f)
    if no is not None:
        return no
    return _entitled_cancel_outcome(f, _store_rule(f), refund_limit_days=7, fee_rule="STORE-FEE", refund_rule="STORE-REFUND")


def r_voucher(f):
    v = f.get("validity_months")
    if v is not None and v < 24:
        return _d("BUSINESS_VIOLATED", "VOUCHER", "שובר זיכוי חייב להיות בתוקף שנתיים לפחות")
    if f.get("sale_restriction") is True:
        return _d("BUSINESS_VIOLATED", "VOUCHER", "אסור להגביל שובר זיכוי למוצרים שלא במבצע")
    if f.get("face_value_below_paid") is True:
        return _d("BUSINESS_VIOLATED", "VOUCHER-FACE", "השובר חייב להיות על כל הסכום ששולם")
    if f.get("requires_invoice") is True:
        return _d("BUSINESS_VIOLATED", "VOUCHER-FACE", "אסור להתנות את מימוש השובר בהצגת חשבונית")
    if f.get("change_refused") is True:
        val, bal = f.get("voucher_value"), f.get("balance_left")
        miss = [k for k, x in (("voucher_value", val), ("balance_left", bal)) if x is None]
        if miss:
            return _d("MISSING_INFO", "VOUCHER-CHANGE", missing=miss)
        if bal <= fee_cap(val) + 0.01:
            return _d("BUSINESS_VIOLATED", "VOUCHER-CHANGE", "יתרה קטנה כזו מגיעה לך במזומן")
        return _d("NOT_ENTITLED", "VOUCHER-CHANGE", "היתרה גבוהה מהתקרה, ולכן העסק רשאי להשאיר אותה כזיכוי")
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
    if r > s:  # charging above the binding price is itself forbidden (17ב(ד), 22ג(א)(38))
        if f.get("business_response") == "refused":
            return _d("BUSINESS_VIOLATED", "PRICE-17BD", "משלמים את המחיר שעל המוצר; לבקש מנהל ולתעד")
        return _d("BUSINESS_VIOLATED", "PRICE-17BD", "אסור לחייב מעל המחיר שעל המוצר; לבקש בקופה או מהמנהל את ההפרש")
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
    if f.get("extension_agreed_late") is True:
        up = f.get("price_raised_first_30_days")
        if up is None:
            return _d("MISSING_INFO", "TERM-EXT-30D", missing=["price_raised_first_30_days"])
        if up:
            return _d("BUSINESS_VIOLATED", "TERM-EXT-30D", "ב-30 הימים הראשונים של ההארכה אסור להעלות מחיר; אפשר גם לחזור בך מההסכמה")
        return _d("NOT_ENTITLED", "TERM-EXT-30D", "ההארכה תקינה כל עוד המחיר לא עלה ב-30 הימים הראשונים")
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
    if f.get("visit_outside_legal_hours") is True:
        return _d("BUSINESS_VIOLATED", "TECH-HOURS", "ביקור טכנאי מותר רק בין 08:00 ל-19:00, ובשישי עד 13:00")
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
    g = dict(f, product_exception="none", has_tag=True, packaging_unopened=f.get("packaging_unopened", False))
    no = _store_right(g, need_tag=False)
    if f.get("sign_mentions_legal_exceptions") is False:
        txt = "שלט 'אין החזרות' בלי הסייג שהחוק קובע אסור"
        if no is None:
            txt += ", והזכות להחזיר את המוצר עדיין קיימת"
        elif no.verdict == "NOT_ENTITLED":
            txt += ". אבל את המוצר הזה כבר אי אפשר להחזיר לפי החוק: " + no.remedy
        return _d("BUSINESS_VIOLATED", "SIGN", txt)
    if no is not None:
        return no
    if (f.get("business_response") or "not_asked_yet") == "refused":
        return _d("BUSINESS_VIOLATED", _store_rule(f), "השלט לא מבטל את הזכות שבחוק; לדרוש ביטול")
    return _d("ENTITLED", _store_rule(f), "למרות השלט, החוק נותן זכות ביטול")


def r_delivery(f):
    kind = f.get("delivery_kind")
    if kind is None:
        return _d("MISSING_INFO", "DELIV-NOFEE", missing=["delivery_kind"])
    if kind == "timed_slot":
        w = f.get("wait_minutes")
        if w is None:
            return _d("MISSING_INFO", "DELIV-WAIT", missing=["wait_minutes"])
        if w <= 120:
            return _d("NOT_ENTITLED", "DELIV-WAIT", "המתנה של עד שעתיים מהשעה שתואמה מותרת")
        if w > 300:
            return _d("BUSINESS_VIOLATED", "DELIV-WAIT", "המתנה של יותר מ-5 שעות: פיצוי של 600 ש\"ח בלי הוכחת נזק")
        if w > 240:
            return _d("BUSINESS_VIOLATED", "DELIV-WAIT", "המתנה של יותר מ-4 שעות: פיצוי של 300 ש\"ח בלי הוכחת נזק")
        return _d("BUSINESS_VIOLATED", "DELIV-WAIT", "המתנה של יותר משעתיים אסורה, אבל אין פיצוי קבוע; אפשר לתבוע נזק")
    late = f.get("days_late")
    if late is None:
        return _d("MISSING_INFO", "DELIV-NOFEE", missing=["days_late"])
    if late <= 0:
        return _d("NOT_ENTITLED", "DELIV-NOFEE", "מועד האספקה שנקבע עוד לא עבר, ולכן אין עדיין איחור")
    resp = f.get("business_response") or "not_asked_yet"
    if resp in ("refused", "charged_fee"):
        return _d("BUSINESS_VIOLATED", "DELIV-NOFEE", "המוצר לא סופק בזמן: מותר לבטל בלי דמי ביטול ולקבל החזר מלא")
    if resp == "refund_delayed":
        w = f.get("refund_days_waited")
        if w is None:
            return _d("MISSING_INFO", "DELIV-NOFEE", missing=["refund_days_waited"])
        if w > 14:
            return _d("BUSINESS_VIOLATED", "DELIV-NOFEE", "ההחזר באיחור; לדרוש אותו מיד בכתב")
        return _d("ENTITLED", "DELIV-NOFEE", "ההחזר עוד בתוך 14 הימים")
    return _d("ENTITLED", "DELIV-NOFEE", "מותר לבטל בלי דמי ביטול כי המוצר לא סופק במועד")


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
    "DELIVERY_DELAY": r_delivery,
}
assert set(ENGINE) == set(DEEP_CLASSES)


def days_left(issue_type, f):
    """Days from today until the last day to cancel (0 = today is the last day), or None if unknown.
    The verdict always describes the day the story is written."""
    if issue_type == "DISTANCE_CANCEL":
        days = f.get("days_since_receipt")
        if days is None:
            return None
        ends = [14 - days]
        if f.get("days_since_details_doc") is not None:
            ends.append(14 - f["days_since_details_doc"])
        if f.get("protected_consumer") and f.get("had_phone_conversation"):
            doc = f.get("days_since_details_doc")
            ends.append(120 - (days if doc is None else min(days, doc)))
        return max(ends)
    if issue_type in ("STORE_CANCEL", "NO_RETURNS_SIGN") and f.get("days_since_purchase") is not None:
        return (2 if f.get("product_category") in ("clothing_footwear", "jewelry") else 14) - f["days_since_purchase"]
    return None


def _deadline_advice(left, plan):
    if left == 0:
        txt = "היום הוא היום האחרון לביטול"
    elif left == 1:
        txt = "מחר הוא היום האחרון לביטול"
    else:
        txt = f"נשארו עוד {left} ימים לביטול"
    if plan is not None:
        txt += ". לא לחכות ליום שתוכנן: עד אז המועד יעבור" if plan > left else ". התוכנית לפנות עדיין בתוך הזמן"
    return txt


def decide(issue_type: str, facts: dict) -> Decision:
    if issue_type in ENGINE:
        f = facts or {}
        d = ENGINE[issue_type](f)
        if d.verdict == "ENTITLED" and f.get("business_response") == "not_asked_yet":
            left = days_left(issue_type, f)
            if left is not None:
                d.remedy += ". " + _deadline_advice(left, f.get("plan_in_days"))
        return d
    from .referrals import referral
    section, contact = referral(issue_type)
    remedy = "מצב להפניה: " + REFER_CLASSES.get(issue_type, OTHER_CLASSES.get(issue_type, issue_type)) + ". " + contact
    return Decision(REFER, [], "REFER", section, remedy)


# ------------------------------------------------------------------ docs
SOURCES = {
    "DIST-DOC": "wikisource (consolidated law)",
    "STORE-JEWEL-2D": "wikisource (regulations); protocol.co.il",
    "STORE-REFUND": "wikisource (regulations); protocol.co.il",
    "VOUCHER-FACE": "Amendment 32 text, fs.knesset.gov.il/18/law/18_lsr_301142.pdf",
    "VOUCHER-CHANGE": "Amendment 32 text, fs.knesset.gov.il/18/law/18_lsr_301142.pdf",
    "TERM-EXT-30D": "wikisource (consolidated law); protocol.co.il",
    "TECH-HOURS": "wikisource (consolidated law); chamber.org.il",
}


def write_docs(path="docs/rules.md", ref_path="docs/referrals.md"):
    from .referrals import OUT_OF_DOMAIN_BODIES, REFERRALS
    rows = [r for r in RULES if r != "REFER"]
    out = ["# Rule table", "",
           f"Gold labels come from this table (`src/magiali/rules.py`): {len(rows)} rules for the 12 deep situations.",
           "Sections were checked on 2026-12-07 against the consolidated Hebrew text:", "",
           "- Consumer Protection Law, 1981: https://he.wikisource.org/wiki/חוק_הגנת_הצרכן",
           "- Consumer Protection (Cancellation of Transaction) Regulations, 2010: https://he.wikisource.org/wiki/תקנות_הגנת_הצרכן_(ביטול_עסקה)",
           "", "Wikisource is a consolidated copy, not the official gazette (Reshumot). A legal review is still recommended before the final report.",
           "", "| rule_id | rule | section | verified | source |", "|---|---|---|---|---|"]
    for r in rows:
        t, sec, ok = RULES[r]
        out.append(f"| {r} | {t} | {sec} | {'yes' if ok else 'to check'} | {SOURCES.get(r, 'wikisource')} |")
    out += ["", "## Known simplifications", "",
            "- Clothing and jewelry (2 days excluding rest days), subscriptions (3/6 business days) and in-store refunds (7 business days): the generator states the count already in the right unit, so the engine compares numbers only.",
            "- 4 calendar months for protected consumers are modelled as 120 days; the generator avoids days 121-123.",
            "- The verdict describes the day the story is written. A plan to contact the business later (plan_in_days) never changes the verdict, only the advice (last day to cancel).",
            "- Buying on sale (on_sale) never changes the verdict: the 2010 regulations have no exception for discounted goods.",
            "- Fixed-term deals ending within 4 months of signing (no notice needed) are not modelled.",
            "- Statutory damages a court may award (e.g. for continued billing after cancellation) are not part of the verdict.",
            ""]
    open(path, "w").write("\n".join(out))
    ref = ["# Referral table", "",
           "The 15 routing-only situations get no verdict. As in the week-5 scope slide (situation X, rule Y, contact Z), the system names the law and where to turn (`src/magiali/referrals.py`).",
           "", "| class | law / section | where to turn | verified |", "|---|---|---|---|"]
    for c, (law, contact, ok) in REFERRALS.items():
        ref.append(f"| {c} ({REFER_CLASSES[c]}) | {law} | {contact} | {'yes' if ok else 'to check'} |")
    ref += ["", "## Out of domain", "", "Pointers to the responsible body only; these law names were not checked against the text.", "", "| topic | where to turn |", "|---|---|"]
    ref += [f"| {k} | {v} |" for k, v in OUT_OF_DOMAIN_BODIES.items()]
    open(ref_path, "w").write("\n".join(ref) + "\n")


if __name__ == "__main__":
    write_docs()
