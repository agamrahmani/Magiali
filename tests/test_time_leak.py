from magiali.render import reveals_time


def test_hidden_time_is_found():
    s = {"deleted_fact": "days_since_receipt"}
    for bad in ("בדיוק כשנגנבו לי האופניים בשבוע שעבר הזמנתי מנורה", "קניתי אתמול", "זה הגיע לפני 5 ימים", "לפני שבועיים קניתי", "ב-3 במרץ קניתי", "עברו כבר כמה ימים"):
        assert reveals_time(s, bad), bad
    for ok in ("הזמנתי מנורה באתר והם סירבו להחזיר כסף", "קניתי חצאית, לא השתמשתי בה", "מותר להם לסרב?", "אני מתכננת לפנות אליהם מחר"):
        assert not reveals_time(s, ok), ok
    assert reveals_time({"deleted_fact": "delay_minutes"}, "חיכיתי שעתיים") and not reveals_time({"deleted_fact": "delay_minutes"}, "לא הגיע בשעה שנקבעה")
    assert not reveals_time({"deleted_fact": "price"}, "קניתי אתמול")
