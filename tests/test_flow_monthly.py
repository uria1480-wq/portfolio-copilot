"""זרימת הניהול החודשי: דיווח, תלוש ואזהרות, ברירות מחדל, קרן חירום מצטברת, זוגות, היסטוריה ודשבורד."""
import os
from datetime import date

import pytest

pytest.importorskip("gradio")
os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("OPENAI_BASE_URL", "http://localhost")

from test_flow_interview import complete_profile, new_store

from portfolio_copilot import app as appmod
from portfolio_copilot.monthly import month_choices
from portfolio_copilot.schemas import InvestorProfile
from portfolio_copilot.ui import month_label

_NOW = date.today().year * 12 + date.today().month - 1
MONTHS = [f"{m // 12}-{m % 12 + 1:02d}" for m in range(_NOW - 11, _NOW + 1)]  # מהישן לחדש. האחרון הוא החודש הנוכחי
NEXT, AFTER_NEXT = month_choices()[-12:-10]  # שני החודשים הבאים


# ---------- דיווח חודשי ----------
def test_monthly_report_uses_profile_and_records_history():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(liquid_savings=100000))  # קרן חירום מלאה (יעד 90,000)
    html = appmod.make_monthly_handler(store, uid)(40000, 4000, 2500, "אחוז מהנטו", 25)
    assert 'pc-total">₪10,000<' in html and "25% מהנטו שלך (₪40,000)" in html
    assert "מדד מניות ארה&quot;ב" in html and "₪2,750" in html and "קרן חירום (" not in html
    assert "מכירה" in html and "קנה" not in html  # "אין הצעות מכירה", בלי פעולות קנייה של נכס ספציפי
    event = store.list_salary_events(uid)[0]
    assert (event["net"], event["set_aside"], event["period"]) == (40000, 10000, event["allocation"]["as_of"][:7])


def test_monthly_report_errors_are_shown_and_nothing_is_saved():
    store, uid = new_store()
    store.save_profile(uid, complete_profile())
    handler = appmod.make_monthly_handler(store, uid)
    assert "הזן כמה נכנס נטו" in handler(None, None, None, "סכום קבוע בשקלים", 1000)
    assert "הזן כמה להשקיע" in handler(10000, None, None, "סכום קבוע בשקלים", None)
    assert "גבוה מהנטו" in handler(10000, None, None, "סכום קבוע בשקלים", 20000)
    assert store.list_salary_events(uid) == []


def test_monthly_report_with_partial_profile_lists_what_is_missing():
    store, uid = new_store()
    store.save_profile(uid, InvestorProfile(monthly_expenses=10000, liquid_savings=0))
    html = appmod.make_monthly_handler(store, uid)(20000, 0, 0, "סכום קבוע בשקלים", 5000)
    assert "קרן חירום" in html and "מה חסר בפרופיל" in html and "אופק השקעה" in html


def test_payslip_upload_fills_fields(monkeypatch):
    store, uid = new_store()
    doc = {"doc_type": "payslip", "period": MONTHS[-2], "data": {}, "warnings": [],
           "summary": {"net_to_bank": 17200.0, "pension_monthly_total": 2100.0, "study_fund_monthly_total": 900.0}}
    monkeypatch.setattr(appmod, "read_payslip", lambda path: doc)
    net, pension, study, _, status = appmod.make_payslip_handler(store, uid)("slip.pdf")
    assert (net, pension, study) == (17200.0, 2100.0, 900.0) and "התלוש נקרא" in status
    assert store.conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1

    def not_a_payslip(path):
        raise ValueError("כרגע אפשר לקרוא רק תלושי שכר.")

    monkeypatch.setattr(appmod, "read_payslip", not_a_payslip)
    *_, status = appmod.make_payslip_handler(store, uid)("report.pdf")
    assert "רק תלושי שכר" in status and store.conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1


# ---------- ברירות מחדל, קרן חירום מצטברת ונשואים ----------
def component(demo, label):
    return next(b for b in demo.blocks.values() if getattr(b, "label", None) == label)


def test_default_percent_comes_from_interview_and_user_can_change_it():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(liquid_savings=100000))  # 10,000 מתוך 40,000 = 25%
    demo, _ = appmod.build_demo(store, uid)
    assert component(demo, appmod.AMOUNT_LABEL).value == 25.0
    assert component(demo, "כמה להשקיע החודש").value == "אחוז מהנטו"
    mode, value, *_ = appmod.make_monthly_defaults_handler(store, uid)()
    assert mode["value"] == "אחוז מהנטו" and value["value"] == 25.0 and "אפשר לשנות" in value["info"]
    html = appmod.make_monthly_handler(store, uid)(40000, 0, 0, "אחוז מהנטו", 10)  # המשתמש שינה ל-10%
    assert 'pc-total">₪4,000<' in html


def test_no_default_percent_when_interview_has_no_values():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(monthly_deposit=None))
    demo, _ = appmod.build_demo(store, uid)
    assert component(demo, appmod.AMOUNT_LABEL).value is None
    value = appmod.make_monthly_defaults_handler(store, uid)()[1]
    assert value["value"] is None and value["info"].startswith("השדה ריק")


def test_default_percent_for_partnered_uses_combined_interview_net():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=40000))
    value = appmod.make_monthly_defaults_handler(store, uid)()[1]  # 10,000 מתוך 80,000
    assert value["value"] == 12.5 and "משותף" in value["info"]


def test_emergency_fund_is_not_requested_again_every_month():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(monthly_expenses=10000, liquid_savings=30000))  # חוסר 30,000
    run = appmod.make_monthly_handler(store, uid)
    for month in MONTHS[-4:-1]:
        run(40000, 0, 0, "סכום קבוע בשקלים", 10000, period=month)
    events = store.list_salary_events(uid)
    assert [e["allocation"]["emergency_amount"] for e in reversed(events)] == [10000] * 3
    html = run(40000, 0, 0, "סכום קבוע בשקלים", 5000)  # חודש 4: החוסר מולא
    assert store.list_salary_events(uid)[0]["allocation"]["emergency_amount"] == 0
    assert "קרן החירום מלאה" in html


def test_emergency_history_counts_more_than_twelve_reports():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(monthly_expenses=10000, liquid_savings=0))  # חוסר 60,000
    run = appmod.make_monthly_handler(store, uid)
    for i in range(13):  # 13 x 4,000 = 52,000
        store.add_salary_event(uid, {"period": f"2020-{i + 1:02d}", "net": 40000, "allocation": {"emergency_amount": 4000}})
    run(40000, 0, 0, "סכום קבוע בשקלים", 10000)
    assert store.list_salary_events(uid)[0]["allocation"]["emergency_amount"] == 8000


def test_single_does_not_see_partner_fields_and_married_does():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="רווק"))
    demo, _ = appmod.build_demo(store, uid)
    assert not component(demo, "נטו בן/בת הזוג החודש (₪, לא חובה)").visible
    assert not component(demo, "צרף תלוש של בן/בת הזוג (PDF, לא חובה)").visible
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000))
    demo, _ = appmod.build_demo(store, uid)
    assert component(demo, "נטו בן/בת הזוג החודש (₪, לא חובה)").visible
    *_, net_visible, slip_visible = appmod.make_monthly_defaults_handler(store, uid)()
    assert net_visible["visible"] and slip_visible["visible"]


def test_married_monthly_report_with_and_without_partner_net():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000,
                                             liquid_savings=100000))
    run = appmod.make_monthly_handler(store, uid)
    own = run(40000, 0, 0, "אחוז מהנטו", 10)
    assert 'pc-total">₪4,000<' in own and "נטו שלך" in own
    both = run(40000, 0, 0, "אחוז מהנטו", 10, 20000)
    assert 'pc-total">₪6,000<' in both and all(f"נטו: {who}" in both for who in ("שלך", "בן/בת הזוג", "משותף"))
    assert store.list_salary_events(uid)[0]["partner_net"] == 20000
    assert store.load_profile(uid).spouse_monthly_net_income == 15000  # לא נשמר בפרופיל


def test_partner_payslip_fills_partner_net_and_rejects_non_payslip(monkeypatch):
    store, uid = new_store()
    slip = {"doc_type": "payslip", "period": MONTHS[-2], "data": {}, "warnings": [],
            "summary": {"net_to_bank": 15500.0, "pension_monthly_total": 1900.0, "study_fund_monthly_total": 700.0}}
    monkeypatch.setattr(appmod, "read_payslip", lambda path: slip)
    net, pension, study, _, status = appmod.make_payslip_handler(store, uid, appmod.PARTNER_PAYSLIP_OK)("partner.pdf")
    assert (net, pension, study) == (15500.0, 1900.0, 700.0) and "בן/בת הזוג נקרא" in status

    def not_a_payslip(path):
        raise ValueError("כרגע אפשר לקרוא רק תלושי שכר.")

    monkeypatch.setattr(appmod, "read_payslip", not_a_payslip)
    *_, status = appmod.make_payslip_handler(store, uid, appmod.PARTNER_PAYSLIP_OK)("report.pdf")
    assert "רק תלושי שכר" in status


# ---------- פנסיה והשתלמות של בן/בת הזוג ----------
PARTNER_LABELS = ("נטו בן/בת הזוג החודש (₪, לא חובה)", "פנסיה בן/בת הזוג החודש (₪, לא חובה)",
                  "השתלמות בן/בת הזוג החודש (₪, לא חובה)", "צרף תלוש של בן/בת הזוג (PDF, לא חובה)")


def test_partner_pension_and_study_fields_only_for_partnered():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="רווק"))
    demo, _ = appmod.build_demo(store, uid)
    assert not any(component(demo, label).visible for label in PARTNER_LABELS)
    assert not any(u["visible"] for u in appmod.make_monthly_defaults_handler(store, uid)()[2:])
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000))
    demo, _ = appmod.build_demo(store, uid)
    assert all(component(demo, label).visible for label in PARTNER_LABELS)
    assert all(u["visible"] for u in appmod.make_monthly_defaults_handler(store, uid)()[2:])


def test_married_with_partner_values_saves_own_partner_and_combined():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000,
                                             liquid_savings=100000))
    html = appmod.make_monthly_handler(store, uid)(20000, 2000, 800, "אחוז מהנטו", 10, 15000, 1500, 600)
    assert 'pc-total">₪3,500<' in html and "נטו: משותף" in html
    e = store.list_salary_events(uid)[0]
    assert (e["net"], e["partner_net"], e["household_net"]) == (20000, 15000, 35000)
    assert (e["pension_contributions"], e["partner_pension"], e["total_pension"]) == (2000, 1500, 3500)
    assert (e["study_fund_contributions"], e["partner_study_fund"], e["total_study_fund"]) == (800, 600, 1400)
    assert e["total_saved_this_month"] == 3500 + 3500 + 1400


def test_married_without_partner_values_uses_own_only():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000,
                                             liquid_savings=100000))
    appmod.make_monthly_handler(store, uid)(20000, 2000, 800, "אחוז מהנטו", 10, None, None, None)
    e = store.list_salary_events(uid)[0]
    assert (e["household_net"], e["total_pension"], e["total_study_fund"], e["set_aside"]) == (20000, 2000, 800, 2000)
    assert e["partner_net"] is None and e["partner_pension"] is None and e["percent_base"] == "נטו שלך"


# ---------- טבלת ההיסטוריה ----------
def test_history_table_shows_combined_amounts():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000,
                                             monthly_expenses=10000, liquid_savings=25000))  # יעד 3 חודשים (שכיר + בן/בת זוג מכניס/ה) = 30,000, חוסר 5,000
    appmod.make_monthly_handler(store, uid)(20000, 2000, 800, "סכום קבוע בשקלים", 7000, 15000, 1500, 600)
    _, history = appmod.make_refresh_handler(store, uid)()
    assert month_label(MONTHS[-1]) in history
    for header in ("נטו משותף", "פנסיה", "השתלמות", "הופקד", "מזה לקרן חירום"):
        assert f"<th>{header}</th>" in history
    row = history[history.index("<td>"):]
    assert "₪35,000" in row and "₪3,500" in row and "₪1,400" in row and "₪7,000" in row and "₪5,000" in row
    assert "₪20,000" not in row  # הנטו שלך לבד לא מוצג בטבלה


def test_deposit_above_combined_net_is_rejected_also_with_partner():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000))
    run = appmod.make_monthly_handler(store, uid)
    assert "גבוה מהנטו משותף" in run(20000, 0, 0, "סכום קבוע בשקלים", 35000.01, 15000, None, None)
    assert "גבוה מהנטו שלך" in run(20000, 0, 0, "סכום קבוע בשקלים", 20000.01, None, None, None)
    assert store.list_salary_events(uid) == []
    assert 'pc-total">₪35,000<' in run(20000, 0, 0, "סכום קבוע בשקלים", 35000, 15000, None, None)


def test_history_reads_old_records_without_combined_fields():
    from portfolio_copilot.ui import salary_history_html
    html = salary_history_html([{"period": "2026-01", "net": 9000.0, "set_aside": 1000.0}])
    assert "₪9,000" in html and "₪1,000" in html and "—" in html


# ---------- הדשבורד מתעדכן אחרי דיווח ----------
def test_dashboard_updates_after_monthly_report_and_profile_stays():
    store, uid = new_store()
    profile = complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000, liquid_savings=100000)
    store.save_profile(uid, profile)
    refresh = appmod.make_refresh_handler(store, uid)
    before = refresh()[0]
    assert "₪100,000" in before and "דיווח חודשי" not in before
    run = appmod.make_monthly_handler(store, uid)
    run(20000, 2000, 800, "סכום קבוע בשקלים", 3000, 15000, 1500, 600, period=MONTHS[-2])
    run(20000, 2000, 800, "סכום קבוע בשקלים", 3000, None, None, None)
    after = refresh()[0]
    assert "₪106,000" not in after and "כסף בהשקעה" in after and "₪6,000" in after  # הקרן מלאה: הכול הושקע
    assert "₪200,000 מהראיון + ₪5,500 מדיווחים חודשיים" in after  # פנסיה: 3,500 + 2,000
    assert "₪40,000 מהראיון + ₪2,200 מדיווחים חודשיים" in after   # השתלמות: 1,400 + 800
    assert store.load_profile(uid) == profile


# ---------- חודש אחד = דיווח אחד ----------
def test_second_report_for_the_month_replaces_and_does_not_count_twice():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(monthly_expenses=10000, liquid_savings=57000))  # חוסר 3,000
    run = appmod.make_monthly_handler(store, uid)
    assert "במקום הקודם" not in run(40000, 0, 0, "סכום קבוע בשקלים", 2000)
    html = run(30000, 0, 0, "סכום קבוע בשקלים", 2500)  # אותו חודש, הכנסה אחרת
    [event] = store.list_salary_events(uid)
    assert "במקום הקודם" in html and (event["net"], event["set_aside"]) == (30000, 2500)
    assert event["allocation"]["emergency_amount"] == 2500  # ולא 1,000: הדיווח שהוחלף לא נספר


def test_failed_correction_keeps_the_previous_report():
    store, uid = new_store()
    store.save_profile(uid, complete_profile())
    run = appmod.make_monthly_handler(store, uid)
    run(40000, 0, 0, "סכום קבוע בשקלים", 2000)
    run(40000, 0, 0, "סכום קבוע בשקלים", 50000)
    assert "אפשר לדווח" in run(40000, 0, 0, "סכום קבוע בשקלים", 2000, period="2099-01")
    assert [e["set_aside"] for e in store.list_salary_events(uid)] == [2000]


def test_month_choices_cross_the_year():
    choices = month_choices(date(2026, 12, 28))
    assert choices[:5] == ["2026-09", "2026-10", "2026-11", "2026-12", "2027-01"]
    assert len(choices) == 16 and choices[-1] == "2027-12"


# ---------- חודש הדיווח מול חודש התלוש ----------
TODAY = date(2026, 12, 31)


def upload_slip(monkeypatch, store, uid, period, today=TODAY):
    doc = {"doc_type": "payslip", "period": period, "data": {}, "warnings": [], "summary": {"net_to_bank": 17200.0}}
    monkeypatch.setattr(appmod, "read_payslip", lambda path: doc)
    return appmod.make_payslip_handler(store, uid)("slip.pdf", today=today)


def events(demo, component_id, name):
    return [d for d in demo.config["dependencies"] if (component_id, name) in [tuple(t) for t in d["targets"]]]


@pytest.mark.parametrize("period, known", [("2026-09", True), ("2026-12", True), ("2099-01", False),
                                           ("08/2024", False), (None, False)])
def test_payslip_month_is_remembered_and_unknown_month_is_reported(monkeypatch, period, known):
    store, uid = new_store()
    net, _, _, slip_month, status = upload_slip(monkeypatch, store, uid, period)
    assert net == 17200.0 and slip_month == (period if known else None)
    assert ("לא זוהה חודש" in status) is not known and "pc-banner-err" not in status


@pytest.mark.parametrize("today, period, accepted", [(TODAY, "2026-09", True), (TODAY, "2026-08", False),
                                                     (date(2027, 1, 1), "2026-09", False)])
def test_three_month_limit_follows_the_date(monkeypatch, today, period, accepted):
    store, uid = new_store()
    assert ("התלוש נקרא" in upload_slip(monkeypatch, store, uid, period, today)[-1]) is accepted


def test_payslip_upload_does_not_touch_the_report_month():
    store, uid = new_store()
    demo, _ = appmod.build_demo(store, uid)
    period_id = component(demo, "חודש הדיווח")._id
    for label in ("צרף תלוש שלך (PDF, לא חובה)", "צרף תלוש של בן/בת הזוג (PDF, לא חובה)"):
        [step] = events(demo, component(demo, label)._id, "upload")
        after = [d for d in demo.config["dependencies"] if d.get("trigger_after") == step["id"]]
        assert after and all(period_id not in d["outputs"] for d in [step, *after])
        assert any(period_id in d["inputs"] for d in after)  # ההודעה על הפער מחושבת מול החודש שנבחר


@pytest.mark.parametrize("report, own, partner, own_gap, partner_gap, pair", [
    ("2026-12", "2026-09", None, True, False, False),
    ("2026-12", "2026-12", None, False, False, False),
    ("2026-09", "2026-09", None, False, False, False),        # המשתמש שינה את חודש הדיווח: ההודעה נעלמת
    ("2026-12", "2026-09", "2026-10", True, True, True),
    ("2026-12", "2026-10", "2026-10", True, True, False),
    ("2026-12", None, "2026-12", False, False, False),        # חודש התלוש שלך לא זוהה
])
def test_messages_about_payslip_months(report, own, partner, own_gap, partner_gap, pair):
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000))
    mine, theirs = appmod.make_slip_months_handler(store, uid)(report, own, partner)
    assert ("משמשים כהערכה" in mine, "משמשים כהערכה" in theirs) == (own_gap, partner_gap)
    assert ("מומלץ תלושים מאותו חודש" in theirs, "pc-banner-warn" in theirs) == (pair, pair)
    assert "pc-banner-err" not in mine + theirs


def test_payslip_month_messages_name_the_months():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=15000))
    notes = appmod.make_slip_months_handler(store, uid)
    mine, theirs = notes("2026-12", "2026-09", "2026-10")
    assert ("התלוש הוא מספטמבר 2026. הדיווח הוא לדצמבר 2026. נתוני התלוש משמשים כהערכה לחודש הזה. "
            "אפשר לשנות את חודש הדיווח.") in mine
    assert "התלוש שלך מספטמבר 2026 והתלוש של בן/בת הזוג מאוקטובר 2026. מומלץ תלושים מאותו חודש." in theirs
    store.save_profile(uid, complete_profile(marital_status="גרוש"))
    assert notes("2026-12", "2026-09", "2026-10")[1] == ""  # שדות בן/בת הזוג כבר לא מוצגים


@pytest.mark.parametrize("selected, last_default, today, value", [
    (None, None, TODAY, "2026-12"),                         # טעינת עמוד
    ("2026-12", "2026-12", TODAY, "2026-12"),
    ("2026-12", "2026-12", date(2027, 1, 1), "2027-01"),    # העמוד נשאר פתוח והחודש התחלף
    ("2026-11", "2026-12", TODAY, "2026-11"),               # בחירה של המשתמש נשארת
    ("2026-09", "2026-12", date(2027, 1, 1), "2027-01"),    # הבחירה כבר מחוץ לרשימה
])
def test_report_month_follows_the_date_but_keeps_a_manual_choice(selected, last_default, today, value):
    update, default = appmod.refresh_period(selected, last_default, today)
    assert update["value"] == value and update["choices"] == appmod.month_options(today)
    assert default == f"{today:%Y-%m}"


def test_month_options_change_with_the_date():
    december, january = appmod.month_options(TODAY), appmod.month_options(date(2027, 1, 1))
    assert december[0] == ("ספטמבר 2026", "2026-09") and january[0] == ("אוקטובר 2026", "2026-10")
    assert december[-1][1] == "2027-12" and january[-1][1] == "2028-01"


def test_report_month_is_refreshed_on_page_load_and_on_tab_select():
    store, uid = new_store()
    demo, _ = appmod.build_demo(store, uid)
    period_id = component(demo, "חודש הדיווח")._id
    tab = next(b for b in demo.blocks.values() if type(b).__name__ == "Tab" and b.label == "ניהול חודשי")
    assert any(period_id in d["outputs"] for d in events(demo, tab._id, "select"))
    assert any(period_id in d["outputs"] for d in demo.config["dependencies"]
               if any(t[1] == "load" for t in d["targets"]))


@pytest.mark.parametrize("message", [appmod.PAYSLIP_OK, appmod.PARTNER_PAYSLIP_OK])
def test_old_payslip_is_not_filled_or_saved(monkeypatch, message):
    store, uid = new_store()
    doc = {"doc_type": "payslip", "period": "2024-08", "data": {}, "warnings": [], "summary": {"net_to_bank": 1.0}}
    monkeypatch.setattr(appmod, "read_payslip", lambda path: doc)
    *fields, status = appmod.make_payslip_handler(store, uid, message)("slip.pdf")
    assert "זה תלוש מאוגוסט 2024. העלה תלוש מ-3 החודשים האחרונים." in status and "התלוש נקרא" not in status
    assert fields == [appmod.NOCHANGE()] * 4 or all("value" not in f for f in fields)
    assert store.conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    assert "אפשר לדווח" in appmod.make_monthly_handler(store, uid)(
        13000, 0, 0, "סכום קבוע בשקלים", 1000, period="2024-08")


# ---------- דיווח על חודש שעוד לא הגיע ----------
def test_planned_month_joins_the_money_only_when_it_arrives(monkeypatch):
    from portfolio_copilot import db
    store, uid, run = family_after_two_reports()  # 18,000 + 1,500 + 1,500
    html = run(13000, 1000, 0, "סכום קבוע בשקלים", 1500, period=NEXT)
    assert f"מתוכנן: הסכומים ייכנסו למצב שלך כשיגיע {month_label(NEXT)}" in html
    assert appmod.current_profile(store, uid).liquid_savings == 21000
    picture, history = appmod.make_refresh_handler(store, uid)()
    assert "₪21,000" in picture and history.count("מתוכנן") == 2  # ברשימה ובטבלה
    p = save_form(store, uid)  # שמירת הטופס לא "בולעת" את הדיווח העתידי
    assert (p.liquid_savings, p.pension_balance) == (21000, 142000)
    monkeypatch.setattr(db, "current_month", lambda: NEXT)
    assert store.list_new_reports(uid)[0]["period"] == NEXT and len(store.list_new_reports(uid)) == 1
    assert appmod.current_profile(store, uid).liquid_savings == 22500


def test_planning_a_later_month_counts_what_was_planned_before_it():
    store, uid, run = family_after_two_reports()
    run(13000, 1000, 0, "סכום קבוע בשקלים", 1500, period=NEXT)
    assert "חסרים ₪42,000 בקרן החירום" in run(13000, 1000, 0, "סכום קבוע בשקלים", 1500, period=AFTER_NEXT)
    assert shortfall_after(store, uid, run) == "₪43,500"  # החודש הנוכחי לא סופר את מה שמתוכנן אחריו


# ---------- השמירה האחרונה בפרופיל קובעת ----------
def save_form(store, uid, **typed):
    """שמירת הטופס כמו שהוא מוצג עכשיו, עם מה שהמשתמש שינה בו."""
    shown = {f: u["value"] for f, u in zip(appmod.FORM_FIELDS, appmod.make_form_refresh_handler(store, uid)())}
    status, *_ = appmod.make_save_handler(store, uid)("", None, None, None, [], *[{**shown, **typed}[f] for f in appmod.FORM_FIELDS], "")
    assert "הטופס נשמר" in status
    return store.load_profile(uid)


def family_after_two_reports():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=11000, children_count=2,
                                             monthly_expenses=21500, liquid_savings=18000, pension_balance=140000))
    run = appmod.make_monthly_handler(store, uid)
    for month in MONTHS[-3:-1]:
        run(13000, 1000, 0, "סכום קבוע בשקלים", 1500, period=month)
    return store, uid, run


def shortfall_after(store, uid, run):
    html = run(13000, 1000, 0, "סכום קבוע בשקלים", 1500)
    return next(s for s in ("₪43,500", "₪40,500", "₪46,500") if f"חסרים {s} בקרן החירום" in html)


def test_updating_savings_in_the_form_replaces_instead_of_adding():
    store, uid, run = family_after_two_reports()
    assert save_form(store, uid, liquid_savings="21,000").liquid_savings == 21000
    assert "₪21,000" in appmod.make_refresh_handler(store, uid)()[0]
    assert shortfall_after(store, uid, run) == "₪43,500"  # 64,500 פחות 21,000. קודם נספר פעמיים: 40,500


def test_saving_the_form_for_another_field_keeps_the_deposits():
    store, uid, run = family_after_two_reports()
    p = save_form(store, uid, children_count="3")
    assert (p.children_count, p.liquid_savings, p.pension_balance) == (3, 21000, 142000)
    assert save_form(store, uid) == p  # שמירה חוזרת לא מוסיפה שוב
    assert shortfall_after(store, uid, run) == "₪43,500"


def test_without_a_profile_update_reports_keep_adding():
    store, uid, run = family_after_two_reports()
    assert store.load_profile(uid).liquid_savings == 18000
    assert shortfall_after(store, uid, run) == "₪43,500"


def test_correcting_a_report_already_in_the_profile_does_not_add_it_again():
    store, uid, run = family_after_two_reports()
    save_form(store, uid)
    run(13000, 1000, 0, "סכום קבוע בשקלים", 1600, period=MONTHS[-2])
    assert appmod.current_profile(store, uid).liquid_savings == 21000


def test_chat_update_of_savings_replaces_and_keeps_the_other_deposits(monkeypatch):
    import json
    from test_agent_flow import Call, FakeClient, Msg
    from portfolio_copilot import agent
    store, uid, run = family_after_two_reports()

    def say(args):
        monkeypatch.setattr(agent, "client", FakeClient([
            Msg(tool_calls=[Call("c", "update_profile", json.dumps(args))]), Msg(content="עודכן")]))
        return agent.chat_step([{"role": "user", "content": "עדכון"}], store.load_profile(uid), store, uid)[1]

    assert say({"monthly_expenses": 21500}).liquid_savings == 18000 and len(store.list_new_reports(uid)) == 2
    p = say({"liquid_savings": 21000})
    assert (p.liquid_savings, p.pension_balance) == (21000, 142000) and store.load_profile(uid) == p
    assert shortfall_after(store, uid, run) == "₪43,500"


def test_proposal_says_it_uses_the_form_and_the_reports():
    store, uid = new_store()
    store.save_profile(uid, complete_profile())
    assert "לפי הטופס והדיווחים החודשיים" in appmod.make_proposal_handler(store, uid)()


def test_proposal_counts_reports_since_the_form_was_saved():
    from portfolio_copilot.agent_tools import run_tool
    store, uid, run = family_after_two_reports()

    def shortfalls():
        """החוסר בקרן בכל מקום שמציג אותו: תמונת המצב, ההצעה, ההצעה המותאמת והסוכן."""
        agent_says = run_tool("get_proposal", {}, store, uid, store.load_profile(uid))["safety"]["shortfall"]
        view = appmod._adjustment_view(store, uid, None)
        return {appmod.current_safety(store, uid).shortfall, view.base.safety.shortfall, agent_says}

    assert shortfalls() == {43500} and "₪43,500" in appmod.make_proposal_handler(store, uid)()
    save_form(store, uid)  # הדיווחים נכנסים לפרופיל, ולא נספרים שוב
    assert shortfalls() == {43500} and "₪43,500" in appmod.make_proposal_handler(store, uid)()


def test_invested_money_is_not_offered_again_as_surplus():
    from portfolio_copilot.agent_tools import run_tool
    store, uid = new_store()
    store.save_profile(uid, complete_profile(monthly_expenses=10000, liquid_savings=59000))  # חסרים 1,000 בקרן
    run = appmod.make_monthly_handler(store, uid)
    for month in MONTHS[-3:-1]:
        run(30000, 0, 0, "סכום קבוע בשקלים", 1500, period=month)
    run(30000, 0, 0, "סכום קבוע בשקלים", 1500, period=NEXT)  # מתוכנן: לא נספר

    def state():
        assets = {r["key"]: r["value"] for s in appmod.current_situation(store, uid)["sections"] for r in s["rows"]}
        proposal = run_tool("get_proposal", {}, store, uid, store.load_profile(uid))
        return assets["liquid_savings"], assets["invested"], proposal["capital"]["liquid_surplus"]

    assert state() == (60000, 2000, 0)
    save_form(store, uid)  # נשאר בשורה שלו גם אחרי שהדיווחים נכנסו לפרופיל
    assert store.load_profile(uid).liquid_savings == 60000 and state() == (60000, 2000, 0)


def test_planned_month_does_not_change_the_proposal():
    store, uid, run = family_after_two_reports()
    before = appmod.make_proposal_handler(store, uid)()
    run(13000, 1000, 0, "סכום קבוע בשקלים", 1500, period=month_choices()[-1])
    assert appmod.make_proposal_handler(store, uid)() == before


def test_report_button_refreshes_dashboard():
    store, uid = new_store()
    demo, _ = appmod.build_demo(store, uid)
    by_id = {b._id: b for b in demo.blocks.values()}
    button = next(b for b in demo.blocks.values() if getattr(b, "value", None) == "חשב חלוקה")
    chain = [d for d in demo.config["dependencies"] if any(t[0] == button._id for t in d.get("targets", []))]
    assert chain, "הכפתור לא מחובר"
    refresh_steps = [d for d in demo.config["dependencies"]
                     if d.get("trigger_after") == demo.config["dependencies"].index(chain[0])]
    labels = {by_id[o].__class__.__name__ for d in refresh_steps for o in d["outputs"]}
    assert refresh_steps and labels == {"HTML"}


@pytest.mark.parametrize("message", [appmod.PAYSLIP_OK, appmod.PARTNER_PAYSLIP_OK])
def test_payslip_warnings_are_shown_under_the_reading_result(monkeypatch, message):
    store, uid = new_store()
    warnings = ["ברוטו פחות ניכויי חובה לא שווה לנטו", "חודש התלוש לא בפורמט YYYY-MM"]
    doc = {"doc_type": "payslip", "period": MONTHS[-2], "data": {}, "warnings": warnings,
           "summary": {"net_to_bank": 17200.0, "pension_monthly_total": 2100.0, "study_fund_monthly_total": 900.0}}
    monkeypatch.setattr(appmod, "read_payslip", lambda path: doc)
    net, *_, status = appmod.make_payslip_handler(store, uid, message)("slip.pdf")
    assert net == 17200.0  # השדות עדיין מתמלאים, והמשתמש מחליט אם לתקן
    assert status.index("נקרא") < status.index("בדיקת החשבון בתלוש מצאה פערים")
    assert all(w in status for w in warnings) and "pc-banner-warn" in status


def test_payslip_without_warnings_shows_no_warning_box(monkeypatch):
    store, uid = new_store()
    doc = {"doc_type": "payslip", "period": MONTHS[-2], "data": {}, "warnings": [],
           "summary": {"net_to_bank": 1.0, "pension_monthly_total": None, "study_fund_monthly_total": None}}
    monkeypatch.setattr(appmod, "read_payslip", lambda path: doc)
    *_, status = appmod.make_payslip_handler(store, uid)("slip.pdf")
    assert "pc-banner-warn" not in status and "התלוש נקרא" in status


def test_payslip_warnings_are_escaped():
    from portfolio_copilot.ui import payslip_status_html

    html = payslip_status_html(appmod.PAYSLIP_OK, ["<b>x</b>"])
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html


def test_report_leaves_out_zero_amounts():
    store, uid = new_store()
    store.save_profile(uid, complete_profile(marital_status="נשוי", spouse_monthly_net_income=0, liquid_savings=100000))
    html = appmod.make_monthly_handler(store, uid)(20000, 0, 0, "אחוז מהנטו", 10, 0, 0, 0)
    assert "₪0<" not in html and "הפקדה לפנסיה" not in html and "₪20,000" in html and "pc-deposit" in html
