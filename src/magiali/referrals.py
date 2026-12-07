"""Referral table for the 16 routing-only situations and the out-of-domain class.

For these classes the system gives no verdict. As promised in the week-5 scope
slide ("Situation X, rule Y, contact Z"), it names the relevant law and where to
turn. `verified` stays False until each line is checked against the law text
(wikisource is blocked from the cloud container; check from the Mac).
"""
from __future__ import annotations

CPL = "חוק הגנת הצרכן, התשמ\"א-1981"
AUTH = "הרשות להגנת הצרכן ולסחר הוגן"
SMALL_CLAIMS = "תביעה קטנה בבית משפט לתביעות קטנות"

# class: (law or section, where to turn, verified)
REFERRALS = {
    "REF_REMOTE_SERVICE_CANCEL": (f"{CPL}, ס' 14ג (עסקת מכר מרחוק, גם לשירות)", AUTH, False),
    "REF_DOOR_TO_DOOR": (f"{CPL}, ס' 14 (עסקת רוכלות)", AUTH, False),
    "REF_SALES_EVENT": (f"{CPL} (עסקה בכנס מכירה)", AUTH, False),
    "REF_COURSE_TRIP_IN_STORE": (f"{CPL} (ביטול שירות שנקנה בבית העסק)", AUTH, False),
    "REF_NEW_CAR": ("תקנות הגנת הצרכן (ביטול עסקה), התשע\"א-2010 (רכב)", AUTH, False),
    "REF_GIFT_CARD": (f"{CPL}, ס' 14ח (שובר מתנה)", AUTH, False),
    "REF_MISLEADING_AD": (f"{CPL}, ס' 7 (פרסומת מטעה)", AUTH, False),
    "REF_CANCEL_MISREPRESENTATION": (f"{CPL}, ס' 2 (איסור הטעיה) ו-ס' 32 (ביטול בשל הטעיה)", SMALL_CLAIMS, False),
    "REF_PRICE_TAGGING": (f"{CPL}, ס' 17ב (הצגת מחירים)", AUTH, False),
    "REF_EXIT_FEE": (f"{CPL} (עסקה מתמשכת); בתקשורת גם רישיון משרד התקשורת", "משרד התקשורת (תקשורת) או " + AUTH, False),
    "REF_LOYALTY_CLUB": (f"{CPL} (מועדון לקוחות)", AUTH, False),
    "REF_MEDICAL_SERVICE": (f"{CPL} (עסקה מתמשכת בשירותי רפואה)", AUTH, False),
    "REF_SPAM": ("חוק התקשורת (בזק ושידורים), התשמ\"ב-1982, ס' 30א", SMALL_CLAIMS, False),
    "REF_DELIVERY_DELAY": (f"{CPL} (מועד אספקה)", AUTH, False),
    "REF_WARRANTY": ("תקנות הגנת הצרכן (אחריות ושירות לאחר מכירה), התשס\"ו-2006", AUTH, False),
    "REF_OLD_APPLIANCE_PICKUP": ("חוק לטיפול סביבתי בציוד חשמלי ואלקטרוני ובסוללות, התשע\"ב-2012", "המשרד להגנת הסביבה", False),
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
