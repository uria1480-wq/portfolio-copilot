"""פרופילים עם מטרה אחת (seed קבוע) והפלטים שלהם, להשוואה לגרסה שלפני "כמה מטרות".
golden/proposals_before_goals.json נוצר מהגרסה הקודמת (קומיט 1442dd1): python regression_cases.py עם PYTHONPATH לקוד ההוא."""
import hashlib
import json
import random
import sys
from datetime import date
from pathlib import Path

from portfolio_copilot.adjustments import ProposalAdjustments, apply_adjustments
from portfolio_copilot.monthly import allocate_monthly, monthly_report
from portfolio_copilot.proposal import build_proposal
from portfolio_copilot.schemas import InvestorProfile
from portfolio_copilot.situation import build_situation

GOLDEN = Path(__file__).parent / "golden" / "proposals_before_goals.json"
TODAY = date(2026, 12, 31)
CASES = 400
NEW_KEYS = {"goals", "amount_mode", "amount_value", "edited"}  # שדות שנוספו לפלט. בודקים אותם בנפרד


def profiles():
    rng = random.Random(7)
    maybe = lambda value: None if rng.random() < 0.06 else value
    for _ in range(CASES):
        partnered = rng.random() < 0.5
        yield dict(
            age=maybe(rng.randint(16, 90)), marital_status="נשוי" if partnered else "רווק",
            spouse_monthly_net_income=maybe(rng.choice([0, 9000])) if partnered else None,
            employment_status=rng.choice([["שכיר/ה"], ["עצמאי/ת"], ["שכיר/ה", "עצמאי/ת"], "שכיר/ה"]),
            monthly_net_income=maybe(rng.choice([0, 9000, 17350.5])), monthly_expenses=maybe(rng.choice([0, 4000, 10333])),
            monthly_debt_payments=maybe(rng.choice([0, 1500, 7000])), liquid_savings=maybe(rng.randint(0, 200) * 777),
            monthly_deposit=maybe(rng.choice([0, 500, 3333.33])), other_assets=rng.choice([0, 900000]),
            pension_balance=100000, study_fund_balance=0, investment_goal=rng.choice(["קניית דירה", "טיול", None]),
            goals=rng.choice([[], [], [{"description": "דירה", "years": 3}, {"description": "פנסיה", "years": None}]]),
            investment_horizon_years=maybe(rng.randint(1, 45)), risk_confirmed=rng.random() < 0.95,
            recommended_risk_level=rng.choice(["שמרני", "מאוזן", "אגרסיבי"]),
            no_buy_symbols=rng.choice([[], [], ["קרן כספית"], ['מדד מניות ארה"ב'], ["מניות"], ['אג"ח']]))


def without_new(value):
    if isinstance(value, dict):
        return {k: without_new(v) for k, v in value.items() if k not in NEW_KEYS}
    return [without_new(v) for v in value] if isinstance(value, list) else value


def outputs(data: dict) -> dict:
    """כל מה שמחושב מהפרופיל: ההצעה, ההצעה המותאמת, החלוקה והדוח החודשי, ותמונת המצב."""
    profile = InvestorProfile(**data)
    adj = ProposalAdjustments(equity_shift_pct=-10, emergency_months_extra=2, priority_action="debt_first",
                              factors=["dependents"], reasons=["א"])
    base = build_proposal(profile, TODAY)
    out = {"base": base, "adjusted": apply_adjustments(base, profile, adj),
           "monthly": allocate_monthly(profile, 5000.55, TODAY, 1000),
           "monthly_adjusted": allocate_monthly(profile, 5000.55, TODAY, 0, adj),
           "report": monthly_report(profile, 20000, 500, 0, "percent", 12.5, TODAY)}
    situation = build_situation(profile, [], [])
    return without_new({**{k: v.model_dump(mode="json") for k, v in out.items()},
                        "sections": situation["sections"], "total": situation["total"]})


def digest(data: dict) -> str:
    return hashlib.sha256(json.dumps(outputs(data), ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]


if __name__ == "__main__":
    GOLDEN.parent.mkdir(exist_ok=True)
    GOLDEN.write_text(json.dumps([digest(p) for p in profiles()], indent=0), encoding="utf-8")
    sys.stdout.write("ok\n")
