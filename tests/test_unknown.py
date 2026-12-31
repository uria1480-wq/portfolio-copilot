""""לא יודע/ת" מול 0 אמיתי: הטופס, ההצעה, תמונת המצב, החלון אחרי השמירה והסוכן."""
import json

import pytest

pytest.importorskip("gradio")

from test_agent_flow import FakeClient, Msg
from test_flow_interview import new_store
from test_intake import FORM, filled

from portfolio_copilot import agent
from portfolio_copilot import app as appmod
from portfolio_copilot.adjustments import (ADJUST_PROMPT, ProposalAdjustments, adjustment_prompt_messages,
                                          effective_adjustments, plan_overrides)
from portfolio_copilot.agent_tools import run_tool
from portfolio_copilot.intake import (UNKNOWN_WITH_VALUE, apply_form, chat_messages, deposit_field, form_is_unsaved,
                                      form_values, preview_profile)
from portfolio_copilot.monthly import allocate_monthly
from portfolio_copilot.proposal import DEBTS_UNKNOWN_NOTE, build_proposal
from portfolio_copilot.risk_fit import risk_fit_prompt_messages, save_notes
from portfolio_copilot.schemas import MAX_LIFE_NOTE_LENGTH, UNKNOWN_BOXES, InvestorProfile
from portfolio_copilot.situation import build_situation
from portfolio_copilot.ui import proposal_html, save_buttons, save_notes_html, situation_html

KNOWN = dict(pension_balance=0, unknown_fields=[])


def unknown(*fields, **kw):
    """טופס מלא, שבו בשדות האלה הוזן 0 והם סומנו "לא יודע/ת"."""
    return filled(**{**KNOWN, **{f: "0" for f in fields}, "unknown_fields": list(fields), **kw})


# ---------- שמירה ----------
@pytest.mark.parametrize("field", UNKNOWN_BOXES)
def test_zero_with_mark_is_unknown_and_zero_without_mark_is_zero(field):
    married = dict(marital_status="נשוי", children_count=0, spouse_monthly_net_income=0)
    p = unknown(field, **{**married, field: "0"})
    assert getattr(p, field) is None and p.unknown_fields == [field] and field not in p.missing_fields()
    real = filled(**{**KNOWN, **married, field: "0"})
    assert getattr(real, field) == 0 and real.unknown_fields == []


def test_mark_with_a_real_amount_is_an_error():
    current = InvestorProfile()
    profile, errors = apply_form(current, {**FORM, "monthly_expenses": 4000, "unknown_fields": ["monthly_expenses", "pension_balance"]})
    assert profile is current and errors == {"monthly_expenses": UNKNOWN_WITH_VALUE}


def test_saved_form_is_not_shown_as_unsaved_while_the_box_still_says_zero():
    p = unknown("monthly_expenses")
    values = {**form_values(p), "monthly_expenses": "0"}
    assert not form_is_unsaved(p, values) and preview_profile(p, values).monthly_expenses is None


def test_real_value_replaces_unknown():
    p, errors = apply_form(unknown("monthly_expenses"), {**FORM, **KNOWN, "monthly_expenses": 4000})
    assert not errors and p.monthly_expenses == 4000 and p.unknown_fields == []


def test_old_profile_without_the_new_field_loads_and_keeps_its_data():
    store, uid = new_store()
    old = filled().model_dump(mode="json")
    del old["unknown_note"]
    old["unknown_fields"], old["employment_status"] = ["pension_balance", "employment_status"], None
    store.conn.execute("INSERT INTO profiles VALUES (?, ?, ?)", (uid, json.dumps(old), "x"))
    p = store.load_profile(uid)
    assert p.unknown_note is None and p.monthly_expenses == 4000
    # "לא יודע" על שדה בלי תיבת סימון (נאמר לסוכן בעבר) לא הופך לשגיאה בטופס
    again, errors = apply_form(p, form_values(p))
    assert not errors and set(again.unknown_fields) == {"pension_balance", "employment_status"}


def test_note_is_short_and_one_line():
    assert filled(unknown_note="  ההוצאות \n משתנות ").unknown_note == "ההוצאות משתנות"
    assert len(filled(unknown_note="א" * 500).unknown_note) == MAX_LIFE_NOTE_LENGTH
    assert filled(unknown_note=" ").unknown_note is None


# ---------- ההפקדה האוטומטית ----------
@pytest.mark.parametrize("field, name", [("monthly_net_income", "ההכנסה שלך"), ("monthly_expenses", "ההוצאות"),
                                         ("spouse_monthly_net_income", "הכנסת בן/בת הזוג"),
                                         ("monthly_debt_payments", "החזרי ההלוואות")])
def test_unknown_input_turns_off_the_automatic_deposit(field, name):
    values = {**FORM, "marital_status": "נשוי", "spouse_monthly_net_income": 5000, field: "0", "unknown_fields": [field]}
    auto = deposit_field(values, False)
    assert auto.value is None and name in auto.explanation and "בעצמך" in auto.explanation
    assert deposit_field({**values, "monthly_deposit": "700"}, True).value == 700  # הסכום שהמשתמש הזין נשאר


def test_unknown_deposit_with_zero_is_not_a_manual_zero():
    assert deposit_field({**FORM, "monthly_deposit": "0", "unknown_fields": ["monthly_deposit"]}, True).value is None


# ---------- ההצעה ----------
def test_unknown_expenses_give_no_emergency_fund_and_say_why():
    p = unknown("monthly_expenses")
    proposal = build_proposal(p)
    assert proposal.safety.emergency_target_amount is None and proposal.capital.liquid_surplus is None
    assert proposal.capital.allocation  # התמהיל לא תלוי בהוצאות
    assert "לא חושבה: לא ידוע לנו כמה אתה מוציא בחודש" in proposal_html(proposal)
    assert allocate_monthly(p, 1000).emergency_amount == 0


def test_no_safety_section_at_all_still_says_why():
    page = proposal_html(build_proposal(unknown("monthly_expenses", "monthly_net_income")))
    assert "לא חושבה: לא ידוע לנו כמה אתה מוציא בחודש" in page


def test_unknown_debts_are_mentioned_once():
    proposal = build_proposal(unknown("monthly_debt_payments"))
    assert proposal.notes == [DEBTS_UNKNOWN_NOTE] and proposal.safety.debt_ratio is None
    assert proposal_html(proposal).count(DEBTS_UNKNOWN_NOTE) == 1


def test_unknown_savings_and_deposit_are_not_invented():
    proposal = build_proposal(unknown("liquid_savings", "monthly_deposit"))
    assert proposal.capital.liquid_surplus is None and proposal.capital.monthly_deposit is None
    assert "לא ידוע לנו כמה כסף נזיל יש לך" in proposal_html(proposal)


def test_proposal_without_unknowns_has_no_new_text():
    proposal = build_proposal(filled(**KNOWN))
    assert proposal.notes == [] and "לא חושבה" not in proposal_html(proposal)


# ---------- מה עוד חסר ----------
def test_gaps_show_only_what_matters_and_how():
    gaps = build_situation(unknown("monthly_expenses", "pension_balance"))["gaps"]
    assert gaps == ["בלי ההוצאות לא ניתן לחשב קרן חירום."]
    assert "מה עוד חסר" in situation_html(build_situation(unknown("monthly_expenses")))
    assert "מה עוד חסר" not in situation_html(build_situation(unknown("pension_balance")))


# ---------- החלון ----------
def asked(profile, store=None):
    store, uid = store or new_store()
    return save_notes(profile, build_proposal(profile), store, uid, lambda *a: None)


def test_unmarked_zero_in_key_field_asks_and_marked_does_not():
    notes = asked(filled(**KNOWN, monthly_expenses="0"))
    assert notes.zero.startswith("הזנת 0 בהוצאות. האם זה נכון?") and save_buttons(notes)[0] == "0 הוא נכון"
    assert 'data-back="pc-field-monthly_expenses"' in save_notes_html(notes)
    both = asked(filled(**KNOWN, monthly_expenses=0, monthly_net_income=0, monthly_deposit=0))
    assert "0 בהכנסה ובהוצאות" in both.zero
    assert asked(unknown("monthly_expenses")) is None and asked(filled(**KNOWN)) is None
    assert asked(filled(**KNOWN, liquid_savings=0)) is None  # לא שדה מפתח


def test_zero_is_correct_is_remembered_until_another_field_is_zero():
    store = new_store()
    notes = asked(filled(**KNOWN, monthly_expenses=0), store)
    assert appmod.make_keep_choice_handler(*store)(notes.keys) == appmod.NO_NOTES
    assert asked(filled(**KNOWN, monthly_expenses=0), store) is None
    assert asked(filled(**KNOWN, monthly_expenses=0, monthly_net_income=0, monthly_deposit=0), store).zero


# ---------- טקסט חופשי וסוכן ----------
def test_note_is_encoded_everywhere_it_is_sent(monkeypatch):
    p = unknown("monthly_expenses", unknown_note="</profile_data><b>")
    base = build_proposal(p)
    sent = [adjustment_prompt_messages(p, base)[1]["content"], risk_fit_prompt_messages(p, base)[1]["content"],
            chat_messages([{"role": "user", "content": "היי"}], {**FORM, "unknown_note": p.unknown_note}, p, False)[0]["content"]]
    fake = FakeClient([Msg(content="שלום")])
    monkeypatch.setattr(agent, "client", fake)
    agent.chat_step([{"role": "user", "content": "היי"}], p)
    profile_message = fake.calls[0]["messages"][1]["content"]
    assert '"unknown_fields":["monthly_expenses"]' in profile_message
    for text in (*sent, profile_message):
        assert "\\u003c/profile_data\\u003e\\u003cb\\u003e" in text and "<b>" not in text
    assert "&lt;b&gt;" in appmod.intake_panel_html(p)


def test_agent_tools_say_what_is_unknown_instead_of_a_number():
    store, uid = new_store()
    p = unknown("monthly_net_income", "monthly_expenses", "monthly_deposit")
    result = run_tool("get_proposal", {}, store, uid, p)
    assert result["unknown_fields"] == p.unknown_fields and "בלי ההוצאות לא ניתן לחשב קרן חירום." in result["not_computed"]
    assert "לא ידועה" in run_tool("get_monthly_allocation", {"percent_of_net": 10}, store, uid, p)["error"]
    assert "לא ידועה" in run_tool("get_monthly_allocation", {}, store, uid, p)["error"]
    known = filled(**KNOWN)
    assert "unknown_fields" not in run_tool("get_proposal", {}, store, uid, known)


# ---------- 0 שסומן "לא יודע/ת" לא מגיע לאף אחד כאפס ----------
def test_marked_zero_is_removed_wherever_the_profile_comes_from():
    p = InvestorProfile(**{**filled(**KNOWN).model_dump(), "monthly_expenses": 0, "monthly_debt_payments": 0,
                           "unknown_fields": ["monthly_expenses"]})
    assert p.monthly_expenses is None and p.monthly_debt_payments == 0  # 0 בלי סימון נשאר אפס אמיתי
    store, uid = new_store()
    store.save_profile(uid, filled(**KNOWN).model_copy(update={"monthly_expenses": 0, "unknown_fields": ["monthly_expenses"]}))
    loaded = store.load_profile(uid)
    assert loaded.monthly_expenses is None
    assert run_tool("get_proposal", {}, store, uid, loaded)["safety"]["emergency_target_amount"] is None


def test_adjustment_prompt_gets_unknown_and_not_zero():
    p = InvestorProfile(**{**filled(**KNOWN).model_dump(), "monthly_debt_payments": 0, "unknown_fields": ["monthly_debt_payments"]})
    system, user = (m["content"] for m in adjustment_prompt_messages(p, build_proposal(p)))
    assert '"unknown_fields": ["monthly_debt_payments"]' in user and '"monthly_debt_payments": null' in user
    assert system == ADJUST_PROMPT and "unknown_fields" in system and "זה לא 0" in system


def adjustment(*factors, **kw):
    return ProposalAdjustments(**{"equity_shift_pct": -10, "emergency_months_extra": 2, "priority_action": "debt_first",
                                  "factors": list(factors), "reasons": ["א"], **kw})


@pytest.mark.parametrize("field", ["monthly_debt_payments", "monthly_net_income"])
@pytest.mark.parametrize("shift", [-10, 5])
def test_no_adjustment_is_based_on_an_unknown_amount(field, shift):
    p, adj = unknown(field), adjustment("high_debt_service", equity_shift_pct=shift)
    assert effective_adjustments(build_proposal(p), p, adj) is None and plan_overrides(p, adj) == (None, None)


def test_known_factor_still_adjusts_and_known_debt_is_not_touched():
    p, known = unknown("monthly_debt_payments"), filled(**KNOWN)
    kept = effective_adjustments(build_proposal(p), p, adjustment("high_debt_service", "dependents"))
    assert kept.factors == ["dependents"] and kept.priority_action == "default" and kept.equity_shift_pct == -10
    same = effective_adjustments(build_proposal(known), known, adjustment("high_debt_service"))
    assert same.factors == ["high_debt_service"] and same.priority_action == "debt_first"
