"""עריכה ומחיקה של דיווחים חודשיים: תוצאה כמו לדווח נכון מההתחלה, בלי כפילות ובלי ספירה כפולה."""
import json

import pytest

pytest.importorskip("gradio")

from test_flow_interview import complete_profile, new_store
from test_flow_monthly import MONTHS, NEXT
from test_wiring import built_demo, button, clicks, component, run

from portfolio_copilot import app as appmod
from portfolio_copilot.agent_tools import tool_specs
from portfolio_copilot.monthly import month_choices, report_inputs
from portfolio_copilot.ui import salary_history_html

A, B, C = MONTHS[-3], MONTHS[-2], MONTHS[-1]
OLD = MONTHS[0]  # לפני החודשים שאפשר לדווח עליהם
FIXED, PERCENT = "סכום קבוע בשקלים", "אחוז מהנטו"
CREATED = "x"


def user(liquid=80000):
    """יעד קרן החירום 90,000, ולכן חסרים 10,000 והדיווח הראשון קובע כמה נשאר לשני."""
    store, uid = new_store()
    store.save_profile(uid, complete_profile(liquid_savings=liquid))
    return store, uid


def report(store, uid, period, amount, editing=None, mode=FIXED, pension=1000):
    html = appmod.make_monthly_handler(store, uid)(40000, pension, 500, mode, amount, period=period, editing=editing)
    assert "pc-banner-err" not in html, html
    return html


def state(store, uid):
    """כל מה שהמשתמש רואה: הדיווחים (בלי התגית "נערך"), היתרות, תמונת המצב וההצעה."""
    events = [{k: v for k, v in e.items() if k != "edited"} for e in store.list_salary_events(uid, -1)]
    picture, _ = appmod.make_refresh_handler(store, uid)()
    return events, appmod.current_profile(store, uid), picture, appmod.make_proposal_handler(store, uid)()


def old_report(store, uid, period=OLD, **changes):
    """דיווח ישן מגרסה קודמת: בלי amount_mode, amount_value ו-edited."""
    report(store, uid, C, 3000)
    event = {**store.list_salary_events(uid)[0], "period": period, **changes}
    for key in ("amount_mode", "amount_value", "edited"):
        del event[key]
    store.rewrite_reports(uid, [], deleted=C)
    store.add_salary_event(uid, event)
    return event


# ---------- כמו לדווח נכון מההתחלה ----------
@pytest.mark.parametrize("wrong, right", [(8000, 2000), (2000, 8000), (12000, 3000), (3000, 15000)])
def test_edit_first_month_equals_reporting_it_right_from_the_start(wrong, right):
    edited, clean = user(), user()
    report(*edited, A, wrong), report(*edited, B, 5000), report(*edited, C, 6000)
    report(*edited, A, right, editing=A)
    report(*clean, A, right), report(*clean, B, 5000), report(*clean, C, 6000)
    assert state(*edited) == state(*clean)


def test_later_month_is_recalculated_and_said():
    store, uid = user()
    report(store, uid, A, 8000), report(store, uid, B, 5000)
    assert store.list_salary_events(uid)[0]["allocation"]["emergency_amount"] == 2000
    html = report(store, uid, A, 1000, editing=A)
    assert store.list_salary_events(uid)[0]["allocation"]["emergency_amount"] == 5000
    assert "גם החלוקה של" in html and appmod.month_label(B) in html


def test_entry_order_and_not_month_order_decides():
    edited, clean = user(), user()
    report(*edited, B, 8000), report(*edited, A, 5000)
    report(*edited, B, 1000, editing=B)
    report(*clean, B, 1000), report(*clean, A, 5000)
    assert state(*edited) == state(*clean)


@pytest.mark.parametrize("gone", [A, B])
def test_delete_equals_never_reported(gone):
    deleted, clean = user(), user()
    report(*deleted, A, 8000), report(*deleted, B, 5000)
    message, box = appmod.make_delete_handler(*deleted)(gone)
    report(*clean, {A: B, B: A}[gone], {A: 5000, B: 8000}[gone])
    assert "נמחק" in message and box["visible"] is False and state(*deleted) == state(*clean)


def test_delete_the_only_report_returns_to_the_start():
    store, uid = user()
    before = state(store, uid)
    report(store, uid, C, 5000)
    appmod.make_delete_handler(store, uid)(C)
    assert state(store, uid) == before
    assert "אין דיווח שמור" in appmod.make_delete_handler(store, uid)(C)[0]


def test_planned_month_can_be_edited_and_stays_planned():
    store, uid = user()
    before = appmod.current_profile(store, uid)
    report(store, uid, NEXT, 5000), report(store, uid, NEXT, 4000, editing=NEXT)
    assert appmod.current_profile(store, uid) == before and store.list_salary_events(uid)[0]["set_aside"] == 4000


# ---------- בלי כפילות ----------
@pytest.mark.parametrize("editing", [None, A])
def test_one_row_per_month_marked_as_edited(editing):
    store, uid = user()
    report(store, uid, A, 8000), report(store, uid, B, 1000)
    report(store, uid, A, 2000, editing=editing)  # גם דיווח רגיל נוסף על אותו חודש הוא תיקון
    events = store.list_salary_events(uid)
    assert [(e["period"], e["set_aside"], e["edited"]) for e in events] == [(B, 1000, False), (A, 2000, True)]
    assert store.conn.execute("SELECT COUNT(*) FROM salary_events").fetchone()[0] == 2
    assert salary_history_html(events).count("נערך") == 1


def test_old_database_with_two_rows_for_a_month_ends_with_one():
    store, uid = user()
    report(store, uid, A, 8000)
    event = store.list_salary_events(uid)[0]
    store.conn.execute("INSERT INTO salary_events (user_id, period, net, data_json, created_at) VALUES (?,?,?,?,?)",
                       (uid, A, 1, json.dumps({**event, "set_aside": 7000}), CREATED))
    report(store, uid, A, 2000, editing=A)
    assert store.conn.execute("SELECT COUNT(*) FROM salary_events").fetchone()[0] == 1


def test_month_that_was_saved_in_the_form_is_never_counted_twice():
    """אחרי שמירת הטופס הדיווח כבר כלול בכסף הנזיל. תיקון או מחיקה שלו לא משנים את היתרות."""
    store, uid = user()
    report(store, uid, A, 8000)
    store.save_profile(uid, appmod.current_profile(store, uid))
    store.mark_reports_in_profile(uid)
    saved = appmod.current_profile(store, uid)
    html = report(store, uid, A, 9000, editing=A)
    assert appmod.current_profile(store, uid) == saved and "כבר כלול בסכומים ששמרת בהיכרות" in html
    allocation = store.list_salary_events(uid)[0]["allocation"]
    assert allocation["emergency_amount"] == 8000 and sum(x["amount"] for x in allocation["lines"]) == 1000
    message, _ = appmod.make_delete_handler(store, uid)(A)
    assert appmod.current_profile(store, uid) == saved and "כבר כלול" in message
    report(store, uid, A, 8000)  # גם דיווח מחדש על אותו חודש לא מתווסף ליתרות
    assert appmod.current_profile(store, uid) == saved


def test_other_user_is_not_touched():
    store, uid = user()
    other = store.get_or_create_user("other")
    store.save_profile(other, complete_profile(liquid_savings=80000))
    report(store, other, A, 8000), report(store, other, B, 5000)
    before = state(store, other)
    report(store, uid, A, 3000), report(store, uid, A, 1000, editing=A)
    appmod.make_delete_handler(store, uid)(A)
    assert "אין דיווח שמור" in appmod.make_delete_handler(store, uid)(B)[0]
    assert state(store, other) == before


# ---------- חודש ישן ----------
def test_old_month_new_report_is_blocked_and_edit_is_allowed():
    store, uid = user()
    assert OLD not in month_choices()
    blocked = appmod.make_monthly_handler(store, uid)(40000, 0, 0, FIXED, 1000, period=OLD)
    assert "pc-banner-err" in blocked and store.list_salary_events(uid) == []
    no_report = appmod.make_monthly_handler(store, uid)(40000, 0, 0, FIXED, 1000, period=OLD, editing=OLD)
    assert "אין דיווח שמור" in no_report and store.list_salary_events(uid) == []
    old_report(store, uid)
    assert "pc-banner-err" in appmod.make_monthly_handler(store, uid)(40000, 0, 0, FIXED, 1000, period=OLD)
    report(store, uid, C, 2500, editing=OLD)  # החודש בתיבה לא קובע, רק החודש שנערך
    assert [(e["period"], e["set_aside"]) for e in store.list_salary_events(uid)] == [(OLD, 2500)]


def test_report_from_an_older_version_opens_with_its_amount():
    store, uid = user()
    event = old_report(store, uid)
    assert (report_inputs(event)["mode"], report_inputs(event)["value"]) == ("fixed", 3000)


def test_same_validation_as_a_new_report():
    store, uid = user()
    report(store, uid, A, 3000)
    before = state(store, uid)
    handler = appmod.make_monthly_handler(store, uid)
    for net, mode, value, message in ((None, FIXED, 100, "כמה נכנס נטו"), (1000, FIXED, 5000, "גבוה מהנטו"),
                                      (1000, PERCENT, 120, "100%"), (1000, FIXED, None, "כמה להשקיע")):
        assert message in handler(net, 0, 0, mode, value, period=A, editing=A)
    assert state(store, uid) == before


# ---------- הטופס ----------
def test_edit_form_opens_with_what_was_reported_and_closes_only_after_success():
    store, uid = user()
    report(store, uid, A, 10, mode=PERCENT)
    start, end = appmod.make_edit_handlers(store, uid)
    views = start(A)
    assert len(views) == len(end(A)) == appmod.FORM_VIEW_COUNT and views[0] == A
    assert views[5:9] == (40000, 1000, 500, PERCENT) and views[9]["value"] == 10
    assert views[2]["visible"] is False and views[3]["visible"] is True  # בחירת החודש מוסתרת, הביטול מוצג
    assert end(A, "<div class=\"pc-banner pc-banner-err\">")[0] == appmod.NOCHANGE()
    closed = end(A, "<div>")
    assert closed[0] is None and closed[5] is None and closed[2]["visible"] is True
    assert start(B)[0] == start(None)[0] == appmod.NOCHANGE()
    assert appmod.make_monthly_defaults_handler(store, uid)(A)[1] == appmod.NOCHANGE()  # מעבר בין לשוניות לא דורס עריכה


def test_partner_amounts_of_an_old_report_survive_a_status_change():
    store, uid = user()
    store.save_profile(uid, complete_profile(liquid_savings=80000, marital_status="נשוי", spouse_monthly_net_income=9000))
    run_report = appmod.make_monthly_handler(store, uid)
    run_report(10000, 0, 0, PERCENT, 10, 9000, 300, 0, period=A)
    store.save_profile(uid, complete_profile(liquid_savings=80000))
    views = appmod.make_edit_handlers(store, uid)[0](A)
    assert views[10]["value"] == 9000 and views[10]["visible"] is True
    run_report(10000, 0, 0, PERCENT, 20, 9000, 300, 0, period=A, editing=A)
    assert store.list_salary_events(uid)[0]["set_aside"] == 3800
    run_report(10000, 0, 0, PERCENT, 20, 9000, 300, 0, period=A)  # דיווח רגיל: שדות מוסתרים לא נספרים
    assert store.list_salary_events(uid)[0]["set_aside"] == 2000


def test_old_slip_is_accepted_only_for_the_month_being_edited(monkeypatch):
    store, uid = user()
    doc = {"doc_type": "payslip", "period": OLD, "data": {}, "warnings": [], "summary": {"net_to_bank": 1}}
    monkeypatch.setattr(appmod, "read_payslip", lambda path: doc)
    upload = appmod.make_payslip_handler(store, uid)
    assert upload("s.pdf")[4].startswith('<div class="pc-banner pc-banner-err') and upload("s.pdf", OLD)[3] == OLD


def test_wiring_slip_cannot_change_the_edited_month_and_agent_cannot_write():
    demo, *_ = built_demo()
    period, editing = component(demo, "חודש הדיווח"), None
    save = clicks(demo, button(demo, "חשב חלוקה"))[0]
    editing = save["inputs"][-1]
    for step in demo.config["dependencies"]:
        if demo.fns[step["id"]].fn and demo.fns[step["id"]].fn.__name__ == "upload":
            assert editing in step["inputs"] and not {editing, period._id} & set(step["outputs"])
    delete_yes = clicks(demo, button(demo, "כן, מחק את הדיווח"))
    assert len(delete_yes) == 1 and demo.fns[delete_yes[0]["id"]].fn.__name__ == "delete"
    assert not any("report" in t["function"]["name"] or "delete" in t["function"]["name"] for t in tool_specs())


def test_shown_proposal_is_updated_and_hidden_one_stays_hidden():
    store, uid = user()
    update = appmod.make_shown_proposal_handler(store, uid)
    shown = appmod.make_proposal_handler(store, uid)()
    report(store, uid, C, 5000)
    assert update("", None) == (appmod.NOCHANGE(),) * 2
    assert update(shown, None)[0] == appmod.make_proposal_handler(store, uid)() != shown
