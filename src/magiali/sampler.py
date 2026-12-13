"""Label-first scenario sampler.

1. Sample the facts of a situation (with extra weight on boundary values).
2. Optionally delete one decisive fact (=> MISSING_INFO, the fact goes to missing_facts).
3. Compute the gold label with the rule engine.
4. Attach a persona/style so the LLM writer produces varied stories.

The story itself is written later by an LLM (generate.py). Gold labels never
come from the LLM.
"""
from __future__ import annotations

import copy
import hashlib
import json
import random
import re

from .phrasing import after_phrase, charge_phrase, clock_phrase, days_phrase, exact_phrase, plan_phrase
from .rules import days_left, decide
from .schema import DEEP_CLASSES, FACTS, OTHER_CLASSES, PRODUCT_EXCEPTIONS, REFER_CLASSES


def _days(rng, boundary, hi):
    """Days with extra mass right around the legal boundary."""
    if rng.random() < 0.45:
        return max(0, boundary + rng.choice([-1, 0, 0, 1, 1, 2]))
    return rng.randint(0, hi)


def _price(rng):
    """Price in NIS, drawn by legal relevance only (no per-product price list).
    The story writer later picks a product that realistically costs this much."""
    r = rng.random()
    if r < 0.25:  # around the 50 NIS in-store threshold
        return rng.choice([25, 30, 39, 45, 49, 50, 52, 55, 60, 70])
    if r < 0.45:  # around 2,000 NIS, where 5% equals the 100 NIS fee cap
        return rng.choice([1500, 1800, 1900, 1990, 2000, 2100, 2200, 2500])
    if r < 0.75:
        return rng.choice(range(80, 1500, 10))
    return rng.choice(range(2500, 9000, 50))


CATEGORIES = ["furniture_electric_home", "clothing_footwear", "jewelry", "other"]


# Price limits for product kinds that would otherwise look absurd (flowers for 8,000 NIS).
EXCEPTION_MAX_PRICE = {"swimwear_underwear": 600, "food": 900, "medicine_supplements": 600, "perishable": 900,
                       "opened_software_media": 500}


def _jewelry_price(rng):
    """Around the 3,000 NIS jewelry threshold (reg. 2(7)) and the 50 NIS floor."""
    return rng.choice([45, 120, 250, 480, 900, 1500, 2500, 2900, 3000, 3100, 3500, 4800])


def sample_distance(rng):
    f = {}
    exc = "none" if rng.random() < 0.8 else rng.choice(PRODUCT_EXCEPTIONS[1:])
    f["product_exception"] = exc
    f["days_since_receipt"] = _days(rng, 14, 60) if rng.random() < 0.8 else rng.choice([20, 45, 90, 100, 115, 119, 125, 130])  # 4 calendar months = 120-123 days: avoid that grey zone
    # 14ג(ג)(1): the period runs from the later of receipt and the details document
    f["days_since_details_doc"] = None
    if f["days_since_receipt"] > 14 and rng.random() < 0.25:
        f["days_since_details_doc"] = rng.choice([3, 7, 10, 13, 14, 15, 16, 20])
    f["price"] = _price(rng)
    if exc == "jewelry_over_3000":
        f["price"] = rng.choice(range(3500, 9000, 100))
    prot = rng.random() < 0.25
    f["protected_consumer"] = prot
    # only matters for protected consumers; otherwise usually left unsaid
    f["had_phone_conversation"] = rng.random() < 0.5 if prot else rng.choice([True, False, None, None, None])
    resp = rng.choice(["not_asked_yet", "refused", "charged_fee", "charged_fee", "refund_delayed", "voucher_only"])
    f["business_response"] = resp
    f["fee_amount"] = None
    f["refund_days_waited"] = None
    if resp == "charged_fee":
        cap = min(0.05 * f["price"], 100)
        f["fee_amount"] = int(rng.choice([cap * 0.5, cap, cap * 1.5, cap * 3, 150, 250])) or 10
    if resp == "refund_delayed":
        f["refund_days_waited"] = _days(rng, 14, 40)
    return f


def sample_defect(rng):
    resp = rng.choice(["not_asked_yet", "refused", "charged_fee", "voucher_only"])
    return {
        "issue": rng.choice(["defect", "mismatch"]),
        "business_response": resp,
        "fee_amount": rng.choice([30, 50, 100, 200]) if resp == "charged_fee" else None,
    }


def sample_store(rng):
    cat = rng.choice(["furniture_electric_home", "clothing_footwear", "clothing_footwear", "jewelry", "other"])
    price = _jewelry_price(rng) if cat == "jewelry" else _price(rng)
    f = {"product_category": cat}
    f["days_since_purchase"] = _days(rng, 2 if cat in ("clothing_footwear", "jewelry") else 14, 30)
    f["price"] = price
    f["used_or_damaged"] = rng.random() < 0.15
    f["has_tag"] = (rng.random() < 0.8) if cat == "clothing_footwear" else None
    f["packaging_unopened"] = (rng.random() < 0.5) if cat == "other" else None
    f["product_exception"] = "none"
    if cat in ("clothing_footwear", "furniture_electric_home") and rng.random() < 0.25:
        f["product_exception"] = "swimwear_underwear" if cat == "clothing_footwear" else rng.choice(["custom_made", "assembled_furniture"])
    resp = rng.choice(["not_asked_yet", "refused", "charged_fee", "voucher_only", "refund_delayed"])
    f["business_response"] = resp
    f["fee_amount"] = None
    f["refund_days_waited"] = None
    if resp == "charged_fee":
        cap = min(0.05 * f["price"], 100)
        f["fee_amount"] = int(rng.choice([cap, cap * 2, 150])) or 10
    if resp == "refund_delayed":
        f["refund_days_waited"] = _days(rng, 7, 25)  # business days (reg. 4(a))
    return f


def sample_voucher(rng):
    f = {
        "validity_months": rng.choice([3, 6, 12, 18, 23, 24, 24, 24, 36, 36]),
        "sale_restriction": rng.random() < 0.25,
        "wants_cash_instead": rng.random() < 0.25,
        "face_value_below_paid": rng.random() < 0.1,
        "requires_invoice": rng.random() < 0.1,
        "voucher_value": None, "balance_left": None, "change_refused": None,
    }
    if rng.random() < 0.35:  # 14ז(ג): small balance back in cash
        val = rng.choice([150, 300, 500, 800, 1200, 1990, 2000, 2500, 4000])
        cap = min(0.05 * val, 100)
        f["voucher_value"] = val
        f["balance_left"] = max(1, int(rng.choice([cap * 0.5, cap, cap + 1, cap * 1.5, cap * 3])))
        f["change_refused"] = True
        f["wants_cash_instead"] = False
    return f


def sample_price_display(rng):
    f = {"price_excludes_vat": None, "foreign_currency_only": None, "sector_exception": False}
    if rng.random() < 0.2:  # flights, trips abroad, duty free: foreign currency only is allowed
        return dict(f, foreign_currency_only=True, sector_exception=True)
    f[rng.choice(["price_excludes_vat", "foreign_currency_only"])] = rng.random() < 0.6
    return f


def sample_shelf(rng):
    s = round(rng.choice([4.9, 9.9, 12.9, 19.9, 29.9, 49.9, 89.9, 149.9, 299.0]), 2)
    # Always charged MORE than the shelf price: nobody complains about paying less or the same.
    r = round(s + (rng.choice([2, 8, 1, 3, 5, 10, 20]) if rng.random() < 0.85 else 4), 2)
    return {"shelf_price": s, "register_price": r,
            "business_response": rng.choice(["not_asked_yet", "refused", "refused"])}


def sample_card_min(rng):
    m = rng.choice([20, 30, 40, 50, 100])
    acc = rng.random() < 0.8
    return {"accepts_cards": acc, "minimum_amount": m if acc else None, "purchase_amount": rng.randint(5, m - 1)}


def sample_subscription(rng):
    ch = rng.choice(["phone", "email", "registered_mail", "in_person", "website", "not_yet"])
    f = {"cancel_channel": ch, "business_demands_channel": rng.random() < 0.3,
         "charged_after_request": False, "days_since_request": None,
         "wants_refund_before_request": rng.random() < 0.15}
    if ch != "not_yet" and rng.random() < 0.55:
        f["charged_after_request"] = True
        f["days_since_request"] = _days(rng, 3 if ch != "registered_mail" else 6, 45)
    return f


def sample_fixed_term(rng):
    sector = rng.choice(["cellular", "gas", "other", "other", "other"])
    f = {"sector": sector, "auto_renewed": rng.random() < 0.8,
         "price_after_stated_in_advance": rng.random() < 0.3 if sector == "other" else None,
         "notice_given": rng.random() < 0.5,
         "extension_agreed_late": False, "price_raised_first_30_days": None}
    if rng.random() < 0.25:  # extension agreed after the notice window (13א)
        f.update(auto_renewed=None, notice_given=None, price_after_stated_in_advance=None,
                 extension_agreed_late=True, price_raised_first_30_days=rng.random() < 0.5)
    return f


def sample_technician(rng):
    d = rng.choice([30, 60, 90, 115, 120, 125, 150, 200, 230, 235, 250, 270, 290, 295, 310, 330, 360])  # skip exactly 240/300 ("חלפו" is ambiguous at the second)
    f = {"delay_minutes": d, "visit_outside_legal_hours": rng.random() < 0.1,
         "cancelled_late_by_business": rng.random() < 0.12,
         "business_response": rng.choice(["not_asked_yet", "refused"])}
    if f["cancelled_late_by_business"]:  # a cancelled visit has no arrival delay
        f.update(delay_minutes=None, visit_outside_legal_hours=False)
    if f["visit_outside_legal_hours"]:  # one problem per story
        f["delay_minutes"] = None
    return f


def sample_sign(rng):
    cat = rng.choice(CATEGORIES)
    price = _jewelry_price(rng) if cat == "jewelry" else _price(rng)
    return {"product_category": cat,
            "days_since_purchase": _days(rng, 2 if cat in ("clothing_footwear", "jewelry") else 14, 30),
            "price": price, "used_or_damaged": rng.random() < 0.1,
            "packaging_unopened": (rng.random() < 0.5) if cat == "other" else None,
            "sign_mentions_legal_exceptions": rng.random() < 0.5,
            "business_response": rng.choice(["not_asked_yet", "refused", "refused"])}


def sample_delivery(rng):
    f = {"delivery_kind": rng.choice(["late_date", "late_date", "timed_slot"]),
         "days_late": None, "wait_minutes": None, "business_response": None, "refund_days_waited": None}
    if f["delivery_kind"] == "timed_slot":
        f["wait_minutes"] = rng.choice([30, 60, 90, 115, 120, 125, 150, 200, 235, 250, 290, 310, 360])  # no exact 240/300
        return f
    f["days_late"] = rng.choice([-3, -1, 0, 1, 2, 5, 7, 10, 14, 21, 30])
    # before the date passes the only open question is whether this already counts as late
    resp = rng.choice(["not_asked_yet", "refused", "charged_fee", "refund_delayed"]) if f["days_late"] > 0 else "not_asked_yet"
    f["business_response"] = resp
    if resp == "refund_delayed":
        f["refund_days_waited"] = _days(rng, 14, 40)
    return f


SAMPLERS = {
    "DISTANCE_CANCEL": sample_distance, "DEFECT_CANCEL": sample_defect,
    "STORE_CANCEL": sample_store, "CREDIT_VOUCHER": sample_voucher,
    "PRICE_DISPLAY": sample_price_display, "SHELF_VS_REGISTER": sample_shelf,
    "CARD_MINIMUM": sample_card_min, "SUBSCRIPTION_CANCEL": sample_subscription,
    "FIXED_TERM_RENEWAL": sample_fixed_term, "TECHNICIAN_LATE": sample_technician,
    "NO_RETURNS_SIGN": sample_sign, "DELIVERY_DELAY": sample_delivery,
}


# A fact that only makes sense next to another fact: {fact: (other fact, its allowed values)}.
DEPENDS = {"fee_amount": ("business_response", ("charged_fee",)), "refund_days_waited": ("business_response", ("refund_delayed",)),
           "days_since_request": ("charged_after_request", (True,)), "voucher_value": ("change_refused", (True,)),
           "balance_left": ("change_refused", (True,)), "minimum_amount": ("accepts_cards", (True,)),
           "price_raised_first_30_days": ("extension_agreed_late", (True,)), "price_after_stated_in_advance": ("sector", ("other",)),
           "packaging_unopened": ("product_category", ("other",)), "has_tag": ("product_category", ("clothing_footwear",)),
           "days_late": ("delivery_kind", ("late_date",)), "wait_minutes": ("delivery_kind", ("timed_slot",))}


STORE_EXCEPTIONS = {"furniture_electric_home": ("none", "custom_made", "assembled_furniture"), "clothing_footwear": ("none", "custom_made", "swimwear_underwear"),
                    "jewelry": ("none", "custom_made"), "other": ("none", "custom_made", "medicine_supplements", "food", "perishable", "opened_software_media")}


def consistent(it, f):
    """No fact is left over from a situation that the other facts rule out (matters for contrast pairs)."""
    for k, (other, allowed) in DEPENDS.items():
        if f.get(k) is not None and f.get(other) not in allowed:
            return False
    exc = f.get("product_exception") or "none"
    if it == "STORE_CANCEL" and exc not in STORE_EXCEPTIONS.get(f.get("product_category"), (exc,)):
        return False
    if exc == "jewelry_over_3000" and (f.get("price") or 10 ** 6) <= 3000:
        return False
    resp = f.get("business_response")
    if it == "DEFECT_CANCEL" and (resp == "refund_delayed" or (resp == "charged_fee" and f.get("fee_amount") is None)):
        return False
    if it == "SUBSCRIPTION_CANCEL" and f.get("cancel_channel") == "not_yet" and f.get("charged_after_request"):
        return False
    if it == "SHELF_VS_REGISTER" or it == "TECHNICIAN_LATE" or it == "NO_RETURNS_SIGN":
        if resp not in (None, "not_asked_yet", "refused"):
            return False
    if it == "TECHNICIAN_LATE":  # one problem per story
        return (f.get("delay_minutes") is not None) + bool(f.get("visit_outside_legal_hours")) + bool(f.get("cancelled_late_by_business")) <= 1
    if it == "DELIVERY_DELAY":
        return (resp is None) == (f.get("delivery_kind") == "timed_slot") and resp != "voucher_only"
    if it == "FIXED_TERM_RENEWAL" and f.get("extension_agreed_late"):
        return f.get("auto_renewed") is None and f.get("notice_given") is None
    if it == "PRICE_DISPLAY" and f.get("sector_exception"):
        return f.get("price_excludes_vat") is None
    return True


def plausible(it, f):
    """Reject fact sets nobody would write about, or that cannot happen."""
    if not consistent(it, f):
        return False
    resp, price, fee = f.get("business_response"), f.get("price"), f.get("fee_amount")
    if resp == "agreed":
        return False  # nothing left to complain about
    if f.get("plan_in_days") is not None and resp != "not_asked_yet":
        return False  # a plan to contact the business makes sense only before contacting it
    if fee is not None and (fee < 5 or (price is not None and fee >= price)):
        return False
    if f.get("used_or_damaged") and f.get("packaging_unopened"):
        return False
    if it in ("DISTANCE_CANCEL", "STORE_CANCEL"):
        exc, cat = f.get("product_exception") or "none", f.get("product_category")
        if price is not None:
            if price > EXCEPTION_MAX_PRICE.get(exc, 10 ** 6) or (exc == "assembled_furniture" and price < 250):
                return False
        if exc in ("food", "perishable") and (f.get("days_since_receipt") or 0) > 10:
            return False
        if resp in ("refund_delayed", "charged_fee") and decide(it, dict(f, business_response="not_asked_yet")).verdict == "NOT_ENTITLED":
            return False  # the business approved a cancellation it did not owe: a different question
        doc = f.get("days_since_details_doc")
        if doc is not None and (resp == "refund_delayed" or (f.get("days_since_receipt") or 0) <= doc):
            return False
    if it in ("STORE_CANCEL", "NO_RETURNS_SIGN") and price is not None:
        if price > {"clothing_footwear": 3000, "other": 2000}.get(f.get("product_category"), 10 ** 6):
            return False
    if it == "CREDIT_VOUCHER":  # one problem per story
        v = f.get("validity_months")
        issues = [v is not None and v < 24, bool(f.get("sale_restriction")), bool(f.get("face_value_below_paid")),
                  bool(f.get("requires_invoice")), bool(f.get("wants_cash_instead")), bool(f.get("change_refused"))]
        return sum(issues) <= 1
    if it == "PRICE_DISPLAY" and f.get("sector_exception"):
        return bool(f.get("foreign_currency_only"))
    if it == "SHELF_VS_REGISTER" and None not in (f.get("shelf_price"), f.get("register_price")):
        return f["register_price"] > f["shelf_price"]
    if it == "CARD_MINIMUM" and None not in (f.get("minimum_amount"), f.get("purchase_amount")):
        return f["purchase_amount"] < f["minimum_amount"]
    if it == "SUBSCRIPTION_CANCEL":
        if f.get("business_demands_channel") and f.get("cancel_channel") == "in_person":
            return False
        return sum(bool(f.get(k)) for k in ("business_demands_channel", "charged_after_request", "wants_refund_before_request")) <= 1
    if it == "FIXED_TERM_RENEWAL" and f.get("auto_renewed") is False:
        return f.get("notice_given") is not True  # ended on time and was told: no complaint
    if it == "DELIVERY_DELAY" and f.get("days_late") is not None and f["days_late"] <= 0:
        return resp == "not_asked_yet"
    return True


def phrases(rng, it, f):
    """Wording of every time fact, chosen by code (see phrasing.py)."""
    out = {}
    plan = f.get("plan_in_days")
    if plan is not None:
        out["plan_in_days"] = plan_phrase(plan)
    pending = f.get("business_response") == "refund_delayed"
    asked = f.get("business_response") not in (None, "not_asked_yet")
    for k, event in (("days_since_receipt", "המוצר הגיע"), ("days_since_purchase", "המוצר נקנה")):
        if f.get(k) is not None:
            if plan is not None:
                out[k] = exact_phrase(f[k], event)
            elif pending or (asked and f.get("days_since_details_doc") is None and rng.random() < 0.5):
                out[k] = "ביקש/ה לבטל " + after_phrase(f[k], event)
            else:  # once the customer has asked, say that it was today: the day of the request is what counts
                out[k] = days_phrase(rng, f[k], event) + (", ורק היום ביקש/ה לבטל" if asked and f[k] > 0 else "")
    if f.get("days_since_details_doc") is not None:
        doc, event = f["days_since_details_doc"], "אישור ההזמנה עם כל פרטי העסקה הגיע רק אחרי המוצר,"
        dated = "והיום" in " ".join(out.values())  # one story has only one "today"
        out["days_since_details_doc"] = exact_phrase(doc, event) if dated or plan is not None else days_phrase(rng, doc, event)
    if (f.get("days_late") or 0) > 0 and pending:
        out["days_late"] = "המוצר לא הגיע. ביקש/ה לבטל " + after_phrase(f["days_late"], "עבר תאריך האספקה")
    elif (f.get("days_late") or 0) > 0:
        out["days_late"] = days_phrase(rng, f["days_late"], "תאריך האספקה שנקבע בהזמנה היה") + ", והמוצר עוד לא הגיע"
    if f.get("days_since_request") is not None:
        out["days_since_request"] = charge_phrase(rng, f["days_since_request"])
    for k in ("delay_minutes", "wait_minutes"):
        if f.get(k) is not None:
            out[k] = clock_phrase(rng, f[k])
    return out


# Background that keeps stories different from each other. Never affects the label.
SETTINGS = {
    "DEFECT_CANCEL": ["אוזניות", "כיסא משרדי", "שמלה לאירוע", "מיקסר", "תיק גב", "מנורה", "עגלת תינוק", "נעלי ספורט", "מדפסת", "שטיח", "שעון יד", "כורסה", "מקלדת", "וילון מוכן", "משחק לילדים"],
    "PRICE_DISPLAY": ["מצלמה", "תיק יד", "כלי עבודה", "מזגן נייד", "קורקינט", "סט סירים", "עט יוקרתי", "ציוד קמפינג", "מסך מחשב", "משקפי שמש", "כרטיס מסך", "מכונת קפה", "גיטרה", "אופניים"],
    "SHELF_VS_REGISTER": ["שמפו", "גבינה", "חיתולים", "צעצוע", "ספר", "מגבות", "קפה", "סוללות", "יין", "אבקת כביסה", "מחברות", "נרות"],
    "CARD_MINIMUM": ["קיוסק", "מכולת", "בית קפה", "מספרה", "חנות פרחים", "פלאפל", "מאפייה", "חנות טבע", "סנדלר", "חנות ספרים יד שנייה", "מכבסה"],
    "SUBSCRIPTION_CANCEL": ["חדר כושר", "שירות סטרימינג", "אינטרנט ביתי", "עיתון", "אפליקציית היכרויות", "סטודיו לפילאטיס", "חבילת טלוויזיה", "אפליקציית לימוד שפות", "מנוי לארוחות מוכנות"],
    "TECHNICIAN_LATE": ["טכנאי אינטרנט", "טכנאי מזגנים", "טכנאי מקרר", "טכנאי מכונת כביסה", "מתקין טלוויזיה", "טכנאי תנור", "נציג של חברת הכבלים", "טכנאי דוד שמש"],
    "CREDIT_VOUCHER": ["חנות בגדים", "חנות צעצועים", "חנות כלי בית", "חנות נעליים", "חנות מתנות", "חנות אלקטרוניקה", "חנות ספרים", "חנות ציוד ספורט"],
    "DELIVERY_DELAY": ["ספה", "מקרר", "שולחן כתיבה", "מיטת תינוק", "אופניים", "מכונת כביסה", "ארון", "טלוויזיה", "מזרן", "הליכון", "תנור", "כיסאות לפינת אוכל"],
}
FIXED_SETTINGS = {"cellular": ["חבילת סלולר"], "gas": ["ספק הגז"],
                  "other": ["חדר כושר", "אינטרנט ביתי", "עיתון", "שירות סטרימינג", "חבילת טלוויזיה", "שירות גיבוי בענן", "מנוי לבר מים"]}

ABROAD = ["כרטיס טיסה", "חבילת נופש בחו\"ל", "בושם בדיוטי פרי בשדה התעופה", "שוקולדים בדיוטי פרי בשדה התעופה"]


# A kind of product, not a price list: the writer picks the exact item that fits the price.
KINDS = {"furniture_electric_home": ["משהו למטבח", "משהו לסלון", "משהו לחדר שינה", "משהו למרפסת", "משהו לחדר עבודה", "תאורה", "שעון", "מוצר לתינוק או לחדר ילדים",
                                     "מוצר אלקטרוניקה", "משהו לחדר אמבטיה", "מוצר לניקיון הבית", "רהיט"],
         "clothing_footwear": ["מעיל", "שמלה", "מכנסיים", "נעליים", "חולצה", "סוודר", "חליפה", "סנדלים", "חצאית", "מגפיים"],
         "jewelry": ["טבעת", "עגילים", "שרשרת", "צמיד", "תליון"],
         "other": ["צעצוע", "ספר או סט ספרים", "קוסמטיקה", "ציוד ספורט", "כלי נגינה", "ציוד לחיות מחמד", "ציוד קמפינג", "ציוד אמנות", "משחק קופסה", "ציוד משרדי", "תיק"]}


def setting_pool(it, f):
    if it in ("STORE_CANCEL", "NO_RETURNS_SIGN"):
        return None if (f.get("product_exception") or "none") != "none" else KINDS[f["product_category"]]
    if it == "DISTANCE_CANCEL":
        return None if (f.get("product_exception") or "none") != "none" else [x for v in KINDS.values() for x in v]
    if it == "SHELF_VS_REGISTER" and max(f.get("shelf_price") or 0, f.get("register_price") or 0) > 60:
        return ["סיר", "תיק גב", "סט מצעים", "מאוורר", "נעלי בית לכל המשפחה", "קומקום", "משחק קופסה", "בושם", "מטרייה ומעיל גשם"]
    if it == "FIXED_TERM_RENEWAL":
        return FIXED_SETTINGS[f["sector"]]
    if it == "PRICE_DISPLAY" and f.get("sector_exception"):
        return ABROAD
    return SETTINGS.get(it)


# ------------------------------------------------------------------ personas
PERSONAS = {
    "age": ["סטודנטית בת 23", "אבא בן 38", "פנסיונרית בת 71", "בן 67", "אמא בת 45", "חייל בן 20", "עולה חדשה בת 30 (כותבת בעברית פשוטה ותקינה)"],
    "channel": ["הודעת וואטסאפ לחברה", "פוסט בקבוצת פייסבוק של צרכנות", "שאלה בפורום", "שאלה לצ'אט שעוזר לצרכנים", "הודעה קולית מתומללת"],
    "tone": ["כועס", "מבולבל", "רגוע וענייני", "לחוץ", "עם הומור"],
    "noise": ["בלי פרטים מיותרים", "בלי פרטים מיותרים", "DETAIL", "עם סלנג"],
    "opening": ["ישר לעניין, בלי ברכה", "ברכה קצרה של מילה אחת", "פתיחה בשאלה", "פתיחה ישר במה שקרה", "פתיחה במוצר או בשירות",
                "פתיחה במשפט קצר ומאופק על ההרגשה"],
    "length": ["קצר (2-3 משפטים)", "בינוני (4-6 משפטים)", "ארוך (7-9 משפטים)"],
    "question": ["אם מגיע לו/לה משהו", "אם מותר לעסק לעשות את זה", "אם יש מה לעשות", "מי צודק", "מה כדאי לעשות עכשיו",
                 "בלי שאלה ישירה, רק מבקש/ת עצה"],
}

# One example ending per story instead of a fixed list in the prompt, which the writer kept copying.
# {male|female} is resolved by the writer's gender.
CLOSERS = {
    "אם מגיע לו/לה משהו": ["מגיע לי משהו במקרה כזה?", "יש לי פה איזו זכות?", "אני {יכול|יכולה} לדרוש מהם משהו?", "זה משהו שמגיע לי או שאני טועה?"],
    "אם מותר לעסק לעשות את זה": ["זה חוקי בכלל?", "הם יכולים לעשות דבר כזה?", "מותר להם?", "זה בסדר מצידם?"],
    "אם יש מה לעשות": ["אפשר לעשות עם זה משהו?", "יש טעם לפנות אליהם?", "זה אבוד?", "אפשר עוד לתקן את זה?"],
    "מי צודק": ["אני {צודק|צודקת} או הם?", "אני טועה פה?", "הצדק איתי?", "הם צודקים?"],
    "מה כדאי לעשות עכשיו": ["כדאי לי לעשות עם זה משהו או לוותר?", "איך הייתם פועלים?", "מה הצעד הבא?", "לפנות אליהם או לעזוב את זה?"],
    "בלי שאלה ישירה, רק מבקש/ת עצה": ["תגידו לי מה אתם חושבים.", "רוצה להבין מה הכללים.", "מי שמכיר את הנושא, שיכתוב לי.", "{צריך|צריכה} כיוון."],
}
MALE_AGES = {"אבא בן 38", "בן 67", "חייל בן 20"}


def gender(age):
    return "זכר" if age in MALE_AGES else "נקבה"


def allowed_questions(it, f):
    """Before the customer contacted the business there is no dispute: asking "who is right"
    would push the writer to invent a refusal."""
    if it == "OFF_TOPIC":
        return []
    qs = list(PERSONAS["question"])
    if f.get("business_response") == "not_asked_yet" or f.get("cancel_channel") == "not_yet":
        qs.remove("מי צודק")
        if it in ("DISTANCE_CANCEL", "STORE_CANCEL", "DEFECT_CANCEL", "SUBSCRIPTION_CANCEL"):
            qs.remove("אם מותר לעסק לעשות את זה")
    return qs


def _question(rng, it, f, p):
    qs = allowed_questions(it, f)
    p["question"] = rng.choice(qs) if qs else None
    p["closer"] = rng.choice(CLOSERS[p["question"]]) if qs else None


def _fix_gender(p):
    if p["closer"]:
        p["closer"] = re.sub(r"\{(.*?)\|(.*?)\}", lambda m: m[1] if p["age"] in MALE_AGES else m[2], p["closer"])


# Chosen by code: left alone, the writer keeps returning to the same two or three details.
SIDE_DETAILS = ["הגשם לא הפסיק", "אחות שמתחתנת בקרוב", "שיפוץ אצל השכנים", "נסיעה ארוכה באוטובוס", "מעבר דירה", "חתול שמפיל דברים",
                "יום הולדת במשפחה", "התחלה של עבודה חדשה", "ילד חולה בבית", "חניה שלא מוצאים", "אח שחזר מטיול", "ארוחת שישי אצל ההורים",
                "אופניים שנגנבו", "שכנה שנתנה עצה", "תקופת חגים", "קורס שחייה", "גינה שהתחילה לפרוח", "חברה שגרה רחוק",
                "משמרת לילה", "תור ארוך אצל הרופא", "מבחן נהיגה", "כאב גב", "מזגן שלא עובד", "נכד שלומד לקרוא"]

PROTECTED_AGES = ["פנסיונרית בת 71", "בן 67", "עולה חדשה בת 30 (כותבת בעברית פשוטה ותקינה)"]


def sample_persona(rng, facts=None, issue_type=None):
    p = {k: rng.choice(v) for k, v in PERSONAS.items()}
    if p["noise"] == "DETAIL":
        p["noise"] = f"עם פרט צדדי קצר שלא קשור לעסקה: {rng.choice(SIDE_DETAILS)}"
    if p["noise"] == "בלי פרטים מיותרים":  # a long text without details invites invented facts
        p["length"] = rng.choice(PERSONAS["length"][:2])
    _question(rng, issue_type, facts or {}, p)
    prot = (facts or {}).get("protected_consumer")
    if prot is True:  # persona must agree with the fact (65+ / new immigrant)
        p["age"] = rng.choice(PROTECTED_AGES)
    elif prot is False:  # and must not contradict it
        p["age"] = rng.choice([a for a in PERSONAS["age"] if a not in PROTECTED_AGES])
    _fix_gender(p)
    return p


# Seeds for the non-deep classes: a short topic the writer expands into a story.
REFER_SEEDS = {
    "REF_REMOTE_SERVICE_CANCEL": ["הזמנתי באתר טיפול ספא חד-פעמי ורוצה לבטל", "הזמנתי צלם לאירוע בטלפון ורוצה לבטל", "הזמנתי דרך אפליקציה ניקיון חד-פעמי לבית ורוצה לבטל",
                                   "סגרתי בטלפון הובלת דירה ורוצה לבטל", "הזמנתי באתר סדנת בישול לערב אחד ורוצה לבטל"],
    "REF_DOOR_TO_DOOR": ["מוכר הגיע הביתה ומכר לי מסנן מים", "נציג דפק בדלת ומכר לי מנוי לעיתון", "איש מכירות בא הביתה ומכר לאמא שלי שואב אבק יקר",
                         "נציג בא עד הדלת והחתים אותי על מערכת אזעקה", "מישהו עבר בין הדירות ומכר לי סט ספרים"],
    "REF_SALES_EVENT": ["קניתי סירים בכנס מכירה במלון", "בהרצאה על בריאות מכרו לי מזרן", "הזמינו אותי לערב עם ארוחה ושם מכרו לי כורסת עיסוי",
                        "בטיול מאורגן עצרו אותנו במצגת מכירה וקניתי שמיכה", "במפגש הדגמה באולם קניתי מכשיר לטיהור אוויר"],
    "REF_COURSE_TRIP_IN_STORE": ["נרשמתי לקורס אנגלית בסניף ורוצה לבטל", "קניתי טיול מאורגן במשרד של סוכנות ורוצה לבטל", "נרשמתי במקום לקורס צילום ורוצה לבטל",
                                 "נרשמתי במשרד לקורס פסיכומטרי ורוצה לבטל", "קניתי בסוכנות נסיעות נופש בארץ ורוצה לבטל"],
    "REF_NEW_CAR": ["הזמנתי רכב חדש מהיבואן ורוצה לבטל לפני המסירה", "חתמתי באולם התצוגה על רכב חדש והתחרטתי", "שילמתי מקדמה על רכב חדש ורוצה לבטל",
                    "הזמנתי רכב חשמלי חדש והמסירה עוד לא הייתה, רוצה לבטל"],
    "REF_GIFT_CARD": ["קיבלתי גיפט קארד במתנה ופג לו התוקף", "תו קנייה שקיבלתי במתנה לא מתקבל בחנות", "קיבלתי מהעבודה שובר מתנה והרשת אומרת שהוא לא תקף",
                      "נשארה יתרה בגיפט קארד ולא נותנים לי להשתמש בה", "אי אפשר להשתמש בשובר מתנה על מוצרים במבצע"],
    "REF_MISLEADING_AD": ["בפרסומת היה כתוב שהמוצר עמיד במים והוא לא", "הפרסומת הבטיחה הנחה שלא קיימת בחנות", "בפרסומת נראה שמקבלים שני מוצרים והגיע אחד כי ככה כתוב באותיות הקטנות",
                          "פרסמו שהמלאי מוגבל להיום בלבד והמבצע נמשך חודש", "בשלט כתוב חינם ובפועל צריך לקנות משהו"],
    "REF_CANCEL_MISREPRESENTATION": ["המוכר אמר שהמוצר מקורי והתברר שהוא חיקוי ואני רוצה לבטל", "המוכר הבטיח שהמחשב חדש והתברר שהוא מחודש ואני רוצה לבטל",
                                     "אמרו לי שהספה מעור אמיתי וזה דמוי עור ואני רוצה לבטל", "המוכר אמר שהמכשיר מתאים לטלפון שלי וזה לא נכון ואני רוצה לבטל"],
    "REF_PRICE_TAGGING": ["בסופר אין מחירים על המוצרים בכלל", "במדף לא מופיע מחיר ליחידת מידה", "בחנות בגדים צריך לשאול את המוכרת כמה כל דבר עולה",
                          "בחלון הראווה אין מחירים על כלום", "בחנות צעצועים חצי מהמוצרים בלי מדבקת מחיר"],
    "REF_EXIT_FEE": ["רוצים לגבות ממני קנס יציאה מחדר הכושר", "חברת האינטרנט דורשת קנס על יציאה מוקדמת", "רוצים ממני תשלום על ניתוק מהטלוויזיה לפני הזמן",
                     "הסטודיו דורש תשלום על ההנחות שקיבלתי אם אפרוש", "חברת הסלולר רוצה קנס כי עזבתי באמצע"],
    "REF_LOYALTY_CLUB": ["מועדון הלקוחות שינה את ההטבות", "המועדון נסגר והנקודות שלי נמחקו", "הורידו את ערך הנקודות במועדון בלי להודיע",
                         "ביטלו את הטבת יום ההולדת במועדון ששילמתי עליו", "המועדון התחיל לדרוש דמי חבר"],
    "REF_MEDICAL_SERVICE": ["נרשמתי לטיפולי שיניים בתשלום חודשי ורוצה להפסיק", "יש לי מנוי למרפאה אסתטית ורוצה להפסיק", "סדרת טיפולי פיזיותרפיה בתשלום חודשי ורוצה להפסיק",
                            "עושה סדרה של טיפולי לייזר רפואיים ורוצה להפסיק באמצע", "מעקב חודשי אצל דיאטנית קלינית ורוצה להפסיק"],
    "REF_SPAM": ["ביטלתי מנוי ועדיין שולחים לי הודעות פרסום", "מקבלת מסרונים פרסומיים בלי שאישרתי", "ביקשתי להסיר אותי מרשימת הדיוור וממשיכים לשלוח מיילים",
                 "חנות שקניתי בה פעם אחת שולחת לי פרסומות כל יום", "מתקשרים אליי עם הקלטות פרסומיות"],
    "REF_WARRANTY": ["המחשב התקלקל בתוך שנת האחריות והמעבדה מסרבת לתקן", "כמה זמן אחריות יש על מכונת כביסה", "המקרר בתיקון כבר הרבה זמן במסגרת האחריות",
                     "איבדתי את תעודת האחריות של התנור והוא התקלקל", "המעבדה רוצה כסף על תיקון באחריות"],
    "REF_OLD_APPLIANCE_PICKUP": ["קניתי מקרר חדש ולא לקחו את הישן", "המובילים של מכונת הכביסה החדשה סירבו לקחת את הישנה", "רוצים ממני כסף כדי לפנות את התנור הישן כשמביאים חדש",
                                 "קניתי מזגן חדש ואמרו שהפינוי של הישן עליי"],
    "OUT_OF_DOMAIN": ["הטיסה שלי בוטלה ורוצה פיצוי", "הבנק גבה עמלה לא מוצדקת", "חברת הביטוח לא משלמת על תאונה",
                      "חשבון החשמל גבוה מדי", "בעל הדירה לא מחזיר פיקדון", "המעסיק לא שילם שעות נוספות", "קיבלתי דוח חניה לא מוצדק",
                      "חשבון המים קפץ פי שלושה", "הבנק סירב לבקשת הלוואה", "המזוודה שלי אבדה בטיסה"],
    "OFF_TOPIC": ["ממליצים על מסעדה טובה בתל אביב?", "איך מתכוננים למבחן בסטטיסטיקה", "מישהו יודע מתי פתוח הדואר בשישי?",
                  "מה עדיף לקנות, אייפון או גלקסי?", "איזה צבע לצבוע את חדר הילדים?", "איך מוציאים כתם קפה מחולצה לבנה?", "מחפשת רעיון למתנה לחברה",
                  "איזה מסלול טיול מתאים לילדים קטנים?", "כמה זמן לבשל אורז מלא?", "איזו סדרה כדאי לראות עכשיו?"],
}
assert set(REFER_SEEDS) == set(REFER_CLASSES) | set(OTHER_CLASSES)


# ------------------------------------------------------------------ main API
def _scenario_id(issue_type, facts, idx):
    h = hashlib.md5(json.dumps([issue_type, facts, idx], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return f"{issue_type[:6]}-{h[:8]}"


# Facts whose absence the remaining facts would reveal anyway (e.g. "30 days late" reveals a dated delivery).
NOT_DELETABLE = {"delivery_kind", "sector", "extension_agreed_late", "cancelled_late_by_business", "visit_outside_legal_hours"}


def _maybe_delete(rng, issue_type, facts, p):
    """With probability p, delete one fact so that the verdict becomes MISSING_INFO."""
    if rng.random() >= p:
        return facts, None
    keys = [k for k, v in facts.items() if v is not None and k not in NOT_DELETABLE]
    if facts.get("business_response") == "refund_delayed":  # the cancellation was approved: only the waiting time is open
        keys = [k for k in keys if k == "refund_days_waited"]
    rng.shuffle(keys)
    for k in keys:
        g = dict(facts, **{k: None})
        if issue_type == "CARD_MINIMUM":
            g["minimum_amount"] = None  # a stated minimum would reveal that cards are accepted
        if issue_type == "CREDIT_VOUCHER" and k in ("validity_months", "sale_restriction"):
            g["validity_months"] = g["sale_restriction"] = None
        if decide(issue_type, g).verdict == "MISSING_INFO" and _matters(issue_type, g):
            return g, k
    return facts, None


_PROBE = {"days": [0, 1, 2, 3, 10, 14, 15, 60, 200], "minutes": [30, 130, 250, 310], "fee": [1, 5, 60, 150], "price": [30, 200, 4000], "months": [6, 24]}


def _matters(it, f):
    """True if the missing fact can still change the verdict (otherwise it is not really missing)."""
    if f.get("days_since_details_doc") is not None:
        return False  # the document date already bounds the delivery date
    if (f.get("balance_left") or 0) > 100:
        return False  # above 100 NIS no cash is due, whatever the voucher was worth
    seen = set()
    for k in decide(it, f).missing_facts:
        typ, allowed, _ = FACTS[it][k]
        vals = allowed or ([True, False] if typ == "bool" else next((v for p, v in _PROBE.items() if p in k), [1, 5, 50, 500]))
        for v in vals:
            d = decide(it, dict(f, **{k: v}))
            seen.add(d.verdict)
    return len(seen - {"MISSING_INFO"}) > 1 or it in ("SHELF_VS_REGISTER", "PRICE_DISPLAY", "CREDIT_VOUCHER")


SALE_CLASSES = ("STORE_CANCEL", "NO_RETURNS_SIGN")
PLAN_CLASSES = ("DISTANCE_CANCEL", "STORE_CANCEL", "NO_RETURNS_SIGN")


def _plan(rng, it, f, p=0.3):
    """When the customer plans to contact the business. Drawn for every verdict alike, so that
    a plan gives no hint about the answer; about half of the plans sit right on the deadline."""
    if f.get("business_response") != "not_asked_yet" or rng.random() >= p:
        return None
    left = days_left(it, f)
    if left is not None and 0 <= left <= 10 and rng.random() < 0.6:
        return max(1, left + rng.choice([0, 1]))
    return rng.choice([1, 1, 2, 3, 4, 7])


def sample_scenario(rng, issue_type, idx=0, p_missing=0.2):
    setting = None
    if issue_type in SAMPLERS:
        facts = SAMPLERS[issue_type](rng)
        while not plausible(issue_type, facts):
            facts = SAMPLERS[issue_type](rng)
        facts, deleted = _maybe_delete(rng, issue_type, facts, p_missing)
        if issue_type in PLAN_CLASSES:
            facts["plan_in_days"] = _plan(rng, issue_type, facts)
        if issue_type in SALE_CLASSES:  # drawn for every verdict alike, so a sale gives no hint about the answer
            facts["on_sale"] = True if rng.random() < 0.25 else None
        pool = setting_pool(issue_type, facts)
        setting = rng.choice(pool) if pool else None
        seed = None
    else:
        facts, deleted = {}, None
        seed = rng.choice(REFER_SEEDS[issue_type])
    dec = decide(issue_type, facts)
    group = hashlib.md5(json.dumps([issue_type, facts, seed, setting], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    return {
        "scenario_id": _scenario_id(issue_type, facts, idx),
        "group_id": group,  # identical fact sets share a group -> same split side
        "issue_type": issue_type,
        "facts": facts,
        "deleted_fact": deleted,
        "setting": setting,
        "phrases": phrases(rng, issue_type, facts),
        "seed": seed,
        "persona": sample_persona(rng, facts, issue_type),
        "label": dec.to_dict(),
    }


def sample_dataset(n_deep_per_class=300, n_other_per_class=40, seed=13, p_missing=0.35, max_tries=60):
    """Verdict-balanced sampling: per class, fill an equal quota for every verdict
    the class can produce (rejection sampling), so no verdict dominates."""
    rng = random.Random(seed)
    out = []
    for c in DEEP_CLASSES:
        pool = {}
        for i in range(n_deep_per_class * max_tries // 4):
            s = sample_scenario(rng, c, i, p_missing)
            pool.setdefault(s["label"]["verdict"], []).append(s)
        quota = n_deep_per_class // len(pool)
        picked = []
        for v, items in sorted(pool.items(), key=lambda kv: len(kv[1])):
            take = min(quota, len(items))
            picked += items[:take]
            # redistribute unused quota to the remaining verdicts
            left = len(pool) - len({x["label"]["verdict"] for x in picked})
            if left:
                quota = (n_deep_per_class - len(picked)) // left
        out += picked
    for c in list(REFER_CLASSES) + list(OTHER_CLASSES):
        for i in range(n_other_per_class):
            out.append(sample_scenario(rng, c, i))
    return out


# ------------------------------------------------------------------ contrast pairs
def contrast_of(rng, scn, tries=40):
    """Change ONE fact so that the verdict flips (Gardner et al., 2020)."""
    it, f = scn["issue_type"], scn["facts"]
    if it not in SAMPLERS:
        return None
    base = scn["label"]["verdict"]
    keys = [k for k, v in f.items() if v is not None and k not in ("plan_in_days", "on_sale")]
    if not keys:
        return None
    for _ in range(tries):
        k = rng.choice(keys)
        v = f[k]
        if isinstance(v, bool):
            nv = not v
        elif isinstance(v, (int, float)):
            nv = type(v)(v + rng.choice([-3, -2, -1, 1, 2, 3]) * (1 if v < 50 else max(1, int(v * 0.05))))
            if nv < 0:
                continue
        else:
            kind, allowed, _ = FACTS[it][k]
            if not allowed:
                continue
            nv = rng.choice([a for a in allowed if a != v])
        g = dict(f, **{k: nv})
        d = decide(it, g)
        if d.verdict != base and d.verdict != "MISSING_INFO":
            if not plausible(it, g):
                continue
            pair = copy.deepcopy(scn)
            pair["facts"] = g
            new, same_resp = phrases(rng, it, g), k != "business_response"
            pair["phrases"] = {n: scn.get("phrases", {}).get(n, t) if n != k and same_resp else t for n, t in new.items()}
            if sum("והיום" in t for t in pair["phrases"].values()) > 1:
                continue  # two different "today" dates
            pool = setting_pool(it, g)
            if pair["setting"] not in (pool or [None]):
                pair["setting"] = rng.choice(pool) if pool else None
            if k == "protected_consumer":
                pair["persona"]["age"] = sample_persona(rng, g, it)["age"]
            if k == "protected_consumer" or pair["persona"]["question"] not in allowed_questions(it, g):
                _question(rng, it, g, pair["persona"])
                _fix_gender(pair["persona"])
            pair["label"] = d.to_dict()
            pair["scenario_id"] = scn["scenario_id"] + "-c"
            pair["group_id"] = hashlib.md5(json.dumps([it, g, None, pair.get("setting")], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
            pair["changed_fact"] = {"name": k, "from": v, "to": nv}
            return pair
    return None
