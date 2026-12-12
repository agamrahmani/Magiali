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

from .rules import decide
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


EXCEPTION_PRODUCTS = {
    "custom_made": ["ספה בעיצוב אישי לפי מידה", "וילונות לפי מידה", "ארון בהזמנה אישית"],
    "swimwear_underwear": ["בגד ים", "הלבשה תחתונה", "ביקיני"],
    "food": ["סל מזון", "עוגה", "קפסולות קפה"],
    "medicine_supplements": ["תוספי תזונה", "ויטמינים", "אבקת חלבון"],
    "perishable": ["פרחים", "פירות מארז"],
    "opened_software_media": ["משחק מחשב שנפתח", "תוכנה שהותקנה"],
    "jewelry_over_3000": ["טבעת יהלום ב-5,000 ש\"ח", "שרשרת זהב ב-4,200 ש\"ח"],
    "assembled_furniture": ["מיטה שהורכבה בבית", "ארון שהורכב בבית"],
}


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
    f["had_phone_conversation"] = rng.random() < 0.5 if prot else rng.choice([True, False])
    resp = rng.choice(["not_asked_yet", "refused", "charged_fee", "charged_fee", "agreed", "refund_delayed", "voucher_only"])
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
    resp = rng.choice(["not_asked_yet", "refused", "charged_fee", "agreed", "voucher_only"])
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
    f["product_exception"] = "none" if rng.random() < 0.85 else rng.choice(["swimwear_underwear", "custom_made", "assembled_furniture"])
    resp = rng.choice(["not_asked_yet", "refused", "charged_fee", "agreed", "voucher_only", "refund_delayed"])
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
        "validity_months": rng.choice([3, 6, 12, 18, 23, 24, 24, 36, None]),
        "sale_restriction": rng.choice([True, False, False, None]),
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
    kind = rng.choice(["vat", "fx"])
    f = {"price_excludes_vat": None, "foreign_currency_only": None, "sector_exception": rng.random() < 0.15}
    f["price_excludes_vat" if kind == "vat" else "foreign_currency_only"] = rng.random() < 0.65
    return f


def sample_shelf(rng):
    s = round(rng.choice([4.9, 9.9, 12.9, 19.9, 29.9, 49.9, 89.9, 149.9, 299.0]), 2)
    # register never below shelf: nobody complains about paying less
    r = round(s + rng.choice([0, 0, 1, 3, 5, 10, 20]), 2) if rng.random() < 0.85 else s
    return {"shelf_price": s, "register_price": max(r, 0.9),
            "business_response": rng.choice(["not_asked_yet", "refused", "refused", "agreed"])}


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
         "business_response": rng.choice(["not_asked_yet", "refused", "agreed"])}
    if f["cancelled_late_by_business"]:  # a cancelled visit has no arrival delay
        f.update(delay_minutes=None, visit_outside_legal_hours=False)
    return f


def sample_sign(rng):
    cat = rng.choice(CATEGORIES)
    price = _jewelry_price(rng) if cat == "jewelry" else _price(rng)
    return {"product_category": cat,
            "days_since_purchase": _days(rng, 2 if cat in ("clothing_footwear", "jewelry") else 14, 30),
            "price": price, "used_or_damaged": rng.random() < 0.1,
            "packaging_unopened": (rng.random() < 0.5) if cat == "other" else None,
            "sign_mentions_legal_exceptions": rng.random() < 0.5,
            "business_response": rng.choice(["not_asked_yet", "refused", "refused", "agreed"])}


def sample_delivery(rng):
    f = {"delivery_kind": rng.choice(["late_date", "late_date", "timed_slot"]),
         "days_late": None, "wait_minutes": None, "business_response": None, "refund_days_waited": None}
    if f["delivery_kind"] == "timed_slot":
        f["wait_minutes"] = rng.choice([30, 60, 90, 115, 120, 125, 150, 200, 235, 250, 290, 310, 360])  # no exact 240/300
        return f
    f["days_late"] = rng.choice([-3, -1, 0, 1, 2, 5, 7, 10, 14, 21, 30])
    resp = rng.choice(["not_asked_yet", "refused", "charged_fee", "agreed", "refund_delayed"])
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

# ------------------------------------------------------------------ personas
PERSONAS = {
    "age": ["סטודנטית בת 23", "אבא בן 38", "פנסיונרית בת 71", "בן 67", "אמא בת 45", "חייל בן 20", "עולה חדשה בת 30 (עברית לא מושלמת)"],
    "channel": ["הודעת וואטסאפ לחברה", "פוסט בקבוצת פייסבוק של צרכנות", "שאלה בפורום", "מייל לשירות הלקוחות", "הודעה קולית מתומללת"],
    "tone": ["כועס", "מבולבל", "רגוע ועניני", "לחוץ", "עם הומור"],
    "noise": ["בלי פרטים מיותרים", "עם פרט צדדי לא קשור", "עם כמה שגיאות כתיב", "עם סלנג"],
    "length": ["קצר (2-3 משפטים)", "בינוני (4-6 משפטים)", "ארוך (7-10 משפטים)"],
}


PROTECTED_AGES = ["פנסיונרית בת 71", "בן 67", "עולה חדשה בת 30 (עברית לא מושלמת)"]


def sample_persona(rng, facts=None):
    p = {k: rng.choice(v) for k, v in PERSONAS.items()}
    prot = (facts or {}).get("protected_consumer")
    if prot is True:  # persona must agree with the fact (65+ / new immigrant)
        p["age"] = rng.choice(PROTECTED_AGES)
    elif prot is False:  # and must not contradict it
        p["age"] = rng.choice([a for a in PERSONAS["age"] if a not in PROTECTED_AGES])
    return p


# Seeds for the non-deep classes: a short topic the writer expands into a story.
REFER_SEEDS = {
    "REF_REMOTE_SERVICE_CANCEL": ["הזמנתי באתר טיפול ספא ורוצה לבטל", "הזמנתי צלם לאירוע בטלפון ורוצה לבטל"],
    "REF_DOOR_TO_DOOR": ["מוכר הגיע הביתה ומכר לי מסנן מים", "נציג דפק בדלת ומכר מנוי לעיתון"],
    "REF_SALES_EVENT": ["קניתי סירים בכנס מכירה במלון", "בהרצאה על בריאות מכרו לי מזרן"],
    "REF_COURSE_TRIP_IN_STORE": ["נרשמתי לקורס אנגלית בסניף ורוצה לבטל", "קניתי טיול מאורגן בסוכנות ורוצה לבטל"],
    "REF_NEW_CAR": ["הזמנתי רכב חדש מהיבואן ורוצה לבטל לפני המסירה"],
    "REF_GIFT_CARD": ["קיבלתי גיפט קארד שפג תוקפו", "תו קנייה במתנה לא מתקבל בחנות"],
    "REF_MISLEADING_AD": ["בפרסומת היה כתוב שהמוצר עמיד במים והוא לא", "הפרסומת הבטיחה הנחה שלא קיימת"],
    "REF_CANCEL_MISREPRESENTATION": ["המוכר אמר שהמוצר מקורי והתברר שהוא חיקוי ואני רוצה לבטל"],
    "REF_PRICE_TAGGING": ["בסופר אין מחירים על המוצרים בכלל", "במדף לא מופיע מחיר ליחידת מידה"],
    "REF_EXIT_FEE": ["רוצים לגבות ממני קנס יציאה מחדר הכושר", "חברת האינטרנט דורשת קנס על יציאה מוקדמת"],
    "REF_LOYALTY_CLUB": ["מועדון הלקוחות שינה את ההטבות", "המועדון נסגר והנקודות שלי נמחקו"],
    "REF_MEDICAL_SERVICE": ["נרשמתי לטיפולי שיניים בתשלום חודשי ורוצה לבטל", "מנוי למרפאה אסתטית"],
    "REF_SPAM": ["ביטלתי מנוי ועדיין שולחים לי הודעות פרסום", "מקבלת SMS פרסומי בלי שאישרתי"],
    "REF_WARRANTY": ["המחשב התקלקל בתוך שנת האחריות והמעבדה מסרבת", "כמה זמן אחריות יש על מכונת כביסה"],
    "REF_OLD_APPLIANCE_PICKUP": ["קניתי מקרר חדש ולא לקחו את הישן"],
    "OUT_OF_DOMAIN": ["הטיסה שלי בוטלה ורוצה פיצוי", "הבנק גבה עמלה לא מוצדקת", "חברת הביטוח לא משלמת על תאונה",
                      "חשבון החשמל גבוה מדי", "בעל הדירה לא מחזיר פיקדון", "המעסיק לא שילם שעות נוספות"],
    "OFF_TOPIC": ["ממליצים על מסעדה טובה בתל אביב?", "איך מתכוננים למבחן בסטטיסטיקה", "מישהו יודע מתי פתוח הדואר בשישי?",
                  "מה עדיף לקנות, אייפון או גלקסי?", "איזה צבע לצבוע את חדר הילדים?"],
}
assert set(REFER_SEEDS) == set(REFER_CLASSES) | set(OTHER_CLASSES)


# ------------------------------------------------------------------ main API
def _scenario_id(issue_type, facts, idx):
    h = hashlib.md5(json.dumps([issue_type, facts, idx], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return f"{issue_type[:6]}-{h[:8]}"


# Facts whose absence the remaining facts would reveal anyway (e.g. "30 days late" reveals a dated delivery).
NOT_DELETABLE = {"delivery_kind"}


def _maybe_delete(rng, issue_type, facts, p):
    """With probability p, delete one fact so that the verdict becomes MISSING_INFO."""
    if rng.random() >= p:
        return facts, None
    keys = [k for k, v in facts.items() if v is not None and k not in NOT_DELETABLE]
    rng.shuffle(keys)
    for k in keys:
        g = dict(facts, **{k: None})
        if decide(issue_type, g).verdict == "MISSING_INFO":
            return g, k
    return facts, None


def sample_scenario(rng, issue_type, idx=0, p_missing=0.2):
    if issue_type in SAMPLERS:
        facts = SAMPLERS[issue_type](rng)
        product = None  # chosen by the writer to fit the price and category
        exc = facts.get("product_exception")
        if exc and exc != "none":
            product = rng.choice(EXCEPTION_PRODUCTS[exc])
        facts, deleted = _maybe_delete(rng, issue_type, facts, p_missing)
        if issue_type == "CARD_MINIMUM" and facts.get("accepts_cards") is None:
            facts["minimum_amount"] = None  # a stated minimum would reveal that cards are accepted
        dec = decide(issue_type, facts)
        seed = None
    else:
        facts, deleted, product = {}, None, None
        seed = rng.choice(REFER_SEEDS[issue_type])
        dec = decide(issue_type, facts)
    group = hashlib.md5(json.dumps([issue_type, facts, seed], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    return {
        "scenario_id": _scenario_id(issue_type, facts, idx),
        "group_id": group,  # identical fact sets share a group -> same split side
        "issue_type": issue_type,
        "facts": facts,
        "deleted_fact": deleted,
        "product": product,
        "seed": seed,
        "persona": sample_persona(rng, facts),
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
    keys = [k for k, v in f.items() if v is not None]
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
        if it == "SHELF_VS_REGISTER":  # keep it realistic: the register is never below the shelf price
            if k == "register_price":
                nv = max(nv, f["shelf_price"] or nv)
            elif k == "shelf_price" and f.get("register_price") is not None:
                nv = min(nv, f["register_price"])
        g = dict(f, **{k: nv})
        d = decide(it, g)
        if d.verdict != base and d.verdict != "MISSING_INFO":
            pair = copy.deepcopy(scn)
            pair["facts"] = g
            pair["label"] = d.to_dict()
            pair["scenario_id"] = scn["scenario_id"] + "-c"
            pair["group_id"] = hashlib.md5(json.dumps([it, g, None], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
            pair["changed_fact"] = {"name": k, "from": v, "to": nv}
            return pair
    return None
