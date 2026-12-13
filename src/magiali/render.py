"""Turn a sampled scenario into Hebrew bullet points the story writer must convey."""
from __future__ import annotations

import hashlib
import re

from .schema import DEEP_CLASSES, FACTS

CH = {"phone": "בטלפון", "email": "במייל", "registered_mail": "בדואר רשום", "in_person": "בסניף, פנים מול פנים",
      "website": "דרך האתר", "not_yet": "עוד לא ביקש/ה לבטל"}
RESP = {"not_asked_yet": "עוד לא פנה/תה לעסק", "refused": "ביקש/ה לבטל ולקבל את הכסף, והעסק סירב", "charged_fee": "העסק הסכים לבטל אבל ניכה דמי ביטול",
        "agreed": "העסק הסכים", "voucher_only": "העסק מוכן לתת רק זיכוי לחנות, לא כסף",
        "refund_delayed": "העסק אישר את הביטול אבל הכסף עוד לא חזר"}
CAT = {"furniture_electric_home": "רהיט, מוצר חשמל או אלקטרוניקה, כלי בית, או שעון", "clothing_footwear": "בגד או נעליים",
       "jewelry": "תכשיט (לא שעון)",
       "other": "מוצר שאינו רהיט, חשמל, אלקטרוניקה, כלי בית, שעון, בגד, נעליים או תכשיט (למשל ספר, צעצוע, קוסמטיקה, ציוד ספורט, ציוד משרדי)"}
SECTOR = {"cellular": None, "gas": None, "other": None}  # the setting line names the service
EXC = {"none": None, "custom_made": "המוצר יוצר במיוחד עבור הכותב/ת, לפי מידה או בעיצוב אישי (לבחור מוצר שמתאים למחיר, למשל ספל עם תמונה, חולצה עם הדפסה אישית, וילון לפי מידה, ספה לפי מידה)", "swimwear_underwear": "בגד ים או הלבשה תחתונה",
       "food": "מוצר מזון (למשל עוגה, סל מזון, קפסולות קפה)", "medicine_supplements": "תוספי תזונה או ויטמינים", "perishable": "מוצר שמתקלקל מהר (למשל זר פרחים או מארז פירות)",
       "opened_software_media": "משחק מחשב או תוכנה, והכותב/ת כבר פתח/ה את האריזה", "jewelry_over_3000": "תכשיט יקר (מעל 3,000 ש\"ח)",
       "assembled_furniture": "רהיט שהורכב בבית"}


# Several everyday wordings per situation and per common fact: the writer tends to copy them,
# and one fixed wording would end up in hundreds of stories.
FRAME = {
    "DISTANCE_CANCEL": ["הכותב/ת קנה/תה משהו באינטרנט ורוצה לבטל", "הכותב/ת הזמין/ה מוצר באתר ורוצה לבטל", "קנייה אונליין שהכותב/ת רוצה להחזיר"],
    "DEFECT_CANCEL": ["הכותב/ת הזמין/ה מוצר באינטרנט, יש איתו בעיה, והוא/היא רוצה לבטל", "הכותב/ת קנה/תה באתר והמוצר שהגיע לא בסדר. רוצה להחזיר",
                      "משהו שהזמינו אונליין הגיע עם בעיה, והכותב/ת רוצה לבטל"],
    "STORE_CANCEL": ["הכותב/ת קנה/תה משהו בחנות ורוצה להחזיר", "קנייה בחנות רגילה (לא באינטרנט) שהכותב/ת רוצה להחזיר", "הכותב/ת רוצה להחזיר לחנות משהו שקנה/תה בה"],
    "CREDIT_VOUCHER": ["הכותב/ת החזיר/ה מוצר וקיבל/ה שובר זיכוי", "החנות נתנה לכותב/ת זיכוי על מוצר שהוחזר", "לכותב/ת יש שובר זיכוי מחנות, אחרי החזרה של מוצר"],
    "PRICE_DISPLAY": ["הכותב/ת ראה/תה מוצר בחנות או באתר, והמחיר הוצג בצורה שנראתה לו/לה מוזרה", "יש לכותב/ת שאלה על הדרך שבה עסק מציג מחיר של מוצר",
                      "הכותב/ת התעניין/ה במוצר, ותצוגת המחיר לא נראתה לו/לה תקינה"],
    "SHELF_VS_REGISTER": ["המחיר על המדף לא היה כמו המחיר בקופה", "הכותב/ת גילה/תה בקופה מחיר שונה ממה שכתוב על המוצר", "מה שחייבו בקופה לא תאם למחיר שעל המדף"],
    "CARD_MINIMUM": ["הכותב/ת רצה/תה לשלם בכרטיס אשראי, ולא נתנו", "בקופה לא הסכימו לקבל מהכותב/ת אשראי", "הכותב/ת הוציא/ה כרטיס אשראי לשלם, והעסק סירב לקחת אותו"],
    "SUBSCRIPTION_CANCEL": ["לכותב/ת יש מנוי שמשלמים עליו כל חודש, והוא/היא רוצה לבטל", "מנוי שיורד מהכרטיס כל חודש, והכותב/ת לא רוצה להמשיך בו",
                            "הכותב/ת רוצה לצאת ממנוי בתשלום חודשי"],
    "FIXED_TERM_RENEWAL": ["הכותב/ת סגר/ה חוזה לשנה, והשנה נגמרה", "התחייבות לשנה שהגיעה לסופה", "הכותב/ת הצטרף/ה לשנה אחת, והיא הסתיימה"],
    "TECHNICIAN_LATE": ["קבעו עם הכותב/ת ביקור בבית לשעה מסוימת", "הכותב/ת חיכה/תה בבית לאיש שירות שקבע שעה", "תיאמו עם הכותב/ת שעה לביקור בבית"],
    "NO_RETURNS_SIGN": ["הכותב/ת קנה/תה בחנות שיש בה שלט על החזרות, ורוצה להחזיר", "הכותב/ת רוצה להחזיר משהו לחנות שתלוי בה שלט על החזרות"],
    "DELIVERY_DELAY": ["הכותב/ת הזמין/ה מוצר עם משלוח הביתה, ויש בעיה עם המשלוח", "הכותב/ת מחכה או חיכה/תה למשלוח שהזמין/ה הביתה", "הכותב/ת שואל/ת על משלוח של משהו שהזמין/ה עד הבית"],
}

VARIANTS = {
    "הכותב/ת לא השתמש/ה במוצר והוא לא נפגע": ["הכותב/ת לא נגע/ה במוצר, והוא במצב מצוין", "הכותב/ת לא השתמש/ה במוצר, והוא במצב תקין", "המוצר לא היה בשימוש ואין עליו שום נזק"],
    "ביקש/ה לבטל ולקבל את הכסף, והעסק סירב": ["הכותב/ת רצה/תה את הכסף חזרה, והעסק לא הסכים", "העסק אמר לא כשהכותב/ת ביקש/ה לבטל ולקבל החזר", "ביקש/ה לבטל ולקבל את הכסף, והעסק סירב"],
    "העסק מוכן לתת רק זיכוי לחנות, לא כסף": ["העסק מציע רק זיכוי ולא מחזיר כסף", "כשהכותב/ת ביקש/ה לבטל, הציעו לו/לה זיכוי במקום כסף", "העסק מוכן לתת רק זיכוי לחנות, לא כסף"],
    "העסק הסכים לבטל אבל ניכה דמי ביטול": ["הביטול אושר, אבל העסק הוריד מההחזר דמי ביטול", "העסק הסכים לבטל אבל ניכה דמי ביטול", "העסק ביטל ולקח על זה דמי ביטול"],
    "עוד לא פנה/תה לעסק": ["הכותב/ת עוד לא דיבר/ה עם העסק", "עוד לא פנה/תה לעסק", "העסק עוד לא יודע על זה: הכותב/ת רוצה לברר קודם"],
    "בשובר אין הגבלות על מה אפשר לקנות": ["אפשר לקנות בשובר כל דבר בחנות", "בשובר אין הגבלות על מה אפשר לקנות", "השובר טוב לכל המוצרים"],
    "במוצר יש פגם": ["במוצר יש פגם (בחר פגם קטן ומתאים)", "המוצר הגיע לא תקין (בחר תקלה מתאימה)"],
    "ההזמנה נעשתה באתר, בלי לדבר עם נציג": ["ההזמנה נעשתה באתר, בלי לדבר עם נציג", "הכותב/ת הזמין/ה לבד באתר ולא דיבר/ה עם אף אחד מהעסק"],
}


def _pick(scn, key, options):
    """Stable choice: the writer, the judge and both stories of a contrast pair see the same wording."""
    sid = scn["scenario_id"].removesuffix("-c")
    return options[int(hashlib.md5(f"{sid}|{key}".encode()).hexdigest(), 16) % len(options)]


def _b(v, yes, no):
    return yes if v else no


def fact_line(it, k, v, phrase=None):
    if v is None:
        return None
    if phrase:
        return phrase
    if k in ("days_since_receipt", "days_since_purchase"):
        return f"עברו {v} ימים מאז {'שהמוצר הגיע' if k == 'days_since_receipt' else 'הקנייה'}"
    if k == "days_since_details_doc":
        return f"אישור ההזמנה עם כל פרטי העסקה הגיע רק אחרי המוצר, לפני {v} ימים"
    if k == "price":
        return f"המחיר: {v} ש\"ח (בחר מוצר שבאמת עולה בערך כך. אם המחיר גבוה לסוג המוצר, בחר גרסה של מותג או גרסה יוקרתית)"
    if k == "on_sale":
        return _b(v, "המוצר נקנה במבצע או בסייל (המחיר הוא מה ששולם אחרי ההנחה)", None)
    if k == "product_exception":
        return EXC[v]
    if k == "protected_consumer":
        return _b(v, "הכותב/ת בן/בת 65 ומעלה, או עם מוגבלות, או עולה חדש/ה (לבחור אחד בהתאם לפרסונה)", None)
    if k == "had_phone_conversation":
        return _b(v, "ההזמנה כללה שיחה עם נציג (בטלפון, או בצ׳אט או וידאו עם נציג אנושי)", "ההזמנה נעשתה באתר, בלי לדבר עם נציג")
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
        return _b(v, "הכותב/ת כבר השתמש/ה במוצר, או שהוא נפגע אצלו/ה", "הכותב/ת לא השתמש/ה במוצר והוא לא נפגע")
    if k == "has_tag":
        return _b(v, "התווית עוד על הבגד", "התווית כבר הוסרה")
    if k == "validity_months":
        return f"תוקף שובר הזיכוי: {v} חודשים"
    if k == "sale_restriction":
        return _b(v, "כתוב שהשובר לא תקף על מוצרים במבצע / בתקופת מבצעים", "בשובר אין הגבלות על מה אפשר לקנות")
    if k == "wants_cash_instead":
        return _b(v, "הכותב/ת רוצה כסף במקום השובר. המוצר היה תקין, הוא הוחזר כמה חודשים אחרי הקנייה בחנות, והחנות הסכימה לקבל אותו רק תמורת שובר", None)
    if k == "face_value_below_paid":
        return _b(v, "הסכום על השובר נמוך מהסכום ששולם על המוצר", None)
    if k == "requires_invoice":
        return _b(v, "בחנות דורשים להציג חשבונית כדי להשתמש בשובר", None)
    if k == "voucher_value":
        return f"הסכום על השובר: {v} ש\"ח"
    if k == "balance_left":
        return f"אחרי הקנייה בשובר נשארה יתרה של {v} ש\"ח"
    if k == "change_refused":
        return _b(v, "העסק מסרב להחזיר את היתרה במזומן ומציע רק להשאיר אותה בשובר", None)
    if k == "price_excludes_vat":
        return _b(v, "המחיר שהיה כתוב לא כלל מע\"מ, והמע\"מ נוסף רק בתשלום",
                  "ליד המחיר הסופי כתוב גם המחיר לפני מע\"מ. המחיר הסופי כולל מע\"מ, וזה בדיוק מה שמשלמים")
    if k == "foreign_currency_only":
        return _b(v, "המחיר היה כתוב רק בדולרים או ביורו, בלי שקלים",
                  "המחיר כתוב בשקלים, ולידו גם בדולרים. המחיר בשקלים הוא בדיוק מה שמשלמים")
    if k == "sector_exception":
        return _b(v, "מדובר בכרטיס טיסה, חבילת נופש בחו\"ל או חנות דיוטי פרי בשדה התעופה", None)
    if k == "shelf_price":
        return f"המחיר על המוצר או המדף: {v} ש\"ח"
    if k == "register_price":
        return f"המחיר שחויב בקופה: {v} ש\"ח"
    if k == "accepts_cards":
        return _b(v, "העסק מקבל אשראי, אבל רק מסכום מינימום", "העסק לא מקבל אשראי בכלל, רק מזומן")
    if k == "minimum_amount":
        return f"סכום המינימום שנדרש: {v} ש\"ח"
    if k == "purchase_amount":
        return f"סכום הקנייה: {v} ש\"ח"
    if k == "cancel_channel":
        return "הכותב/ת עוד לא ביקש/ה לבטל" if v == "not_yet" else f"הכותב/ת ביקש/ה לבטל {CH[v]}"
    if k == "business_demands_channel":
        return _b(v, "העסק אומר שאפשר לבטל רק אם מגיעים פיזית לסניף או למשרד", None)
    if k == "charged_after_request":
        return _b(v, "חייבו את הכרטיס שוב אחרי בקשת הביטול", None)
    if k == "days_since_request":
        return f"החיוב היה {v} ימי עסקים אחרי בקשת הביטול (בלי שבת וחג)"
    if k == "wants_refund_before_request":
        return _b(v, "הכותב/ת רוצה החזר גם על החודשים שלפני שביקש/ה לבטל", None)
    if k == "sector":
        return SECTOR[v]
    if k == "auto_renewed":
        return _b(v, "בסוף התקופה העסקה התחדשה לבד", "בסוף התקופה השירות פשוט הופסק ולא התחדש")
    if k == "price_after_stated_in_advance":
        return _b(v, "בחוזה נכתב מראש מה המחיר אחרי התקופה", "בחוזה לא נכתב מה המחיר אחרי התקופה")
    if k == "notice_given":
        return _b(v, "העסק שלח הודעה כחודש-חודשיים לפני סוף התקופה", "העסק לא שלח שום הודעה לפני סוף התקופה")
    if k == "extension_agreed_late":
        return _b(v, "שבועיים לפני סוף התקופה התקשרו מהעסק, והכותב/ת הסכים/ה להאריך", None)
    if k == "price_raised_first_30_days":
        return _b(v, "המחיר עלה כבר בחודש הראשון של ההארכה", "המחיר לא השתנה בחודש הראשון של ההארכה")
    if k == "visit_outside_legal_hours":
        return _b(v, "העסק קובע את הביקור ל-20:30 בערב, או ל-15:00 ביום שישי (לבחור אחד), והכותב/ת לא ביקש/ה את זה", None)
    if k == "delivery_kind":
        return "בהזמנה נקבע תאריך אספקה" if v == "late_date" else "תיאמו שעה מדויקת להגעת המשלוח, והכותב/ת חיכה/תה בבית"
    if k == "days_late":
        if v <= 0:
            return f"המשלוח אמור להגיע {'מחר' if v == -1 else f'בעוד {-v} ימים'}, לפי התאריך שנקבע בהזמנה. אין עדיין שום עדכון" if v < 0 else "היום זה בדיוק תאריך האספקה שנקבע, והמשלוח עוד לא הגיע"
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


def concern(it, f) -> str:
    """What bothers the writer. Without it the LLM invents a problem of its own."""
    resp = f.get("business_response")
    if it == "NO_RETURNS_SIGN" and f.get("sign_mentions_legal_exceptions") is False:
        return "האם מותר לחנות לתלות שלט כזה" + (" ולסרב בגללו" if resp == "refused" else "")
    if it == "DEFECT_CANCEL" and resp == "not_asked_yet":
        return "האם אפשר לבטל ולקבל את כל הכסף"
    if it in ("DISTANCE_CANCEL", "STORE_CANCEL", "DEFECT_CANCEL", "NO_RETURNS_SIGN"):
        return {"refused": "האם מותר לעסק לסרב", "voucher_only": "האם חייבים להסתפק בזיכוי או שמגיע כסף",
                "charged_fee": "האם מותר היה לקחת דמי ביטול" + ("" if f.get("fee_amount") is None else " בסכום הזה"),
                "refund_delayed": "האם מותר להם להחזיר את הכסף רק אחרי זמן כזה"}.get(resp, "האם עוד אפשר להחזיר ולקבל את הכסף")
    if it == "CREDIT_VOUCHER":
        if f.get("wants_cash_instead"):
            return "האם מגיע כסף במקום השובר"
        if f.get("change_refused"):
            return "האם מגיעה היתרה במזומן"
        if f.get("validity_months") is None:
            return "האם השובר שנתנו לו/לה בסדר. אל תכתוב שהוא/היא רוצה כסף במקום, ואל תכתוב למה המוצר הוחזר"
        if f.get("sale_restriction") or f.get("requires_invoice") or f.get("face_value_below_paid"):
            return "האם מותר להגביל ככה את השובר, או לתת שובר כזה"
        if f["validity_months"] < 24:
            return "האם התוקף הזה לא קצר מדי"
        return "האם אפשר להשתמש בשובר גם בעוד כמה חודשים וגם כשיש מבצעים. הכותב/ת לא מבקש/ת כסף במקום"
    if it == "PRICE_DISPLAY":
        if f.get("price_excludes_vat") is None and f.get("foreign_currency_only") is None:
            return "משהו בדרך שבה המחיר היה כתוב נראה לו/לה לא בסדר, והוא/היא שואל/ת אם מותר. ההודעה לא מסבירה מה בדיוק היה כתוב"
        return "האם מותר להציג מחיר ככה"
    if it == "SHELF_VS_REGISTER":
        if f.get("shelf_price") is None or f.get("register_price") is None:
            return "איזה מחיר קובע. אל תכתוב אם המחיר בקופה היה גבוה או נמוך יותר"
        return "איזה מחיר קובע"
    if it == "CARD_MINIMUM":
        return "האם מותר לעסק לא לקבל את הכרטיס"
    if it == "SUBSCRIPTION_CANCEL":
        if f.get("wants_refund_before_request"):
            return "האם מגיע החזר על החודשים שלפני הבקשה"
        if f.get("business_demands_channel"):
            return "האם חייבים לבטל רק בדרך שהעסק דורש"
        if f.get("charged_after_request"):
            return "האם החיוב הזה בסדר"
        if f.get("cancel_channel") == "not_yet":
            return "האם אפשר לבטל באמצע. אל תכתוב שהעסק סירב"
        return "האם הביטול תקף ככה. מאז הבקשה עוד לא חייבו שוב. אל תכתוב על חיוב נוסף או על סירוב"
    if it == "FIXED_TERM_RENEWAL":
        if f.get("extension_agreed_late"):
            return "האם ההארכה הזו בסדר"
        if f.get("auto_renewed") is False:
            return "האם היו חייבים להודיע מראש" if f.get("notice_given") is False else "האם מותר להפסיק ככה"
        return "האם מותר לחדש לבד"
    if it == "TECHNICIAN_LATE":
        return "האם מגיע פיצוי" + (", אחרי שהעסק סירב לפצות" if resp == "refused" else "")
    if it == "DELIVERY_DELAY":
        if f.get("delivery_kind") == "timed_slot":
            return "האם מגיע פיצוי על ההמתנה"
        if f.get("days_late") is not None and f["days_late"] <= 0:
            return "האם זה כבר נחשב איחור שבגללו מגיע משהו. הכותב/ת לא מבקש/ת לבטל"
        if f.get("days_late") is None and resp in ("charged_fee", "not_asked_yet"):
            return "האם מותר לקחת דמי ביטול" if resp == "charged_fee" else "האם אפשר לבטל"
        return {"refused": "האם מותר לעסק לסרב", "charged_fee": "האם מותר לקחת דמי ביטול כשהם אלה שמאחרים",
                "refund_delayed": "האם מותר להם להחזיר את הכסף רק אחרי זמן כזה"}.get(resp, "האם אפשר לבטל בגלל האיחור")
    return ""


def _waited(it, v):
    biz = it == "STORE_CANCEL"
    if v == 1:
        return "עבר יום עסקים אחד" if biz else "עבר יום אחד"
    if v == 2:
        return "עברו שני ימי עסקים" if biz else "עברו יומיים"
    return f"עברו {v} {'ימי עסקים' if biz else 'ימים'}"


def render(scn) -> list[str]:
    it, f = scn["issue_type"], scn["facts"]
    if it not in DEEP_CLASSES:
        return [f"נושא: {scn['seed']}"]
    ph, lines = scn.get("phrases") or {}, ["המצב: " + _pick(scn, "frame", FRAME[it])]
    if scn.get("setting"):
        lines.append(f"על מה מדובר: {scn['setting']}")
    elif it in ("DISTANCE_CANCEL", "STORE_CANCEL", "NO_RETURNS_SIGN"):
        lines.append("המוצר: בחר מוצר אחד שמתאים לסוג ולמחיר, ולא את הראשון שעולה בראש")
    for k in FACTS[it]:
        v = f.get(k)
        if it in ("TECHNICIAN_LATE", "SHELF_VS_REGISTER") and k == "business_response" and v == "refused":
            ln = "ביקש/ה פיצוי והעסק סירב" if it == "TECHNICIAN_LATE" else "פנה/תה לעסק, והעסק סירב לתקן את החיוב"
        elif k == "protected_consumer" and v and scn.get("persona"):
            age = scn["persona"]["age"]
            ln = "הכותבת עולה חדשה (חובה לציין)" if "עולה" in age else f"הכותב/ת {age.removeprefix('פנסיונרית ')} (חובה לציין את הגיל)"
        elif k == "refund_days_waited" and v is not None:
            ln = f"מאז שהעסק אישר את הביטול {_waited(it, v)}, והכסף עוד לא חזר"
        elif k == "business_response" and v == "refund_delayed" and f.get("refund_days_waited") is not None:
            ln = None  # said by the line above
        else:
            ln = None if k == "sector_exception" and scn.get("setting") else fact_line(it, k, v, ph.get(k))
        if ln:
            lines.append(_pick(scn, k, VARIANTS[ln]) if ln in VARIANTS else ln)
    if it == "NO_RETURNS_SIGN" and f.get("product_category") == "clothing_footwear" and not f.get("used_or_damaged"):
        lines.append("התווית עוד על הבגד")  # the engine assumes a tag here, so the story must say it
    lines.append("מה מטריד את הכותב/ת: " + concern(it, f))
    return lines


# What a story must not say when a fact was removed on purpose (-> MISSING_INFO).
HIDE = {
    "packaging_unopened": "אם האריזה נפתחה או נשארה סגורה (לא לכתוב 'חדש באריזה', 'סגור' או 'לא פתחתי')",
    "accepts_cards": "אם העסק בכלל מקבל אשראי, אם יש סכום מינימום, או אם מקבלים רק מזומן. רק לכתוב שלא נתנו לשלם בכרטיס",
    "shelf_price": "מה היה המחיר על המדף, ואם המחיר בקופה היה גבוה או נמוך ממנו",
    "register_price": "כמה חויב בקופה, ואם זה היה יותר או פחות מהמחיר על המדף",
    "price_excludes_vat": "אם המחיר כלל מע\"מ, באיזה מטבע הוא היה, ואם שילמו סכום שונה",
    "foreign_currency_only": "אם המחיר כלל מע\"מ, באיזה מטבע הוא היה, ואם שילמו סכום שונה",
    "voucher_value": "מה היה הסכום על השובר, וכמה עלתה הקנייה ששילמו בו",
    "balance_left": "כמה כסף נשאר בשובר, גם לא 'קצת' או 'הרבה', וכמה עלתה הקנייה ששילמו בו",
    "validity_months": "מה התוקף של השובר ואילו הגבלות יש עליו",
    "sale_restriction": "מה התוקף של השובר ואילו הגבלות יש עליו",
    "days_since_receipt": "מתי המוצר הגיע וכמה זמן עבר מאז, גם לא בערך",
    "days_since_purchase": "מתי המוצר נקנה וכמה זמן עבר מאז, גם לא בערך",
    "days_since_request": "כמה זמן אחרי בקשת הביטול היה החיוב, גם לא בערך (לא 'למחרת', 'השבוע' או 'אחרי חודש')",
    "refund_days_waited": "כמה זמן מחכים להחזר, גם לא בערך",
    "days_late": "מה תאריך האספקה, אם הוא כבר עבר, ואם המשלוח מאחר. רק לכתוב שנקבע תאריך ושהמשלוח עוד לא הגיע",
    "delay_minutes": "בכמה זמן הטכנאי איחר ומתי הגיע. רק לכתוב שלא הגיע בשעה שנקבעה, בלי 'שעות' או 'כל היום'",
    "wait_minutes": "בכמה זמן המשלוח איחר ומתי הגיע. רק לכתוב שלא הגיע בשעה שנקבעה, בלי 'שעות' או 'כל היום'",
    "has_tag": "אם התווית עוד על הבגד",
    "price": "כמה המוצר עלה, גם לא 'יקר' או 'זול'",
    "fee_amount": "כמה דמי ביטול נגבו, גם לא 'הרבה' או 'קצת'",
    "notice_given": "אם העסק הודיע מראש על סוף התקופה או לא",
    "price_after_stated_in_advance": "אם בחוזה כתוב מה המחיר אחרי התקופה",
    "price_raised_first_30_days": "אם המחיר השתנה אחרי ההארכה",
    "had_phone_conversation": "איך בוצעה ההזמנה, ואם דיברו עם נציג",
}


def forbidden(scn) -> list[str]:
    """Facts the story must NOT reveal (deleted on purpose -> MISSING_INFO)."""
    d = scn.get("deleted_fact")
    if not d:
        return []
    names = {k: desc for k, (_, _, desc) in FACTS.get(scn["issue_type"], {}).items()}
    return [HIDE.get(d, names.get(d, d))]


_TIME = (r"אתמול|שלשום|למחרת|(ב|ה)שבוע שעבר|בחודש שעבר|השבוע|לאחרונה|מזמן|(לפני|אחרי|כעבור|תוך|עברו|עבר) (כבר )?(כמעט |בערך |יותר מ|פחות מ|כ-?)?(כמה |\d+ |[א-ת]+ )?"
         r"(יום|יומיים|ימים|ימי עסקים|שבוע|שבועיים|שבועות|חודש|חודשיים|חודשים|שנה)(?![א-ת])|\d{1,2} ב(ינואר|פברואר|מרץ|אפריל|מאי|יוני|יולי|אוגוסט|ספטמבר|אוקטובר|נובמבר|דצמבר)")
_HOURS = r"\d{1,2}:\d{2}|שעתיים|שעות|חצי שעה|שעה וחצי|דקות|כל היום"
TIME_LEAK = {**{k: re.compile(_TIME) for k in ("days_since_receipt", "days_since_purchase", "days_since_request", "refund_days_waited", "days_late")},
             **{k: re.compile(_HOURS) for k in ("delay_minutes", "wait_minutes")}}


def reveals_time(scn, story) -> bool:
    """True if a story gives any time hint although its time fact was removed on purpose."""
    rx = TIME_LEAK.get(scn.get("deleted_fact"))
    return bool(rx and rx.search(story))


def time_checks(scn) -> list[str]:
    """For the judge: the exact number behind every time wording, and its legal side."""
    it, f, out = scn["issue_type"], scn["facts"], []
    short = f.get("product_category") in ("clothing_footwear", "jewelry")
    limits = {"days_since_receipt": ("מאז שהמוצר הגיע (עד בקשת הביטול)", 14, "ימים"), "days_since_details_doc": ("מאז שהגיע אישור ההזמנה", 14, "ימים"),
              "days_since_purchase": ("מאז הקנייה (עד בקשת הביטול)", 2 if short else 14, "ימים"),
              "refund_days_waited": ("המתנה להחזר", 7 if it == "STORE_CANCEL" else 14, "ימים"),
              "days_since_request": ("מבקשת הביטול עד החיוב", 6 if f.get("cancel_channel") == "registered_mail" else 3, "ימי עסקים"),
              "days_late": ("איחור במשלוח", 0, "ימים"), "delay_minutes": ("איחור הטכנאי", None, "דקות"), "wait_minutes": ("איחור המשלוח", None, "דקות")}
    for k, (name, lim, unit) in limits.items():
        v = f.get(k)
        if v is None:
            continue
        if lim is None:
            lim = max([x for x in (120, 240, 300) if v > x], default=120)
        side = f"יותר מ-{lim}" if v > lim else f"לא יותר מ-{lim}"
        out.append(f"{name}: בפועל {v} {unit}, כלומר {side}")
    if f.get("plan_in_days") is not None:
        out.append(f"מתי מתכננים לפנות לעסק: בעוד {f['plan_in_days']} ימים. הזמנים האחרים נספרים עד היום שבו נכתבה ההודעה, ולא עד הפנייה המתוכננת")
    return out
