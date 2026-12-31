"""שלב 2 "מצב והצעה": מה מוצג, מאיזה מקור, ואיך הערך נראה. הכל בקוד, בלי מודל שפה.

קורא את InvestorProfile (נתוני הראיון) ואת היסטוריית הדיווחים החודשיים שמועברת מבחוץ (בלי גישה ל-DB).
לא קורא אחזקות, מחירים, דוחות קרנות או תלושים, ולא את תשובות הטופס הישן או את ההזנה הידנית הישנה.
הפרופיל לא משתנה: מה שנוסף מהדיווחים מוצג בנפרד, עם מקור "דיווח חודשי".
"""
from portfolio_copilot.schemas import DEBT_PAYMENTS_TEXT, EXPENSES_TEXT, InvestorProfile, current_month, format_money

SOURCE_INTERVIEW = "ראיון"
SOURCE_MONTHLY = "דיווח חודשי"
EMPTY = "—"

GOALS_TITLE = "יעדים"

# (שדה בפרופיל, תווית, סוג הערך). הסדר הוא סדר ההצגה.
SECTIONS = [
    ("עליך", [
        ("age", "גיל", "int"),
        ("marital_status", "מצב משפחתי", "text"),
        ("children_count", "מספר ילדים", "int"),
        ("employment_status", "מצב תעסוקתי", "list"),
    ]),
    ("תזרים חודשי", [
        ("monthly_net_income", "הכנסה נטו חודשית", "money"),
        ("spouse_monthly_net_income", "הכנסת בן/בת זוג", "money"),
        ("monthly_expenses", EXPENSES_TEXT, "money"),
        ("monthly_debt_payments", DEBT_PAYMENTS_TEXT, "money"),
        ("monthly_deposit", "כמה אפשר להפריש בחודש", "money"),
    ]),
    ("נכסים", [
        ("liquid_savings", "כסף נזיל וחסכונות בבנק", "money"),
        ("pension_balance", "קרן פנסיה", "money"),
        ("study_fund_balance", "קרן השתלמות", "money"),
        ("other_assets", "נכסים אחרים", "money"),
    ]),
    (GOALS_TITLE, [
        ("investment_goal", "יעד", "text"),
        ("investment_horizon_years", "אופק השקעה", "years"),
    ]),
]
INVESTED_KEY = "invested"  # מחושב מהדיווחים, לא שדה בפרופיל
ASSET_KEYS = ("liquid_savings", INVESTED_KEY, "pension_balance", "study_fund_balance", "other_assets")


# מה כל נתון שחסר משנה בתוצאה. נתון שלא כאן (למשל יתרת הפנסיה) לא משפיע על ההצעה, ולכן לא מוצג כחסר
GAP_EFFECTS = {
    "monthly_expenses": "בלי ההוצאות לא ניתן לחשב קרן חירום.",
    "liquid_savings": "בלי הכסף הנזיל לא ניתן לדעת כמה חסר בקרן החירום וכמה פנוי להשקעה.",
    "monthly_net_income": "בלי ההכנסה לא ניתן לחשב את ההפקדה החודשית ואת החלק של החזרי ההלוואות ממנה.",
    "spouse_monthly_net_income": "בלי הכנסת בן/בת הזוג, קרן החירום מחושבת לפי 6 חודשים וההפקדה החודשית לא מחושבת לבד.",
    "monthly_debt_payments": "בלי החזרי ההלוואות, קרן החירום וההפקדה החודשית לא לוקחות אותם בחשבון.",
    "monthly_deposit": "בלי ההפקדה החודשית לא ניתן להראות איך היא מתחלקת.",
    "employment_status": "בלי המצב התעסוקתי, קרן החירום מחושבת לפי 6 חודשים.",
    "age": "בלי הגיל לא ניתן לבנות את חלוקת ההשקעה ואת מסלול הפנסיה.",
    "investment_horizon_years": "בלי האופק לא ניתן לבנות את חלוקת ההשקעה.",
    "recommended_risk_level": "בלי רמת סיכון לא ניתן לבנות את חלוקת ההשקעה.",
}


def missing_effects(profile: InvestorProfile, fields=tuple(GAP_EFFECTS)) -> list[str]:
    """מה שחסר או סומן "לא יודע/ת", וגם משנה את התוצאה: שורה אחת לכל נתון, איך הוא משפיע. ריק = אין מה להשלים.
    fields: רק מתוך השדות האלה (למשל רק מה שסומן כלא ידוע)."""
    def matters(field: str) -> bool:
        if field == "spouse_monthly_net_income":
            return profile.is_partnered()
        if field == "employment_status":  # קובע רק בין 3 ל-6 חודשים, למי שלבן/בת הזוג יש הכנסה
            return profile.is_partnered() and bool(profile.spouse_monthly_net_income)
        return True
    return [text for field, text in GAP_EFFECTS.items() if field in fields and getattr(profile, field) is None and matters(field)]


def format_value(kind: str, value) -> str:
    """ערך לתצוגה. None הוא תמיד "—", ו-0 מוצג כ-0 (המשתמש אמר "אין")."""
    if value is None:
        return EMPTY
    if kind == "money":
        return format_money(value)
    if kind == "list":
        return " + ".join(value)
    if kind == "years":
        return f"{value} שנים"
    return str(value)


def _row(key, label, kind, value, source, unknown=False) -> dict:
    status = "unknown" if unknown else "missing" if value is None else "known"
    return {"key": key, "label": label, "kind": kind, "value": value, "display": format_value(kind, value),
            "source": source, "status": status, "added": None, "added_source": None, "detail": None}


def _sum(history: list[dict], key: str, fallback: str) -> float:
    """סכום שדה מכל הדיווחים. רשומות ישנות בלי השדה המשותף נקראות מהשדה שלך."""
    return round(sum(float(e.get(key, e.get(fallback)) or 0) for e in history), 2)


def invested_in_reports(reports: list[dict]) -> float:
    """כמה כסף הושקע בדיווחים: מה שחולק לפי התמהיל, בלי החלק של קרן החירום ובלי סכום שלא חולק (חסרו נתונים).
    חודש שעוד לא הגיע לא נספר. רשומות ישנות בלי allocation נספרות כ-0."""
    return round(sum(float(line["amount"]) for e in reports if (e.get("period") or "") <= current_month()
                     for line in (e.get("allocation") or {}).get("lines") or []), 2)


def monthly_additions(history: list[dict]) -> dict:
    """כמה נוסף מהדיווחים החודשיים: לנזיל מה שהופקד ולא הושקע (קרן החירום), לפנסיה ולהשתלמות ההפקדות של שני
    בני הזוג."""
    return {
        "liquid_savings": round(_sum(history, "set_aside", "set_aside") - invested_in_reports(history), 2),
        "pension_balance": _sum(history, "total_pension", "pension_contributions"),
        "study_fund_balance": _sum(history, "total_study_fund", "study_fund_contributions"),
    }


def with_reports(profile: InvestorProfile, new_reports: list[dict]) -> InvestorProfile:
    """הפרופיל עם הסכומים של היום: מה שבפרופיל ועוד הדיווחים שעדיין לא כלולים בו. סכום חסר נשאר חסר."""
    return profile.model_copy(update={key: round(getattr(profile, key) + added, 2)
                                      for key, added in monthly_additions(new_reports).items()
                                      if added and getattr(profile, key) is not None})


def update_balances(store, user_id: int, before: InvestorProfile, after: InvestorProfile,
                    changed) -> InvestorProfile:
    """עדכון פרופיל מחוץ לטופס (שיחה). אם נמסר כסף נזיל, פנסיה או השתלמות, הסכום החדש הוא מה שיש היום ומחליף
    את הקודם. הדיווחים עד עכשיו נכנסים גם לשאר הסכומים, ומסומנים ככלולים בפרופיל. אחרת הפרופיל מוחזר כמו שהוא."""
    keys = monthly_additions([]).keys()
    if not any(k in changed for k in keys):
        return after
    today = with_reports(before, store.list_new_reports(user_id))
    store.mark_reports_in_profile(user_id)
    return after.model_copy(update={k: getattr(today, k) for k in keys if k not in changed})


def _add_monthly(row: dict, added: float) -> None:
    """מוסיף לשורה את מה שנוסף מהדיווחים. הבסיס מהראיון נשאר במקור "ראיון", והתוספת מסומנת בנפרד.
    אם הבסיס חסר, לא ממציאים סכום: הערך נשאר ריק, ורק ההסבר מראה מה נוסף."""
    row["added"], row["added_source"] = added, SOURCE_MONTHLY
    if row["value"] is None:
        row["detail"] = f"+{format_value('money', added)} מדיווחים חודשיים (הבסיס מהראיון חסר)"
        return
    base = row["value"]
    row["value"] = round(base + added, 2)
    row["display"] = format_value("money", row["value"])
    row["detail"] = f"{format_value('money', base)} מהראיון + {format_value('money', added)} מדיווחים חודשיים"


def _invested_row(invested: float) -> dict:
    row = _row(INVESTED_KEY, "כסף בהשקעה", "money", invested, SOURCE_MONTHLY)
    row["detail"] = "מהדיווחים החודשיים, בלי רווח או הפסד"
    return row


def build_situation(profile: InvestorProfile, history: list[dict] | None = None,
                    all_reports: list[dict] | None = None) -> dict:
    """בונה את תמונת המצב לתצוגה מהפרופיל, ומוסיף לנזיל, לפנסיה ולהשתלמות את מה שהופקד בדיווחים החודשיים.
    history: הדיווחים שעדיין לא כלולים בפרופיל. all_reports: כל הדיווחים, ל"כסף בהשקעה" (אין לו שדה בפרופיל,
    ולכן הוא נספר גם אחרי שמירת הטופס). בלי all_reports: מ-history.
    כל ערך מהפרופיל מסומן במקור "ראיון". שדה שהמשתמש אמר עליו "לא יודע" מוצג כ-"—" עם מקור "ראיון"."""
    additions = monthly_additions(history or [])
    invested = invested_in_reports(all_reports if all_reports is not None else history or [])
    sections = []
    for title, fields in SECTIONS:
        rows = []
        for key, label, kind in fields:
            if key == "spouse_monthly_net_income" and not profile.is_partnered():
                continue
            if key == "children_count" and not profile.asks_children():
                continue
            value = getattr(profile, key)
            if value is not None:
                rows.append(_row(key, label, kind, value, SOURCE_INTERVIEW))
            elif key in profile.unknown_fields:
                rows.append(_row(key, label, kind, None, SOURCE_INTERVIEW, unknown=True))
            else:
                rows.append(_row(key, label, kind, None, None))
            if additions.get(key):
                _add_monthly(rows[-1], additions[key])
            if key == "liquid_savings" and invested:
                rows.append(_invested_row(invested))
        if title == GOALS_TITLE and profile.has_several_goals():
            rows = [_row(f"goal_{i}", g.description, "text", f"{g.years} שנים, {g.share:g}% מההפקדה", SOURCE_INTERVIEW)
                    for i, g in enumerate(profile.goal_plan)]
        sections.append({"title": title, "rows": rows})

    known = [r["value"] for s in sections for r in s["rows"] if r["key"] in ASSET_KEYS and r["value"] is not None]
    return {"sections": sections, "total": round(sum(known), 2) if known else None,
            "gaps": missing_effects(profile)}


def load_situation(store, user_id: int, history: list[dict] | None = None,
                   all_reports: list[dict] | None = None) -> dict:
    """קורא מה-Store את הפרופיל, ומחזיר את תמונת המצב לתצוגה. הדיווחים מועברים מבחוץ (ראו build_situation)."""
    return build_situation(store.load_profile(user_id), history, all_reports)
