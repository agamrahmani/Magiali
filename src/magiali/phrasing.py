"""Time wording chosen by code, so the story can be vague or use dates and still
fall on the correct side of every legal boundary (2, 7, 14, 120 days)."""
from __future__ import annotations

import datetime as dt

MONTHS = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]
SMALL = {1: "יום", 2: "יומיים", 3: "שלושה ימים", 4: "ארבעה ימים", 5: "חמישה ימים", 6: "שישה ימים"}


def ago(rng, n):
    """Natural wording for 'n days ago'. Never crosses 2, 14 or 120 days."""
    if n == 0:
        return "היום"
    if n == 1:
        return "אתמול"
    if n == 2:
        return rng.choice(["לפני יומיים", "שלשום"])
    if n < 7:
        return f"לפני {SMALL[n]}"
    if n == 7:
        return rng.choice(["לפני שבוע", "לפני שבוע בדיוק"])
    if n < 14:
        return rng.choice(["לפני שבוע וקצת", "לפני פחות משבועיים", f"לפני {n} ימים"])
    if n == 14:
        return rng.choice(["לפני שבועיים", "בדיוק לפני שבועיים"])
    if n < 21:
        return rng.choice(["לפני שבועיים וקצת", "לפני קצת יותר משבועיים", f"לפני שבועיים ו{SMALL[n - 14]}"])
    if n == 21:
        return "לפני שלושה שבועות"
    if n < 28:
        return rng.choice(["לפני שלושה שבועות וקצת", f"לפני {n} ימים"])
    if n <= 31:
        return f"לפני {n} ימים"
    for days, txt in ((45, "חודש וחצי"), (60, "חודשיים"), (90, "שלושה חודשים")):
        if n == days:
            return f"לפני {txt}"
    if n < 60:
        return rng.choice(["לפני יותר מחודש", f"לפני {n} ימים"])
    if n < 90:
        return "לפני יותר מחודשיים"
    if n < 115:
        return "לפני יותר משלושה חודשים"
    if n <= 120:
        return "לפני כמעט ארבעה חודשים"
    return "לפני קצת יותר מארבעה חודשים"


def _date(d, year=False):
    return f"{d.day} ב{MONTHS[d.month - 1]}"


def days_phrase(rng, n, event):
    """One wording for 'event happened n days ago': number, natural or two dates."""
    r = rng.random()
    if n >= 3 and r < 0.25:
        today = dt.date(2026, 1, 15) + dt.timedelta(days=rng.randrange(330))
        return f"{event} ב-{_date(today - dt.timedelta(days=n))}, והיום {_date(today)} (לכתוב את שני התאריכים)"
    if n >= 3 and r < 0.5:
        return f"{event} לפני {n} ימים"
    return f"{event} {ago(rng, n)} (לשמור על המשמעות, לא לעגל)"


def exact_phrase(n, event):
    """Exact count: used when the story also says when the customer plans to contact the business."""
    return f"{event} {['היום', 'אתמול', 'לפני יומיים'][n] if n < 3 else f'לפני {n} ימים'} (לשמור על המספר)"


def plan_phrase(n):
    when = {1: "מחר", 2: "מחרתיים", 7: "בעוד שבוע"}.get(n, f"בעוד {SMALL.get(n, f'{n} ימים')}")
    return f"מתכנן/ת לפנות לעסק {when} (לכתוב את זה, בלי לשנות את הזמן)"


def after_phrase(n, event):
    """'asked to cancel n days after the event' (used when a refund is already pending)."""
    if n == 0:
        return f"באותו יום ש{event}"
    if n == 1:
        return f"יום אחרי ש{event}"
    if n == 2:
        return f"יומיים אחרי ש{event}"
    return f"{n} ימים אחרי ש{event}"


def clock_phrase(rng, minutes):
    """Agreed hour and arrival hour, minutes apart."""
    latest = max(8 * 60, 19 * 60 - minutes)
    start = rng.randrange(8 * 60, latest + 1, 30)
    end = start + minutes
    f = lambda m: f"{m // 60}:{m % 60:02d}"
    return f"נקבע לשעה {f(start)} והגיעו רק ב-{f(end)} (לכתוב את שתי השעות)"


def charge_phrase(rng, n):
    """Charge n business days after the request (limits: 3, or 6 by registered mail)."""
    if n == 0:
        return "החיוב היה באותו יום שבו ביקש/ה לבטל"
    if n == 1:
        return "החיוב היה יום עסקים אחד אחרי בקשת הביטול"
    opts = [f"החיוב היה {n} ימי עסקים אחרי בקשת הביטול"]
    if n > 25:
        opts.append("החיוב היה יותר מחודש אחרי בקשת הביטול")
    elif n > 11:
        opts.append("החיוב היה יותר משבועיים אחרי בקשת הביטול")
    return rng.choice(opts)
