"""Label space and fact schemas for Magiali.

29 issue classes:
  * 12 "deep" situations, where the rule engine decides a verdict;
  * 15 "refer" situations, recognised and routed only;
  * OUT_OF_DOMAIN (consumer-like but another regulator) and OFF_TOPIC.

The 12th topic of the proposal, "products that cannot be cancelled", is not a
class: it is the `product_exception` fact inside the cancellation classes.
"""
from __future__ import annotations

# ---------------------------------------------------------------- verdicts
VERDICTS = ["BUSINESS_VIOLATED", "ENTITLED", "NOT_ENTITLED", "MISSING_INFO"]
VERDICT_HE = {
    "BUSINESS_VIOLATED": "העסק עבר על החוק",
    "ENTITLED": "מגיע לך",
    "NOT_ENTITLED": "אין זכות",
    "MISSING_INFO": "חסר מידע",
}
REFER = "REFER"  # verdict slot for non-deep classes

# ---------------------------------------------------------------- classes
DEEP_CLASSES = {
    "DISTANCE_CANCEL": "ביטול קנייה באינטרנט או בטלפון",
    "DEFECT_CANCEL": "ביטול בגלל פגם או אי-התאמה",
    "STORE_CANCEL": "ביטול קנייה בחנות",
    "CREDIT_VOUCHER": "שובר זיכוי במקום כסף",
    "PRICE_DISPLAY": "מחיר בלי מע\"מ או לא בשקלים",
    "SHELF_VS_REGISTER": "מחיר בקופה שונה מהמחיר על המוצר",
    "CARD_MINIMUM": "סכום מינימום לתשלום באשראי",
    "SUBSCRIPTION_CANCEL": "ביטול מנוי (עסקה מתמשכת)",
    "FIXED_TERM_RENEWAL": "סוף תקופה וחידוש אוטומטי",
    "TECHNICIAN_LATE": "איחור טכנאי או נציג שירות",
    "NO_RETURNS_SIGN": "שלט 'אין החזרות'",
    "DELIVERY_DELAY": "איחור במשלוח",
}

REFER_CLASSES = {
    "REF_REMOTE_SERVICE_CANCEL": "ביטול שירות חד-פעמי שהוזמן מרחוק",
    "REF_DOOR_TO_DOOR": "עסקת רוכלות (מכירה בבית הלקוח)",
    "REF_SALES_EVENT": "עסקה בכנס מכירה או במצגת",
    "REF_COURSE_TRIP_IN_STORE": "ביטול קורס, טיול או מנוי שנקנה בעסק",
    "REF_NEW_CAR": "ביטול רכב חדש מיבואן",
    "REF_GIFT_CARD": "שובר מתנה וגיפט קארד",
    "REF_MISLEADING_AD": "פרסום מטעה",
    "REF_CANCEL_MISREPRESENTATION": "ביטול עסקה בגלל הטעיה",
    "REF_PRICE_TAGGING": "חובת סימון מחיר על כל מוצר",
    "REF_EXIT_FEE": "קנס יציאה ממנוי",
    "REF_LOYALTY_CLUB": "שינוי או סיום מועדון לקוחות",
    "REF_MEDICAL_SERVICE": "עסקה מתמשכת בשירותי רפואה",
    "REF_SPAM": "פרסומות אחרי ביטול מנוי (חוק הספאם)",
    "REF_WARRANTY": "אחריות ושירות לאחר מכירה",
    "REF_OLD_APPLIANCE_PICKUP": "פינוי מוצר חשמלי ישן",
}

OTHER_CLASSES = {
    "OUT_OF_DOMAIN": "מחוץ לתחום (טיסות, בנקים, ביטוח, חשמל/מים/גז, שכירות, עבודה)",
    "OFF_TOPIC": "לא רלוונטי",
}

ALL_CLASSES = {**DEEP_CLASSES, **REFER_CLASSES, **OTHER_CLASSES}
assert len(ALL_CLASSES) == 29, len(ALL_CLASSES)

# ---------------------------------------------------------------- facts
# Each fact: (type, allowed values or None, Hebrew description).
# Value None in a record means "not said in the story" (different from False).
PRODUCT_EXCEPTIONS = [
    "none", "custom_made", "swimwear_underwear", "food", "medicine_supplements",
    "perishable", "opened_software_media", "jewelry_over_3000", "assembled_furniture",
]
STORE_CATEGORIES = ["furniture_electric_home", "clothing_footwear", "jewelry", "other"]
BUSINESS_RESPONSES_CANCEL = [
    "not_asked_yet", "refused", "charged_fee", "agreed", "voucher_only", "refund_delayed",
]

FACTS = {
    "DISTANCE_CANCEL": {
        "days_since_receipt": ("int", None, "ימים מאז קבלת המוצר"),
        "days_since_details_doc": ("int", None, "ימים מאז קבלת מסמך פרטי העסקה, אם הגיע אחרי המוצר"),
        "price": ("int", None, "מחיר בשקלים"),
        "product_exception": ("enum", PRODUCT_EXCEPTIONS, "האם המוצר מסוג שאין לו ביטול"),
        "protected_consumer": ("bool", None, "בן/בת 65+, אדם עם מוגבלות או עולה חדש/ה"),
        "had_phone_conversation": ("bool", None, "העסקה כללה שיחה (טלפון)"),
        "business_response": ("enum", BUSINESS_RESPONSES_CANCEL, "תגובת העסק"),
        "fee_amount": ("int", None, "דמי ביטול שנגבו בשקלים"),
        "refund_days_waited": ("int", None, "ימים שמחכים להחזר"),
        "plan_in_days": ("int", None, "בעוד כמה ימים הכותב/ת מתכנן/ת לפנות לעסק (לא משנה את התשובה, רק את העצה)"),
    },
    "DEFECT_CANCEL": {
        "issue": ("enum", ["defect", "mismatch"], "פגם או אי-התאמה להזמנה"),
        "business_response": ("enum", BUSINESS_RESPONSES_CANCEL, "תגובת העסק"),
        "fee_amount": ("int", None, "דמי ביטול שנגבו בשקלים"),
    },
    "STORE_CANCEL": {
        "product_category": ("enum", STORE_CATEGORIES, "סוג המוצר"),
        "days_since_purchase": ("int", None, "ימים מאז הקנייה/הקבלה"),
        "price": ("int", None, "מחיר בשקלים"),
        "used_or_damaged": ("bool", None, "המוצר נפגע או היה בשימוש"),
        "has_tag": ("bool", None, "התווית עדיין על הבגד"),
        "packaging_unopened": ("bool", None, "המוצר באריזה המקורית שלא נפתחה (למוצר מסוג 'אחר')"),
        "product_exception": ("enum", PRODUCT_EXCEPTIONS, "האם המוצר מסוג שאין לו ביטול"),
        "business_response": ("enum", BUSINESS_RESPONSES_CANCEL, "תגובת העסק"),
        "fee_amount": ("int", None, "דמי ביטול שנגבו בשקלים"),
        "refund_days_waited": ("int", None, "ימי עסקים שמחכים להחזר"),
        "plan_in_days": ("int", None, "בעוד כמה ימים הכותב/ת מתכנן/ת לפנות לעסק (לא משנה את התשובה, רק את העצה)"),
        "on_sale": ("bool", None, "המוצר נקנה במבצע או בסייל (לא משנה את התשובה: אין בתקנות חריג למבצעים)"),
    },
    "CREDIT_VOUCHER": {
        "validity_months": ("int", None, "תוקף השובר בחודשים"),
        "sale_restriction": ("bool", None, "השובר לא תקף בתקופת מבצעים/על מוצרים במבצע"),
        "wants_cash_instead": ("bool", None, "הלקוח רוצה כסף במקום שובר"),
        "face_value_below_paid": ("bool", None, "השובר נמוך מהסכום ששולם"),
        "requires_invoice": ("bool", None, "העסק דורש חשבונית כדי לממש את השובר"),
        "voucher_value": ("int", None, "הסכום הנקוב בשובר"),
        "balance_left": ("int", None, "היתרה שנשארה אחרי קנייה בשובר"),
        "change_refused": ("bool", None, "העסק סירב להחזיר את היתרה במזומן"),
    },
    "PRICE_DISPLAY": {
        "price_excludes_vat": ("bool", None, "המחיר המוצג לא כולל מע\"מ"),
        "foreign_currency_only": ("bool", None, "המחיר מוצג רק במטבע זר"),
        "sector_exception": ("bool", None, "טיסות, נופש בחו\"ל או דיוטי פרי"),
    },
    "SHELF_VS_REGISTER": {
        "shelf_price": ("float", None, "המחיר על המוצר/המדף"),
        "register_price": ("float", None, "המחיר בקופה"),
        "business_response": ("enum", ["not_asked_yet", "refused", "agreed"], "תגובת העסק"),
    },
    "CARD_MINIMUM": {
        "accepts_cards": ("bool", None, "העסק מקבל כרטיסי אשראי באופן כללי"),
        "minimum_amount": ("int", None, "סכום המינימום שנדרש"),
        "purchase_amount": ("int", None, "סכום הקנייה"),
    },
    "SUBSCRIPTION_CANCEL": {
        "cancel_channel": ("enum", ["phone", "email", "registered_mail", "in_person", "website", "not_yet"], "איך ביקשו לבטל"),
        "business_demands_channel": ("bool", None, "העסק דורש ערוץ ביטול מסוים (למשל רק בסניף)"),
        "charged_after_request": ("bool", None, "חייבו אחרי בקשת הביטול"),
        "days_since_request": ("int", None, "ימים מאז בקשת הביטול"),
        "wants_refund_before_request": ("bool", None, "רוצה החזר על חודשים שלפני הבקשה"),
    },
    "FIXED_TERM_RENEWAL": {
        "sector": ("enum", ["cellular", "gas", "other"], "תחום העסקה"),
        "auto_renewed": ("bool", None, "העסקה התחדשה אוטומטית"),
        "price_after_stated_in_advance": ("bool", None, "המחיר אחרי התקופה נכתב בחוזה מראש"),
        "notice_given": ("bool", None, "העסק שלח הודעה לפני סוף התקופה"),
        "extension_agreed_late": ("bool", None, "הלקוח הסכים להארכה אחרי מועד ההודעה (בחודש האחרון)"),
        "price_raised_first_30_days": ("bool", None, "המחיר עלה ב-30 הימים הראשונים של ההארכה"),
    },
    "TECHNICIAN_LATE": {
        "delay_minutes": ("int", None, "איחור בדקות מהשעה שנקבעה"),
        "visit_outside_legal_hours": ("bool", None, "העסק קבע ביקור מחוץ ל-08:00-19:00 (שישי אחרי 13:00)"),
        "cancelled_late_by_business": ("bool", None, "העסק ביטל/דחה אחרי 20:00 בערב שלפני"),
        "business_response": ("enum", ["not_asked_yet", "refused", "agreed"], "תגובת העסק לבקשת פיצוי"),
    },
    "NO_RETURNS_SIGN": {
        "product_category": ("enum", STORE_CATEGORIES, "סוג המוצר"),
        "days_since_purchase": ("int", None, "ימים מאז הקנייה/הקבלה"),
        "price": ("int", None, "מחיר בשקלים"),
        "used_or_damaged": ("bool", None, "המוצר נפגע או היה בשימוש"),
        "packaging_unopened": ("bool", None, "המוצר באריזה המקורית שלא נפתחה (למוצר מסוג 'אחר')"),
        "sign_mentions_legal_exceptions": ("bool", None, "השלט מבהיר שזה לא חל במקרים שהחוק קובע"),
        "business_response": ("enum", ["not_asked_yet", "refused", "agreed"], "תגובת העסק"),
        "plan_in_days": ("int", None, "בעוד כמה ימים הכותב/ת מתכנן/ת לפנות לעסק (לא משנה את התשובה, רק את העצה)"),
        "on_sale": ("bool", None, "המוצר נקנה במבצע או בסייל (לא משנה את התשובה: אין בתקנות חריג למבצעים)"),
    },
    "DELIVERY_DELAY": {
        "delivery_kind": ("enum", ["late_date", "timed_slot"], "איחור במועד האספקה שנקבע, או המתנה למשלוח שתואם לשעה"),
        "days_late": ("int", None, "ימים מעבר למועד האספקה שנקבע בהזמנה (0 ומטה = לא באיחור)"),
        "wait_minutes": ("int", None, "דקות המתנה מעבר לשעה שתואמה למשלוח"),
        "business_response": ("enum", ["not_asked_yet", "refused", "charged_fee", "agreed", "refund_delayed"], "תגובת העסק לבקשת ביטול"),
        "refund_days_waited": ("int", None, "ימים שמחכים להחזר"),
    },
}
assert set(FACTS) == set(DEEP_CLASSES)


def empty_facts(issue_type: str) -> dict:
    return {k: None for k in FACTS.get(issue_type, {})}
