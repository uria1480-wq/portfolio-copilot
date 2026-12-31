"""כמה מטרות: הפרופיל, הטופס, התמהיל המצרפי, הכרטיסים, התאמת הסיכון, הסוכן והדוח החודשי."""
import json
from datetime import date

import pytest

pytest.importorskip("gradio")

import regression_cases as regression
from test_agent_flow import FakeClient, Msg
from test_flow_interview import new_store
from test_intake import FORM, as_boxes, submit
from test_risk_fit import answer, check

from portfolio_copilot import agent
from portfolio_copilot import app as appmod
from portfolio_copilot.adjustments import ProposalAdjustments, apply_adjustments
from portfolio_copilot.agent_tools import run_tool
from portfolio_copilot.intake import (FORM_FIELDS, GOAL_BOXES, GOAL_OTHER, apply_form, form_values, goal_field, preview_profile,
                                      shares_note, split_shares, texts_for_llm)
from portfolio_copilot.monthly import allocate_monthly
from portfolio_copilot.proposal import build_proposal
from portfolio_copilot.risk_fit import data_hash, save_notes, should_check, suspicious_goals
from portfolio_copilot.schemas import InvestorProfile, apply_profile_update, equal_shares
from portfolio_copilot.situation import build_situation
from portfolio_copilot.ui import profile_html, proposal_html, save_notes_html

HOME, FREE = "קניית דירה", "עצמאות כלכלית"
TODAY = date(2026, 12, 31)


def goal_boxes(*goals, **kw):
    """(שם, שנים, חלק) בתיבות הטופס. שם שלא מהרשימה: דרך goal_other."""
    values = {**FORM, "pension_balance": 0, "unknown_fields": [], "investment_goal": [g for g, *_ in goals], **kw}
    values.pop("investment_horizon_years")
    for name, years, share in goals:
        values.update({goal_field(name, "years"): years, goal_field(name, "share"): share})
    return values


def saved(*goals, **kw) -> InvestorProfile:
    profile, errors = apply_form(InvestorProfile(), goal_boxes(*goals, **kw))
    assert errors == {}
    return profile.model_copy(update={"risk_confirmed": True})


def mix(p):
    return [line.percent for line in p.capital.allocation]


# ---------- רגרסיה: מטרה אחת = בדיוק כמו בגרסה הקודמת ----------
def test_one_goal_gives_the_same_outputs_as_before_goals():
    golden = json.loads(regression.GOLDEN.read_text(encoding="utf-8"))
    assert len(golden) == regression.CASES
    assert [i for i, (p, old) in enumerate(zip(regression.profiles(), golden)) if regression.digest(p) != old] == []


def test_old_profile_is_read_as_a_list_of_one_goal_and_changes_nothing():
    store, uid = new_store()
    old = {"investment_goal": "טיול גדול", "investment_horizon_years": 9, "goals": [{"description": "דירה", "years": 3}]}
    profile = InvestorProfile(**old)
    [goal] = profile.planned_goals()
    assert (goal.description, goal.years, goal.share) == ("טיול גדול", 9, 100)
    assert profile.goal_plan == [] and not profile.has_several_goals()
    store.save_profile(uid, profile)
    assert store.load_profile(uid) == profile
    values = form_values(profile)
    assert values["investment_goal"] == [GOAL_OTHER] and values["goal_other"] == "טיול גדול"
    assert values[goal_field(GOAL_OTHER, "years")] == 9
    again = preview_profile(profile, values)
    assert (again.investment_goal, again.investment_horizon_years, again.goals) == ("טיול גדול", 9, profile.goals)


def test_one_goal_is_shown_as_before():
    one = saved((HOME, "8", "100"))
    p = build_proposal(one)
    assert one.goal_plan == [] and p.goals == [] and "החלוקה לפי מטרה" not in proposal_html(p)
    assert one.investment_goal == HOME and one.investment_horizon_years == 8


# ---------- התמהיל ----------
def test_two_goals_half_and_half_give_the_average_of_their_mixes():
    p = build_proposal(saved((HOME, "5", "50"), (FREE, "30", "50")))
    home, free = build_proposal(saved((HOME, "5", "100"))), build_proposal(saved((FREE, "30", "100")))
    assert mix(home) == [20, 20, 21, 21, 18] and mix(free) == [32.5, 32.5, 12.25, 12.25, 10.5]  # מהטבלה, ביד
    assert [list(g.percents.values()) for g in p.goals] == [mix(home), mix(free)]
    assert mix(p) == pytest.approx([26.25, 26.25, 16.625, 16.625, 14.25], abs=0.01) and round(sum(mix(p)), 2) == 100
    assert p.capital.equity_percent == 52.5 and p.safety == free.safety and p.pension.pension_track == free.pension.pension_track


def test_share_changes_the_weight_and_the_money_of_each_goal():
    p = build_proposal(saved((HOME, "5", "70"), (FREE, "30", "30"), monthly_deposit="1000"))
    assert mix(p) == pytest.approx([23.75, 23.75, 18.375, 18.375, 15.75], abs=0.01)
    assert [g.monthly_amount for g in p.goals] == [700, 300]


def test_same_horizon_gives_the_same_mix_as_one_goal():
    several = saved((HOME, "8", "33.33"), (FREE, "8", "33.33"), ("לימודים", "8", "33.34"))
    assert mix(build_proposal(several)) == mix(build_proposal(saved((HOME, "8", "100"))))


def test_age_cap_restrictions_and_adjustment_apply_to_every_goal():
    base = saved((HOME, "5", "50"), (FREE, "30", "50"))
    old = base.model_copy(update={"age": 80, "recommended_risk_level": "אגרסיבי"})
    assert [g.equity_percent for g in build_proposal(old).goals] == [30, 30]
    blocked = base.model_copy(update={"no_buy_symbols": ["מניות"]})
    assert [g.equity_percent for g in build_proposal(blocked).goals] == [0, 0]
    proposal = build_proposal(base)
    adjusted = apply_adjustments(proposal, base, ProposalAdjustments(
        equity_shift_pct=-10, emergency_months_extra=0, priority_action="default", factors=["dependents"], reasons=["א"]))
    assert [g.equity_percent for g in adjusted.goals] == [30, 55] and adjusted.capital.equity_percent == 42.5
    assert [g.equity_percent for g in proposal.goals] == [40, 65]


def test_monthly_report_uses_the_combined_mix():
    profile = saved((HOME, "5", "50"), (FREE, "30", "50"), liquid_savings="500000")
    lines = {i.asset_class: i.amount for i in allocate_monthly(profile, 10000, TODAY).lines}
    want = {line.asset_class: line.percent * 100 for line in build_proposal(profile).capital.allocation}
    assert lines == pytest.approx(want, abs=1)


# ---------- הטופס ----------
@pytest.mark.parametrize("goals, kw, text", [
    ([(HOME, "5", "50"), (FREE, "30", "40")], {}, "סך החלקים הוא 90%"),
    ([(HOME, "5", "60"), (FREE, "30", "60")], {}, "סך החלקים הוא 120%"),
    ([(HOME, "5", "100"), (FREE, "30", "0")], {}, "גדול מ-0"),
    ([(HOME, "5", "50"), (FREE, "", "50")], {}, None),
    ([(HOME, "5", "50"), (GOAL_OTHER, "3", "50")], {"goal_other": " "}, "מה היעד"),
    ([(HOME, "5", "50"), (GOAL_OTHER, "3", "50")], {"goal_other": HOME}, "פעמיים"),
    ([(g, "5", "20") for g in (HOME, FREE, "לימודים", "חיסכון לילדים", "פנסיה ופרישה")], {}, "עד 4"),
])
def test_bad_goals_are_rejected_and_nothing_is_saved(goals, kw, text):
    store, uid = new_store()
    values = goal_boxes(*goals, **kw)
    _, errors = apply_form(InvestorProfile(), values)
    assert errors and (text is None or any(text in reason for reason in errors.values()))
    status, *_ = appmod.make_save_handler(store, uid)("", None, None, None, [], *as_boxes(values), False)
    assert "עוד לא נשמר" in status and store.load_profile(uid) == InvestorProfile()


def test_profile_with_shares_that_are_not_whole_is_invalid():
    with pytest.raises(ValueError):
        InvestorProfile(goal_plan=[dict(description="א", years=3, share=50), dict(description="ב", years=9, share=40)])


def test_goals_are_saved_loaded_and_shown_in_the_form():
    store, uid = new_store()
    values = goal_boxes((HOME, "5", "70"), (GOAL_OTHER, "30", "30"), goal_other="חווה בגליל",
                        **{goal_field(HOME, "target"): "400,000"})
    status, *_ = appmod.make_save_handler(store, uid)("", None, None, None, [], *as_boxes(values), False)
    profile = store.load_profile(uid)
    assert appmod.form_is_saved(status)
    assert [(g.description, g.years, g.share, g.target_amount) for g in profile.goal_plan] == [
        (HOME, 5, 70, 400000), ("חווה בגליל", 30, 30, None)]
    assert profile.investment_goal == f"{HOME} + חווה בגליל" and profile.investment_horizon_years == 30
    assert apply_form(profile, form_values(profile)) == (profile, {})
    shown = dict(zip(FORM_FIELDS, appmod.make_form_refresh_handler(store, uid)()))
    assert shown["investment_goal"]["value"] == [HOME, GOAL_OTHER] and shown[goal_field(HOME, "share")]["value"] == "70"
    assert "5 שנים, 70% מההפקדה" in str(build_situation(profile, [], [])["sections"])
    assert texts_for_llm(values) == {"יעד": "חווה בגליל"}  # רק מה שנכתב במילים


def test_page_load_shows_the_saved_goals_in_the_same_event():
    """הדף נבנה מהפרופיל שהיה בעליית השרת. בלי זה המטרה השנייה הופיעה רק אחרי כמה שניות. נמצא בבדיקה בדפדפן."""
    store, uid = new_store()
    store.save_profile(uid, saved((HOME, "5", "70"), (GOAL_OTHER, "30", "30"), goal_other="חווה"))
    out = appmod.make_form_load_handler(store, uid)()
    form, (*rows, equal_btn, note) = dict(zip(FORM_FIELDS, out)), out[len(FORM_FIELDS) + 3:]
    assert [g for g, row in zip(GOAL_BOXES, rows, strict=True) if row["visible"]] == [HOME, GOAL_OTHER]
    assert equal_btn["visible"] and note == ""
    assert form[goal_field(HOME, "share")]["visible"] and form[goal_field(HOME, "share")]["value"] == "70"
    assert form["goal_other"]["visible"] and form["goal_other"]["value"] == "חווה"


def test_back_to_one_goal_clears_the_plan():
    store, uid = new_store()
    store.save_profile(uid, saved((HOME, "5", "50"), (FREE, "30", "50")))
    submit(store, uid)
    profile = store.load_profile(uid)
    assert profile.goal_plan == [] and (profile.investment_goal, profile.investment_horizon_years) == (HOME, 8)


def test_equal_split_and_live_note():
    for n in (1, 2, 3, 4):
        assert round(sum(equal_shares(n)), 2) == 100 and max(equal_shares(n)) - min(equal_shares(n)) <= 0.02
    edited = goal_boxes((HOME, "5", "70"), (FREE, "30", "30"))
    assert split_shares(edited) == {HOME: 70, FREE: 30} and split_shares(edited, force=True) == {HOME: 50, FREE: 50}
    assert shares_note(edited) == "" and "110%" in shares_note({**edited, goal_field(HOME, "share"): "80"})
    third = {**edited, "investment_goal": [HOME, FREE, "לימודים"]}  # מטרה חדשה בלי חלק: חוזרים לשווה
    assert set(split_shares(third)) == {HOME, FREE, "לימודים"} and max(split_shares(third).values()) < 34


# ---------- התאמת הסיכון ----------
def test_gate_checks_every_goal_by_its_own_horizon():
    names = lambda risk, *goals: [g.description for g in suspicious_goals(saved(*goals, recommended_risk_level=risk))]
    assert names("אגרסיבי", (HOME, "2", "50"), (FREE, "40", "50")) == [HOME]
    assert names("שמרני", (HOME, "2", "50"), (FREE, "40", "50")) == [FREE]
    assert names("מאוזן", (HOME, "2", "50"), (FREE, "40", "50")) == []
    assert should_check(saved((HOME, "2", "50"), (FREE, "40", "50"), recommended_risk_level="אגרסיבי"))


@pytest.mark.parametrize("named", [[HOME], [], ["מטרה שהומצאה"], [HOME, "מטרה שהומצאה"]])
def test_one_note_names_the_right_goal(named):
    p = saved((HOME, "2", "50"), (FREE, "40", "50"), recommended_risk_level="אגרסיבי")
    fit, _ = check(answer(direction="too_aggressive", goals=named), p)
    store, uid = new_store()
    notes = save_notes(p, build_proposal(p), store, uid, lambda *_: fit)
    page = save_notes_html(notes)
    assert notes.risk.goals == [HOME] and f"מדובר במטרה: {HOME} (2 שנים)" in page and FREE not in page and "הומצאה" not in page


def test_changing_a_goal_asks_again():
    a, b = saved((HOME, "2", "50"), (FREE, "40", "50")), saved((HOME, "3", "50"), (FREE, "40", "50"))
    assert data_hash(a) != data_hash(b)


# ---------- הסוכן ----------
def test_agent_sees_the_goals_and_cannot_change_them(monkeypatch):
    store, uid = new_store()
    profile = saved((HOME, "5", "50"), (FREE, "30", "50"))
    store.save_profile(uid, profile)
    fake = FakeClient([Msg(content="שלום")])
    monkeypatch.setattr(agent, "client", fake)
    agent.chat_step([{"role": "user", "content": "היי"}], profile)
    prompt, sent = (m["content"] for m in fake.calls[0]["messages"][:2])
    assert '"goal_plan":[{"description":"' + HOME in sent and "אל תמציא מטרות" in prompt
    result = run_tool("get_proposal", {}, store, uid, profile)
    assert [(g["description"], g["years"], g["share"]) for g in result["goals"]] == [(HOME, 5, 50), (FREE, 30, 50)]
    updated, _, rejected = apply_profile_update(profile, {"investment_horizon_years": 3, "investment_goal": "רכב"})
    assert updated.goal_plan == profile.goal_plan and updated.investment_horizon_years == 30
    assert set(rejected) == {"investment_horizon_years", "investment_goal"}


# ---------- התצוגה ----------
def test_goal_cards_under_the_combined_chart_and_escaped():
    profile = saved((HOME, "5", "50"), (GOAL_OTHER, "30", "50"), goal_other="<b>חווה</b>")
    page = proposal_html(build_proposal(profile))
    assert page.count('class="pc-card pc-goal"') == 2 and page.index("pc-stackbar") < page.index("החלוקה לפי מטרה")
    assert "<b>חווה" not in page + profile_html(profile) and "&lt;b&gt;חווה" in page
