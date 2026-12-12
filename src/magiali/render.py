"""Turn a sampled scenario into Hebrew bullet points the story writer must convey."""
from __future__ import annotations

from .schema import DEEP_CLASSES, FACTS

CH = {"phone": "בטלפון", "email": "במייל", "registered_mail": "בדואר רשום", "in_person": "בסניף, פנים מול פנים",
      "website": "דרך האתר", "not_yet": "עוד לא ביקש/ה לבטל"}
RESP = {"not_asked_yet": "עוד לא פנה/תה לעסק", "refused": "העסק סירב", "charged_fee": "העסק גבה דמי ביטול",
        "agreed": "העסק הסכים", "voucher_only": "העסק מוכן לתת רק זיכוי לחנות, לא כסף",
        "refund_delayed": "העסק אישר את הביטול אבל הכסף עוד לא חזר"}
CAT = {"furniture_electric_home": "רהיט, מוצר חשמל או אלקטרוניקה, כלי בית, או שעון", "clothing_footwear": "בגד או נעליים",
       "jewelry": "תכשיט (לא שעון)",
       "other": "מוצר שאינו רהיט, חשמל, אלקטרוניקה, כלי בית, שעון, בגד, נעליים או תכשיט (למשל ספר, צעצוע, קוסמטיקה, ציוד ספורט, ציוד משרדי)"}
SECTOR = {"cellular": "חבילת סלולר או טלפון", "gas": "ספק גז", "other": "מנוי לשירות (למשל חדר כושר, סטרימינג, עיתון)"}
EXC = {"none": None, "custom_made": "המוצר הוזמן לפי מידה או בעיצוב אישי", "swimwear_underwear": "בגד ים או הלבשה תחתונה",
       "food": "מוצר מזון", "medicine_supplements": "תרופות או תוספי תזונה", "perishable": "מוצר מתכלה",
       "opened_software_media": "תוכנה/משחק/מדיה שנפתחו", "jewelry_over_3000": "תכשיט יקר (מעל 3,000 ש\"ח)",
       "assembled_furniture": "רהיט שהורכב בבית"}


FRAME = {
    "DISTANCE_CANCEL": "קנייה מרחוק (אתר, אפליקציה או טלפון) שהכותב/ת רוצה לבטל",
    "DEFECT_CANCEL": "מוצר שהוזמן מרחוק הגיע פגום או לא כמו שהוזמן, והכותב/ת רוצה לבטל",
    "STORE_CANCEL": "קנייה בחנות פיזית שהכותב/ת רוצה להחזיר",
    "CREDIT_VOUCHER": "הכותב/ת החזיר/ה מוצר וקיבל/ה שובר זיכוי",
    "PRICE_DISPLAY": "משהו לא ברור במחיר שהוצג בחנות או באתר (משהו באופן שבו המחיר הוצג)",
    "SHELF_VS_REGISTER": "המחיר על המוצר/המדף לא תאם את מה שחויב בקופה",
    "CARD_MINIMUM": "הכותב/ת רצה לשלם בכרטיס אשראי בעסק, ולא נתנו לו/לה",
    "SUBSCRIPTION_CANCEL": "מנוי חודשי מתמשך (חדר כושר, סטרימינג, אינטרנט, עיתון וכו') שהכותב/ת רוצה לבטל",
    "FIXED_TERM_RENEWAL": "עסקה לתקופה קבועה (למשל שנה) שהגיעה לסופה",
    "TECHNICIAN_LATE": "תיאמו ביקור טכנאי או נציג שירות בבית לשעה מסוימת",
    "NO_RETURNS_SIGN": "קנייה בחנות שיש בה שלט על החזרות, והכותב/ת רוצה להחזיר",
    "DELIVERY_DELAY": "הזמנה מאתר או בטלפון, והמשלוח לא הגיע בזמן",
}


def _b(v, yes, no):
    return yes if v else no


def fact_line(it, k, v):
    if v is None:
        return None
    if k in ("days_since_receipt", "days_since_purchase"):
        extra = " (ימים רגילים, לא שבת או חג)" if it in ("STORE_CANCEL", "NO_RETURNS_SIGN") else ""
        return f"עברו {v} ימים{extra} מאז {'שהמוצר הגיע' if k == 'days_since_receipt' else 'הקנייה'} (אפשר לנסח בעקיפין, למשל שני תאריכים, אבל מהסיפור חייב להיות אפשר לחשב בדיוק {v} ימים: בלי עיגול ובלי ביטויים כמו 'שבועיים וקצת', 'בערך' או 'לפני כמה ימים')"
    if k == "days_since_details_doc":
        return f"מסמך פרטי העסקה (אישור הזמנה עם כל פרטי העסקה) הגיע רק אחרי המוצר, לפני {v} ימים"
    if k == "price":
        return f"המחיר: {v} ש\"ח (בחר מוצר שבאמת עולה בערך כך)"
    if k == "product_exception":
        return EXC[v] and f"שימו לב: {EXC[v]}"
    if k == "protected_consumer":
        return _b(v, "הכותב/ת בן/בת 65 ומעלה, או עם מוגבלות, או עולה חדש/ה (לבחור אחד בהתאם לפרסונה)", None)
    if k == "had_phone_conversation":
        return _b(v, "ההזמנה כללה שיחה עם נציג (בטלפון, או בצ׳אט או וידאו עם נציג אנושי)", "ההזמנה נעשתה לבד באתר, בלי שום שיחה או צ׳אט עם נציג")
    if k == "business_response":
        return RESP[v]
    if k == "fee_amount":
        return f"דמי הביטול שנגבו: {v} ש\"ח"
    if k == "refund_days_waited":
        unit = "ימי עסקים (בלי שבת וחג)" if it == "STORE_CANCEL" else "ימים"
        return f"העסק אישר את הביטול, ומחכים להחזר הכסף כבר {v} {unit}"
    if k == "issue":
        return "במוצר יש פגם" if v == "defect" else "המוצר שהגיע שונה ממה שהוזמן (צבע/דגם/מידה)"
    if k == "product_category":
        return f"סוג המוצר: {CAT[v]}"
    if k == "packaging_unopened":
        return _b(v, "המוצר עדיין באריזה המקורית הסגורה", "האריזה המקורית כבר נפתחה")
    if k == "used_or_damaged":
        return _b(v, "המוצר כבר היה בשימוש או נפגע", "המוצר לא נפתח/לא היה בשימוש")
    if k == "has_tag":
        return _b(v, "התווית עוד על הבגד", "התווית כבר הוסרה")
    if k == "validity_months":
        return f"תוקף שובר הזיכוי: {v} חודשים"
    if k == "sale_restriction":
        return _b(v, "כתוב שהשובר לא תקף על מוצרים במבצע / בתקופת מבצעים", "אין שום הגבלה על השימוש בשובר")
    if k == "wants_cash_instead":
        return _b(v, "הכותב/ת רוצה כסף במקום שובר (ואין סיבה מיוחדת כמו פגם)", None)
    if k == "face_value_below_paid":
        return _b(v, "השובר שקיבלו נמוך מהסכום ששולם על המוצר", None)
    if k == "requires_invoice":
        return _b(v, "בחנות דורשים להציג חשבונית כדי להשתמש בשובר", None)
    if k == "voucher_value":
        return f"הסכום על השובר: {v} ש\"ח"
    if k == "balance_left":
        return f"אחרי הקנייה בשובר נשארה יתרה של {v} ש\"ח"
    if k == "change_refused":
        return _b(v, "העסק מסרב להחזיר את היתרה במזומן ומציע רק להשאיר אותה בשובר", None)
    if k == "price_excludes_vat":
        return _b(v, "המחיר שהוצג לא כלל מע\"מ, והמע\"מ נוסף בקופה", "המחיר שהוצג כלל מע\"מ")
    if k == "foreign_currency_only":
        return _b(v, "המחיר הוצג רק במטבע זר (יורו או דולר), בלי שקלים", "המחיר הוצג גם במטבע זר וגם בשקלים")
    if k == "sector_exception":
        return _b(v, "מדובר בחברת תעופה / חבילת נופש בחו\"ל / דיוטי פרי", None)
    if k == "shelf_price":
        return f"המחיר על המוצר או המדף: {v} ש\"ח"
    if k == "register_price":
        return f"המחיר שחויב בקופה: {v} ש\"ח"
    if k == "accepts_cards":
        return _b(v, "העסק כן מקבל אשראי, אבל דורש סכום מינימום", "העסק לא מקבל אשראי בכלל, רק מזומן")
    if k == "minimum_amount":
        return f"סכום המינימום שנדרש: {v} ש\"ח"
    if k == "purchase_amount":
        return f"סכום הקנייה: {v} ש\"ח"
    if k == "cancel_channel":
        return f"בקשת הביטול: {CH[v]}"
    if k == "business_demands_channel":
        return _b(v, "העסק אומר שאפשר לבטל רק בדרך אחת מסוימת (למשל רק בהגעה לסניף)", None)
    if k == "charged_after_request":
        return _b(v, "חייבו את הכרטיס שוב אחרי בקשת הביטול", None)
    if k == "days_since_request":
        return f"החיוב היה {v} ימי עסקים אחרי בקשת הביטול (בלי שבת וחג)"
    if k == "wants_refund_before_request":
        return _b(v, "הכותב/ת רוצה החזר גם על החודשים שלפני שביקש/ה לבטל", None)
    if k == "sector":
        return SECTOR[v]
    if k == "auto_renewed":
        return _b(v, "העסקה לתקופה קצובה (למשל שנה) התחדשה לבד בסוף התקופה", "העסקה לא התחדשה לבד")
    if k == "price_after_stated_in_advance":
        return _b(v, "בחוזה נכתב מראש מה המחיר אחרי התקופה", "בחוזה לא נכתב מה המחיר אחרי התקופה")
    if k == "notice_given":
        return _b(v, "העסק שלח הודעה כחודש-חודשיים לפני סוף התקופה", "העסק לא שלח שום הודעה לפני סוף התקופה")
    if k == "extension_agreed_late":
        return _b(v, "בחודש האחרון של העסקה, אחרי מועד ההודעה, העסק התקשר והכותב/ת הסכים/ה להאריך", None)
    if k == "price_raised_first_30_days":
        return _b(v, "המחיר עלה כבר בחודש הראשון של ההארכה", "המחיר לא השתנה בחודש הראשון של ההארכה")
    if k == "visit_outside_legal_hours":
        return _b(v, "העסק קבע את הביקור לשעה מאוחרת (למשל 20:30 ביום חול, או 15:00 ביום שישי)", None)
    if k == "delivery_kind":
        return "בהזמנה נקבע תאריך אספקה" if v == "late_date" else "תיאמו עם חברת המשלוחים שעה מסוימת להגעת המשלוח, והכותב/ת חיכה/תה בבית"
    if k == "days_late":
        if v <= 0:
            return f"תאריך האספקה שנקבע עוד לא עבר (נשארו {-v} ימים עד אליו); הכותב/ת חושש/ת שזה יתעכב" if v < 0 else "היום זה בדיוק תאריך האספקה שנקבע, והמשלוח עוד לא הגיע"
        return f"המשלוח באיחור של {v} ימים מעבר לתאריך שנקבע בהזמנה, והמוצר עוד לא הגיע"
    if k == "wait_minutes":
        h, m = divmod(v, 60)
        return f"המשלוח הגיע {h} שעות ו-{m} דקות אחרי השעה שתואמה (לנסח כשעות, למשל 'אמרו בין 9 ל-10 והגיעו ב-...')"
    if k == "delay_minutes":
        h, m = divmod(v, 60)
        return f"הטכנאי איחר {h} שעות ו-{m} דקות מהשעה שנקבעה (לנסח כשעות הגעה, למשל 'נקבע ל-10:00 והגיע ב-...')"
    if k == "cancelled_late_by_business":
        return _b(v, "העסק ביטל את הביקור בהודעה אחרי 20:00 בערב שלפני", None)
    if k == "sign_mentions_legal_exceptions":
        return _b(v, "בחנות תלוי שלט 'אין החזרות, למעט במקרים שקובע החוק'", "בחנות תלוי שלט 'אין החזרות ואין זיכויים'")
    return f"{k}: {v}"


def render(scn) -> list[str]:
    it = scn["issue_type"]
    lines = []
    if scn.get("product"):
        lines.append(f"המוצר: {scn['product']}")
    elif it in ("DISTANCE_CANCEL", "DEFECT_CANCEL", "STORE_CANCEL", "NO_RETURNS_SIGN", "DELIVERY_DELAY"):
        lines.append("המוצר: בחר בעצמך מוצר שמתאים לסוג ולמחיר, ותגוון בין סיפורים")
    if it in DEEP_CLASSES:
        frame = FRAME[it]
        f = scn["facts"]
        if it == "SHELF_VS_REGISTER" and f.get("shelf_price") is not None and f.get("shelf_price") == f.get("register_price"):
            frame = ("הכותב/ת חושב/ת שחויב/ה בקופה יותר ממה שהיה כתוב על המוצר/המדף (למשל זכר/ה מחיר אחר או התבלבל/ה עם מוצר דומה), "
                     "אבל בקבלה המחיר זהה למחיר שעל המוצר. הכותב/ת מציין/ת את שני המספרים ושואל/ת אם מגיע לו/לה משהו")
        lines.append("המצב: " + frame)
        for k in FACTS[it]:
            ln = fact_line(it, k, scn["facts"].get(k))
            if ln:
                lines.append(ln)
    else:
        lines.append(f"נושא: {scn['seed']}")
    return lines


def forbidden(scn) -> list[str]:
    """Facts the story must NOT reveal (deleted on purpose -> MISSING_INFO)."""
    d = scn.get("deleted_fact")
    if not d:
        return []
    names = {it: desc for it, (_, _, desc) in FACTS.get(scn["issue_type"], {}).items()}
    return [names.get(d, d)]
