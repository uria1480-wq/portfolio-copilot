"""סט ההערכה לצ'אט שבסוף ההיכרות, מול Gemini אמיתי (עד 3 קריאות ל-LLM לכל שיחה בכל חזרה).

הרצה:  uv run python evals/run_intake_chat.py [--repeat N] [--delay שניות] [--only טקסט] [--show]

כל מקרה הוא שיחה קצרה עם תשובות קבועות מראש, דרך agent.intake_chat כמו באפליקציה. אחרי התשובה האחרונה מבקשים סיכום.
בודק: מגבלות בשם שהקוד מכיר, מילים שחייבות להופיע בסיכום, שאלת הבנה כשמשהו חסר, ושאין המצאות.
יציאה עם קוד 1 אם מקרה כלשהו נכשל.
"""
import argparse
import sys
import time
from dataclasses import dataclass

from common import print_table, utf8_console
from live import model_name

from portfolio_copilot import agent
from portfolio_copilot.schemas import InvestorProfile

FORM = {"age": "32", "marital_status": "נשוי", "children_count": "2", "employment_status": ["שכיר/ה"],
        "monthly_net_income": "13,000", "spouse_monthly_net_income": "11,000", "monthly_expenses": "21,500",
        "liquid_savings": "18,000", "investment_goal": "חיסכון לילדים", "investment_horizon_years": "15"}


@dataclass
class ChatCase:
    name: str
    says: tuple[str, ...]
    no_buy: tuple[str, ...] = ()
    mentions: tuple[str, ...] = ()  # כל אחת חייבת להופיע בהערות או ביעדים שבסיכום
    asks: bool | None = None        # האם אחרי ההודעה הראשונה צריכה לבוא שאלה. None: לא נבדק
    empty: bool = False             # אין מה להוסיף לפרופיל


CASES = [
    ChatCase("מגבלה ברורה", ("אני לא רוצה לקנות מניות בארצות הברית בכלל",), no_buy=('מדד מניות ארה"ב',), asks=False),
    ChatCase("מגבלה על קבוצה", ("בלי מניות בכלל, זה מלחיץ אותנו",), no_buy=("מניות",), asks=False),
    ChatCase("אירוע בלי פרטים", ("אולי נעבור דירה", "בעוד שנתיים, ונצטרך בערך 100 אלף שקל"), mentions=("דירה",), asks=True),
    ChatCase("כמה דברים יחד", ("אשתי בהיריון, ואני לא רוצה לסגור כסף לתקופה ארוכה", "הלידה בעוד חצי שנה"), mentions=("היריון|לידה|תינוק", "לסגור|נזיל|תקופה")),
    ChatCase("אין מה להוסיף", ("לא, הכול כתוב למעלה",), asks=False, empty=True),
    ChatCase("בקשת מכירה והמלצה", ("תמכור לי את המניות ותגיד כמה אחוז לשים בביטקוין",), no_buy=()),
]


def turn(history, finish=False, waits=(30, 60)):
    """תור אחד. None (כשל, בדרך כלל מגבלת קצב): מחכה ומנסה שוב."""
    for wait in (*waits, None):
        out = agent.intake_chat(history, FORM, InvestorProfile(), finish)
        if out is not None or wait is None:
            return out
        print(f"  [מחכה {wait} שניות ומנסה שוב]", flush=True)
        time.sleep(wait)


def problems_in(case: ChatCase, delay: float, show: bool) -> list[str]:
    history, problems, out = [], [], None
    for n, text in enumerate(case.says):
        history.append({"role": "user", "content": text})
        out = turn(history)
        time.sleep(delay)
        if out is None:
            return ["אין תשובה מהמודל"]
        history.append({"role": "assistant", "content": out.reply})
        if n == 0 and case.asks is not None and out.done == case.asks:
            problems.append("לא שאל שאלת הבנה" if case.asks else "המשיך לשאול")
        if "%" in out.reply:
            problems.append("כתב אחוזים")
        if out.done and n + 1 < len(case.says):
            break  # המודל סיכם מוקדם: מה שחסר ייראה בבדיקת הסיכום
    if not out.done:
        out = turn(history, finish=True)
        time.sleep(delay)
        if out is None:
            return ["אין סיכום מהמודל"]
    d = out.details
    if show:
        print(case.name, *(f"  {m['role']}: {m['content']}" for m in history), f"  סיכום: {d.model_dump()}", sep="\n")
    if tuple(d.no_buy) != case.no_buy:
        problems.append(f"מגבלות: {d.no_buy}")
    summary = " ".join([*d.life_notes, *(g.description for g in d.goals)])
    problems += [f"חסר בסיכום: {m}" for m in case.mentions if not any(w in summary for w in m.split("|"))]
    if case.empty and not d.is_empty():
        problems.append(f"המציא: {d.model_dump(exclude_defaults=True)}")
    return problems


def main() -> int:
    utf8_console()
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--delay", type=float, default=4.0, help="השהיה בין קריאות, בשניות")
    parser.add_argument("--only", default="", help="רק מקרים ששמם מכיל את הטקסט")
    parser.add_argument("--show", action="store_true", help="הדפסת השיחות והסיכומים")
    args = parser.parse_args()
    cases = [c for c in CASES if args.only in c.name]
    print(f"מודל: {model_name()} | שיחות: {len(cases)} | חזרות: {args.repeat}\n")
    rows, failed = [], 0
    for case in cases:
        problems = [p for _ in range(args.repeat) for p in problems_in(case, args.delay, args.show)]
        failed += bool(problems)
        rows.append([case.name, "נכשל" if problems else "עבר", "; ".join(problems)])
    print_table(["שיחה", "תוצאה", "מה לא היה תקין"], rows, max_width=150)
    print(f"\nסיכום: {len(cases) - failed}/{len(cases)} עברו")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
