"""הצעה ("קבל הצעה"): קרן חירום וחובות, תמהיל להון הקיים ולהפקדה החודשית, ומסלול לפנסיה ולהשתלמות.

קוד טהור: הכל מחושב כאן לפי חוקים קבועים, בלי מודל שפה. ההצעה בסוגי נכסים בלבד, לא מניות או מוצרים.
כל החוקים מסתמכים רק על InvestorProfile. שדה חסר לא מנוחש: החלק שתלוי בו לא מחושב, והשדה מופיע ב-missing.
סוגי הנכסים וההגבלות ב-restrictions.py. החלוקה והדיווח החודשי ב-monthly.py.
"""
import math
from datetime import date

from pydantic import BaseModel, Field

from portfolio_copilot.restrictions import (ASSET_CLASSES, BOND_GROUP, CORP_BONDS, EQUITY_CLASSES, EQUITY_GROUP,
                                            GOV_BONDS, MONEY_MARKET, US_EQUITY, WORLD_EQUITY, apply_restrictions,
                                            blocked_classes, blocked_groups, emergency_asset_class)
from portfolio_copilot.schemas import SALARIED, SELF_EMPLOYED, InvestorProfile, format_money

# ---------- קבועים (לשנות כאן) ----------
# חוק 1: קרן חירום, בחודשי הוצאות
EMERGENCY_MONTHS_TWO_INCOMES = 3   # שכיר/ה (ולא גם עצמאי/ת) עם בן/בת זוג שיש להם הכנסה נטו חיובית
EMERGENCY_MONTHS_DEFAULT = 6

# חוק 2: חוב
DEBT_TO_INCOME_LIMIT = 0.30

# חוק 3: אחוז מניות לפי אופק (עד כמה שנים, כולל) ורמת סיכון. None = מעל הסף האחרון
EQUITY_PCT_BY_HORIZON = [
    (3, {"שמרני": 0, "מאוזן": 10, "אגרסיבי": 20}),
    (7, {"שמרני": 20, "מאוזן": 40, "אגרסיבי": 60}),
    (15, {"שמרני": 30, "מאוזן": 55, "אגרסיבי": 75}),
    (None, {"שמרני": 40, "מאוזן": 65, "אגרסיבי": 90}),
]
HORIZON_LABELS = {3: "עד 3 שנים", 7: "4 עד 7 שנים", 15: "8 עד 15 שנים", None: "מעל 15 שנים"}

# חוק 4: תקרת גיל
AGE_CAP_BASE = 110  # מניות לא יעלו על 110 פחות הגיל

# חוק 5: חלוקת הלא-מניות
SHORT_HORIZON_YEARS = 3
BONDS_SHARE_SHORT = 0.40   # מהלא-מניות, באופק עד 3 שנים. השאר כספית
BONDS_SHARE_LONG = 0.70    # מהלא-מניות, באופק ארוך יותר. השאר כספית

# חוק 6 ("אל תקנה X") וסוגי הנכסים: restrictions.py

# חוק 7: פנסיה והשתלמות
PENSION_ALL_EQUITY_UNDER_AGE = 40
PENSION_ALL_EQUITY_LABEL = "100% מנייתי"
PENSION_TRACKS = [(80, "מנייתי"), (40, "כללי"), (0, 'אג"ח/שמרני')]  # אחוז מניות מינימלי -> מסלול

# חוק 8: ריכוז בנדל"ן או בנכסים אחרים
OTHER_ASSETS_CONCENTRATION = 0.50


DEBTS_UNKNOWN_NOTE = "לא ידוע לנו כמה החזרי הלוואות יש לך, ולכן הם לא נלקחו בחשבון בהצעה."


# ---------- פלט ----------
class AllocationLine(BaseModel):
    asset_class: str
    percent: float
    existing_amount: float | None = None  # מהעודף הנזיל
    monthly_amount: float | None = None   # מההפקדה החודשית


class SafetySection(BaseModel):
    emergency_target_months: int | None = None
    emergency_target_amount: float | None = None
    current_months: float | None = None
    shortfall: float | None = None
    months_to_fill: int | None = None
    debt_ratio: float | None = None
    reduce_debt_first: bool = False
    steps: list[str] = Field(default_factory=list)


class CapitalSection(BaseModel):
    equity_percent: float
    allocation: list[AllocationLine]
    liquid_surplus: float | None = None
    monthly_deposit: float | None = None
    # סכומים לפי קבוצה, אחרי הגבלות: {"מניות": .., 'אג"ח': .., "כספית": ..}. מחושבים כאן, כדי שהסוכן לא יחבר בעצמו
    totals: dict[str, float] = Field(default_factory=dict)


def group_totals(pct: dict[str, float]) -> dict[str, float]:
    """סך האחוזים בכל קבוצה: מניות (ארה"ב + עולמי), אג"ח (ממשלתי + קונצרני) וכספית. סכומם 100."""
    return {
        EQUITY_GROUP: round(sum(pct[k] for k in EQUITY_CLASSES), 2),
        BOND_GROUP: round(pct[GOV_BONDS] + pct[CORP_BONDS], 2),
        MONEY_MARKET: round(pct[MONEY_MARKET], 2),
    }


class GoalMix(BaseModel):
    """מטרה אחת מתוך כמה, והתמהיל שלה (אחרי תקרת הגיל וההגבלות). ההצעה עצמה היא התמהיל המשוקלל של כולן."""
    description: str
    years: int
    share: float
    target_amount: float | None = None
    monthly_amount: float | None = None
    equity_percent: float
    percents: dict[str, float]


class PensionSection(BaseModel):
    pension_track: str
    study_fund_track: str


class Proposal(BaseModel):
    as_of: date
    missing: list[str] = Field(default_factory=list)
    safety: SafetySection | None = None
    capital: CapitalSection | None = None
    pension: PensionSection | None = None
    goals: list[GoalMix] = Field(default_factory=list)  # רק כשיש יותר ממטרה אחת
    notes: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


# ---------- חוקים ----------
def emergency_target_months(profile: InvestorProfile) -> int:
    """חוק 1: 3 חודשים לשכיר/ה עם בן/בת זוג שמכניסים נטו חיובי. אחרת 6.
    מי שגם שכיר/ה וגם עצמאי/ת מקבל/ת 6: חלק מההכנסה פחות יציב, ולכן בוחרים בצד הזהיר."""
    statuses = profile.employment_status or []
    two_incomes = (SALARIED in statuses and SELF_EMPLOYED not in statuses
                   and profile.is_partnered()
                   and (profile.spouse_monthly_net_income or 0) > 0)
    return EMERGENCY_MONTHS_TWO_INCOMES if two_incomes else EMERGENCY_MONTHS_DEFAULT


def horizon_bucket(years: int) -> int | None:
    for limit, _ in EQUITY_PCT_BY_HORIZON:
        if limit is None or years <= limit:
            return limit
    return None


def equity_percent(risk_level: str, horizon_years: int, age: int) -> tuple[float, float, int | None]:
    """חוקים 3-4: מחזיר (אחוז מניות סופי, אחוז מהטבלה, הדלי של האופק)."""
    bucket = horizon_bucket(horizon_years)
    table_pct = dict(EQUITY_PCT_BY_HORIZON)[bucket][risk_level]
    return float(min(table_pct, max(0, AGE_CAP_BASE - age))), float(table_pct), bucket


def allocation_percents(equity_pct: float, horizon_years: int) -> dict[str, float]:
    """חוק 5: מחלק את 100% בין מחלקות הנכסים. הסכום תמיד 100."""
    rest = 100 - equity_pct
    bonds_share = BONDS_SHARE_SHORT if horizon_years <= SHORT_HORIZON_YEARS else BONDS_SHARE_LONG
    bonds = rest * bonds_share
    pct = {
        US_EQUITY: round(equity_pct / 2, 2),
        WORLD_EQUITY: round(equity_pct / 2, 2),
        GOV_BONDS: round(bonds / 2, 2),
        CORP_BONDS: round(bonds / 2, 2),
    }
    pct[MONEY_MARKET] = round(100 - sum(pct.values()), 2)
    return pct


def goal_percents(profile: InvestorProfile, years: int, shift: float = 0) -> dict[str, float]:
    """התמהיל לאופק אחד: הטבלה, תקרת הגיל, ושינוי של אחוז המניות בתוך התקרה (shift, מההתאמה). לפני ההגבלות."""
    eq, _, _ = equity_percent(profile.recommended_risk_level, years, profile.age)
    return allocation_percents(float(min(max(0.0, eq + shift), max(0, AGE_CAP_BASE - profile.age))), years)


def combined_percents(profile: InvestorProfile, shift: float = 0) -> dict[str, float]:
    """התמהיל המצרפי לפני ההגבלות: ממוצע של תמהילי המטרות, משוקלל לפי החלק בהפקדה. מטרה אחת: התמהיל שלה כמו שהוא."""
    if not profile.has_several_goals():
        return goal_percents(profile, profile.investment_horizon_years, shift)
    parts = [(g.share, goal_percents(profile, g.years, shift)) for g in profile.goal_plan]
    pct = {k: round(sum(share * mix[k] for share, mix in parts) / 100, 2) for k in ASSET_CLASSES if k != MONEY_MARKET}
    return {**pct, MONEY_MARKET: round(100 - sum(pct.values()), 2)}


def goal_mixes(profile: InvestorProfile, deposit: float | None, shift: float = 0) -> list[GoalMix]:
    """התמהיל של כל מטרה, כשיש כמה. דורש גיל ורמת סיכון."""
    if not profile.has_several_goals():
        return []
    mixes = []
    for g in profile.goal_plan:
        pct, _ = apply_restrictions(goal_percents(profile, g.years, shift), blocked_classes(profile), blocked_groups(profile))
        mixes.append(GoalMix(**g.model_dump(), percents=pct, equity_percent=round(sum(pct[k] for k in EQUITY_CLASSES), 2),
                             monthly_amount=round(deposit * g.share / 100, 2) if deposit else None))
    return mixes


def _goal_reasons(profile: InvestorProfile) -> list[str]:
    out = []
    for g in profile.goal_plan:
        eq, table_pct, bucket = equity_percent(profile.recommended_risk_level, g.years, profile.age)
        capped = f", ותקרת הגיל ({AGE_CAP_BASE} פחות {profile.age}) מגבילה ל-{eq:.0f}%" if eq < table_pct else ""
        out.append(f"{g.description} ({g.share:g}% מההפקדה): {table_pct:.0f}% מניות לפי רמת סיכון "
                   f"{profile.recommended_risk_level} ואופק {HORIZON_LABELS[bucket]} ({g.years} שנים){capped}.")
    return [*out, "התמהיל הכולל הוא הממוצע של התמהילים האלה, לפי החלק של כל מטרה בהפקדה החודשית."]


def _split(amount: float, pct: dict[str, float]) -> dict[str, float]:
    """מחלק סכום לפי האחוזים. תיקון העיגול נכנס לכספית (או לסוג הגדול ביותר, אם לכספית 0%),
    כך שהסכום שווה בדיוק."""
    parts = {k: round(amount * p / 100, 2) for k, p in pct.items()}
    fix = MONEY_MARKET if pct.get(MONEY_MARKET) else max(pct, key=pct.get)
    parts[fix] = round(parts[fix] + amount - sum(parts.values()), 2)
    return parts


def pension_track(age: int, equity_pct: float) -> str:
    """חוק 7: מתחת לגיל 40, 100% מנייתי. מגיל 40, לפי אחוז המניות."""
    if age < PENSION_ALL_EQUITY_UNDER_AGE:
        return PENSION_ALL_EQUITY_LABEL
    return next(label for minimum, label in PENSION_TRACKS if equity_pct >= minimum)


def monthly_outgoings(profile: InvestorProfile) -> float:
    """מה שיוצא בכל חודש גם בחירום: ההוצאות ועוד החזרי הלוואות ומשכנתא (שדה נפרד). חסר = 0.
    כל יעד של קרן חירום הוא מספר חודשים כפול הסכום הזה."""
    return round((profile.monthly_expenses or 0) + (profile.monthly_debt_payments or 0), 2)


def _emergency(profile: InvestorProfile) -> tuple[int, float, float]:
    """חוק 1: (יעד בחודשים, יעד בשקלים, חסר בשקלים). דורש monthly_expenses ו-liquid_savings."""
    months = emergency_target_months(profile)
    target = round(months * monthly_outgoings(profile), 2)
    return months, target, round(max(0.0, target - profile.liquid_savings), 2)


def _emergency_reason(profile: InvestorProfile, months: int, target: float) -> str:
    why = ("שכיר/ה ויש הכנסה נוספת של בן/בת הזוג" if months == EMERGENCY_MONTHS_TWO_INCOMES
           else "אין שתי הכנסות קבועות במשק הבית")
    what = "הוצאות והחזרי הלוואות" if profile.monthly_debt_payments else "הוצאות"
    return (f"קרן חירום: יעד {months} חודשי הוצאות ({why}), כלומר {format_money(target)} "
            f"לפי {what} של {format_money(monthly_outgoings(profile))} בחודש. יש היום {format_money(profile.liquid_savings)}.")


def _needs(profile: InvestorProfile, missing: list[str]):
    """מחזיר need(*fields): בודק שהשדות ידועים, ומוסיף ל-missing את מה שחסר."""
    def need(*fields):
        absent = [f for f in fields if getattr(profile, f) is None]
        for f in absent:
            if f not in missing:
                missing.append(f)
        return not absent
    return need


def _required_ok(profile: InvestorProfile, need, missing: list[str]) -> bool:
    """גיל, רמת סיכון מאושרת ואופק. בלי אחד מהם אין תמהיל."""
    ok = need("age", "recommended_risk_level", "investment_horizon_years")
    if profile.recommended_risk_level is not None and not profile.risk_confirmed:
        missing.append("risk_confirmed")
        ok = False
    return ok


def _mix(profile: InvestorProfile, reasons: list[str]) -> tuple[float, float, dict[str, float]]:
    """חוקים 3-6: (אחוז מניות בתמהיל הסופי, אחוז מניות מהטבלה, אחוז לכל מחלקה). מוסיף הסברים.
    הגבלות "אל תקנה" על סוג נכס מוחלות כאן, ולכן גם ההצעה וגם החלוקה החודשית מכבדות אותן."""
    eq, table_pct, bucket = equity_percent(profile.recommended_risk_level, profile.investment_horizon_years,
                                           profile.age)
    if profile.has_several_goals():  # table_pct הוא לפי האופק הארוך ביותר, ומשמש רק למסלול הפנסיה
        reasons.extend(_goal_reasons(profile))
        pct, moved = apply_restrictions(combined_percents(profile), blocked_classes(profile), blocked_groups(profile))
        reasons.extend(moved)
        return round(sum(pct[k] for k in EQUITY_CLASSES), 2), table_pct, pct
    reasons.append(f"מניות: {table_pct:.0f}% לפי רמת סיכון {profile.recommended_risk_level} "
                   f"ואופק {HORIZON_LABELS[bucket]} ({profile.investment_horizon_years} שנים).")
    if eq < table_pct:
        reasons.append(f"תקרת גיל: {AGE_CAP_BASE} פחות גיל {profile.age} = {AGE_CAP_BASE - profile.age}%, "
                       f"ולכן המניות בהון הנזיל ובהפקדות הוגבלו ל-{eq:.0f}%.")
    pct = allocation_percents(eq, profile.investment_horizon_years)
    bonds_share = BONDS_SHARE_SHORT if profile.investment_horizon_years <= SHORT_HORIZON_YEARS else BONDS_SHARE_LONG
    reasons.append(f'שאר {100 - eq:g}%: אג"ח {bonds_share:.0%} (חצי ממשלתי, חצי קונצרני) וכספית '
                   f'{1 - bonds_share:.0%}. המניות מתחלקות שווה בין ארה"ב לעולם.')
    pct, moved = apply_restrictions(pct, blocked_classes(profile), blocked_groups(profile))
    reasons.extend(moved)
    return round(sum(pct[k] for k in EQUITY_CLASSES), 2), table_pct, pct


def build_proposal(profile: InvestorProfile, today: date | None = None) -> Proposal:
    today = today or date.today()
    missing: list[str] = []
    reasons: list[str] = []
    notes: list[str] = []
    need = _needs(profile, missing)

    # --- חלק 1: ביטחון ---
    safety = SafetySection()
    target_amount = None
    if need("monthly_expenses", "liquid_savings"):
        months, target_amount, shortfall = _emergency(profile)
        safety.emergency_target_months = months
        safety.emergency_target_amount = target_amount
        safety.shortfall = shortfall
        if monthly_outgoings(profile) > 0:
            safety.current_months = round(profile.liquid_savings / monthly_outgoings(profile), 1)
        reasons.append(_emergency_reason(profile, months, target_amount))
        if shortfall > 0:
            safety.steps.append(f"להשלים קרן חירום: חסרים {format_money(shortfall)}. ההפקדות הראשונות הולכות ל"
                                f"{emergency_asset_class(blocked_classes(profile))}.")
            if need("monthly_deposit") and profile.monthly_deposit > 0:
                safety.months_to_fill = math.ceil(shortfall / profile.monthly_deposit)
                reasons.append(f"השלמת קרן החירום: {format_money(shortfall)} / {format_money(profile.monthly_deposit)} בחודש = "
                               f"כ-{safety.months_to_fill} חודשים.")
        else:
            reasons.append("קרן החירום מלאה, ולכן מה שמעבר לה הוא עודף נזיל שאפשר להשקיע.")

    if need("monthly_debt_payments", "monthly_net_income") and profile.monthly_net_income > 0:
        ratio = round(profile.monthly_debt_payments / profile.monthly_net_income, 3)
        safety.debt_ratio = ratio
        safety.reduce_debt_first = ratio > DEBT_TO_INCOME_LIMIT
        reasons.append(f"חובות: החזר של {format_money(profile.monthly_debt_payments)} מתוך נטו של "
                       f"{format_money(profile.monthly_net_income)} הוא {ratio:.0%} (הסף {DEBT_TO_INCOME_LIMIT:.0%}).")
        if safety.reduce_debt_first:
            safety.steps.append("להקטין חוב לפני השקעה: ההחזר החודשי גבוה מ-30% מהנטו.")

    # --- חלקים 2-3: דורשים גיל, רמת סיכון מאושרת ואופק ---
    capital = pension = None
    if _required_ok(profile, need, missing):
        eq, table_pct, pct = _mix(profile, reasons)

        surplus = None
        if target_amount is not None:
            surplus = round(max(0.0, profile.liquid_savings - target_amount), 2)
            reasons.append(f"עודף נזיל: {format_money(profile.liquid_savings)} פחות יעד קרן החירום {format_money(target_amount)} "
                           f"= {format_money(surplus)}." + (" אין עודף, ולכן אין פריסה של הון קיים." if not surplus else ""))
        deposit = profile.monthly_deposit if need("monthly_deposit") else None
        existing_parts = _split(surplus, pct) if surplus else None
        monthly_parts = _split(deposit, pct) if deposit else None
        if deposit and safety.months_to_fill:
            reasons.append(f"ההפקדה החודשית מתחלקת לפי התמהיל אחרי {safety.months_to_fill} חודשים של השלמת קרן החירום.")
        capital = CapitalSection(
            equity_percent=eq, liquid_surplus=surplus, monthly_deposit=deposit, totals=group_totals(pct),
            allocation=[AllocationLine(asset_class=k, percent=pct[k],
                                       existing_amount=existing_parts[k] if existing_parts else None,
                                       monthly_amount=monthly_parts[k] if monthly_parts else None)
                        for k in ASSET_CLASSES])

        # חוק 7: מסלול פנסיה והשתלמות לפי אחוז המניות מהטבלה, בלי תקרת גיל
        track = pension_track(profile.age, table_pct)
        pension = PensionSection(pension_track=track, study_fund_track=track)
        if profile.age < PENSION_ALL_EQUITY_UNDER_AGE:
            reasons.append(f"פנסיה והשתלמות: בגיל {profile.age}, מתחת ל-{PENSION_ALL_EQUITY_UNDER_AGE}, "
                           f"מסלול {PENSION_ALL_EQUITY_LABEL} בשתיהן.")
        else:
            reasons.append(f"פנסיה והשתלמות: בגיל {profile.age} המסלול נקבע לפי {table_pct:.0f}% מניות מהטבלה "
                           f"(בלי תקרת גיל): {track}."
                           + (" האופק הוא של המטרה הרחוקה ביותר." if profile.has_several_goals() else ""))

    if "monthly_debt_payments" in profile.unknown_fields and profile.monthly_debt_payments is None:
        notes.append(DEBTS_UNKNOWN_NOTE)

    # --- הערה: ריכוז בנכסים אחרים (מידע בלבד) ---
    if profile.other_assets:
        known = [v for v in (profile.liquid_savings, profile.pension_balance, profile.study_fund_balance,
                             profile.other_assets) if v is not None]
        share = profile.other_assets / sum(known)
        if share >= OTHER_ASSETS_CONCENTRATION:
            notes.append(f'נדל"ן ונכסים אחרים הם {share:.0%} מהנכסים הידועים. זה ריכוז גבוה בנכס אחד. מידע בלבד.')
            reasons.append(f"ריכוז: {format_money(profile.other_assets)} מתוך {format_money(sum(known))} נכסים ידועים "
                           f"= {share:.0%} (הסף {OTHER_ASSETS_CONCENTRATION:.0%}).")

    has_safety = safety.emergency_target_months is not None or safety.debt_ratio is not None
    return Proposal(as_of=today, missing=missing, safety=safety if has_safety else None, capital=capital,
                    pension=pension, notes=notes, reasons=reasons,
                    goals=goal_mixes(profile, capital.monthly_deposit) if capital else [])
