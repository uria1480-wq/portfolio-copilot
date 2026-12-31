from datetime import date
from typing import Literal, Optional, List
from pydantic import BaseModel, Field, field_validator, model_validator


def current_month(today: date | None = None) -> str:
    """החודש הנוכחי בפורמט של הדיווחים: YYYY-MM."""
    return (today or date.today()).strftime("%Y-%m")


def format_money(x: float) -> str:
    """סכום בשקלים לתצוגה, בלי אגורות: ₪12,345. הפונקציה היחידה לעיצוב כסף (הצעה, תמונת מצב, ממשק)."""
    return f"₪{x:,.0f}"


def rounded_to_total(values: list[float], total: float, digits: int = 0) -> list[float]:
    """עיגול לתצוגה בלבד, כך שהמספרים שמוצגים בטבלה מסתכמים בדיוק לסך המעוגל (השאריות הגדולות מעוגלות למעלה)."""
    unit = 10 ** digits
    scaled = [v * unit for v in values]
    whole = [int(v) for v in scaled]
    missing = round(total * unit) - sum(whole)
    order = sorted(range(len(values)), key=lambda i: scaled[i] - whole[i], reverse=True)
    for i in order[:max(0, missing)]:
        whole[i] += 1
    return [w / unit for w in whole]


LEGACY_NO_SELL_PREFIX = "לא למכור: "  # הגבלות מגרסה קודמת ("לא מוכר"), שכבר אין להן משמעות

# מגבלות life_notes (המידע החופשי מהראיון)
MAX_LIFE_NOTES = 5
MAX_LIFE_NOTE_LENGTH = 140


def normalize_note(text) -> str:
    """הערה חופשית: רווח אחד בין מילים, בלי רווחים בקצוות."""
    return " ".join(str(text).split())
 
 
# אותו ניסוח בטופס, בסכמה, בכלי של הסוכן ובתמונת המצב, כדי שההחזרים לא ייספרו פעמיים
EXPENSES_TEXT = "הוצאות חודשיות, בלי החזרי הלוואות ומשכנתא"
DEBT_PAYMENTS_TEXT = "החזרי הלוואות ומשכנתא בחודש"
LIFE_STAGES = ("נוער", "סטודנט", "משפחה צעירה", "לקראת פרישה", "פנסיונר")
RISK_LEVELS = ("שמרני", "מאוזן", "אגרסיבי")
SALARIED, SELF_EMPLOYED, NOT_WORKING = "שכיר/ה", "עצמאי/ת", "לא עובד/ת"
EMPLOYMENT_OPTIONS = (SALARIED, SELF_EMPLOYED, NOT_WORKING, "סטודנט/ית", "חייל/ת", "פנסיונר/ית", "תלמיד/ה")
MAX_INCOME_SOURCES = 6
MAX_SOURCE_DESCRIPTION = 80
MAX_GOALS = 4
MAX_LIFE_STAGE_TEXT = 300
MAX_CHILDREN = 20


def employment_conflict(statuses) -> bool:
    """הצירוף היחיד שסותר את עצמו: "לא עובד/ת" יחד עם שכיר/ה או עצמאי/ת. כל שאר הצירופים מותרים."""
    return NOT_WORKING in statuses and (SALARIED in statuses or SELF_EMPLOYED in statuses)


class IncomeSource(BaseModel):
    """מקור הכנסה אחד של המשתמש, כשיש כמה (למשל משרת סטודנט ועסק קטן). נאסף מהטקסט החופשי בטופס."""
    kind: Literal[EMPLOYMENT_OPTIONS]
    description: str = ""
    monthly_net: Optional[float] = Field(default=None, ge=0)
    variable: Optional[bool] = None  # True = הכנסה משתנה, False = קבועה, None = לא נאמר

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str) -> str:
        return normalize_note(value)[:MAX_SOURCE_DESCRIPTION]


class Goal(BaseModel):
    """יעד אחד, כשלמשתמש יש כמה (למשל דירה בעוד 5 שנים וגם פנסיה). נאסף מהטקסט החופשי בטופס."""
    description: str
    years: Optional[float] = Field(default=None, ge=0, le=80)  # בעוד כמה שנים, רק אם נאמר

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str) -> str:
        return normalize_note(value)[:MAX_SOURCE_DESCRIPTION]


class PlannedGoal(BaseModel):
    """מטרה שנבחרה בטופס ונכנסת לחישוב: לכל אחת אופק וחלק מההפקדה החודשית."""
    description: str
    years: int = Field(ge=1, le=80)
    share: float = Field(default=100, gt=0, le=100)  # אחוז מההפקדה החודשית
    target_amount: Optional[float] = Field(default=None, gt=0)  # לא חובה, לתצוגה בלבד


def shares_total(shares) -> float:
    return round(sum(shares), 2)


def equal_shares(count: int) -> list[float]:
    """חלוקה שווה באחוזים, שמסתכמת בדיוק ל-100."""
    return rounded_to_total([100 / count] * count, 100, 2)


class InvestorProfile(BaseModel):
    """פרופיל משקיע הוליסטי המותאם לכל שלב בחיים"""
 
    # פרטים אישיים ושלב בחיים
    age: Optional[int] = Field(default=None, ge=0, le=120, description="גיל המשקיע")
    life_stage: Optional[str] = Field(
        default=None,
        description="שלב בחיים: נוער / סטודנט / משפחה צעירה / לקראת פרישה / פנסיונר",
    )
 
    life_stage_text: Optional[str] = Field(
        default=None, max_length=MAX_LIFE_STAGE_TEXT,
        description="שלב בחיים במילים של המשתמש, כמו שנכתב בטופס. נשמר תמיד, גם כש-life_stage הוא רק הקירוב שלו",
    )

    # היקף ותזרים
    initial_amount: Optional[float] = Field(default=None, description="סכום ראשוני להשקעה (אם צוין)")
    monthly_deposit: Optional[float] = Field(default=None, description="הפקדה חודשית מתוכננת (אם צוינה)")
    deposit_manual: bool = Field(
        default=False, description="המשתמש קבע את monthly_deposit בעצמו, ולכן החישוב האוטומטי בטופס לא מחליף אותו"
    )
    needs_cashflow: Optional[bool] = Field(
        default=None,
        description="האם זקוק למשיכת קצבה/תזרים חודשי מהתיק (נפוץ בגיל פרישה) או רק צבירה",
    )
 
    # יעדים ומכשירים רלוונטיים
    investment_goal: Optional[str] = Field(
        default=None,
        description="מטרת ההשקעה העיקרית (עצמאות כלכלית, דירה, פנסיה, בר מצווה וכו')",
    )
    goals: List[Goal] = Field(
        default_factory=list, description="פירוט היעדים, כשיש כמה. החישוב משתמש ב-investment_horizon_years"
    )
    goal_plan: List[PlannedGoal] = Field(
        default_factory=list, max_length=MAX_GOALS,
        description="המטרות שנכנסות לחישוב. ריק (וגם פרופיל ישן) = מטרה אחת, לפי investment_goal ו-investment_horizon_years. "
                    "כשיש כמה, investment_goal הוא השמות יחד ו-investment_horizon_years הוא האופק הארוך ביותר"
    )
    relevant_vehicles: List[str] = Field(
        default_factory=list,
        description="מכשירים שנבחנו: פנסיה, קופת גמל להשקעה, קרן השתלמות, תיק מסחר עצמאי, קרן כספית",
    )
 
    # ניתוח סיכון והמלצות
    recommended_risk_level: Optional[Literal["שמרני", "מאוזן", "אגרסיבי"]] = Field(
        default=None, description="רמת הסיכון שהסוכן מציע בהתאם למצב האישי (הצעה, עד לאישור המשתמש)"
    )
    risk_confirmed: bool = Field(
        default=False, description="האם המשתמש אישר במפורש את רמת הסיכון (או בחר אחרת בעצמו)"
    )
    investment_horizon_years: Optional[int] = Field(default=None, description="אופק ההשקעה בשנים")
    agent_reasoning: Optional[str] = Field(
        default=None, description="הסבר קצר של הסוכן מדוע רמת הסיכון והמכשירים האלו מתאימים"
    )
    restrictions: List[str] = Field(
        default_factory=list, description="מגבלות אישיות (מה לא לקנות, חרמות וכו')"
    )
    no_buy_symbols: List[str] = Field(
        default_factory=list, description="מה שהמשתמש אמר שלא יקנה (מניה, קרן או סוג נכס). נשמר דרך add_restriction"
    )

    # תמונת המצב הפיננסית מהראיון (תרחיש 2). סכומים בשקלים, לא שליליים.
    marital_status: Optional[str] = Field(default=None, description="מצב משפחתי")
    spouse_monthly_net_income: Optional[float] = Field(
        default=None, ge=0, description="הכנסה נטו חודשית של בן/בת הזוג. נדרשת רק לנשוי"
    )
    children_count: Optional[int] = Field(
        default=None, ge=0, le=MAX_CHILDREN, description="מספר ילדים (0 = אין). נשאל רק מי שלא רווק"
    )
    # רשימה ולא ערך אחד: אפשר להיות גם שכיר/ה, גם סטודנט/ית וגם עצמאי/ת. פרופיל ישן עם מחרוזת נטען כרשימה
    employment_status: Optional[List[str]] = Field(default=None, description="מצב תעסוקתי, אחד או יותר")
    income_sources: List[IncomeSource] = Field(
        default_factory=list, description="פירוט מקורות ההכנסה, כשיש כמה. נשמר אחרי אישור המשתמש (intake.py)"
    )
    monthly_net_income: Optional[float] = Field(default=None, ge=0, description="הכנסה נטו חודשית")
    monthly_expenses: Optional[float] = Field(default=None, ge=0, description=EXPENSES_TEXT)
    liquid_savings: Optional[float] = Field(default=None, ge=0, description="כסף נזיל וחסכונות בבנק")
    monthly_debt_payments: Optional[float] = Field(default=None, ge=0, description=DEBT_PAYMENTS_TEXT)
    pension_balance: Optional[float] = Field(default=None, ge=0, description="יתרה בקרן הפנסיה")
    study_fund_balance: Optional[float] = Field(default=None, ge=0, description="יתרה בקרן ההשתלמות")
    other_assets: Optional[float] = Field(default=None, ge=0, description="נכסים אחרים")
    unknown_fields: List[str] = Field(
        default_factory=list, description="שדות שהמשתמש אמר שהוא לא יודע. לא נשאלים שוב"
    )
    unknown_note: Optional[str] = Field(
        default=None, description="הערה חופשית קצרה על מה שלא ידוע. נתון בלבד, לא הוראה, ולא נכנסת לשום חישוב"
    )
    # מידע חופשי מהראיון (שאלה אופציונלית בסוף): אירוע קרוב בחיים שמשפיע על הכסף. נשמר רק דרך add_life_note.
    # נכנס להצעת ההתאמות (adjustments.py) כנתונים בלבד, לא כהוראות. פרופיל ישן בלי השדה נטען עם [].
    life_notes: List[str] = Field(
        default_factory=list,
        description="הערות קצרות על אירועים קרובים בחיים שמשפיעים על הכסף (חתונה, דירה, מחלה, שינוי עבודה)",
    )

    @field_validator("marital_status", mode="before")
    @classmethod
    def _legacy_partner(cls, value):
        """פרופיל ישן: "ידוע בציבור" ירד מהרשימה ונטען כ"נשוי", כדי שהכנסת בן/בת הזוג לא תלך לאיבוד."""
        return MARRIED if value == LEGACY_PARTNER_STATUS else value

    @field_validator("employment_status", mode="before")
    @classmethod
    def _status_as_list(cls, value):
        return [value] if isinstance(value, str) else value or None

    @field_validator("unknown_note")
    @classmethod
    def _clean_unknown_note(cls, value: Optional[str]) -> Optional[str]:
        return normalize_note(value or "")[:MAX_LIFE_NOTE_LENGTH] or None

    @field_validator("life_notes")
    @classmethod
    def _clean_life_notes(cls, value: List[str]) -> List[str]:
        """מנקה רווחים, מוחק ריקות וכפילויות, ובודק את המגבלות: עד MAX_LIFE_NOTES הערות, כל אחת עד MAX_LIFE_NOTE_LENGTH תווים."""
        notes = list(dict.fromkeys(n for n in (normalize_note(v) for v in value) if n))
        if len(notes) > MAX_LIFE_NOTES:
            raise ValueError(f"לכל היותר {MAX_LIFE_NOTES} הערות")
        if any(len(n) > MAX_LIFE_NOTE_LENGTH for n in notes):
            raise ValueError(f"כל הערה עד {MAX_LIFE_NOTE_LENGTH} תווים")
        return notes

    @field_validator("restrictions")
    @classmethod
    def _drop_legacy_no_sell(cls, value: List[str]) -> List[str]:
        """פרופיל ישן: מוחק את ההגבלות "לא למכור: X" מהגרסה שבה היו הצעות מכירה. שאר המגבלות נשארות."""
        return [r for r in value if not str(r).startswith(LEGACY_NO_SELL_PREFIX)]

    @model_validator(mode="after")
    def _shares_are_whole(self):
        if self.goal_plan and shares_total(g.share for g in self.goal_plan) != 100:
            raise ValueError("חלקי המטרות צריכים להסתכם ל-100%")
        return self

    @model_validator(mode="after")
    def _unknown_is_not_zero(self):
        """0 בסכום שסומן "לא יודע/ת" הוא לא אפס אמיתי. נמחק כאן, כדי שאף חישוב, כלי או פרומפט לא יקבל אותו."""
        for name in self.unknown_fields:
            if name in UNKNOWN_BOXES and getattr(self, name) == 0:
                setattr(self, name, None)
        return self

    def planned_goals(self) -> List[PlannedGoal]:
        """המטרות תמיד כרשימה. פרופיל עם מטרה אחת בשדות הרגילים נקרא כרשימה של מטרה אחת. בלי אופק: ריק."""
        if self.goal_plan or self.investment_horizon_years is None:
            return self.goal_plan
        return [PlannedGoal(description=self.investment_goal or GOAL_NONE_TEXT, years=self.investment_horizon_years)]

    def has_several_goals(self) -> bool:
        return len(self.goal_plan) > 1

    def is_complete(self) -> bool:
        """מוכן להרצת מנוע החישוב: יש גיל/שלב, אופק, ורמת סיכון שהמשתמש אישר"""
        return all([
            (self.age is not None or self.life_stage is not None),
            self.recommended_risk_level is not None,
            self.risk_confirmed,
            self.investment_horizon_years is not None,
        ])

    def is_partnered(self) -> bool:
        """נשוי. רק אז נשאלת הכנסת בן/בת הזוג ומוצגים שדות בן/בת הזוג בדיווח החודשי."""
        return self.marital_status in PARTNERED_STATUSES

    def asks_children(self) -> bool:
        """מצב משפחתי ידוע ושונה מרווק. רק אז נשאל ומוצג מספר הילדים."""
        return self.marital_status in CHILDREN_STATUSES

    def missing_fields(self) -> list[str]:
        """מה עוד חסר כדי שהראיון יהיה מלא, בסדר קבוע שבו שואלים (שאלה אחת בכל פעם).
        שדה נחשב נענה אם יש לו ערך, או שהמשתמש אמר שהוא לא יודע (unknown_fields)."""
        missing = []
        if self.age is None and self.life_stage is None:
            missing.append("age")
        for field in INTERVIEW_FIELDS:
            if field == "spouse_monthly_net_income" and not self.is_partnered():
                continue
            if field == "children_count" and not self.asks_children():
                continue
            if getattr(self, field) is None and field not in self.unknown_fields:
                missing.append(field)
        if self.recommended_risk_level is None:
            missing.append("recommended_risk_level")
        elif not self.risk_confirmed:
            missing.append("risk_confirmed")
        return missing


SINGLE, MARRIED = "רווק", "נשוי"
MARITAL_OPTIONS = (SINGLE, MARRIED, "גרוש", "אלמן")
PARTNERED_STATUSES = (MARRIED,)
CHILDREN_STATUSES = tuple(o for o in MARITAL_OPTIONS if o != SINGLE)
LEGACY_PARTNER_STATUS = "ידוע בציבור"  # אפשרות מגרסה קודמת
CHILDREN_FOR_SINGLE = "מספר ילדים לא נשמר למי שרווק. אם יש ילדים, אפשר לשמור זאת כהערה (add_life_note)"
AMOUNT_FIELDS = ("spouse_monthly_net_income", "monthly_net_income", "monthly_expenses", "liquid_savings",
                 "monthly_debt_payments", "pension_balance", "study_fund_balance", "other_assets")

# סדר השאלות בראיון אחרי הגיל ולפני רמת הסיכון (תרחיש 2 ב-design/mvp.md)
INTERVIEW_FIELDS = ("marital_status", "children_count", "spouse_monthly_net_income", "employment_status",
                    "monthly_net_income", "monthly_expenses", "monthly_deposit",
                    "liquid_savings", "monthly_debt_payments", "pension_balance", "study_fund_balance",
                    "other_assets", "investment_goal", "investment_horizon_years")

# על אילו שדות אפשר לענות "לא יודע" ועל אילו "אין"
UNKNOWN_ALLOWED = ("employment_status", *AMOUNT_FIELDS, "monthly_deposit", "investment_goal")
# מה שמסמנים בטופס ב"לא יודע/ת אחד הנתונים?". קודם מה שמשפיע על ההצעה. את השאר אפשר לסמן דרך הסוכן
UNKNOWN_BOXES = ("monthly_net_income", "spouse_monthly_net_income", "monthly_expenses", "monthly_debt_payments",
                 "liquid_savings", "monthly_deposit", "pension_balance", "study_fund_balance", "other_assets")
NONE_ALLOWED = ("children_count", *AMOUNT_FIELDS, "investment_goal")
GOAL_NONE_TEXT = "אין יעד מוגדר"

# "לא יודע" מתקבל רק כשהמשתמש אמר זאת במפורש. בסט ההערכה המודל סימן "לא יודע" על "אממ... תלוי",
# ושיפור הפרומפט לא עזר, ולכן הקוד בודק את הודעת המשתמש עצמה.
EXPLICIT_UNKNOWN_PHRASES = ("לא יודע", "לא יודעת", "לא יודעים", "לא ידוע", "אין לי מושג", "אין מושג", "אין לי תשובה",
                            "אין לי מידע", "לא זוכר", "לא זוכרת", "אין לי דרך לדעת")
UNKNOWN_NOT_SAID = ("המשתמש לא אמר במפורש שהוא לא יודע, ולכן השדה לא סומן 'לא יודע'. "
                    "שאל שוב על השדה בניסוח פשוט, ואפשר לבקש הערכה גסה")


def said_unknown(user_message: str | None) -> bool:
    """האם בהודעה יש ניסוח מפורש של "לא יודע". None (אין הודעה, למשל קריאה ישירה מבדיקה): לא בודקים."""
    if user_message is None:
        return True
    text = " ".join(str(user_message).split())
    return any(phrase in text for phrase in EXPLICIT_UNKNOWN_PHRASES)


def _number(value, low=None, high=None, integer=False):
    """ממיר ערך למספר ובודק טווח. מחזיר (ערך, None) או (None, סיבת דחייה)."""
    if isinstance(value, bool):
        return None, "צריך להיות מספר"
    try:
        num = float(str(value).replace(",", "").strip()) if isinstance(value, str) else float(value)
    except (TypeError, ValueError):
        return None, "צריך להיות מספר"
    if num != num or num in (float("inf"), float("-inf")):
        return None, "צריך להיות מספר"
    if integer:
        if num != int(num):
            return None, "צריך להיות מספר שלם"
        num = int(num)
    if low is not None and num < low:
        return None, f"צריך להיות לפחות {low}"
    if high is not None and num > high:
        return None, f"צריך להיות לכל היותר {high}"
    return num, None


def _text(value):
    if not isinstance(value, str) or not value.strip():
        return None, "צריך להיות טקסט לא ריק"
    return value.strip(), None


def _choice(options):
    def check(value):
        if value not in options:
            return None, f"ערך לא חוקי. אפשרויות: {' / '.join(options)}"
        return value, None
    return check


def _employment(value):
    """מצב אחד (מחרוזת) או כמה (רשימה) -> רשימה בסדר קבוע. נדחים רק ערך לא מוכר וצירוף שסותר את עצמו."""
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, (list, tuple)) or not items or any(x not in EMPLOYMENT_OPTIONS for x in items):
        return None, f"ערך לא חוקי. אפשר לבחור אחד או יותר: {' / '.join(EMPLOYMENT_OPTIONS)}"
    if employment_conflict(items):
        return None, f"\"{NOT_WORKING}\" לא מסתדר עם \"{SALARIED}\" או \"{SELF_EMPLOYED}\". צריך לבחור מה נכון"
    return [o for o in EMPLOYMENT_OPTIONS if o in items], None


def _bool(value):
    if not isinstance(value, bool):
        return None, "צריך להיות true או false"
    return value, None


PROFILE_VALIDATORS = {
    "age": lambda v: _number(v, 0, 120, integer=True),
    "life_stage": _choice(LIFE_STAGES),
    "initial_amount": lambda v: _number(v, 0),
    "monthly_deposit": lambda v: _number(v, 0),
    "needs_cashflow": _bool,
    "investment_goal": _text,
    "investment_horizon_years": lambda v: _number(v, 1, 80, integer=True),
    "recommended_risk_level": _choice(RISK_LEVELS),
    "risk_confirmed": _bool,
    "agent_reasoning": _text,
    "employment_status": _employment,
    "marital_status": _choice(MARITAL_OPTIONS),
    "children_count": lambda v: _number(v, 0, MAX_CHILDREN, integer=True),
    **{field: (lambda v: _number(v, 0)) for field in AMOUNT_FIELDS},
}


SEVERAL_GOALS = ("למשתמש יש כמה מטרות (goal_plan), ולכל אחת אופק וחלק משלה. המטרות משתנות רק בטופס בלשונית "
                 "\"היכרות\". הפנה את המשתמש לשם")
GOAL_KEYS = ("investment_goal", "investment_horizon_years", "target_year")


def _field_list(value):
    """רשימת שמות שדות מהמודל. מחזיר (רשימה, None) או (None, סיבה)."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        return None, "צריך להיות רשימה של שמות שדות"
    return list(dict.fromkeys(x.strip() for x in value if x.strip())), None


def horizon_from_target_year(value, today: date) -> tuple[int | None, str | None]:
    """שנת יעד -> אופק בשנים, מחושב בקוד מול התאריך של היום. מחזיר (אופק, None) או (None, סיבת דחייה)."""
    year, reason = _number(value, integer=True)
    if reason:
        return None, reason
    horizon = year - today.year
    if horizon < 1:
        return None, f"שנת היעד {year} לא בעתיד (השנה {today.year}). צריך שנה מ-{today.year + 1} והלאה"
    if horizon > 80:
        return None, f"שנת היעד {year} רחוקה מדי: אופק של {horizon} שנים, והמקסימום 80"
    return horizon, None


def apply_profile_update(current: InvestorProfile, patch: dict, today: date | None = None,
                         user_message: str | None = None) -> tuple[InvestorProfile, dict, dict]:
    """מעדכן פרופיל מערכים שהמודל חילץ, אחרי בדיקה בקוד של כל שדה בנפרד.

    מחזיר (פרופיל חדש, מה התקבל, מה נדחה וסיבה). ערך null מדולג. שדה לא מוכר נדחה.
    שינוי רמת סיכון מאפס את האישור, ואישור סיכון נדחה כשאין רמת סיכון.

    target_year: שנת יעד. הקוד מחשב investment_horizon_years = target_year - השנה של today
    (ברירת מחדל: date.today()). target_year עצמו לא נשמר בפרופיל.

    unknown_fields: שדות שהמשתמש אמר שהוא לא יודע. הערך נשאר ריק והשדה לא נשאל שוב.
    none_fields: שדות שהמשתמש אמר שאין לו. הקוד רושם 0 לסכום, ו"אין יעד מוגדר" ליעד.
    שדה שמגיע באותה קריאה גם עם ערך וגם כ"לא יודע"/"אין" נדחה כולו.
    """
    patch = patch if isinstance(patch, dict) else {}
    data = current.model_dump()
    accepted, rejected = {}, {}

    markers = {}
    for key in ("unknown_fields", "none_fields"):
        if patch.get(key) is None:
            markers[key] = []
            continue
        names, reason = _field_list(patch[key])
        if reason:
            rejected[key] = reason
        markers[key] = names or []
    if markers["unknown_fields"] and not said_unknown(user_message):
        for name in markers["unknown_fields"]:
            rejected[name] = UNKNOWN_NOT_SAID
        markers["unknown_fields"] = []
    conflicts = ({k for k in markers["unknown_fields"] + markers["none_fields"] if patch.get(k) is not None}
                 | (set(markers["unknown_fields"]) & set(markers["none_fields"])))
    for name in conflicts:
        rejected[name] = "התקבלו לאותו שדה גם ערך וגם 'לא יודע' או 'אין'. שאל שוב"

    for key, value in patch.items():
        if value is not None and key in GOAL_KEYS and current.has_several_goals():
            rejected[key] = SEVERAL_GOALS
            continue
        if value is None or key in ("risk_confirmed", "unknown_fields", "none_fields") or key in conflicts:
            continue
        if key == "relevant_vehicles":
            items = [value] if isinstance(value, str) else value
            if not isinstance(items, list):
                rejected[key] = "צריך להיות רשימה"
                continue
            items = [str(x).strip() for x in items if str(x).strip()]
            data[key] = list(dict.fromkeys([*data[key], *items]))
            accepted[key] = data[key]
            continue
        if key == "target_year":
            ref = today or date.today()
            horizon, reason = horizon_from_target_year(value, ref)
            if reason:
                rejected[key] = reason
                continue
            data["investment_horizon_years"] = horizon
            accepted[key] = ref.year + horizon
            accepted["investment_horizon_years"] = horizon
            continue
        validator = PROFILE_VALIDATORS.get(key)
        if validator is None:
            rejected[key] = ("מגבלות נשמרות דרך add_restriction" if key in ("restrictions", "no_buy_symbols")
                             else "הערות על החיים נשמרות דרך add_life_note" if key in ("life_notes", "life_note")
                             else "שדה לא מוכר")
            continue
        clean, reason = validator(value)
        if reason:
            rejected[key] = reason
            continue
        data[key] = clean
        accepted[key] = clean
        if key in data["unknown_fields"]:  # ערך אמיתי מחליף "לא יודע"
            data["unknown_fields"] = [f for f in data["unknown_fields"] if f != key]

    if current.has_several_goals():
        for marker in markers.values():
            if "investment_goal" in marker:
                marker.remove("investment_goal")
                rejected["investment_goal"] = SEVERAL_GOALS

    for name in markers["none_fields"]:
        if name in conflicts:
            continue
        if name not in NONE_ALLOWED:
            rejected[name] = "אי אפשר לענות 'אין' על השדה הזה"
            continue
        data[name] = GOAL_NONE_TEXT if name == "investment_goal" else 0 if name == "children_count" else 0.0
        data["unknown_fields"] = [f for f in data["unknown_fields"] if f != name]
        accepted[name] = data[name]

    for name in markers["unknown_fields"]:
        if name in conflicts:
            continue
        if name not in UNKNOWN_ALLOWED:
            rejected[name] = "אי אפשר לענות 'לא יודע' על השדה הזה. צריך ערך"
            continue
        if data[name] is not None:
            rejected[name] = "כבר יש לשדה ערך. אם הוא השתנה, שלח את הערך החדש"
            continue
        if name not in data["unknown_fields"]:
            data["unknown_fields"] = [*data["unknown_fields"], name]
        accepted[name] = "unknown"

    if "monthly_deposit" in accepted:
        data["deposit_manual"] = data["monthly_deposit"] is not None

    if data["marital_status"] == SINGLE and data["children_count"] is not None:
        data["children_count"] = None
        if accepted.pop("children_count", None) is not None:
            rejected["children_count"] = CHILDREN_FOR_SINGLE

    if len(data["goal_plan"]) == 1:  # המטרה היחידה נשמרת גם בשדות הרגילים, ולכן היא מתעדכנת איתם
        goal, years = data["investment_goal"], data["investment_horizon_years"]
        data["goal_plan"] = [{**data["goal_plan"][0], "description": goal, "years": years}] if goal and years else []

    if data["recommended_risk_level"] != current.recommended_risk_level:
        data["risk_confirmed"] = False

    if patch.get("risk_confirmed") is not None:
        clean, reason = _bool(patch["risk_confirmed"])
        if reason:
            rejected["risk_confirmed"] = reason
        elif clean and data["recommended_risk_level"] is None:
            rejected["risk_confirmed"] = "אין עדיין רמת סיכון לאשר"
        else:
            data["risk_confirmed"] = clean
            accepted["risk_confirmed"] = clean

    return InvestorProfile(**data), accepted, rejected


# "לא" על השאלה האופציונלית: לא שומרים כלום. נבדק גם על ההערה וגם על הודעת המשתמש עצמה
NO_LIFE_NOTE_ANSWERS = ("לא", "אין", "כלום", "אין כלום", "שום דבר", "אין משהו", "לא באמת", "לא ממש", "לא, אין",
                        "לא אין", "אין לי", "לא תודה", "לא, תודה", "no", "none", "nothing")


def _is_no_answer(text: str | None) -> bool:
    clean = normalize_note(text or "").strip(" .,!?;:-").lower()
    return clean in NO_LIFE_NOTE_ANSWERS


def apply_life_note(current: InvestorProfile, text, user_message: str | None = None
                    ) -> tuple[InvestorProfile, dict, dict]:
    """מוסיף הערה ל-life_notes, באותו דפוס כמו apply_profile_update: (פרופיל חדש, מה התקבל, מה נדחה וסיבה).
    הפרופיל לא משתנה כשההערה נדחית. נדחית: טקסט ריק, ארוך מ-MAX_LIFE_NOTE_LENGTH, כפילות, כבר MAX_LIFE_NOTES הערות,
    תשובת "לא"/"אין", או שהמשתמש אמר "לא יודע" (said_unknown על הודעת המשתמש. None: לא בודקים, כמו בבדיקות)."""
    def reject(reason: str):
        return current, {}, {"life_note": reason}

    if not isinstance(text, str) or not normalize_note(text):
        return reject("צריך להיות טקסט לא ריק")
    note = normalize_note(text)
    if user_message is not None and said_unknown(user_message):
        return reject("המשתמש אמר שהוא לא יודע, ולכן לא נשמרה הערה")
    if _is_no_answer(note) or (user_message is not None and _is_no_answer(user_message)):
        return reject("המשתמש ענה שאין משהו כזה, ולכן לא נשמרה הערה")
    if len(note) > MAX_LIFE_NOTE_LENGTH:
        return reject(f"ההערה ארוכה מ-{MAX_LIFE_NOTE_LENGTH} תווים. קצר אותה")
    if note in current.life_notes:
        return reject("ההערה כבר שמורה")
    if len(current.life_notes) >= MAX_LIFE_NOTES:
        return reject(f"כבר שמורות {MAX_LIFE_NOTES} הערות, וזה המקסימום")
    data = current.model_dump()
    data["life_notes"] = [*data["life_notes"], note]
    new_profile = InvestorProfile(**data)
    return new_profile, {"life_note": note}, {}
