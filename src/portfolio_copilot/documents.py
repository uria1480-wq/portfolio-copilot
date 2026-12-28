"""קריאת מסמכים פיננסיים שהמשתמש מעלה. כרגע: תלוש שכר בפורמט PDF.

השלבים:
1. חילוץ טקסט מה-PDF בקוד (pdfplumber), כולל תיקון עברית שיוצאת הפוכה.
2. הסתרת פרטים מזהים (ת"ז, חשבון בנק, תיקי ניכויים) לפני שהטקסט נשלח למודל.
3. ה-LLM ממפה את הטקסט לסכמה קבועה (Pydantic). זה החלק שקוד רגיל מתקשה בו,
   כי לכל תוכנת שכר (מיכפל, חילן, סינאל) יש פריסה אחרת.
4. בדיקות חשבון בקוד: ברוטו פחות ניכויי חובה = נטו, וכו'. אם משהו לא מסתדר,
   התוצאה מסומנת כדי שהסוכן יבקש מהמשתמש לאמת.
קובץ ה-PDF עצמו לא נשמר. נשמרים רק המספרים שחולצו.
"""
import json
import re
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

FINAL_LETTERS = "םןץףך"
TOLERANCE = 1.0  # סטייה מותרת בשקלים, בגלל עיגולים בתלוש


# --- 1. חילוץ טקסט ---
def _looks_visual(text: str) -> bool:
    """האם העברית יצאה בסדר הפוך (סדר תצוגה). אות סופית בתחילת מילה מעידה על כך."""
    words = re.findall(r"[א-ת]{2,}", text)
    starts = sum(w[0] in FINAL_LETTERS for w in words)
    ends = sum(w[-1] in FINAL_LETTERS for w in words)
    return starts > ends


def fix_hebrew_order(text: str) -> str:
    if not _looks_visual(text):
        return text
    from bidi import get_display
    return "\n".join(get_display(line) for line in text.splitlines())


def decode_legacy_hebrew(text: str) -> str:
    """תלושים של חילן: העברית שמורה בקידוד ישן (Windows-1255), ו-pdfplumber קורא אותה כאותיות לטיניות ("ùåìú").
    מתקן רק כשיש יותר אותיות כאלה מאותיות עבריות."""
    if len(re.findall(r"[\xe0-\xfa]", text)) <= len(re.findall(r"[א-ת]", text)):
        return text
    return re.sub(r"[\xa0-\xff]+", lambda m: m.group().encode("latin-1").decode("cp1255", "replace"), text)


def pdf_to_text(path: str | Path) -> str:
    import pdfplumber  # יבוא מאוחר, כדי שהבדיקות לא ידרשו קובץ PDF

    with pdfplumber.open(str(path)) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    if not text.strip():
        raise ValueError("לא נמצא טקסט בקובץ. ייתכן שזה מסמך סרוק (תמונה), וזה עדיין לא נתמך.")
    return fix_hebrew_order(decode_legacy_hebrew(text))


# --- 2. הסתרת פרטים מזהים ---
SENSITIVE_LABELS = r"(?<![לב])(מספר זהות|ת\.ז\.?|חשבון|בנק|סניף|תיק ניכויים|מספר תאגיד|תיק בי''?ל)"
# "סכום בבנק 11,100" ו"להעברה לחשבון 6213" הם הנטו, לא מספר חשבון. כאן מסתירים רק מה שנראה כמו חשבון
ACCOUNT_AFTER_TO = re.compile(r"([לב](?:חשבון|בנק|סניף))\s*:?\s*(?:\d+[/\-][\d/\-]+|\d{6,})(?![.,]?\d)")


EMPLOYEE_NUMBER = re.compile(r"((?:מספר|מס['.]?)\s*ה?עובד|עובד\s+מס(?:פר|['.])?)\s*:?\s*(\d+)")
# שם אחרי תווית, עד התווית הבאה. "שם" לבד רק עם נקודתיים, כדי לא לתפוס "שם הקופה"
_NEXT_LABEL = r"(?:מספר|מס|ת\.ז|תלוש|ל?חודש|מחלקה|תאריך|כתובת|חברה|דרגה|מצב|תפקיד|בנק|שכר|משרה|ותק|תחילת)(?![א-ת])"
EMPLOYEE_NAME = re.compile(
    r"(שם\s+ה?עובדת?|שם\s+(?:משפחה|פרטי)|לכבוד|(?<![א-ת])שם(?=\s*:))\s*:?[ \t]*"
    rf"((?:(?!{_NEXT_LABEL})[א-ת][א-ת'\"\-]*[ \t]*){{1,4}})")
# חילן: שורה של שם ומספר עובד בלי תווית ("לוי דנה 12345", לפעמים צמוד), ממש מעל פרטי הבנק
UNLABELED_EMPLOYEE = re.compile(
    r"^[ \t]*([א-ת][א-ת '\"\-]*?)[ \t]*(\d{3,7})[ \t]*$(?=\n[ \t]*פרטי\s*חשבון)", re.M)
HIDDEN = "[הוסתר]"


def _hide_employee(text: str) -> str:
    """מסתיר את שם העובד ומספר העובד, גם במקומות אחרים בתלוש שבהם הם חוזרים."""
    unlabeled = [part.strip() for m in UNLABELED_EMPLOYEE.finditer(text) for part in m.group(0, 1, 2)]
    labeled = [m.group(2).strip() for pattern in (EMPLOYEE_NUMBER, EMPLOYEE_NAME) for m in pattern.finditer(text)]
    text = UNLABELED_EMPLOYEE.sub(HIDDEN, text)
    text = EMPLOYEE_NUMBER.sub(rf"\1: {HIDDEN}", text)
    text = EMPLOYEE_NAME.sub(rf"\1: {HIDDEN} ", text)
    # ערך קצר לא מוחלף בשאר הטקסט, כי הוא עלול להיות גם סכום
    for value in sorted({v for v in unlabeled + labeled if len(v) >= 5}, key=len, reverse=True):
        text = re.sub(rf"(?<![\dא-ת.,]){re.escape(value)}(?![\dא-ת]|[.,]\d)", HIDDEN, text)
    return text


def redact(text: str) -> str:
    """מסתיר ת"ז, חשבון בנק, שם העובד ומספר העובד לפני שהטקסט נשלח ל-LLM."""
    text = re.sub(rf"{SENSITIVE_LABELS}\s*:?\s*[\d/\-]{{3,}}", rf"\1: {HIDDEN}", text)
    text = ACCOUNT_AFTER_TO.sub(rf"\1: {HIDDEN}", text)
    text = _hide_employee(text)
    text = re.sub(r"\b\d{8,}\b", HIDDEN, text)  # מספר ארוך שנשאר (ת"ז, חשבון)
    return text


# --- 3. סכמה וחילוץ בעזרת LLM ---
def _to_number(v):
    """המודל לפעמים מחזיר '6,082.87' או '₪500'. ממירים למספר."""
    if isinstance(v, str):
        cleaned = re.sub(r"[₪,%\s]", "", v)
        return float(cleaned) if cleaned else None
    return v


class FundRow(BaseModel):
    """שורה אחת בטבלת הקופות, כמו שהיא כתובה בתלוש. החיבור של השורות נעשה בקוד (sum_fund_rows)."""
    kind: Optional[str] = None  # pension, severance, study_fund. סוג אחר לא נספר, ולא מפיל את קריאת התלוש
    employee: Optional[float] = None
    employer: Optional[float] = None

    _numbers = field_validator("employee", "employer", mode="before")(classmethod(lambda cls, v: _to_number(v)))


class Payslip(BaseModel):
    """שדות מתלוש שכר ישראלי. כל סכום בשקלים לחודש. null אם לא מופיע בתלוש."""

    is_payslip: Optional[bool] = Field(default=None, description=(
        "true אם זה תלוש שכר חודשי של עובד, מכל סוג. false לכל מסמך אחר (דוח פנסיה, טופס 106, חוזה וכו')"))
    period: Optional[str] = Field(default=None, description="חודש התלוש בפורמט YYYY-MM")
    employer: Optional[str] = Field(default=None, description="שם המעסיק")
    gross_pay: Optional[float] = Field(default=None, description='סה"כ תשלומים (ברוטו), בלי שווי למס')
    taxable_benefits: Optional[float] = Field(default=None, description="שווי למס (רכב, דירה וכו')")
    income_tax: Optional[float] = Field(default=None, description="מס הכנסה שנוכה")
    national_insurance: Optional[float] = Field(default=None, description="ביטוח לאומי (עובד)")
    health_tax: Optional[float] = Field(default=None, description="מס בריאות")
    pension_employee: Optional[float] = Field(default=None, description="הפרשת עובד לפנסיה/גמל")
    study_fund_employee: Optional[float] = Field(default=None, description="הפרשת עובד לקרן השתלמות")
    budgetary_pension_employee: Optional[float] = Field(default=None, description=(
        "ניכוי העובד לפנסיה תקציבית (עובדי מדינה). לא חלק מ-pension_employee ולא שורה ב-fund_rows"))
    mandatory_deductions_total: Optional[float] = Field(default=None, description='סה"כ ניכויי חובה')
    net_pay: Optional[float] = Field(default=None, description="שכר נטו")
    voluntary_deductions_total: Optional[float] = Field(default=None, description='סה"כ ניכויי רשות')
    net_to_bank: Optional[float] = Field(default=None, description="לתשלום (מה שנכנס לבנק)")
    pension_employer: Optional[float] = Field(default=None, description="הפרשת מעסיק לתגמולים (גמל מעסיק)")
    severance_employer: Optional[float] = Field(default=None, description="הפרשת מעסיק לפיצויים")
    study_fund_employer: Optional[float] = Field(default=None, description="הפרשת מעסיק לקרן השתלמות")
    fund_rows: Optional[list[FundRow]] = Field(default=None, description=(
        'טבלת הקופות, אם יש: רשימה עם אובייקט לכל שורה, {"kind": "pension" | "severance" | "study_fund", '
        '"employee": ניכוי העובד או null, "employer": הפרשת המעסיק או null}. בלי שורות סיכום'))
    funds_employee_total: Optional[float] = Field(default=None, description='סה"כ ניכויי העובד לקופות, אם כתוב')
    funds_employer_total: Optional[float] = Field(default=None, description='סה"כ הפרשות המעסיק לקופות, אם כתוב')
    pension_fund: Optional[str] = Field(default=None, description="שם קרן הפנסיה/קופת הגמל")
    marginal_tax_rate: Optional[float] = Field(default=None, ge=0, le=0.5, description="מס שולי כשבר, 14% = 0.14")
    credit_points: Optional[float] = Field(default=None, description="סך נקודות זיכוי")

    @field_validator("*", mode="before")
    @classmethod
    def _clean_number(cls, v, info):
        return _to_number(v) if cls.model_fields[info.field_name].annotation == Optional[float] else v

    @field_validator("marginal_tax_rate", mode="before")
    @classmethod
    def _rate_as_fraction(cls, v):
        if isinstance(v, str):
            v = float(re.sub(r"[%\s]", "", v) or "nan")
        return v / 100 if isinstance(v, (int, float)) and v > 1 else v


EXTRACT_PROMPT = """אתה מחלץ נתונים מתלוש שכר ישראלי. הטקסט חולץ אוטומטית מ-PDF, ולכן הטבלאות שבורות לשורות.
החזר אך ורק אובייקט JSON תקין עם השדות הבאים (ללא מרקדאון):
{fields}

כללים:
- כל ערך חייב להופיע בתלוש. אל תחשב ואל תנחש. אם שדה לא מופיע, החזר null.
- סכומים כמספרים בלבד, בלי ₪ ובלי פסיקים.
- השתמש בנתוני החודש הנוכחי ולא בעמודת "נתונים מצטברים".
- "גמל מעסיק" או "תגמולי מעסיק" הם pension_employer. "פיצויים" הם severance_employer.
- השמות משתנים בין תלושים: "סכום בבנק", "נטו לתשלום" או "סכום להעברה" הם net_to_bank, ו"ניכוי חובה" הוא ניכויי חובה.
- הפרשת העובד לפנסיה מופיעה בדרך כלל בניכויי החובה בשם הקרן (מבטחים, מגדל, הראל, כלל וכו').
- אם יש טבלת קופות, העתק כל שורה בנפרד ל-fund_rows, גם כשאותה קופה מופיעה כמה פעמים. אל תחבר שורות.
  "קצבה" או "תג." הם pension, "פיצויים" הם severance (רק מעסיק), "קרן השתלמות" היא study_fund.
"""


def _fields_doc() -> str:
    return "\n".join(f'- "{name}": {f.description}' for name, f in Payslip.model_fields.items())


def extract_json(text: str | None) -> dict:
    """מחלץ אובייקט JSON מתשובת מודל (גם בתוך ```json או עם טקסט מסביב). strict=False מאפשר ירידות שורה
    גולמיות בתוך מחרוזות, דבר שמודלים עושים הרבה. משותף לתלוש ולסוכן (agent.final_reply_text)."""
    text = (text or "").strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(match.group(0) if match else text, strict=False)


FUND_FIELDS = {("pension", "employee"): "pension_employee", ("pension", "employer"): "pension_employer",
               ("severance", "employer"): "severance_employer",
               ("study_fund", "employee"): "study_fund_employee", ("study_fund", "employer"): "study_fund_employer"}


def sum_fund_rows(p: Payslip) -> Payslip:
    """מחבר את שורות הקופות לשדות הפנסיה, הפיצויים וההשתלמות. בלי שורות, השדות נשארים כמו שנקראו."""
    totals = {}
    for row in p.fund_rows or []:
        for side in ("employee", "employer"):
            field, amount = FUND_FIELDS.get((row.kind, side)), getattr(row, side)
            if field and amount is not None:
                totals[field] = round(totals.get(field, 0) + amount, 2)
    return p.model_copy(update=totals)


def extract_payslip(text: str, client, model: str) -> Payslip:
    response = client.chat.completions.create(
        model=model,
        temperature=0,
        messages=[
            {"role": "system", "content": EXTRACT_PROMPT.format(fields=_fields_doc())},
            {"role": "user", "content": text},
        ],
    )
    try:
        data = extract_json(response.choices[0].message.content)
        return sum_fund_rows(Payslip.model_validate({k: v for k, v in data.items() if k in Payslip.model_fields}))
    except (json.JSONDecodeError, ValidationError, AttributeError) as e:
        raise ValueError(f"לא הצלחתי לקרוא את התלוש: {e}")


# --- 4. בדיקות חשבון בקוד ---
def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE


def check_payslip(p: Payslip) -> list[str]:
    """מחזיר רשימת אזהרות. רשימה ריקה = המספרים מסתדרים זה עם זה."""
    warnings = []
    if p.net_pay is None and p.net_to_bank is None:
        warnings.append("לא נמצא שכר נטו")
    # יש תלושים שבהם ניכויי העובד לקופות כלולים ב"ניכויי חובה", ויש (חילן) שהם רשומים בנפרד. שניהם תקינים
    funds = (p.pension_employee or 0) + (p.study_fund_employee or 0) + (p.budgetary_pension_employee or 0)
    if p.gross_pay is not None and p.mandatory_deductions_total is not None and p.net_pay is not None:
        after_mandatory = p.gross_pay - p.mandatory_deductions_total
        if not (_close(after_mandatory, p.net_pay) or _close(after_mandatory - funds, p.net_pay)):
            warnings.append("ברוטו פחות ניכויי חובה לא שווה לנטו")
    if p.net_pay is not None and p.net_to_bank is not None:
        if not _close(p.net_pay - (p.voluntary_deductions_total or 0), p.net_to_bank):
            warnings.append("נטו פחות ניכויי רשות לא שווה לסכום לתשלום")
    taxes = [p.income_tax, p.national_insurance, p.health_tax]
    if p.mandatory_deductions_total is not None and (funds or any(x is not None for x in taxes)):
        tax_total = sum(x or 0 for x in taxes)
        if not (_close(tax_total, p.mandatory_deductions_total) or _close(tax_total + funds, p.mandatory_deductions_total)):
            warnings.append('סכום רכיבי ניכויי החובה לא שווה לסה"כ')
    employer = (p.pension_employer or 0) + (p.severance_employer or 0) + (p.study_fund_employer or 0)
    for read, total, who in ((funds, p.funds_employee_total, "העובד"), (employer, p.funds_employer_total, "המעסיק")):
        if p.fund_rows and total is not None and not _close(read, total):
            warnings.append(f'סכום ההפרשות של {who} לקופות לא שווה לסה"כ שבתלוש')
    if p.period and not re.fullmatch(r"\d{4}-\d{2}", p.period):
        warnings.append("חודש התלוש לא בפורמט YYYY-MM")
    return warnings


def payslip_summary(p: Payslip) -> dict:
    """מה שהסוכן צריך לשיחה: הכנסה פנויה וחיסכון פנסיוני חודשי. ניכוי לפנסיה תקציבית לא נצבר בקרן, ולכן לא נספר."""
    def total(*xs):
        vals = [x for x in xs if x is not None]
        return round(sum(vals), 2) if vals else None

    return {
        "period": p.period,
        "employer": p.employer,
        "gross_pay": p.gross_pay,
        "net_to_bank": p.net_to_bank if p.net_to_bank is not None else p.net_pay,
        "pension_monthly_total": total(p.pension_employee, p.pension_employer, p.severance_employer),
        "study_fund_monthly_total": total(p.study_fund_employee, p.study_fund_employer),
        "pension_fund": p.pension_fund,
        "marginal_tax_rate": p.marginal_tax_rate,
    }


# --- הכל יחד ---
PAYROLL_WORDS = ("תלוש", "שכר", "משכורת", "ברוטו", "נטו", "ניכוי", "נכוי", "פנסיה", "גמל", "השתלמות", "פיצויים",
                 "מס הכנסה", "ביטוח לאומי", "ב.לאומי", "מס בריאות", "לתשלום", "סכום בבנק")
MIN_PAYROLL_WORDS = 3
NOT_A_PAYSLIP_MSG = "הקובץ לא זוהה כתלוש שכר. כרגע אפשר לקרוא רק תלושי שכר."


def has_payroll_words(text: str) -> bool:
    """סינון לפני ה-LLM: קובץ בלי מילים של שכר (למשל מכתב רפואי) לא נשלח אליו. אם זה באמת תלוש, מחליט ה-LLM
    (Payslip.is_payslip), כדי שגם תלוש במבנה לא מוכר ייקרא."""
    return sum(word in text for word in PAYROLL_WORDS) >= MIN_PAYROLL_WORDS


def read_document(path: str | Path, client, model: str) -> dict:
    text = pdf_to_text(path)
    if not has_payroll_words(text):
        raise ValueError(NOT_A_PAYSLIP_MSG)
    slip = extract_payslip(redact(text), client, model)
    nothing_read = slip.is_payslip is None and slip.net_pay is None and slip.net_to_bank is None
    if slip.is_payslip is False or nothing_read:
        raise ValueError(NOT_A_PAYSLIP_MSG)
    return {
        "doc_type": "payslip",
        "period": slip.period,
        "data": slip.model_dump(),
        "summary": payslip_summary(slip),
        "warnings": check_payslip(slip),
    }
