# Rule table

Gold labels come from this table (`src/magiali/rules.py`): 30 rules for the 12 deep situations.
Sections were checked on 2026-12-07 against the consolidated Hebrew text:

- Consumer Protection Law, 1981: https://he.wikisource.org/wiki/חוק_הגנת_הצרכן
- Consumer Protection (Cancellation of Transaction) Regulations, 2010: https://he.wikisource.org/wiki/תקנות_הגנת_הצרכן_(ביטול_עסקה)

Wikisource is a consolidated copy, not the official gazette (Reshumot). A legal review is still recommended before the final report.

| rule_id | rule | section | verified | source |
|---|---|---|---|---|
| DIST-14D | ביטול עסקת מכר מרחוק תוך 14 יום | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ג(ג)(1) | yes | wikisource |
| DIST-FEE | תקרת דמי ביטול: 5% או 100 ש"ח, הנמוך | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ה(ב)(1) | yes | wikisource |
| DIST-4M | 4 חודשים ל-65+, אנשים עם מוגבלות ועולים חדשים, אם הייתה שיחה | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ג1(ג) | yes | wikisource |
| DIST-REFUND | החזר כספי תוך 14 יום מהודעת הביטול | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ה(א)(1) | yes | wikisource |
| DIST-DOC | 14 הימים נספרים מקבלת המוצר או מקבלת מסמך הפרטים, המאוחר מביניהם | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ג(ג)(1) | yes | wikisource (consolidated law) |
| DIST-EXC | מוצרים שאין להם ביטול בקנייה מרחוק: פסידים, שיוצרו במיוחד, מדיה שנפתחה | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ג(ד) | yes | wikisource |
| EXCEPTIONS | מוצרים שאין להם ביטול בקנייה בחנות | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 6 | yes | wikisource |
| DEFECT-NOFEE | ביטול בשל פגם או אי-התאמה: אסור לגבות דמי ביטול | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ה(א)(1) | yes | wikisource |
| STORE-14D | ביטול בחנות: רהיטים, חשמל ובית, 14 יום | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2(1) והתוספת | yes | wikisource |
| STORE-PKG-14D | ביטול בחנות: מוצר באריזה מקורית שלא נפתחה, 14 יום | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2(1), התוספת פרט 4 | yes | wikisource |
| STORE-CLOTH-2D | ביטול בחנות: ביגוד והנעלה, יומיים שאינם ימי מנוחה, עם תווית | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2(2) | yes | wikisource |
| STORE-50 | אין זכות ביטול בחנות בעסקה עד 50 ש"ח | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 1 | yes | wikisource |
| STORE-OTHER | אין זכות ביטול בחנות למוצר אחר שאריזתו נפתחה | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2 | yes | wikisource |
| STORE-JEWEL-2D | ביטול בחנות: תכשיט עד 3,000 ש"ח, יומיים שאינם ימי מנוחה | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2(7) | yes | wikisource (regulations); protocol.co.il |
| STORE-REFUND | ביטול בחנות: החזר כספי תוך 7 ימי עסקים, באמצעי התשלום המקורי | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 4(א) | yes | wikisource (regulations); protocol.co.il |
| STORE-FEE | ביטול בחנות: דמי ביטול עד 5% או 100 ש"ח | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 5 | yes | wikisource |
| VOUCHER | שובר זיכוי: תוקף שנתיים לפחות, בלי הגבלה למבצעים | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ז | yes | wikisource |
| VOUCHER-FACE | שובר זיכוי: בסכום ששולם, בלי חובה להציג חשבונית | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ז | yes | Amendment 32 text, fs.knesset.gov.il/18/law/18_lsr_301142.pdf |
| VOUCHER-CHANGE | שובר זיכוי: יתרה עד 5% מהשובר או 100 ש"ח (הנמוך) מוחזרת במזומן | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ז(ג) | yes | Amendment 32 text, fs.knesset.gov.il/18/law/18_lsr_301142.pdf |
| PRICE-17D | המחיר המוצג כולל מע"מ ובשקלים | חוק הגנת הצרכן, התשמ"א-1981, ס' 17ד | yes | wikisource |
| PRICE-17BD | מחיר על המוצר שונה מהקופה: משלמים את הנמוך | חוק הגנת הצרכן, התשמ"א-1981, ס' 17ב(ד) | yes | wikisource |
| CARD-MIN | אסור לדרוש סכום מינימום לתשלום באשראי | חוק הגנת הצרכן, התשמ"א-1981, ס' 12א | yes | wikisource |
| SUB-13D | ביטול עסקה מתמשכת: החוזה מסתיים תוך 3 ימי עסקים (6 בדואר רשום) | חוק הגנת הצרכן, התשמ"א-1981, ס' 13ד(ג) | yes | wikisource |
| TERM-13A | עסקה לתקופה קצובה: הודעה מראש ואיסור חידוש אוטומטי | חוק הגנת הצרכן, התשמ"א-1981, ס' 13א | yes | wikisource |
| TERM-EXT-30D | הארכה שסוכמה אחרי מועד ההודעה: אסור להעלות מחיר ב-30 הימים הראשונים | חוק הגנת הצרכן, התשמ"א-1981, ס' 13א(ג)(2) | yes | wikisource (consolidated law); protocol.co.il |
| TECH-HOURS | ביקור טכנאי רק בין 08:00 ל-19:00 (שישי וערב חג עד 13:00) | חוק הגנת הצרכן, התשמ"א-1981, ס' 18א(ג)(1א) | yes | wikisource (consolidated law); chamber.org.il |
| TECH-18A | טכנאי: איחור של יותר משעתיים אסור; פיצוי 300/600 ש"ח מעבר ל-4/5 שעות | חוק הגנת הצרכן, התשמ"א-1981, ס' 18א | yes | wikisource |
| SIGN | הודעה שאין ביטול חייבת לסייג שאינה חלה במקרים שקבע החוק | חוק הגנת הצרכן, התשמ"א-1981, ס' 2(ב2) | yes | wikisource |
| DELIV-NOFEE | מוצר שלא סופק במועד שנקבע: מותר לבטל בלי דמי ביטול, החזר תוך 14 יום | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ה(א) | yes | wikisource |
| DELIV-WAIT | משלוח שתואם לשעה: המתנה של יותר משעתיים אסורה; פיצוי 300/600 ש"ח מעבר ל-4/5 שעות | חוק הגנת הצרכן, התשמ"א-1981, ס' 18א(ג)(1)(ה) ו-(2) | yes | wikisource |

## Known simplifications

- Clothing and jewelry (2 days excluding rest days), subscriptions (3/6 business days) and in-store refunds (7 business days): the generator states the count already in the right unit, so the engine compares numbers only.
- 4 calendar months for protected consumers are modelled as 120 days; the generator avoids days 121-123.
- The verdict describes the day the story is written. A plan to contact the business later (plan_in_days) never changes the verdict, only the advice (last day to cancel).
- Buying on sale (on_sale) never changes the verdict: the 2010 regulations have no exception for discounted goods.
- Fixed-term deals ending within 4 months of signing (no notice needed) are not modelled.
- Statutory damages a court may award (e.g. for continued billing after cancellation) are not part of the verdict.
