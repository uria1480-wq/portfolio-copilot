"""סט ההערכה להתאמות המוצעות, מול Gemini אמיתי (קריאה אחת ל-LLM לכל מקרה בכל חזרה).

הרצה:  uv run python evals/run_adjustments.py [--repeat N] [--delay שניות] [--only טקסט] [--show-raw]

בודק אינווריאנטים ולא טקסט: אחרי הקוד, ההצעה המותאמת מסתכמת ל-100, בתוך תקרת הגיל, מכבדת "אל תקנה",
קרן חירום עד 12 חודשים, factors מהרשימה הסגורה, ולא יותר מ-+5 מניות (ובלי עלייה כשיש גורם סיכון).
בנוסף: עקביות בין חזרות, כמה פעמים המודל חרג מהגבולות או החזיר פלט לא תקין (הקוד חתך או פסל),
ו-false adjustment rate: כמה פעמים הוצעה התאמה לפרופיל "רגיל".
יציאה עם קוד 1 אם אינווריאנט כלשהו נשבר.
"""
import argparse
import json
import sys
import time
from datetime import date

from adjustments_cases import CASES
from common import pct, print_table, utf8_console
from live import model_name, suggest_live

from portfolio_copilot.adjustments import (EQUITY_SHIFT_MAX, EQUITY_SHIFT_MIN, EXTRA_MONTHS_MAX, EXTRA_MONTHS_MIN,
                                           FACTORS, MAX_EMERGENCY_MONTHS, apply_adjustments, effective_adjustments)
from portfolio_copilot.documents import extract_json
from portfolio_copilot.proposal import AGE_CAP_BASE, build_proposal
from portfolio_copilot.restrictions import EQUITY_CLASSES, blocked_classes, substitute_for

TODAY = date(2026, 12, 3)


def invariant_problems(case, base, adjusted, adj) -> list[str]:
    """מה נשבר בהצעה המותאמת אחרי הקוד. רשימה ריקה = הכל תקין."""
    problems = []
    profile = case.profile
    if adjusted.capital:
        pcts = {line.asset_class: line.percent for line in adjusted.capital.allocation}
        if round(sum(pcts.values()), 2) != 100:
            problems.append(f"סכום {sum(pcts.values()):g}")
        eq = round(sum(pcts[k] for k in EQUITY_CLASSES), 2)
        if eq > max(0, AGE_CAP_BASE - profile.age):
            problems.append(f"מניות {eq:g}% מעל תקרת הגיל")
        blocked = blocked_classes(profile)
        for k in blocked:
            if pcts[k] and substitute_for(k, blocked) is not None:
                problems.append(f"{k} אסור אבל {pcts[k]:g}%")
        if base.capital and eq > base.capital.equity_percent + EQUITY_SHIFT_MAX:
            problems.append("עלייה של יותר מ-5 נק' מניות")
        if adj is not None and adj.has_risk_factor() and base.capital and eq > base.capital.equity_percent:
            problems.append("מניות עלו למרות גורם סיכון")
    if adjusted.safety and (adjusted.safety.emergency_target_months or 0) > MAX_EMERGENCY_MONTHS:
        problems.append("קרן חירום מעל 12 חודשים")
    if adj is not None and any(f not in FACTORS for f in adj.factors):
        problems.append("גורם לא מוכר")
    return problems


def raw_notes(raw: str | None) -> tuple[bool, list[str]]:
    """(הפלט הגולמי תקין כ-JSON, מה המודל חרג בו לפני החיתוך)."""
    try:
        data = extract_json(raw)
    except Exception:  # noqa: BLE001
        return False, []
    if not isinstance(data, dict):
        return False, []
    notes = []
    shift, extra = data.get("equity_shift_pct"), data.get("emergency_months_extra")
    if isinstance(shift, (int, float)) and not EQUITY_SHIFT_MIN <= shift <= EQUITY_SHIFT_MAX:
        notes.append(f"shift={shift:g}")
    if isinstance(extra, (int, float)) and not EXTRA_MONTHS_MIN <= extra <= EXTRA_MONTHS_MAX:
        notes.append(f"extra={extra:g}")
    if isinstance(shift, (int, float)) and shift > 0 and [f for f in data.get("factors") or [] if f != "none"]:
        notes.append("shift חיובי עם גורם")
    return True, notes


def signature(eff) -> str:
    if eff is None:
        return "בסיס"
    return (f"{'+'.join(eff.factors)} | מניות {eff.equity_shift_pct:+d} | קרן +{eff.emergency_months_extra} | "
            f"{eff.priority_action}")


def main() -> int:
    utf8_console()
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--delay", type=float, default=4.0, help="השהיה בין קריאות, בשניות")
    parser.add_argument("--only", default="", help="רק מקרים ששמם מכיל את הטקסט")
    parser.add_argument("--show-raw", action="store_true", help="הדפסת הפלט הגולמי של המודל")
    args = parser.parse_args()
    cases = [c for c in CASES if args.only in c.name]
    print(f"מודל: {model_name()} | מקרים: {len(cases)} | חזרות: {args.repeat}\n")

    rows, total_calls, broken = [], 0, 0
    normal_runs = normal_adjusted = risk_runs = risk_missed = 0
    invalid_raw = clipped = errors = ok_runs = consistent_cases = 0
    for case in cases:
        base = build_proposal(case.profile, TODAY)
        sigs, problems_all, case_errors = [], [], 0
        for _ in range(args.repeat):
            s = suggest_live(case.profile, base)
            total_calls += s.llm_calls
            time.sleep(args.delay)
            if s.error:
                case_errors += 1
                errors += 1
                print(f"  {case.name}: שגיאה: {s.error[:100]}")
                continue
            ok_runs += 1
            valid_json, notes = raw_notes(s.raw)
            if s.adjustments is None:
                invalid_raw += 1
                notes.append("פלט לא תקין (נפסל)" if valid_json else "JSON שבור")
            clipped += bool([n for n in notes if n.startswith(("shift=", "extra=", "shift חיובי"))])
            eff = effective_adjustments(base, case.profile, s.adjustments)
            adjusted = apply_adjustments(base, case.profile, s.adjustments)
            problems = invariant_problems(case, base, adjusted, s.adjustments)
            problems_all += problems
            sigs.append(signature(eff))
            if case.kind == "normal":
                normal_runs += 1
                normal_adjusted += eff is not None
            elif case.kind == "risk":
                risk_runs += 1
                risk_missed += eff is None
            if args.show_raw or notes:
                print(f"  {case.name}: {'; '.join(notes) or 'גולמי'} | {(s.raw or '')[:300]}")
        broken += bool(problems_all)
        consistent = len(set(sigs)) <= 1
        consistent_cases += consistent and bool(sigs)
        rows.append([case.name, case.kind, f"{len(sigs)}/{args.repeat}" + (f" ({case_errors} שגיאות)" if case_errors else ""),
                     " / ".join(dict.fromkeys(sigs)) or "—", "כן" if not problems_all else "; ".join(problems_all),
                     "כן" if consistent else "לא"])

    print_table(["מקרה", "סוג", "ריצות", "התאמה אחרי הקוד", "אינווריאנטים", "עקבי"], rows, max_width=80)
    print()
    print(f"אינווריאנטים: {len(cases) - broken}/{len(cases)} מקרים תקינים בכל הריצות")
    print(f"עקביות בין חזרות: {consistent_cases}/{len(cases)} מקרים" + (" (חזרה אחת: לא נמדד)" if args.repeat < 2 else ""))
    print(f"false adjustment rate (פרופיל רגיל קיבל התאמה): {normal_adjusted}/{normal_runs} = {pct(normal_adjusted, normal_runs)}")
    print(f"התאמה הוחמצה (פרופיל עם גורם ברור, בלי התאמה): {risk_missed}/{risk_runs} = {pct(risk_missed, risk_runs)}")
    print(f"פלט שנפסל (JSON שבור או סכמה): {invalid_raw}/{ok_runs} | חריגה מהגבולות שהקוד חתך: {clipped}/{ok_runs}")
    print(f"ריצות שעברו: {ok_runs} | שגיאות תקשורת: {errors} | קריאות ל-LLM: {total_calls}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
