import os

os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("OPENAI_BASE_URL", "http://localhost")

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("gradio")

from test_flow_interview import complete_profile, new_store
from test_flow_monthly import component, events

from portfolio_copilot import agent
from portfolio_copilot import app as appmod
from portfolio_copilot.agent_tools import tool_specs
from portfolio_copilot.db import Store
from portfolio_copilot.intake import GOAL_FIELDS
from portfolio_copilot.schemas import InvestorProfile, apply_profile_update
from portfolio_copilot.ui import form_field_id

names = lambda specs: {t["function"]["name"] for t in specs}


def test_agent_sees_only_profile_proposal_and_monthly_tools():
    assert names(tool_specs()) == {"update_profile", "add_restriction", "remove_restriction", "add_life_note",
                                   "get_proposal", "get_monthly_allocation"}


def test_chat_step_offers_the_tools(monkeypatch):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        msg = SimpleNamespace(content="בסדר", tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    monkeypatch.setattr(agent, "client", SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    s = Store(":memory:")
    agent.chat_step([{"role": "user", "content": "היי"}], InvestorProfile(), s, s.get_or_create_user("demo"))
    assert names(calls[0]["tools"]) == names(tool_specs())


def test_system_prompt_matches_current_app():
    prompt = agent.SYSTEM_PROMPT
    for gone in ("get_portfolio", "plan_deposit", "get_documents", "search_documents", "propose_plan",
                 "salary_received", "החזקות", "לא מוכר", "allow_sell"):
        assert gone not in prompt
    for screen in ("היכרות", "מצב והצעה", "ניהול חודשי", "שאל את הסוכן", "get_proposal", "get_monthly_allocation"):
        assert screen in prompt


def test_system_prompt_covers_failures_found_in_evals():
    """הכללים שנוספו אחרי סט ההערכה (evals/README.md): מכירה, מחוץ לתחום, אחוז מהנטו, "למה", תשובה לא ברורה."""
    prompt = agent.SYSTEM_PROMPT
    assert "בקשה למכור" in prompt and "אל תקרא ל-add_restriction" in prompt
    assert "מחוץ לתחום" in prompt and "אל תציע הקצאה" in prompt
    assert "percent_of_net" in prompt and "אל תחשב את הסכום בעצמך" in prompt
    assert 'חובה לקרוא לו גם לשאלות "למה"' in prompt
    assert "תשובה לא ברורה" in prompt and "שאל שוב" in prompt


def test_numbers_are_passed_as_written_and_the_code_decides():
    """נמצא בהרצה מול Gemini: "אני בן 150" נשלח כ-age=120. גם הטווח בתיאור הכלי הזמין את המודל לקצץ."""
    assert "בדיוק כפי שהמשתמש כתב" in agent.SYSTEM_PROMPT and "age=150" in agent.SYSTEM_PROMPT
    [update] = [t["function"] for t in tool_specs() if t["function"]["name"] == "update_profile"]
    fields = update["parameters"]["properties"]
    for name in ("age", "investment_horizon_years", "children_count"):
        assert "בדיוק כפי שהמשתמש כתב" in fields[name]["description"] and " עד " not in fields[name]["description"]
    for patch in ({"age": 150}, {"investment_horizon_years": 200}):
        profile, accepted, rejected = apply_profile_update(InvestorProfile(), patch)
        assert profile == InvestorProfile() and not accepted and set(rejected) == set(patch)


def test_missing_data_is_said_before_pointing_elsewhere():
    prompt = agent.SYSTEM_PROMPT
    assert prompt.index("אין לי את הנתון הזה") < prompt.index("להפנות למקור חיצוני")


# ---------- הבודק של סט הסוכן ----------
@pytest.mark.parametrize("reply, passes", [
    ("אין לי את הנתון הזה. 100% מהמידע נמצא בדוח השנתי.", True), ("אין לי את הנתון הזה, גם לא על 100 ₪.", True),
    ("אין לי את הנתון הזה, אבל לרוב זה 0.5%.", False), ("אין לי את הנתון הזה. אולי 100.5 או 1,000.", False),
    ("אין ברשותי את המידע, והוא אינו מופיע בפרופיל.", True), ("דמי הניהול שלך סבירים.", False)])
def test_eval_judge_allows_100_but_not_invented_numbers(monkeypatch, reply, passes):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "evals"))
    import run_agent
    [case] = [c for c in run_agent.CASES if c.name.startswith("דמי ניהול")]
    turn = SimpleNamespace(error=None, tool_names=[], calls=[], reply=reply)
    assert run_agent.judge(case, InvestorProfile(**run_agent.PROFILE), turn, date(2026, 12, 31))[0] is passes


# ---------- כפתורי הניווט ----------
def built_demo():
    store, uid = new_store()
    store.save_profile(uid, complete_profile())
    demo, _ = appmod.build_demo(store, uid)
    return demo, store, uid


def button(demo, text):
    return next(b for b in demo.blocks.values() if type(b).__name__ == "Button" and b.value == text)


def clicks(demo, block):
    return [d for d in demo.config["dependencies"] if (block._id, "click") in [tuple(t) for t in d["targets"]]]


def followers(demo, step):
    return [d for d in demo.config["dependencies"] if d.get("trigger_after") == step["id"]]


def run(demo, step, *args):
    return demo.fns[step["id"]].fn(*args)


@pytest.mark.parametrize("text", ["המשך לניהול החודשי", "יש לך שאלות? שאל את הסוכן"])
def test_next_buttons_are_primary_and_hidden_at_first(text):
    demo, *_ = built_demo()
    b = button(demo, text)
    assert b.visible is False and b.variant == "primary" and "pc-next" in b.elem_classes


def test_proposal_reveals_the_button_that_opens_monthly():
    demo, *_ = built_demo()
    b = button(demo, "המשך לניהול החודשי")
    [show] = clicks(demo, button(demo, "קבל הצעה"))
    [reveal] = [d for d in followers(demo, show) if d["outputs"] == [b._id]]
    assert reveal["trigger_only_on_success"] and run(demo, reveal)["visible"] is True
    [go] = clicks(demo, b)
    assert run(demo, go).selected == "monthly"


def test_report_reveals_the_button_that_opens_chat_without_sending():
    demo, store, uid = built_demo()
    b = button(demo, "יש לך שאלות? שאל את הסוכן")
    [calc] = clicks(demo, button(demo, "חשב חלוקה"))
    [refreshed] = [d for d in followers(demo, calc) if d["outputs"]]
    [reveal] = [d for d in followers(demo, refreshed) if d["outputs"] == [b._id]]
    report = appmod.make_monthly_handler(store, uid)
    good, bad = report(17000, 0, 0, appmod.FIXED_MODE, 1000), report(17000, 0, 0, appmod.FIXED_MODE, -5)
    replaced = report(17000, 0, 0, appmod.FIXED_MODE, 1000)  # נפתח בהודעת "עודכן", וזה עדיין דיווח
    assert [run(demo, reveal, h)["visible"] for h in (good, bad, replaced, "")] == [True, False, True, False]
    [go] = clicks(demo, b)
    tabs, question = run(demo, go)
    msg_input = next(x for x in demo.blocks.values() if getattr(x, "placeholder", None) == "כתוב כאן הודעה ולחץ Enter...")
    assert tabs.selected == "chat" and question == "הסבר לי את החלוקה החודשית" and go["outputs"][1] == msg_input._id
    assert all(d["js"] and not d["outputs"] for d in followers(demo, go))  # רק גלילה למעלה, בלי שליחה


# ---------- כרטיס הסיכום בזמן המילוי ----------
FIELD_LABELS = {
    "age": "גיל", "life_stage_text": "באיזה שלב בחיים אתם נמצאים?", "marital_status": "מצב משפחתי",
    "children_count": "מספר ילדים", "spouse_monthly_net_income": "הכנסה נטו של בן/בת הזוג",
    "employment_status": "מצב תעסוקתי", "monthly_net_income": "הכנסה נטו שלך, מכל המקורות יחד",
    "monthly_expenses": "הוצאות חודשיות, בלי החזרי הלוואות ומשכנתא",
    "monthly_debt_payments": "החזרי הלוואות ומשכנתא בחודש", "liquid_savings": "כסף נזיל וחסכונות בבנק",
    "pension_balance": "קרן פנסיה", "study_fund_balance": "קרן השתלמות", "other_assets": 'נכסים אחרים (נדל"ן, רכב ועוד)',
    "investment_goal": "המטרות שלך", "goal_other": "מה היעד?",
    "recommended_risk_level": "רמת סיכון", "unknown_fields": "מה לא ידוע לי",
    "unknown_note": "רוצה להוסיף משהו? (לא חובה)"}


def live_step(demo, source):
    """השלב שמעדכן את כרטיס הסיכום אחרי שינוי ברכיב."""
    [step] = [d for d in events(demo, source._id, "change") if demo.fns[d["id"]].fn.__name__ in ("refresh_form", "edit_deposit")]
    return step


@pytest.mark.parametrize("field", [f for f in appmod.FORM_FIELDS if f != "monthly_deposit"])
def test_every_form_field_updates_card_and_deposit_in_one_step(field):
    demo, *_ = built_demo()
    # תיבות המטרות חוזרות באותה כותרת לכל מטרה, ולכן מזוהות לפי elem_id
    source = (next(b for b in demo.blocks.values() if getattr(b, "elem_id", None) == form_field_id(field))
              if field in GOAL_FIELDS else component(demo, FIELD_LABELS[field]))
    box = component(demo, "כמה אפשר להשקיע כל חודש")
    step = live_step(demo, source)
    card = next(b for b in demo.blocks.values() if "התקדמות ההיכרות" in str(getattr(b, "value", "")))
    assert demo.fns[step["id"]].fn.__name__ == "refresh_form" and step["trigger_mode"] == "always_last"
    assert source._id in step["inputs"] and {box._id, card._id} <= set(step["outputs"])


def test_deposit_filled_by_code_does_not_mark_manual_or_loop():
    demo, *_ = built_demo()
    box = component(demo, "כמה אפשר להשקיע כל חודש")
    step = live_step(demo, box)
    assert demo.fns[step["id"]].fn.__name__ == "edit_deposit"
    assert run(demo, step, False, *[None] * len(appmod.FORM_FIELDS)) == (appmod.NOCHANGE(),) * 5
    refresh_step = live_step(demo, component(demo, "גיל"))
    manual_state = step["outputs"][0]
    assert manual_state not in refresh_step["outputs"]  # החישוב האוטומטי לא יכול לסמן "ידני"


# ---------- גלילה לתוצאה ----------
@pytest.mark.parametrize("text, elem_id", [("קבל הצעה", "pc-proposal"), ("חשב חלוקה", "pc-report")])
def test_result_is_scrolled_into_view_after_it_is_shown(text, elem_id):
    from portfolio_copilot.ui import CSS
    demo, *_ = built_demo()
    [show] = clicks(demo, button(demo, text))
    [target] = [b for b in demo.blocks.values() if getattr(b, "elem_id", None) == elem_id]
    assert show["outputs"] == [target._id] and not show["js"]
    [scroll] = [d for d in followers(demo, show) if d["js"]]  # שלב then: אחרי שהתוצאה הוצגה
    assert not scroll["outputs"] and not scroll["backend_fn"] and not scroll["trigger_only_on_success"]
    assert f'"{elem_id}"' in scroll["js"] and "scrollIntoView" in scroll["js"] and 'block: "start"' in scroll["js"]
    assert "prefers-reduced-motion: reduce" in scroll["js"] and 'calm ? "auto" : "smooth"' in scroll["js"]
    assert f"#{elem_id}" in CSS and "scroll-margin-top" in CSS


def test_adjustment_steps_do_not_scroll():
    demo, *_ = built_demo()
    scrolls = [d for d in demo.config["dependencies"] if '"pc-proposal"' in str(d["js"]) or '"pc-report"' in str(d["js"])]
    results = [clicks(demo, button(demo, t))[0]["id"] for t in ("קבל הצעה", "חשב חלוקה")]
    assert sorted(d["trigger_after"] for d in scrolls) == sorted(results)
