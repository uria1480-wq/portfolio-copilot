# Portfolio Copilot - Modules

## 1. התרחיש הראשון (Thin Slice) - בוצע והוחלף
- **אז**: סכום להפקדה חודשית ויעדי הקצאה -> כמה שקלים לקנות מכל נכס.
- **היום**: החלוקה נעשית ב-`allocate_monthly` (`monthly.py`) לפי חוקים קבועים: קודם השלמת קרן החירום, והשאר לפי התמהיל של ההצעה. בלי LLM.

## 2. מודולים (מצב נוכחי)
| מודול | מה הוא עושה | ממי הוא מקבל | מי משתמש בו | LLM? |
| --- | --- | --- | --- | --- |
| `schemas.py` | פרופיל המשקיע (Pydantic): שדות, אימות כל ערך, עדכון בטוח (`apply_profile_update`), "לא יודע"/"אין", אופק משנת יעד, מה חסר בראיון, `is_partnered()`, ועיצוב סכום (`format_money`). `life_notes` (עד 5 הערות, עד 140 תווים, בלי כפילויות) ו-`apply_life_note` | ערכים מהכלים `update_profile` ו-`add_life_note` | כל המודולים | לא |
| `db.py` | SQLite: משתמשים, פרופיל (JSON), תלושים שהועלו, היסטוריית דיווחים חודשיים, וערכים לפי מפתח (`set_state`/`get_state`/`delete_state`, טבלת `state`: ההתאמה המאושרת) | פרופיל, תלוש, דיווח והתאמה מאושרת מ-`app.py` ומהסוכן | `app.py`, `agent.py`, `agent_tools.py` ו-`adjustments.py` (דרך ה-Store שמועבר אליהם) | לא |
| `restrictions.py` | חמשת סוגי הנכסים והתחליפים. "אל תקנה X": זיהוי סוג נכס או קבוצה ("מניות", "אג"ח") מטקסט, והעברת החלק האסור לתחליף (`apply_restrictions`). לאן הולכת קרן החירום | פרופיל (`no_buy_symbols`), טקסט מהכלי | `proposal.py`, `monthly.py`, `agent_tools.py` | לא |
| `proposal.py` | "קבל הצעה" (`build_proposal`): קרן חירום, חובות, תמהיל בסוגי נכסים (כולל החלת ההגבלות), מסלול פנסיה והשתלמות | פרופיל | `app.py`, `agent_tools.py`, `monthly.py`, `adjustments.py`, `ui.py` | לא (חוקים בקוד) |
| `adjustments.py` | התאמות מוצעות להצעה. הסכמה הסגורה `ProposalAdjustments` (מניות -15 עד +5, קרן חירום +0 עד +6, סדר צעדים, גורמים מרשימה סגורה, עד 3 סיבות), עם חיתוך לגבולות. `apply_adjustments`: הקוד מחיל את ההתאמה (תקרת גיל והגבלות בתוקף, סכום 100, קרן חירום עד 12 חודשים, סדר צעדים בלבד). `suggest_adjustments`: הקריאה ל-LLM (temperature=0, פלט מובנה, כל כשל = None). `propose_adjustment`, `approve`/`reject`/`approved_adjustments` (שמירה ב-Store), `adjustment_view` לתצוגה, `plan_overrides` לדוח החודשי, והדגל `adjustments_enabled()` (`ADJUSTMENTS_ENABLED`) | פרופיל והצעה בסיסית; client ושם מודל מ-`agent.suggest_proposal_adjustments` | `app.py`, `agent.py`, `agent_tools.py`, `monthly.py`, `ui.py` | כן (הצעה בלבד: הקוד חותך ומחליט, המשתמש מאשר) |
| `monthly.py` | ניהול חודשי: חלוקת ההשקעה (`allocate_monthly`), דיווח חודשי (`monthly_report`), מעקב קרן החירום על פני ההיסטוריה (`emergency_deposited`), ברירת מחדל לאחוז, שורת היסטוריה. התאמה מאושרת (פרמטר `adjustments`) משנה את יעד הקרן ואת התמהיל דרך `adjustments.plan_overrides` | פרופיל, סכומי החודש, היסטוריית הדיווחים והתאמה מאושרת (אם יש) | `app.py`, `agent_tools.py`, `ui.py` | לא (חוקים בקוד) |
| `situation.py` | תמונת המצב ל"המצב שלי": ערך ומקור לכל שדה ("ראיון" / "דיווח חודשי"), תוספות מהדיווחים, מה חסר | פרופיל מה-Store והיסטוריה מ-`app.py` | `app.py` | לא |
| `agent.py` | פרומפט המערכת, שיחה מרובת תורות, לולאת קריאה לכלים חסומה (`MAX_TOOL_ROUNDS=4`), תקרות עלות (`MAX_HISTORY_MESSAGES=20` הודעות אחרונות, `MAX_REPLY_TOKENS=2048` לתשובה), התאריך של היום בהקשר. מחזיק את ה-client ושם המודל, וחושף לקריאת תלוש רק את `read_payslip(path)` ולהצעת התאמה רק את `suggest_proposal_adjustments(profile, base)` | היסטוריית השיחה, פרופיל ו-Store מ-`app.py`; נתיב תלוש; פרופיל והצעה בסיסית | `app.py` (ההיכרות, "שאל את הסוכן", העלאת תלוש והתאמות מוצעות) | כן |
| `agent_tools.py` | הגדרות הכלים והרצתם: `update_profile`, `add_restriction`, `remove_restriction`, `add_life_note`, `get_proposal`, `get_monthly_allocation`. `update_profile` מחזיר `optional_question` פעם אחת, כשהראיון מושלם. כשיש התאמה מאושרת, `get_proposal` מחזיר את ההצעה המותאמת ו-`adjustment` (גורמים, סיבות, מספרי לפני), ו-`get_monthly_allocation` מחלק לפיה. אישור התאמה הוא כפתור בממשק, לא כלי | ארגומנטים מה-LLM דרך `agent.py` | `agent.py` | לא (קריאה לכלים: הקוד מחשב, ה-LLM מסביר) |
| `documents.py` | קריאת תלוש שכר (PDF): חילוץ טקסט בקוד, הסתרת פרטים מזהים, חילוץ שדות ב-LLM, בדיקות חשבון (`check_payslip`). גם `extract_json`, המשותף לסוכן | קובץ PDF, client ושם מודל מ-`agent.read_payslip` | `agent.py` | כן (חילוץ + אימות בקוד) |
| `ui.py` | CSS ופונקציות HTML: פרופיל, התקדמות ההיכרות, תמונת מצב, הצעה, דיווח חודשי, היסטוריה, והודעת קריאת תלוש עם אזהרות בדיקת החשבון (`payslip_status_html`). בלוקי "מה השפיע עליך" ו"הצעה מותאמת" עם לפני/אחרי (`adjustments_html`) | אובייקטים מוכנים (`Proposal`, `MonthlyReport`, `AdjustmentView`, תמונת מצב, אזהרות) | `app.py` | לא |
| `app.py` | ממשק Gradio בעברית: היכרות, המצב שלי (כולל כפתורי "אשר את ההצעה המותאמת" / "השאר את ההצעה הבסיסית", מוסתרים כשהדגל כבוי), ניהול חודשי, שאל את הסוכן. חיווט בלבד, בלי לוגיקה עסקית. `--fresh` (מסד בזיכרון), `--share` (קישור ציבורי עם סיסמה מ-`SHARE_PASSWORD`) | פעולות המשתמש בממשק | נקודת הכניסה (`python -m portfolio_copilot.app` או `portfolio-copilot`) | לא |

כיוון התלויות במודולי החישוב: `restrictions` ← `proposal` ← `adjustments` ← `monthly`. כולם תלויים רק ב-`schemas`, ואף אחד מהם לא מייבא openai. `adjustments` מקבל את ה-client כפרמטר מ-`agent.py`, כמו `documents`.

## 3. מה עוד חסר (ראו mvp.md)
סט הערכה לשיחה, לסוכן ולהצעה. אימות קריאה לכלים מול Gemini אמיתי.
