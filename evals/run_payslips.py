"""סט ההערכה לקריאת תלושים, מול Gemini אמיתי (קריאה אחת ל-LLM לכל תלוש בכל חזרה). התלושים בדויים.

הרצה:  uv run python evals/run_payslips.py [--repeat N] [--delay שניות] [--only טקסט]

אותו מסלול כמו האפליקציה (agent.read_payslip), רק שהטקסט מגיע מ-payslip_cases.py ולא מקובץ PDF.
בודק את החודש, הנטו, הפנסיה וההשתלמות, ושמסמך אחר נדחה. יציאה עם קוד 1 אם מקרה כלשהו נכשל.
"""
import argparse
import sys
import time

from common import print_table, utf8_console
from live import RATE_LIMIT_WAITS, _retryable, model_name
from payslip_cases import CASES, SUMMARY_FIELDS

from portfolio_copilot import agent, documents


def read_live(text: str) -> dict:
    """קורא תלוש אחד. אחרי 429 או 5xx מחכה ומנסה שוב."""
    original = documents.pdf_to_text
    documents.pdf_to_text = lambda path: text
    try:
        for wait in RATE_LIMIT_WAITS:
            try:
                return agent.read_payslip("case.pdf")
            except Exception as e:  # noqa: BLE001
                if not _retryable(str(e)):
                    raise
                print(f"  [{str(e)[:40]}: מחכה {wait} שניות ומנסה שוב]", flush=True)
                time.sleep(wait)
        return agent.read_payslip("case.pdf")
    finally:
        documents.pdf_to_text = original


def problems_in(case) -> list[str]:
    """מה לא נקרא נכון. רשימה ריקה = עבר."""
    try:
        doc = read_live(case.text)
    except ValueError as e:
        rejected = str(e) == documents.NOT_A_PAYSLIP_MSG
        return [] if rejected and not case.is_payslip else [str(e)]
    except Exception as e:  # noqa: BLE001
        return [f"שגיאת תקשורת: {e}"]
    if not case.is_payslip:
        return ["נקרא כתלוש"]
    got = [doc["summary"][f] for f in SUMMARY_FIELDS]
    wrong = [f"{f}: {g} במקום {e}" for f, g, e in zip(SUMMARY_FIELDS, got, case.expected) if (g or None) != e]
    return wrong + doc["warnings"]


def main() -> int:
    utf8_console()
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--delay", type=float, default=4.0, help="השהיה בין קריאות, בשניות")
    parser.add_argument("--only", default="", help="רק מקרים ששמם מכיל את הטקסט")
    args = parser.parse_args()
    cases = [c for c in CASES if args.only in c.name]
    print(f"מודל: {model_name()} | תלושים: {len(cases)} | חזרות: {args.repeat}\n")
    rows, failed = [], 0
    for case in cases:
        problems = []
        for _ in range(args.repeat):
            problems += problems_in(case)
            time.sleep(args.delay)
        failed += bool(problems)
        rows.append([case.name, "נכשל" if problems else "עבר", "; ".join(problems)])
    print_table(["תלוש", "תוצאה", "מה לא נקרא נכון"], rows, max_width=150)
    print(f"\nסיכום: {len(cases) - failed}/{len(cases)} עברו")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
