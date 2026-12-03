"""life_notes: המידע החופשי מהראיון (שאלה אופציונלית בסוף) והכלי add_life_note."""
import os

os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("OPENAI_BASE_URL", "http://localhost")

import pytest
from pydantic import ValidationError

from portfolio_copilot import agent
from portfolio_copilot.agent_tools import LIFE_NOTE_QUESTION, run_profile_tool
from portfolio_copilot.db import Store
from portfolio_copilot.schemas import (MAX_LIFE_NOTE_LENGTH, MAX_LIFE_NOTES, InvestorProfile, apply_life_note,
                                       apply_profile_update)


def note(profile, text, message=None):
    return run_profile_tool("add_life_note", {"text": text}, profile, user_message=message)


def test_add_note_saves_clean_text():
    result, p = note(InvestorProfile(), "  מתחתן   בעוד חצי שנה ", "אני מתחתן בעוד חצי שנה")
    assert result["saved"] and p.life_notes == ["מתחתן בעוד חצי שנה"] and "error" not in result


def test_note_too_long_is_rejected_and_profile_unchanged():
    start = InvestorProfile(age=30)
    result, p = note(start, "א" * (MAX_LIFE_NOTE_LENGTH + 1), "משהו ארוך")
    assert not result["saved"] and str(MAX_LIFE_NOTE_LENGTH) in result["error"] and p == start


def test_note_at_exact_length_limit_is_saved():
    _, p = note(InvestorProfile(), "א" * MAX_LIFE_NOTE_LENGTH, "ארוך")
    assert len(p.life_notes) == 1


def test_more_than_max_notes_rejected():
    p = InvestorProfile(life_notes=[f"הערה {i}" for i in range(MAX_LIFE_NOTES)])
    result, new = note(p, "עוד אחת", "עוד אחת")
    assert not result["saved"] and new == p


def test_duplicate_note_rejected_even_with_spaces():
    p = InvestorProfile(life_notes=["קונה דירה"])
    result, new = note(p, " קונה   דירה ", "קונה דירה")
    assert not result["saved"] and new.life_notes == ["קונה דירה"]


@pytest.mark.parametrize("message", ["לא יודע", "אין לי מושג, אולי משהו", "לא יודעת מה יהיה"])
def test_unknown_answer_is_not_saved(message):
    result, p = note(InvestorProfile(), "אולי שינוי עבודה", message)
    assert not result["saved"] and p.life_notes == []


@pytest.mark.parametrize("message", ["לא", "אין.", "לא, תודה", "כלום"])
def test_no_answer_is_not_saved(message):
    result, p = note(InvestorProfile(), message, message)
    assert not result["saved"] and p.life_notes == []


def test_empty_or_non_text_rejected():
    for bad in ("", "   ", None, 5):
        result, p = run_profile_tool("add_life_note", {"text": bad}, InvestorProfile(), user_message="היי")
        assert not result["saved"] and p.life_notes == []


def test_model_validation_limits():
    with pytest.raises(ValidationError):
        InvestorProfile(life_notes=[f"n{i}" for i in range(MAX_LIFE_NOTES + 1)])
    with pytest.raises(ValidationError):
        InvestorProfile(life_notes=["x" * (MAX_LIFE_NOTE_LENGTH + 1)])
    assert InvestorProfile(life_notes=[" a ", "a", "", "b"]).life_notes == ["a", "b"]


def test_old_profile_without_field_loads_with_empty_notes():
    s = Store(":memory:")
    uid = s.get_or_create_user("demo")
    with s.conn:
        s.conn.execute("INSERT INTO profiles (user_id, data_json, updated_at) VALUES (?, ?, ?)",
                       (uid, '{"age": 40, "monthly_expenses": 8000}', "2026-01-01"))
    p = s.load_profile(uid)
    assert p.age == 40 and p.life_notes == []
    s.save_profile(uid, apply_life_note(p, "מעבר דירה")[0])
    assert s.load_profile(uid).life_notes == ["מעבר דירה"]


def test_update_profile_cannot_write_life_notes():
    p, accepted, rejected = apply_profile_update(InvestorProfile(), {"life_notes": ["x"], "life_note": "y"})
    assert p.life_notes == [] and set(rejected) == {"life_notes", "life_note"} and "add_life_note" in rejected["life_note"]


def test_optional_question_offered_once_when_interview_completes():
    almost = InvestorProfile(age=35, marital_status="רווק", employment_status="שכיר/ה", monthly_net_income=10000,
                             monthly_expenses=7000, monthly_deposit=1000, liquid_savings=20000,
                             monthly_debt_payments=0, pension_balance=0, study_fund_balance=0, other_assets=0,
                             investment_goal="פנסיה", investment_horizon_years=20, recommended_risk_level="מאוזן")
    result, done = run_profile_tool("update_profile", {"risk_confirmed": True}, almost, user_message="כן, מאשר")
    assert result["complete"] and result["optional_question"] == LIFE_NOTE_QUESTION
    again, _ = run_profile_tool("update_profile", {"monthly_deposit": 1200}, done, user_message="1200")
    assert "optional_question" not in again  # רק במעבר לפרופיל מלא
    partial, _ = run_profile_tool("update_profile", {"age": 30}, InvestorProfile(), user_message="30")
    assert "optional_question" not in partial


def test_prompt_and_tool_list_cover_life_note():
    assert "optional_question" in agent.SYSTEM_PROMPT and "add_life_note" in agent.SYSTEM_PROMPT
    assert "add_life_note" in agent.PROFILE_TOOLS
