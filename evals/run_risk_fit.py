"""סט ההערכה לבדיקת התאמת הסיכון, מול Gemini אמיתי (קריאה אחת ל-LLM לכל מקרה בכל חזרה).

הרצה:  uv run python evals/run_risk_fit.py [--repeat N] [--delay שניות] [--only טקסט]

הקריאה נשלחת בכל המקרים, גם כשהשער בקוד (should_check) היה חוסך אותה, כדי לבדוק את המודל. העמודה "שער" מראה אם
האפליקציה הייתה שואלת. בודק mismatch, direction, essential_need, ועל איזו מטרה ההערה (כשיש כמה), ולא את הניסוח: ההודעות מודפסות לקריאה.
פלט שהסכמה פסלה נספר ככישלון. יציאה עם קוד 1 אם מקרה נכשל, או אם קריאה לא עברה בגלל תקשורת.
"""
import argparse
import sys
import time
from datetime import date

from common import print_table, utf8_console
from live import model_name, risk_fit_live
from risk_fit_cases import CASES

from portfolio_copilot.proposal import build_proposal
from portfolio_copilot.risk_fit import should_check

TODAY = date(2026, 12, 31)


def problems(case, fit) -> list[str]:
    """מה לא תואם לציפייה. רשימה ריקה = עבר."""
    if fit is None:
        return ["הפלט נפסל"]
    out = []
    if fit.mismatch not in case.mismatch:
        out.append(f"mismatch={fit.mismatch}")
    if fit.mismatch != "none" and fit.direction != case.direction:
        out.append(f"direction={fit.direction}")
    if case.essential_need is not None and fit.essential_need != case.essential_need:
        out.append(f"essential_need={fit.essential_need}")
    if case.goals and fit.mismatch != "none" and set(fit.goals) != set(case.goals):
        out.append(f"goals={', '.join(fit.goals) or 'ריק'}")
    return out


def main(argv=None) -> int:
    utf8_console()
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--delay", type=float, default=4.0, help="השהיה בין קריאות, בשניות")
    parser.add_argument("--only", default="", help="רק מקרים ששמם מכיל את הטקסט")
    args = parser.parse_args(argv)
    cases = [c for c in CASES if args.only in c.name]
    print(f"מודל: {model_name()} | מקרים: {len(cases)} | חזרות: {args.repeat}\n")

    rows, passed_cases, errors, calls = [], 0, 0, 0
    for case in cases:
        base = build_proposal(case.profile, TODAY)
        passed, answers, failed = 0, [], []
        for _ in range(args.repeat):
            s = risk_fit_live(case.profile, base)
            calls += s.llm_calls
            time.sleep(args.delay)
            if s.error:
                errors += 1
                failed.append("תקשורת")
                print(f"  {case.name}: שגיאה: {s.error[:100]}")
                continue
            fit = s.adjustments
            bad = problems(case, fit)
            passed += not bad
            failed += bad
            answers.append(fit.mismatch if fit else "—")
            print(f"  {case.name}: {fit.message or '(בלי הודעה)' if fit else (s.raw or '')[:400]}")
        passed_cases += passed == args.repeat
        rows.append([case.name, "כן" if should_check(case.profile) else "לא", "/".join(case.mismatch),
                     " / ".join(answers) or "—", f"{passed}/{args.repeat}", "; ".join(dict.fromkeys(failed)) or "—"])

    print()
    print_table(["מקרה", "שער", "מצופה", "התקבל", "עבר", "מה נכשל"], rows)
    print(f"\nעברו: {passed_cases}/{len(cases)} מקרים | שגיאות תקשורת: {errors} | קריאות ל-LLM: {calls}")
    return 0 if passed_cases == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
