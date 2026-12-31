"""שכבת ההתאמות: סכמה, חיתוך לגבולות וכללי ההחלה (קוד בלבד, בלי LLM)."""
import random
from datetime import date

import pytest
from pydantic import ValidationError

from portfolio_copilot.adjustments import (EQUITY_SHIFT_MAX, EQUITY_SHIFT_MIN, EXTRA_MONTHS_MAX, MAX_EMERGENCY_MONTHS,
                                           MAX_REASONS, ProposalAdjustments, adjusted_mix, adjustments_enabled,
                                           apply_adjustments, effective_adjustments)
from portfolio_copilot.proposal import build_proposal, monthly_outgoings
from portfolio_copilot.restrictions import ASSET_CLASSES, EQUITY_CLASSES, MONEY_MARKET, blocked_classes
from portfolio_copilot.schemas import InvestorProfile

TODAY = date(2026, 12, 3)
BASE = dict(age=35, investment_horizon_years=20, recommended_risk_level="מאוזן", risk_confirmed=True,
            employment_status="שכיר/ה", marital_status="רווק", monthly_net_income=15000, monthly_expenses=8000,
            liquid_savings=30000, monthly_debt_payments=0, monthly_deposit=2000)


def profile(**kw) -> InvestorProfile:
    return InvestorProfile(**{**BASE, **kw})


def adj(shift=0, extra=0, priority="default", factors=("none",), reasons=()) -> ProposalAdjustments:
    return ProposalAdjustments(equity_shift_pct=shift, emergency_months_extra=extra, priority_action=priority,
                               factors=list(factors), reasons=list(reasons))


def pct_of(p):
    return {line.asset_class: line.percent for line in p.capital.allocation}


def check_invariants(prof, prop):
    pct = pct_of(prop)
    assert round(sum(pct.values()), 2) == 100
    assert prop.capital.equity_percent <= max(0, 110 - prof.age)
    assert prop.capital.equity_percent == round(sum(pct[k] for k in EQUITY_CLASSES), 2)
    for k in blocked_classes(prof):
        assert pct[k] == 0 or k == MONEY_MARKET  # כספית אסורה בלי תחליף מותר היא המקרה היחיד שנשאר
    if prop.safety and prop.safety.emergency_target_months is not None:
        assert prop.safety.emergency_target_months <= MAX_EMERGENCY_MONTHS


# ---------- סכמה וחיתוך ----------
@pytest.mark.parametrize("raw,expected", [(-40, EQUITY_SHIFT_MIN), (99, EQUITY_SHIFT_MAX), (-7, -7), ("3", 3)])
def test_equity_shift_is_clipped(raw, expected):
    assert ProposalAdjustments(equity_shift_pct=raw, emergency_months_extra=0, priority_action="default",
                               factors=["none"]).equity_shift_pct == expected


@pytest.mark.parametrize("raw,expected", [(-3, 0), (40, EXTRA_MONTHS_MAX), (2, 2)])
def test_extra_months_is_clipped(raw, expected):
    assert adj(extra=raw).emergency_months_extra == expected


@pytest.mark.parametrize("bad", [
    {"factors": ["bogus"]},
    {"priority_action": "sell_everything"},
    {"equity_shift_pct": "abc"},
    {"equity_shift_pct": 2.5},
    {"equity_shift_pct": True},
    {"factors": "self_employed"},
])
def test_invalid_output_is_rejected(bad):
    data = {"equity_shift_pct": 0, "emergency_months_extra": 0, "priority_action": "default", "factors": ["none"],
            **bad}
    with pytest.raises(ValidationError):
        ProposalAdjustments.model_validate(data)


def test_missing_fields_rejected():
    with pytest.raises(ValidationError):
        ProposalAdjustments.model_validate({})
    with pytest.raises(ValidationError):
        ProposalAdjustments.model_validate({"factors": ["self_employed"]})


def test_factors_and_reasons_are_cleaned():
    a = adj(factors=["self_employed", "none", "self_employed"], reasons=["  א  ", "", "ב", "ג", "ד", "x" * 500])
    assert a.factors == ["self_employed"]
    assert a.reasons == ["א", "ב", "ג"] and len(a.reasons) == MAX_REASONS
    assert adj(factors=[]).factors == ["none"]


# ---------- כללים ----------
def test_rule2_positive_shift_blocked_with_risk_factor():
    p = profile()
    base = build_proposal(p, TODAY)
    assert effective_adjustments(base, p, adj(shift=5, factors=["self_employed"])) is None
    out = apply_adjustments(base, p, adj(shift=5, extra=2, factors=["self_employed"]))
    assert out.capital.equity_percent == base.capital.equity_percent  # המניות לא עלו
    assert out.safety.emergency_target_months == base.safety.emergency_target_months + 2


def test_rule2_positive_shift_allowed_without_factor_up_to_5():
    p = profile()
    base = build_proposal(p, TODAY)
    out = apply_adjustments(base, p, adj(shift=50))
    assert out.capital.equity_percent == base.capital.equity_percent + 5
    check_invariants(p, out)


def test_without_factor_only_positive_shift_survives():
    p = profile()
    base = build_proposal(p, TODAY)
    eff = effective_adjustments(base, p, adj(shift=-10, extra=3, priority="debt_first"))
    assert eff is None  # שלילי, חודשים וסדר דורשים גורם


def test_rule1_age_cap_holds():
    p = profile(age=80, recommended_risk_level="אגרסיבי", investment_horizon_years=20)  # טבלה 90, תקרה 30
    base = build_proposal(p, TODAY)
    assert base.capital.equity_percent == 30
    assert effective_adjustments(base, p, adj(shift=5)) is None  # כבר בתקרה: אין השפעה
    out = apply_adjustments(base, p, adj(shift=5))
    assert out.capital.equity_percent == 30


def test_rule1_restrictions_hold():
    p = profile(no_buy_symbols=['מדד מניות ארה"ב', 'אג"ח קונצרני'])
    base = build_proposal(p, TODAY)
    out = apply_adjustments(base, p, adj(shift=-15, factors=["unstable_income"]))
    pct = pct_of(out)
    assert pct['מדד מניות ארה"ב'] == 0 and pct['אג"ח קונצרני'] == 0
    assert out.capital.equity_percent == base.capital.equity_percent - 15
    check_invariants(p, out)


def test_all_equities_blocked_shift_has_no_effect():
    p = profile(no_buy_symbols=["מניות"])
    base = build_proposal(p, TODAY)
    assert effective_adjustments(base, p, adj(shift=5)) is None


def test_rule3_sum_100_with_money_market_blocked():
    p = profile(no_buy_symbols=["כספית"])
    out = apply_adjustments(build_proposal(p, TODAY), p, adj(shift=-7, factors=["dependents"]))
    assert pct_of(out)[MONEY_MARKET] == 0
    check_invariants(p, out)


def test_rule4_emergency_months_capped_at_12_and_amounts_recomputed():
    p = profile()
    base = build_proposal(p, TODAY)  # 6 חודשים, יעד 48,000, נזיל 30,000
    out = apply_adjustments(base, p, adj(extra=6, factors=["self_employed"]))
    s = out.safety
    assert s.emergency_target_months == MAX_EMERGENCY_MONTHS
    assert s.emergency_target_amount == 12 * 8000 and s.shortfall == 12 * 8000 - 30000
    assert s.months_to_fill == -(-(12 * 8000 - 30000) // 2000)
    assert s.steps[0].startswith("להשלים קרן חירום") and "₪66,000" in s.steps[0]
    assert out.capital.liquid_surplus == 0
    two_incomes = profile(marital_status="נשוי", spouse_monthly_net_income=9000)  # בסיס 3 חודשים
    out2 = apply_adjustments(build_proposal(two_incomes, TODAY), two_incomes, adj(extra=4, factors=["dependents"]))
    assert out2.safety.emergency_target_months == 7


def test_rule4_surplus_and_existing_amounts_follow_new_target():
    p = profile(liquid_savings=200000)
    base = build_proposal(p, TODAY)
    out = apply_adjustments(base, p, adj(extra=2, factors=["near_term_goal"]))
    assert out.capital.liquid_surplus == 200000 - 8 * 8000
    assert round(sum(l.existing_amount for l in out.capital.allocation), 2) == out.capital.liquid_surplus


def test_rule5_priority_changes_order_only():
    p = profile(monthly_debt_payments=6000)  # 40% מהנטו: צעד חוב
    base = build_proposal(p, TODAY)
    assert [s.split(":")[0][:10] for s in base.safety.steps] == ["להשלים קרן", "להקטין חוב"]
    out = apply_adjustments(base, p, adj(priority="debt_first", factors=["high_debt_service"]))
    assert out.safety.steps == [base.safety.steps[1], base.safety.steps[0]]
    assert out.safety.shortfall == base.safety.shortfall and pct_of(out) == pct_of(base)
    assert out.capital.allocation == base.capital.allocation


def test_rule6_empty_adjustment_ignored():
    p = profile()
    base = build_proposal(p, TODAY)
    for empty in (adj(factors=["self_employed"]), adj(), adj(priority="debt_first", factors=["dependents"])):
        # האחרון: אין צעד חוב, ולכן שינוי סדר לא משנה כלום
        assert effective_adjustments(base, p, empty) is None
        assert apply_adjustments(base, p, empty) == base


def test_base_proposal_is_not_mutated():
    p = profile()
    base = build_proposal(p, TODAY)
    snapshot = base.model_copy(deep=True)
    apply_adjustments(base, p, adj(shift=-15, extra=6, priority="emergency_first", factors=["unstable_income"]))
    assert base == snapshot == build_proposal(p, TODAY)


def test_missing_capital_only_emergency_applies():
    p = profile(risk_confirmed=False)
    base = build_proposal(p, TODAY)
    assert base.capital is None
    out = apply_adjustments(base, p, adj(shift=-10, extra=1, factors=["self_employed"]))
    assert out.capital is None and out.safety.emergency_target_months == 7


@pytest.mark.parametrize("seed", range(20))
def test_invariants_on_random_profiles(seed):
    rng = random.Random(seed)
    blocked_pool = list(ASSET_CLASSES) + ["מניות", 'אג"ח', "TSLA"]
    p = profile(age=rng.randint(16, 90), investment_horizon_years=rng.randint(1, 40),
                recommended_risk_level=rng.choice(["שמרני", "מאוזן", "אגרסיבי"]),
                monthly_expenses=rng.choice([0, 3000, 9000, 20000]),
                liquid_savings=rng.choice([0, 10000, 80000, 500000]),
                monthly_deposit=rng.choice([0, 500, 3000]),
                no_buy_symbols=rng.sample(blocked_pool, rng.randint(0, 3)))
    base = build_proposal(p, TODAY)
    check_invariants(p, base)
    a = adj(shift=rng.randint(-30, 20), extra=rng.randint(-2, 10),
            priority=rng.choice(["default", "debt_first", "emergency_first"]),
            factors=rng.choice([["none"], ["self_employed"], ["dependents", "near_term_goal"], []]))
    out = apply_adjustments(base, p, a)
    check_invariants(p, out)
    if a.has_risk_factor():
        assert out.capital.equity_percent <= base.capital.equity_percent
    else:
        assert base.capital.equity_percent <= out.capital.equity_percent <= base.capital.equity_percent + 5
    eq, pct = adjusted_mix(p, a.equity_shift_pct)
    assert round(sum(pct.values()), 2) == 100 and eq <= max(0, 110 - p.age)


def test_flag_reads_env_at_call_time():
    assert adjustments_enabled({}) and adjustments_enabled({"ADJUSTMENTS_ENABLED": "true"})
    for off in ("false", "0", "OFF", " no "):
        assert not adjustments_enabled({"ADJUSTMENTS_ENABLED": off})


@pytest.mark.parametrize("seed", range(10))
def test_monthly_allocation_matches_adjusted_proposal(seed):
    """הדוח החודשי (plan_overrides) והצעה המותאמת המוצגת (apply_adjustments) מסכימים על התמהיל ועל קרן החירום."""
    from portfolio_copilot.monthly import allocate_monthly
    rng = random.Random(100 + seed)
    p = profile(age=rng.randint(20, 80), investment_horizon_years=rng.randint(1, 30),
                liquid_savings=rng.choice([0, 48000, 200000]), no_buy_symbols=rng.sample(list(ASSET_CLASSES), 1))
    a = adj(shift=rng.randint(-15, 5), extra=rng.randint(0, 6), factors=rng.choice([["none"], ["dependents"]]))
    out = apply_adjustments(build_proposal(p, TODAY), p, a)
    alloc = allocate_monthly(p, 100000, TODAY, adjustments=a)
    rest = 100000 - alloc.emergency_amount
    assert alloc.emergency_amount == min(out.safety.shortfall, 100000)
    for line, prop_line in zip(alloc.lines, out.capital.allocation):
        assert abs(line.amount - rest * prop_line.percent / 100) <= 0.02
    assert allocate_monthly(p, 5000, TODAY, adjustments=None) == allocate_monthly(p, 5000, TODAY)


# ---------- יעד קרן החירום כולל החזרי הלוואות ----------
@pytest.mark.parametrize("debts, outgoings", [(0, 8000), (2500, 10500), (None, 8000)])
def test_emergency_target_is_months_times_expenses_and_debt_payments(debts, outgoings):
    from portfolio_copilot.monthly import allocate_monthly
    p = profile(monthly_debt_payments=debts, liquid_savings=40000)
    assert monthly_outgoings(p) == outgoings
    base = build_proposal(p, TODAY)
    assert (base.safety.emergency_target_amount, base.safety.shortfall) == (6 * outgoings, 6 * outgoings - 40000)
    assert base.safety.current_months == round(40000 / outgoings, 1)
    extra = adj(extra=2, factors=("unstable_income",), reasons=("הכנסה משתנה",))
    adjusted = apply_adjustments(base, p, extra)
    assert (adjusted.safety.emergency_target_amount, adjusted.safety.shortfall) == (8 * outgoings, 8 * outgoings - 40000)
    # החלוקה החודשית מסכימה עם ההצעה, גם בבסיס וגם בהתאמה מאושרת
    for approved, target in ((None, 6 * outgoings), (extra, 8 * outgoings)):
        assert allocate_monthly(p, 10 ** 6, today=TODAY, adjustments=approved).emergency_amount == target - 40000


def test_emergency_reason_says_what_is_counted():
    with_debt, without = (build_proposal(profile(monthly_debt_payments=d), TODAY).reasons[0] for d in (2500, 0))
    assert "לפי הוצאות והחזרי הלוואות של ₪10,500 בחודש" in with_debt and "לפי הוצאות של ₪8,000 בחודש" in without
