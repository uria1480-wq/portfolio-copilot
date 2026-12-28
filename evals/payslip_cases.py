"""תלושים בדויים בכמה מבנים (לא של אנשים אמיתיים), כמו הטקסט ש-pdfplumber מחזיר, ומה שצריך להיקרא מהם.

משמשים גם את run_payslips.py (מול Gemini אמיתי) וגם את tests/test_documents.py (עם מודל מדומה, בלי רשת).
"""
from dataclasses import dataclass

SUMMARY_FIELDS = ("period", "net_to_bank", "pension_monthly_total", "study_fund_monthly_total")


@dataclass
class PayslipCase:
    name: str
    text: str
    fields: dict              # מה שכתוב בתלוש, לפי documents.Payslip
    expected: tuple           # לפי SUMMARY_FIELDS, חושב ביד
    private: tuple = ()       # פרטים מזהים שאסור לשלוח ל-LLM
    is_payslip: bool = True


CASES = [
    PayslipCase(
        name="חילן: שורות קופה מפוצלות",
        text="""חברה לדוגמה א' ריכוז הנתונים בתלוש שכר זה
תיק ניכויים: 912345678
סך-כל התשלומים 9,000.00
תלוש שכר לחודש: אוגוסט2026
ניכויי חובה-מסים 400.00
קופות גמל בהסכם 700.00
שכר נטו 7,900.00
נטו לתשלום 7,900.00
לוידנה54321
פרטי חשבון הבנק: 000123456
מס הכנסה ביטוח לאומי ביטוח בריאות סה"כ נכויי חובה
100.00 250.00 50.00 400.00
קופה שם סוג הקופה סכום בסיס הפרשת מעסיק סכום הניכוי
314 קופה לדוגמה קצבה שכיר-תג. 7,500.00 550.00 500.00
314 קופה לדוגמה פיצויים 7,500.00 600.00
455 קופה אחרת קרן השתלמות 4,000.00 300.00 100.00
514 קופה לדוגמה קצבה שכיר-תג. 1,200.00 90.25 80.50
514 קופה לדוגמה פיצויים 1,200.00 70.00
614 קופה לדוגמה קצבה שכיר-תג. 195.00 9.75 19.50
סה"כ קופות גמל בהסכם 1,620.00 700.00
לוידנה54321
הודעה לעובד""",
        fields={
            "is_payslip": True, "period": "2026-08", "gross_pay": 9000, "income_tax": 100, "national_insurance": 250,
            "health_tax": 50, "mandatory_deductions_total": 400, "net_pay": 7900, "net_to_bank": 7900,
            "fund_rows": [{"kind": "pension", "employee": 500, "employer": 550}, {"kind": "severance", "employer": 600},
                          {"kind": "study_fund", "employee": 100, "employer": 300},
                          {"kind": "pension", "employee": 80.5, "employer": 90.25}, {"kind": "severance", "employer": 70},
                          {"kind": "pension", "employee": 19.5, "employer": 9.75}],
            "funds_employee_total": 700, "funds_employer_total": 1620},
        expected=("2026-08", 7900, 1920, 400),
        private=("לוידנה", "54321", "912345678", "000123456")),
    PayslipCase(
        name="עובד מדינה: פנסיה תקציבית",
        text="""משרד לדוגמה תלוש שכר לחודש 10/2026
שם העובד: כהן-לוי דנה מספר עובד: 7654321 דרגה: 40
ת.ז: 123456782 פרטי חשבון בנק: 10-800-123456
סיכום התלוש
סה"כ תשלומים 14,000.00
ניכוי חובה 2,300.00
קופות 540.00
ניכוי רשות 60.00
סכום בבנק 11,100.00
פירוט ניכוי חובה
מס הכנסה 1,200.00
ביטוח לאומי 500.00
מס בריאות 600.00
קופות ניכוי עובד הפרשת מעסיק
פנסיה תקציבית 2% 240.00
קרן השתלמות 300.00 900.00
ניכוי רשות
דמי חבר ועד 60.00""",
        fields={
            "is_payslip": True, "period": "2026-10", "gross_pay": 14000, "income_tax": 1200, "national_insurance": 500,
            "health_tax": 600, "mandatory_deductions_total": 2300, "voluntary_deductions_total": 60,
            "budgetary_pension_employee": 240, "net_to_bank": 11100,
            "fund_rows": [{"kind": "study_fund", "employee": 300, "employer": 900}],
            "funds_employee_total": 540},
        expected=("2026-10", 11100, None, 1200),
        private=("כהן-לוי", "דנה", "7654321", "123456782", "123456")),
    PayslipCase(
        name="מורים",
        text="""משרד החינוך הודעה על תשלום משכורת לעובדי הוראה
שם: מזרחי אבי מספר זהות: 123456782
חודש התשלום 11/2026 משרות לחודש 1.00
שכר משולב 10,500.00
גמול חינוך 1,500.00
סה"כ תשלומים 12,000.00
ניכויי חובה
מס הכנסה 700.00
ביטוח לאומי 450.00
מס בריאות 350.00
סה"כ ניכויי חובה 1,500.00
ניכויים אחרים
קרן פנסיה 700.00
קרן השתלמות 500.00
סה"כ לתשלום 9,300.00
בנק 12 סניף 345 מספר חשבון 000123456
הפרשות המעסיק פנסיה 750.00 פיצויים 600.00 קרן השתלמות 1,000.00""",
        fields={
            "is_payslip": True, "period": "2026-11", "gross_pay": 12000, "income_tax": 700, "national_insurance": 450,
            "health_tax": 350, "mandatory_deductions_total": 1500, "net_pay": 9300, "net_to_bank": 9300,
            "pension_employee": 700, "pension_employer": 750, "severance_employer": 600, "study_fund_employee": 500,
            "study_fund_employer": 1000},
        expected=("2026-11", 9300, 2050, 1500),
        private=("מזרחי", "אבי", "123456782", "000123456")),
    PayslipCase(
        name="חברה פרטית: פנסיה בתוך ניכויי החובה",
        text="""חברה : 001 - חברה לדוגמה בע"מ תיק ניכויים: 912345678 תלוש שכר לחודש 09/2026
לכבוד ישראלי ישראלה
מספר זהות: 123456782 מספר העובד: 0042
בנק: 12/345 חשבון: 000123456
001 משכורת 182.00 54.95 10000.00 ב.לאומי 350.00
מס בריאות 400.00
מס הכנסה 700.00
מגדל פנסיה 600.00
סה"כ תשלומים 10000.00 ניכויי חובה 2050.00
שכר נטו 7950.00
אחוז מס שולי 20% גמל מעסיק 650.00 לפיצ. 833.00
18 ועד 50.00 נכויי רשות 50.00
לתשלום 7900.00""",
        fields={
            "is_payslip": True, "period": "2026-09", "gross_pay": 10000, "income_tax": 700, "national_insurance": 350,
            "health_tax": 400, "pension_employee": 600, "mandatory_deductions_total": 2050, "net_pay": 7950,
            "voluntary_deductions_total": 50, "net_to_bank": 7900, "pension_employer": 650, "severance_employer": 833,
            "marginal_tax_rate": 0.2},
        expected=("2026-09", 7900, 2083, None),
        private=("ישראלי", "ישראלה", "123456782", "0042", "12/345", "000123456")),
    PayslipCase(
        name="מבנה לא מוכר: בלי המילה תלוש",
        text="""עסק קטן לדוגמה
פירוט משכורת 12-2026
שם עובד: לוי דנה
ברוטו 7000
ביטוח לאומי 150
בריאות 217
פנסיה חלק העובד 420
פנסיה חלק המעסיק 455
פיצויים 583
סכום להעברה לחשבון 6213""",
        fields={
            "is_payslip": True, "period": "2026-12", "gross_pay": 7000, "national_insurance": 150, "health_tax": 217,
            "pension_employee": 420, "pension_employer": 455, "severance_employer": 583, "net_to_bank": 6213},
        expected=("2026-12", 6213, 1458, None),
        private=("לוי", "דנה")),
    PayslipCase(
        name="לא תלוש: דוח שנתי של קרן פנסיה",
        text="""דוח שנתי מקוצר לעמית בקרן הפנסיה לשנת 2025
יתרת הכספים בקרן בסוף השנה 140,000
הפקדות לתגמולים ולפיצויים
מועד משכורת תגמולי עובד תגמולי מעסיק פיצויים
01/2025 12,000 720 780 999""",
        fields={"is_payslip": False}, expected=(), is_payslip=False),
]
