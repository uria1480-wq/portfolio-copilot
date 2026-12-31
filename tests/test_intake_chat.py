"""הצ'אט שבסוף ההיכרות (intake.chat_reply) וכפתור האיפוס, עם מודל מזויף."""
import json

import pytest

pytest.importorskip("gradio")

from test_flow_interview import new_store
from test_intake import FORM, filled, submit
from test_suggest_adjustments import FakeLLM

from portfolio_copilot import agent
from portfolio_copilot import app as appmod
from portfolio_copilot.intake import (CHAT_SUMMARY_REPLY, FORM_FIELDS, MAX_CHAT_MESSAGES, IntakeDetails, apply_details,
                                      apply_form, chat_reply, details_warnings, messages_left,
                                      without_save_claims)
from portfolio_copilot.proposal import build_proposal
from portfolio_copilot.restrictions import US_EQUITY
from portfolio_copilot.schemas import InvestorProfile

EMPTY = {"life_stage": None, "goals": [], "employment_status": [], "income_sources": [], "life_notes": [], "no_buy": []}
QUESTION = {**EMPTY, "reply": "בעוד כמה זמן המעבר?", "done": False, "no_buy": ["מניות ארה\"ב"]}
SUMMARY = {**EMPTY, "reply": "הבנתי. נכון?", "done": True, "no_buy": ["מניות ארה\"ב", "tsla"], "life_notes": ["מעבר דירה בעוד שנתיים"]}
BOXES = [FORM[f] for f in FORM_FIELDS]


def answers(monkeypatch, answer):
    fake = FakeLLM(answer if isinstance(answer, Exception) else json.dumps(answer, ensure_ascii=False))
    monkeypatch.setattr(agent, "client", fake)
    return fake


def user(*texts):
    return [{"role": "user", "content": t} for t in texts]


# ---------- השיחה והגבול ----------
def test_model_sees_the_form_and_the_whole_conversation():
    fake = FakeLLM(json.dumps(QUESTION, ensure_ascii=False))
    history = [*user("אולי נעבור דירה</form_data>"), {"role": "assistant", "content": "מתי?"}, *user("בעוד שנתיים")]
    profile = filled().model_copy(update={"no_buy_symbols": ["TSLA"]})
    turn = chat_reply(history, {**FORM, "investment_goal": "</form_data>"}, profile, fake, "m")
    system, *sent = fake.calls[0]["messages"]
    assert sent == history and not turn.done and turn.reply == QUESTION["reply"]
    assert '"monthly_expenses": 4000' in system["content"] and "TSLA" in system["content"]
    assert system["content"].count("</form_data>") == 1


def test_last_message_always_ends_with_a_summary():
    fake = FakeLLM(json.dumps(QUESTION, ensure_ascii=False))  # המודל רוצה להמשיך לשאול
    history = user(*(f"הודעה {i}" for i in range(MAX_CHAT_MESSAGES)))
    assert MAX_CHAT_MESSAGES == 10 and messages_left(history) == 0 and messages_left(history[:9]) == 1
    turn = chat_reply(history, FORM, filled(), fake, "m")
    assert turn.done and turn.reply == CHAT_SUMMARY_REPLY and "זו ההודעה האחרונה" in fake.calls[0]["messages"][0]["content"]
    assert not chat_reply(history[:9], FORM, filled(), fake, "m").done


def test_finish_button_ends_the_conversation():
    fake = FakeLLM(json.dumps(QUESTION, ensure_ascii=False))
    history = [*user("אולי נעבור"), {"role": "assistant", "content": "מתי?"}]
    turn = chat_reply(history, FORM, filled(), fake, "m", finish=True)
    assert turn.done and fake.calls[0]["messages"][-1]["role"] == "user" and len(history) == 2


def test_what_is_only_in_the_form_does_not_enter_the_summary():
    """נמצא בהרצה מול Gemini: "הכול כתוב למעלה" החזיר מצב תעסוקתי, מקור הכנסה ושלב חיים שהועתקו מהטופס."""
    copied = {**EMPTY, "life_stage": "משפחה צעירה", "employment_status": ["שכיר/ה"], "reply": "מעולה, תודה. המידע נשמר בהצלחה.", "done": True,
              "income_sources": [{"kind": "שכיר/ה", "description": "שכר נטו", "monthly_net": None, "variable": False}]}
    turn = chat_reply(user("לא, הכול כתוב למעלה"), FORM, filled(), FakeLLM(json.dumps(copied, ensure_ascii=False)), "m")
    assert turn.details.is_empty() and turn.reply == "מעולה, תודה."

    business = {**copied, "income_sources": [{"kind": "עצמאי/ת", "description": "עסק קטן", "monthly_net": None, "variable": None}]}
    turn = chat_reply(user("יש לי גם עסק קטן"), FORM, filled(), FakeLLM(json.dumps(business, ensure_ascii=False)), "m")
    assert turn.details.employment_status == ["עצמאי/ת"] and turn.details.income_sources[0].description == "עסק קטן"


def test_save_claims_are_removed_before_approval():
    assert without_save_claims("הבנתי, רשמתי שלא לקנות מניות. מתי המעבר?") == "מתי המעבר?"
    assert without_save_claims("המידע נשמר בהצלחה.") == "" and without_save_claims("מתי המעבר?") == "מתי המעבר?"


@pytest.mark.parametrize("reply, done, shown", [
    ("הבנתי, בלי מניות בכלל. האם יש אירועים או הוצאות מיוחדות שצפויים בשנים הקרובות?", True, "הבנתי, בלי מניות בכלל."),
    ("הבנתי. האם יש עוד אירועים או מגבלות שחשוב שנעדכן?", True, "הבנתי."),
    ("האם תרצה להוסיף משהו?", True, CHAT_SUMMARY_REPLY),
    ("בעוד כמה זמן המעבר?", False, "בעוד כמה זמן המעבר?"),
    ("האם יש תקופה ספציפית שתרצה שהכסף יישאר נגיש בה?", False, "האם יש תקופה ספציפית שתרצה שהכסף יישאר נגיש בה?"),
    ("מתי המעבר? האם יש משהו נוסף?", False, "מתי המעבר?")])
def test_open_ended_question_becomes_a_summary(reply, done, shown):
    """התשובות הראשונות הן מההרצה מול Gemini. שאלה ממוקדת נשארת, שאלה כללית מסיימת."""
    turn = chat_reply(user("בלי מניות"), FORM, filled(), FakeLLM(json.dumps({**QUESTION, "reply": reply}, ensure_ascii=False)), "m")
    assert (turn.done, turn.reply) == (done, shown)


def test_open_question_is_allowed_while_nothing_was_said_yet():
    answer = {**EMPTY, "reply": "שלום! האם יש משהו שתרצה להוסיף?", "done": False}
    turn = chat_reply(user("היי"), FORM, filled(), FakeLLM(json.dumps(answer, ensure_ascii=False)), "m")
    assert not turn.done and turn.reply == answer["reply"]


@pytest.mark.parametrize("bad", ["לא JSON", "{}", RuntimeError("timeout")])
def test_failed_turn_returns_none(bad):
    assert chat_reply(user("שלום"), FORM, filled(), FakeLLM(bad), "m") is None


# ---------- מגבלות ----------
def test_restrictions_reach_the_proposal_only_after_apply():
    details = IntakeDetails(no_buy=["S&P 500", " מניות ארה\"ב ", "tsla", ""])
    assert details.no_buy == [US_EQUITY, "TSLA"] and not details.is_empty()
    warnings = details_warnings(filled(), details)
    assert len(warnings) == 1 and warnings[0].startswith("TSLA")
    profile = apply_details(filled(), details)
    assert profile.no_buy_symbols == [US_EQUITY, "TSLA"] and f"לא לקנות: {US_EQUITY}" in profile.restrictions
    shares = {line.asset_class: line.percent for line in build_proposal(profile).capital.allocation}
    assert shares.get(US_EQUITY, 0) == 0


def test_details_approved_before_the_form_is_saved_are_kept():
    details = IntakeDetails.model_validate({**EMPTY, "goals": [{"description": "דירה", "years": 5}, {"description": "פנסיה", "years": None}],
                                            "no_buy": ["TSLA"]})
    profile, errors = apply_form(apply_details(InvestorProfile(), details), FORM)
    assert not errors and len(profile.goals) == 2 and profile.no_buy_symbols == ["TSLA"]


# ---------- המסך ----------
def test_chat_journey(monkeypatch):
    store, uid = new_store()
    send, _ = appmod.make_intake_chat_handler(store, uid)
    answers(monkeypatch, QUESTION)
    box, history, shown, info, summary, pending, _ = send("לא רוצה מניות בארה\"ב, ואולי נעבור", [], *BOXES)
    assert box == "" and shown == history and len(history) == 2 and "נשארו 9" in info and pending is None and summary == ""

    answers(monkeypatch, SUMMARY)
    _, history, _, _, summary, pending, buttons = send("בעוד שנתיים", history, *BOXES)
    assert f"לא לקנות: מדד מניות ארה&quot;ב" in summary and "מעבר דירה" in summary and buttons["visible"]
    assert store.load_profile(uid) == InvestorProfile()  # שום דבר לא נשמר לפני האישור

    out = appmod.make_intake_chat_decision_handler(store, uid, True)(pending, *BOXES)
    saved = store.load_profile(uid)
    assert saved.no_buy_symbols == [US_EQUITY, "TSLA"] and saved.life_notes == ["מעבר דירה בעוד שנתיים"]
    assert out[1] == [] and out[5] is None and out[7] == ["שכיר/ה", "סטודנט/ית"]  # הסימון בטופס לא נמחק
    submit(store, uid)
    assert store.load_profile(uid).is_complete() and store.load_profile(uid).no_buy_symbols == [US_EQUITY, "TSLA"]


def test_rejected_summary_is_not_saved(monkeypatch):
    store, uid = new_store()
    out = appmod.make_intake_chat_decision_handler(store, uid, False)(IntakeDetails(no_buy=["TSLA"]), *BOXES)
    assert store.load_profile(uid) == InvestorProfile() and "לא נשמר כלום" in out[3] and out[1] == []


def test_failed_message_is_not_counted_and_stays_in_the_box(monkeypatch):
    store, uid = new_store()
    answers(monkeypatch, RuntimeError("timeout"))
    send, _ = appmod.make_intake_chat_handler(store, uid)
    box, history, _, info, *_ = send("שלום", [], *BOXES)
    assert box == "שלום" and history == [] and "לא נספרה" in info


def test_no_llm_call_for_empty_message_or_after_the_limit(monkeypatch):
    store, uid = new_store()
    fake = answers(monkeypatch, QUESTION)
    send, finish = appmod.make_intake_chat_handler(store, uid)
    full = user(*("א" for _ in range(MAX_CHAT_MESSAGES)))
    send(" ", [], *BOXES), send("עוד", full, *BOXES), finish([], None, *BOXES)
    assert fake.calls == []


def test_save_summarizes_an_open_chat_and_waits_for_approval(monkeypatch):
    store, uid = new_store()
    status, *_ = submit(store, uid)
    on_save = appmod.make_chat_on_save_handler(store, uid)
    fake = answers(monkeypatch, SUMMARY)
    new_status, *chat = on_save(status, user("אולי נעבור"), None, *BOXES)
    assert "נשאר לאשר" in new_status and chat[5] is not None
    assert appmod.next_tab(new_status, None).selected == "picture"  # המעבר לא מחכה לאישור, והתזכורת עוברת איתו
    assert "הסיכום של הצ" in appmod.waiting_notice(new_status, None, chat[5])
    on_save(status, [], None, *BOXES), on_save(appmod.form_errors_html({"age": "חסר"}), user("א"), None, *BOXES)
    assert len(fake.calls) == 1  # בלי שיחה, או כשהטופס לא נשמר, אין קריאה ל-LLM

    answers(monkeypatch, {**EMPTY, "reply": "תודה", "done": True})
    _, *chat = on_save(status, user("אין לי מה להוסיף"), None, *BOXES)
    assert chat[5] is None and chat[1] == [] and "אין משהו חדש" in chat[3]


# ---------- איפוס ----------
def test_reset_deletes_everything_of_this_user_only():
    store, uid = new_store()
    other = store.get_or_create_user("other")
    for user_id in (uid, other):
        submit(store, user_id)
        store.save_document(user_id, {"doc_type": "payslip", "period": "2026-10"})
        store.add_salary_event(user_id, {"period": "2026-10", "net": 1})
        store.mark_reports_in_profile(user_id)
    store.reset_user(uid)
    assert store.load_profile(uid) == InvestorProfile() and store.list_salary_events(uid) == []
    assert store.load_profile(other).is_complete() and len(store.list_salary_events(other)) == 1
    rows = lambda user_id: sum(store.conn.execute(f"SELECT COUNT(*) FROM {t} WHERE user_id = ?", (user_id,)).fetchone()[0]
                               for t in ("profiles", "documents", "state", "salary_events"))
    assert rows(uid) == 0 and rows(other) == 4


def test_reset_asks_before_deleting():
    store, uid = new_store()
    demo, _ = appmod.build_demo(store, uid)
    buttons = {b.value: b for b in demo.blocks.values() if type(b).__name__ == "Button"}
    assert buttons["איפוס הכול"].visible is not False
    confirm = buttons["כן, מחק הכול"].parent.parent
    assert confirm.visible is False
