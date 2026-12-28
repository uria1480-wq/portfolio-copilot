import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from portfolio_copilot import documents
from portfolio_copilot.db import Store
from portfolio_copilot.documents import (Payslip, check_payslip, decode_legacy_hebrew, extract_payslip, fix_hebrew_order,
                                         has_payroll_words, read_document, redact)
from portfolio_copilot.schemas import InvestorProfile

sys.path.append(str(Path(__file__).parents[1] / "evals"))
from payslip_cases import CASES, SUMMARY_FIELDS  # noqa: E402

# תלוש בדוי (לא של אדם אמיתי), בפריסה דומה למה ש-pdfplumber מחזיר
SLIP_TEXT = """חברה : 001 - חברה לדוגמה בע"מ תיק ניכויים: 912345678 תלוש שכר לחודש 09/2026
פרטים אישיים
מספר זהות: 123456782 מספר העובד: 0042
בנק: 12/345 חשבון: 000123456
תאור התשלום עבור כמות תעריף גילום שווי למס התשלום נכויי חובה הניכוי
001 משכורת 160.00 50.00 8000.00 ב.לאומי 300.00
מס בריאות 400.00
מס הכנסה 500.00
מגדל פנסיה 480.00
סה"כ תשלומים 8000.00 ניכויי חובה 1680.00
שכר נטו 6320.00
אחוז מס שולי 20% גמל מעסיק 520.00 לפיצ. 500.00
18 ועד 20.00 נכויי רשות 20.00
לתשלום 6300.00"""

GOOD = {
    "period": "2026-09", "employer": "חברה לדוגמה", "gross_pay": "8,000.00",
    "income_tax": 500, "national_insurance": 300, "health_tax": 400, "pension_employee": 480,
    "mandatory_deductions_total": 1680, "net_pay": 6320, "voluntary_deductions_total": 20,
    "net_to_bank": "₪6,300", "pension_employer": 520, "severance_employer": 500,
    "pension_fund": "מגדל", "marginal_tax_rate": "20%", "made_up_field": 1,
}


class FakeClient:
    def __init__(self, content):
        self.content, self.messages = content, None
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.messages = kwargs["messages"]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))])


def test_hebrew_visual_order_is_fixed():
    assert fix_hebrew_order("םולשתל 6300.00") == "6300.00 לתשלום"
    assert fix_hebrew_order("לתשלום 6300.00") == "לתשלום 6300.00"  # כבר תקין, לא נוגעים


def test_legacy_hebrew_encoding_is_decoded():
    """תלוש חילן: קידוד Windows-1255 שנקרא כאותיות לטיניות, ובסדר הפוך."""
    lines = ['תלוש שכר לחודש 08/2026', 'שכר נטו 7,000.00', 'לתשלום 7,000.00', 'קופות גמל בהסכם']
    visual = "\n".join(line[::-1] for line in lines)
    garbled = visual.encode("cp1255").decode("latin-1")
    assert not has_payroll_words(garbled)
    fixed = fix_hebrew_order(decode_legacy_hebrew(garbled))
    assert "תלוש שכר לחודש" in fixed and "קופות גמל בהסכם" in fixed and has_payroll_words(fixed)
    assert decode_legacy_hebrew(SLIP_TEXT) == SLIP_TEXT  # תלוש שכבר תקין לא משתנה


# פריסה כמו בחילן, במספרים בדויים: הקופות מפוצלות לשורות, וניכויי העובד רשומים מחוץ ל"ניכויי חובה"
FUNDS = {
    "period": "2026-08", "gross_pay": 9000, "income_tax": 100, "national_insurance": 250, "health_tax": 50,
    "mandatory_deductions_total": 400, "net_pay": 7900, "net_to_bank": 7900,
    "fund_rows": [
        {"kind": "pension", "employee": "500.00", "employer": 550}, {"kind": "severance", "employee": None, "employer": 600},
        {"kind": "study_fund", "employee": 100, "employer": 300}, {"kind": "pension", "employee": 80.5, "employer": 90.25},
        {"kind": "severance", "employer": 70}, {"kind": "pension", "employee": 19.5, "employer": 9.75}],
    "funds_employee_total": 700, "funds_employer_total": 1620,
}


def test_fund_rows_are_summed_in_code():
    slip = extract_payslip("טקסט", FakeClient(json.dumps(FUNDS)), "m")
    assert (slip.pension_employee, slip.pension_employer, slip.severance_employer) == (600, 650, 670)
    summary = documents.payslip_summary(slip)
    assert (summary["pension_monthly_total"], summary["study_fund_monthly_total"]) == (1920, 400)
    assert check_payslip(slip) == []


def test_unknown_fund_kind_does_not_break_the_slip():
    data = {**FUNDS, "fund_rows": [*FUNDS["fund_rows"], {"kind": "disability", "employee": 10, "employer": 20}]}
    slip = extract_payslip("טקסט", FakeClient(json.dumps(data)), "m")
    assert (slip.pension_employee, slip.pension_employer) == (600, 650)


def test_missing_fund_row_is_flagged():
    broken = {**FUNDS, "fund_rows": FUNDS["fund_rows"][:3]}
    warnings = check_payslip(extract_payslip("טקסט", FakeClient(json.dumps(broken)), "m"))
    assert any("העובד לקופות" in w for w in warnings) and any("המעסיק לקופות" in w for w in warnings)


def test_redact_hides_ids_and_bank_details():
    out = redact(SLIP_TEXT)
    for secret in ("123456782", "000123456", "912345678", "12/345"):
        assert secret not in out
    assert "6300.00" in out and "8000.00" in out  # סכומים נשארים


def test_extract_cleans_numbers_and_ignores_unknown_fields():
    slip = extract_payslip("טקסט", FakeClient("```json\n" + json.dumps(GOOD, ensure_ascii=False) + "\n```"), "m")
    assert slip.gross_pay == 8000.0 and slip.net_to_bank == 6300.0
    assert slip.marginal_tax_rate == pytest.approx(0.20)


def test_extract_bad_json_raises_value_error():
    with pytest.raises(ValueError):
        extract_payslip("טקסט", FakeClient("לא JSON"), "m")


def test_arithmetic_checks():
    slip = Payslip.model_validate(GOOD)
    assert check_payslip(slip) == []
    wrong = slip.model_copy(update={"net_pay": 7000.0})
    assert len(check_payslip(wrong)) >= 2  # גם ברוטו-ניכויים וגם נטו-רשות לא מסתדרים
    assert check_payslip(Payslip()) == ["לא נמצא שכר נטו"]


def test_read_document_sends_only_redacted_text(monkeypatch):
    monkeypatch.setattr(documents, "pdf_to_text", lambda path: SLIP_TEXT)
    fake = FakeClient(json.dumps(GOOD, ensure_ascii=False))
    doc = read_document("x.pdf", fake, "m")
    assert "123456782" not in fake.messages[1]["content"]
    assert doc["doc_type"] == "payslip" and doc["warnings"] == []
    assert doc["summary"]["net_to_bank"] == 6300.0
    assert doc["summary"]["pension_monthly_total"] == 1500.0  # 480 + 520 + 500


def _read(monkeypatch, text, answer):
    monkeypatch.setattr(documents, "pdf_to_text", lambda path: text)
    client = FakeClient(json.dumps(answer, ensure_ascii=False))
    return client, lambda: read_document("x.pdf", client, "m")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_payslip_layouts(monkeypatch, case):
    """המודל מדומה: נבדק מה שהקוד עושה לפניו (סינון, הסתרה) ואחריו (חיבור, בדיקת חשבון). הקריאה עצמה: evals/run_payslips.py."""
    client, read = _read(monkeypatch, case.text, case.fields)
    if not case.is_payslip:
        with pytest.raises(ValueError, match="לא זוהה כתלוש"):
            read()
        return
    doc = read()
    assert tuple(doc["summary"][f] for f in SUMMARY_FIELDS) == case.expected and doc["warnings"] == []
    sent = client.messages[1]["content"]
    assert [secret for secret in case.private if secret in sent] == []
    amounts = [f"{v:,.2f}" for v in case.fields.values() if type(v) is int and v > 999]
    assert all(a in sent or a.replace(",", "") in sent or a.replace(",", "")[:-3] in sent for a in amounts)


def test_file_without_payroll_words_is_not_sent_to_the_llm(monkeypatch):
    client, read = _read(monkeypatch, "מכתב רפואי. המטופל נבדק ב-3.9.2026. מומלצת מנוחה של 5 ימים. אישור לביטוח לאומי", GOOD)
    with pytest.raises(ValueError, match="תלושי שכר"):
        read()
    assert client.messages is None


def test_unrelated_file_with_nothing_read_is_rejected(monkeypatch):
    _, read = _read(monkeypatch, "הסכם שכר ופנסיה: ברוטו, ניכוי", {})
    with pytest.raises(ValueError, match="תלושי שכר"):
        read()


def test_redaction_keeps_amounts_and_fund_names():
    text = "שם הקופה מגדל 480\nהראל ביטוח 1480\nלתשלום 9300\nתלוש לחודש אוגוסט2026\nשכר נטו 9300\n"
    text += "סכום בבנק 11100.00\nלהעברה לחשבון 6213"
    assert redact(text) == text
    assert "123456" not in redact("הועבר לחשבון 123456\nהועבר לבנק 12-345-123456")


def _doc(period, net):
    slip = Payslip.model_validate({**GOOD, "period": period, "net_to_bank": net, "net_pay": net + 20,
                                   "gross_pay": net + 1700})
    return {"doc_type": "payslip", "period": period, "data": slip.model_dump(),
            "summary": documents.payslip_summary(slip), "warnings": check_payslip(slip)}


def test_store_keeps_one_slip_per_month_newest_first():
    s = Store(":memory:")
    uid = s.get_or_create_user("demo")
    s.save_document(uid, _doc("2026-08", 6000.0))
    s.save_document(uid, _doc("2026-09", 6300.0))
    s.save_document(uid, _doc("2026-09", 6400.0))  # העלאה חוזרת של אותו חודש מחליפה
    rows = s.conn.execute("SELECT period, data_json FROM documents WHERE user_id = ? ORDER BY period DESC", (uid,))
    docs = [(r["period"], json.loads(r["data_json"])["summary"]["net_to_bank"]) for r in rows]
    assert docs == [("2026-09", 6400.0), ("2026-08", 6000.0)]

