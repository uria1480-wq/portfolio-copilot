"""זרימת ההתאמות דרך ה-handlers של הממשק: ראיון -> הצעה -> התאמה -> אישור -> דוח חודשי,
וגם דחייה, כשל של ה-LLM והדגל כבוי. ה-LLM מזויף."""
import json
import os

import pytest

pytest.importorskip("gradio")
os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("OPENAI_BASE_URL", "http://localhost")

from test_agent_flow import Call, FakeClient, Msg
from test_flow_interview import complete_profile, new_store, say
from test_suggest_adjustments import FakeLLM

from portfolio_copilot import agent
from portfolio_copilot import app as appmod
from portfolio_copilot.adjustments import APPROVED_KEY, ProposalAdjustments, approve
from portfolio_copilot.agent_tools import LIFE_NOTE_QUESTION, run_tool
from portfolio_copilot.ui import NO_ADJUSTMENT_TEXT

# שכיר רווק: קרן חירום 6 חודשים = ₪90,000, ויש בדיוק ₪90,000 נזיל. מניות 55% (מאוזן, אופק 10)
PROFILE = dict(liquid_savings=90000, employment_status="עצמאי/ת")
ANSWER = json.dumps({"equity_shift_pct": -10, "emergency_months_extra": 3, "priority_action": "emergency_first",
                     "factors": ["self_employed", "near_term_goal"],
                     "reasons": ["עצמאי/ת: הכנסה משתנה", "חתונה בעוד שנה"]}, ensure_ascii=False)


def ready_store(**extra):
    store, uid = new_store()
    store.save_profile(uid, complete_profile(**{**PROFILE, **extra}))
    return store, uid


def monthly(store, uid, amount=10000):
    """דיווח חודשי בסכום קבוע. מחזיר את הרשומה שנשמרה בהיסטוריה."""
    appmod.make_monthly_handler(store, uid)(40000, 0, 0, appmod.FIXED_MODE, amount)
    return store.list_salary_events(uid)[0]["allocation"]


def suggest(monkeypatch, store, uid, content=ANSWER):
    fake = FakeLLM(content)
    monkeypatch.setattr(agent, "client", fake)
    html, pending = appmod.make_adjustments_handler(store, uid)()
    return html, pending, fake


def test_full_journey_interview_to_monthly_report(monkeypatch):
    store, uid = new_store()
    chat = appmod.make_chat_handler(store, uid)
    history = []
    start = complete_profile(**PROFILE).model_copy(update={"risk_confirmed": False})
    store.save_profile(uid, start)

    # 1. ראיון: אישור רמת הסיכון משלים את הפרופיל, והכלי מחזיר את השאלה האופציונלית
    out, fake = say(monkeypatch, chat, "כן, מאשר", history, start, ("update_profile", {"risk_confirmed": True}),
                    reply=LIFE_NOTE_QUESTION)
    _, history, profile, *_ = out
    tool_result = json.loads(fake.calls[1]["messages"][-1]["content"])
    assert tool_result["complete"] and tool_result["optional_question"] == LIFE_NOTE_QUESTION
    out, _ = say(monkeypatch, chat, "כן, אני מתחתן בעוד שנה", history, profile,
                 ("add_life_note", {"text": "מתחתן בעוד שנה"}))
    _, history, profile, *_ = out
    assert store.load_profile(uid).life_notes == ["מתחתן בעוד שנה"]
    saved_profile = store.load_profile(uid)

    # 2. הצעה בסיסית (קוד בלבד) ואז התאמה מוצעת לצידה, עם הפתקים בבלוק הנתונים
    base_html = appmod.make_proposal_handler(store, uid)()
    assert "55%" in base_html
    html, pending, fake = suggest(monkeypatch, store, uid)
    assert "מתחתן בעוד שנה" in fake.calls[0]["messages"][1]["content"]
    assert pending.factors == ["self_employed", "near_term_goal"]
    assert "כלי AI הציע התאמה אישית" in html and "ממתינה לאישור" in html and "וההכנסה יכולה להשתנות" in html and "עצמאי/ת" in html
    assert "45%" in html and "9 חודשים" in html and "חתונה בעוד שנה" in html
    assert store.get_state(uid, APPROVED_KEY) is None  # עדיין לא בתוקף

    # 3. בלי אישור: הדוח החודשי כמו היום (הקרן מלאה)
    assert monthly(store, uid)["emergency_amount"] == 0

    # 4. אישור: נשמר עם הסיבות, הפרופיל לא משתנה, והדוח החודשי משתמש בהצעה המותאמת
    html, pending = appmod.make_approve_handler(store, uid)(pending)
    assert pending is None and "אישרת" in html and "בתוקף" in html
    record = store.get_state(uid, APPROVED_KEY)
    assert record["adjustments"]["reasons"] == ["עצמאי/ת: הכנסה משתנה", "חתונה בעוד שנה"]
    assert store.load_profile(uid) == saved_profile
    allocation = monthly(store, uid)
    assert allocation["emergency_amount"] == 10000  # 9 חודשים = ₪135,000, חסרים ₪45,000
    assert any("לפי ההתאמה שאישרת" in r for r in allocation["reasons"])

    # 5. הסוכן מסביר דרך get_proposal: ההצעה שבתוקף והמספרים של לפני, מהקוד
    result = run_tool("get_proposal", {}, store, uid, store.load_profile(uid))
    assert result["capital"]["equity_percent"] == 45 and result["adjustment"]["base"]["equity_percent"] == 55
    assert result["safety"]["emergency_target_months"] == 9 and result["adjustment"]["approved"]
    monthly_tool = run_tool("get_monthly_allocation", {"amount": 5000}, store, uid, store.load_profile(uid))
    assert monthly_tool["emergency_amount"] == 5000


def test_reject_keeps_base_and_clears_approval(monkeypatch):
    store, uid = ready_store()
    baseline = run_tool("get_proposal", {}, store, uid, store.load_profile(uid))
    _, pending, _ = suggest(monkeypatch, store, uid)
    approve(store, uid, pending)  # גם התאמה שכבר אושרה נמחקת בדחייה
    html, pending = appmod.make_reject_handler(store, uid)(pending)
    assert pending is None and "ההצעה הבסיסית בתוקף" in html
    assert store.get_state(uid, APPROVED_KEY) is None
    assert run_tool("get_proposal", {}, store, uid, store.load_profile(uid)) == baseline
    assert monthly(store, uid)["emergency_amount"] == 0


def test_approve_without_pending_does_nothing():
    store, uid = ready_store()
    html, pending = appmod.make_approve_handler(store, uid)(None)
    assert pending is None and "אין התאמה שממתינה" in html and store.get_state(uid, APPROVED_KEY) is None


@pytest.mark.parametrize("content", [RuntimeError("Error code: 429"), "not json", '{"factors": ["astrology"]}',
                                     json.dumps({"equity_shift_pct": 0, "emergency_months_extra": 0,
                                                 "priority_action": "default", "factors": ["none"], "reasons": []})])
def test_llm_failure_or_no_factor_falls_back_to_base(monkeypatch, content):
    store, uid = ready_store()
    baseline = monthly(store, uid)
    html, pending, fake = suggest(monkeypatch, store, uid, content)
    assert pending is None and NO_ADJUSTMENT_TEXT in html and "AI" not in html and len(fake.calls) == 1
    assert "מותאם לך" not in html and "על מה ההצעה מבוססת" in html
    assert appmod.make_proposal_handler(store, uid)() == appmod.proposal_html(
        appmod.build_proposal(appmod.current_profile(store, uid)))
    assert monthly(store, uid)["emergency_amount"] == baseline["emergency_amount"]


def test_adjustment_buttons_follow_what_can_be_decided():
    store, uid = ready_store()
    show = lambda pending: tuple(u["visible"] for u in appmod.make_adjustment_buttons_handler(store, uid)(pending))
    pending = ProposalAdjustments.model_validate_json(ANSWER)
    assert show(None) == (False, False) and show(pending) == (True, True)
    appmod.make_approve_handler(store, uid)(pending)
    assert show(None) == (True, False)  # אושרה: נשאר רק הכפתור שמחזיר לבסיסית
    appmod.make_reject_handler(store, uid)(None)
    assert show(None) == (False, False)


def test_flag_off_behaves_like_today(monkeypatch):
    store, uid = ready_store()
    approve(store, uid, ProposalAdjustments.model_validate_json(ANSWER))  # נשמרה כשהדגל היה דלוק
    monkeypatch.setenv("ADJUSTMENTS_ENABLED", "false")
    html, pending, fake = suggest(monkeypatch, store, uid)
    assert NO_ADJUSTMENT_TEXT in html and "AI" not in html and pending is None and fake.calls == []  # בלי קריאה ל-LLM
    result = run_tool("get_proposal", {}, store, uid, store.load_profile(uid))
    assert "adjustment" not in result and result["capital"]["equity_percent"] == 55
    assert monthly(store, uid)["emergency_amount"] == 0
    html, _ = appmod.make_approve_handler(store, uid)(ProposalAdjustments.model_validate_json(ANSWER))
    assert "אין התאמה שממתינה" in html


def test_flag_off_hides_adjustment_controls(monkeypatch):
    def visible_labels(demo):
        return {b.value for b in demo.blocks.values() if type(b).__name__ == "Button" and b.visible is not False}

    store, uid = ready_store()
    on, _ = appmod.build_demo(store, uid)
    monkeypatch.setenv("ADJUSTMENTS_ENABLED", "false")
    off, _ = appmod.build_demo(store, uid)
    assert "אשר את ההצעה המותאמת" in {b.value for b in on.blocks.values() if type(b).__name__ == "Button"}
    rows_hidden = [b for b in off.blocks.values() if type(b).__name__ == "Row" and b.visible is False]
    assert rows_hidden  # שורת כפתורי האישור מוסתרת
    assert "קבל הצעה" in visible_labels(off)


def test_agent_explains_adjustment_from_tool_result(monkeypatch):
    """הסוכן מקבל את ההתאמה המאושרת דרך get_proposal, בלי כלי נוסף."""
    store, uid = ready_store()
    approve(store, uid, ProposalAdjustments.model_validate_json(ANSWER))
    fake = FakeClient([Msg(tool_calls=[Call("c1", "get_proposal")]), Msg(content="ההצעה שלך מותאמת")])
    monkeypatch.setattr(agent, "client", fake)
    agent.chat_step([{"role": "user", "content": "מה ההצעה שלי?"}], store.load_profile(uid), store, uid)
    tool_message = json.loads(fake.calls[1]["messages"][-1]["content"])
    assert tool_message["adjustment"]["factors"] == ["עצמאי/ת", "יעד קרוב"]
    assert "approve_adjustments" not in {t["function"]["name"] for t in fake.calls[0]["tools"]}
