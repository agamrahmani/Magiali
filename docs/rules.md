# Rule table

Gold labels come from this table (`src/magiali/rules.py`). Every section was checked on 2026-12-07 against the consolidated Hebrew text:

- Consumer Protection Law, 1981: https://he.wikisource.org/wiki/חוק_הגנת_הצרכן
- Consumer Protection (Cancellation of Transaction) Regulations, 2010: https://he.wikisource.org/wiki/תקנות_הגנת_הצרכן_(ביטול_עסקה)

Wikisource is a consolidated copy, not the official gazette (Reshumot). A legal review is still recommended before the final report.

| rule_id | rule | section | verified |
|---|---|---|---|
| DIST-14D | ביטול עסקת מכר מרחוק תוך 14 יום | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ג(ג)(1) | yes |
| DIST-FEE | תקרת דמי ביטול: 5% או 100 ש"ח, הנמוך | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ה(ב)(1) | yes |
| DIST-4M | 4 חודשים ל-65+, אנשים עם מוגבלות ועולים חדשים, אם הייתה שיחה | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ג1(ג) | yes |
| DIST-REFUND | החזר כספי תוך 14 יום מהודעת הביטול | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ה(א)(1) | yes |
| DIST-EXC | מוצרים שאין להם ביטול בקנייה מרחוק: פסידים, שיוצרו במיוחד, מדיה שנפתחה | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ג(ד) | yes |
| EXCEPTIONS | מוצרים שאין להם ביטול בקנייה בחנות | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 6 | yes |
| DEFECT-NOFEE | ביטול בשל פגם או אי-התאמה: אסור לגבות דמי ביטול | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ה(א)(1) | yes |
| STORE-14D | ביטול בחנות: רהיטים, חשמל ובית, 14 יום | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2(1) והתוספת | yes |
| STORE-PKG-14D | ביטול בחנות: מוצר באריזה מקורית שלא נפתחה, 14 יום | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2(1), התוספת פרט 4 | yes |
| STORE-CLOTH-2D | ביטול בחנות: ביגוד והנעלה, יומיים שאינם ימי מנוחה, עם תווית | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2(2) | yes |
| STORE-50 | אין זכות ביטול בחנות בעסקה עד 50 ש"ח | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 1 | yes |
| STORE-OTHER | אין זכות ביטול בחנות למוצר אחר שאריזתו נפתחה | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 2 | yes |
| STORE-FEE | ביטול בחנות: דמי ביטול עד 5% או 100 ש"ח | תקנות הגנת הצרכן (ביטול עסקה), התשע"א-2010, תקנה 5 | yes |
| VOUCHER | שובר זיכוי: תוקף שנתיים לפחות, בלי הגבלה למבצעים | חוק הגנת הצרכן, התשמ"א-1981, ס' 14ז | yes |
| PRICE-17D | המחיר המוצג כולל מע"מ ובשקלים | חוק הגנת הצרכן, התשמ"א-1981, ס' 17ד | yes |
| PRICE-17BD | מחיר על המוצר שונה מהקופה: משלמים את הנמוך | חוק הגנת הצרכן, התשמ"א-1981, ס' 17ב(ד) | yes |
| CARD-MIN | אסור לדרוש סכום מינימום לתשלום באשראי | חוק הגנת הצרכן, התשמ"א-1981, ס' 12א | yes |
| SUB-13D | ביטול עסקה מתמשכת: החוזה מסתיים תוך 3 ימי עסקים (6 בדואר רשום) | חוק הגנת הצרכן, התשמ"א-1981, ס' 13ד(ג) | yes |
| TERM-13A | עסקה לתקופה קצובה: הודעה מראש ואיסור חידוש אוטומטי | חוק הגנת הצרכן, התשמ"א-1981, ס' 13א | yes |
| TECH-18A | טכנאי: איחור של יותר משעתיים אסור; פיצוי 300/600 ש"ח מעבר ל-4/5 שעות | חוק הגנת הצרכן, התשמ"א-1981, ס' 18א | yes |
| SIGN | הודעה שאין ביטול חייבת לסייג שאינה חלה במקרים שקבע החוק | חוק הגנת הצרכן, התשמ"א-1981, ס' 2(ב2) | yes |

## Known simplifications

- Clothing (2 days excluding rest days) and subscriptions (3/6 business days): the generator states the count already in the right unit, so the engine compares numbers only.
- 4 calendar months for protected consumers are modelled as 120 days; the generator avoids days 121-123.
- Jewelry up to 3,000 NIS bought in a store (2 days, regulation 2(7)) is not modelled.
- In-store refund timing (7 business days, regulation 4(a)) is not modelled.
- The 'up to 10,000 NIS' compensation for continued billing is mentioned in a remedy text only and is not verified.
