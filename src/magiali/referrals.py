"""Referral table for the 16 routing-only situations and the out-of-domain class.

For these classes the system gives no verdict. As promised in the week-5 scope
slide ("Situation X, rule Y, contact Z"), it names the relevant law and where to
turn. All lines were checked on 2026-12-07 against the consolidated text on
he.wikisource.org (consumer law, cancellation regulations, communications law,
e-waste law).
"""
from __future__ import annotations

CPL = "חוק הגנת הצרכן, התשמ\"א-1981"
REGS = "תקנות הגנת הצרכן (ביטול עסקה), התשע\"א-2010"
AUTH = "הרשות להגנת הצרכן ולסחר הוגן"
SMALL_CLAIMS = "תביעה קטנה בבית משפט לתביעות קטנות"

# class: (law or section, where to turn, verified)
REFERRALS = {
    "REF_REMOTE_SERVICE_CANCEL": (f"{CPL}, ס' 14ג(ג)(2) (שירות שהוזמן מרחוק: 14 יום, ולפחות יומיים שאינם ימי מנוחה לפני השירות)", AUTH, True),
    "REF_DOOR_TO_DOOR": (f"{CPL}, ס' 14 (עסקה ברוכלות: ביטול עד 14 יום)", AUTH, True),
    "REF_SALES_EVENT": (f"{REGS}, תקנה 2(5) ופרט 20 בתוספת (אירוע הצגה: 14 יום)", AUTH, True),
    "REF_COURSE_TRIP_IN_STORE": (f"{REGS}, תקנה 2(3) ופרטים 8-9 בתוספת (נופש, נסיעה, חוגים וקורסים)", AUTH, True),
    "REF_NEW_CAR": (f"{REGS}, תקנה 2(6) ופרט 21 בתוספת (14 יום, אם הרכב עוד לא נרשם על שם הצרכן)", AUTH, True),
    "REF_GIFT_CARD": (f"{CPL}, ס' 14ח (תווי קנייה: תוקף 5 שנים לפחות) ו-ס' 14ז(ד)", AUTH, True),
    "REF_MISLEADING_AD": (f"{CPL}, ס' 2 (איסור הטעיה) ו-ס' 7 (אחריות להטעיה בפרסומת)", AUTH, True),
    "REF_CANCEL_MISREPRESENTATION": (f"{CPL}, ס' 32 (ביטול בזמן סביר; החזר תוך 7 ימים)", SMALL_CLAIMS, True),
    "REF_PRICE_TAGGING": (f"{CPL}, ס' 17ב(א) (חובת הצגת מחיר על הטובין)", AUTH, True),
    "REF_EXIT_FEE": (f"{CPL}, ס' 13א1 והתוספת הרביעית (מכון כושר); בתקשורת: רישיונות והוראות משרד התקשורת",
                     "משרד התקשורת (תקשורת) או " + AUTH, True),
    "REF_LOYALTY_CLUB": (f"{CPL}, ס' 16א (שינוי תכנית הטבות לצרכן או סיומה)", AUTH, True),
    "REF_MEDICAL_SERVICE": (f"{CPL}, ס' 13ה-13ז (עסקה מתמשכת בשירותי רפואה)", AUTH, True),
    "REF_SPAM": ("חוק התקשורת (בזק ושידורים), התשמ\"ב-1982, ס' 30א (סיום עסקה מתמשכת = סירוב לפרסומות; עד 1,000 ש\"ח להודעה)", SMALL_CLAIMS, True),
    "REF_DELIVERY_DELAY": (f"{CPL}, ס' 14ה(א) (קנייה מרחוק: לא סופק במועד, ביטול בלי דמי ביטול) ו-ס' 18א(ג)(1)(ה) (הובלה שתואמה לשעה)", AUTH, True),
    "REF_WARRANTY": ("תקנות הגנת הצרכן (אחריות ושירות לאחר מכירה), התשס\"ו-2006, מכוח ס' 18א(א)", AUTH, True),
    "REF_OLD_APPLIANCE_PICKUP": ("חוק לטיפול סביבתי בציוד חשמלי ואלקטרוני ובסוללות, התשע\"ב-2012, ס' 30(א)", "המשרד להגנת הסביבה", True),
}

OUT_OF_DOMAIN_BODIES = {
    "טיסות וחבילות נופש": "רשות התעופה האזרחית; חוק שירותי תעופה (פיצוי וסיוע בשל ביטול טיסה או שינוי בתנאיה), התשע\"ב-2012",
    "בנקים וכרטיסי אשראי": "הפיקוח על הבנקים, בנק ישראל",
    "ביטוח": "רשות שוק ההון, ביטוח וחיסכון",
    "חשמל, מים וגז": "רשות החשמל, רשות המים, משרד האנרגיה",
    "שכירות דירה": "לא דיני צרכנות: חוק השכירות והשאילה; ייעוץ משפטי",
    "עבודה": "לא דיני צרכנות: זכויות עובדים, משרד העבודה או בית הדין לעבודה",
}


def referral(issue_type: str):
    """(section, remedy) for a non-deep class."""
    if issue_type in REFERRALS:
        law, contact, _ = REFERRALS[issue_type]
        return law, f"לפנות אל: {contact}"
    if issue_type == "OUT_OF_DOMAIN":
        return "", "מחוץ לדיני הצרכנות. לפי הנושא: " + "; ".join(f"{k}: {v}" for k, v in OUT_OF_DOMAIN_BODIES.items())
    return "", "השאלה לא קשורה לזכויות צרכן"
