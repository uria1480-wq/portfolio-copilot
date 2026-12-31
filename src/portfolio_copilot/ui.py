"""עיצוב הממשק: CSS ופונקציות שמייצרות HTML. בלי תלות ב-Gradio, כדי שיהיה קל לבדוק."""
import html
import inspect

from portfolio_copilot.adjustments import FACTOR_LABELS, AdjustmentView
from portfolio_copilot.intake import IntakeDetails
from portfolio_copilot.monthly import MonthlyReport, history_row, is_planned
from portfolio_copilot.proposal import Proposal, SafetySection
from portfolio_copilot.restrictions import restriction_text
from portfolio_copilot.risk_fit import RiskFit
from portfolio_copilot.schemas import Goal, IncomeSource, InvestorProfile, format_money
from portfolio_copilot.situation import ASSET_KEYS


def esc(value) -> str:
    """כל טקסט שמגיע מהמשתמש או מהמודל עובר escape לפני שהוא נכנס ל-HTML."""
    return html.escape(str(value), quote=True)


def supported(callable_, **kwargs) -> dict:
    """מסנן פרמטרים שהגרסה המותקנת של Gradio לא מכירה, כדי שהקוד יעבוד בכמה גרסאות."""
    try:
        params = inspect.signature(callable_).parameters
    except (TypeError, ValueError):
        return kwargs
    if any(p.kind == p.VAR_KEYWORD for p in params.values()):
        return kwargs
    return {k: v for k, v in kwargs.items() if k in params}


CSS = """
:root {
  --pc-bg:#f3f5f1; --pc-card:#ffffff; --pc-ink:#10211d; --pc-muted:#4a5d57; --pc-line:#dfe5e1; --pc-edge:#c5cfca;
  --pc-deep:#00463c; --pc-deep-soft:#1d6256; --pc-on-deep:#cfe3dc; --pc-short:#ff8a75; --pc-short-text:#ffb9ac;
  --pc-primary:#00604f; --pc-primary-soft:#e6f5c8; --pc-track:#e8edea; --pc-bar:#00463c; --pc-bar-2:#5fa777;
  --pc-ok:#00604f; --pc-ok-soft:#e6f5c8; --pc-warn:#8a4b00; --pc-warn-soft:#fdf1d8;
  --pc-err:#b3261e; --pc-err-soft:#fde8e8;
}
.dark {
  --pc-bg:#0e1714; --pc-card:#17231f; --pc-ink:#ecf3ef; --pc-muted:#a5b7b0; --pc-line:#2a3a34; --pc-edge:#40544c;
  --pc-primary:#a9d9c5; --pc-primary-soft:#1f3a31; --pc-track:#2a3a34; --pc-bar:#5fa777; --pc-bar-2:#a9cf8f;
  --pc-ok:#b9e0a0; --pc-ok-soft:#1f3a31; --pc-warn:#f2c879; --pc-warn-soft:#3a2d10; --pc-err:#ffb4ab; --pc-err-soft:#3d1a1a;
}
body, gradio-app { background: var(--pc-bg) !important; overflow-x: clip; }
.gradio-container {
  direction: rtl; background: var(--pc-bg) !important; width: 100% !important; max-width: 1200px !important; overflow: visible !important;
  margin: 0 auto !important; padding-top: 0 !important; font-family: 'Heebo','Segoe UI',Arial,sans-serif !important;
}
.gradio-container .prose, .gradio-container .message, .gradio-container textarea,
.gradio-container input, .gradio-container label { direction: rtl; text-align: right; }
footer { display: none !important; }

/* הכותרת והלשוניות: פס ירוק אחד לכל רוחב המסך */
.gradio-container .block.pc-top, .gradio-container .pc-tabs > .tab-wrapper { background: var(--pc-deep); box-shadow: 0 0 0 100vmax var(--pc-deep); clip-path: inset(0 -100vmax); }
.gradio-container > .main { padding-top: 0; }
.gradio-container .block.pc-top { margin-bottom: -17px !important; }
.gradio-container .html-container { padding: 0; }
.gradio-container .block { direction: rtl; }
.gradio-container .block:has(> .html-container > .prose:empty) { display: none; }
.pc-hero { direction: rtl; display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 20px; padding: 22px 0 14px; }
.gradio-container .pc-hero h1 { margin: 0; font-size: 28px; font-weight: 800; color: #fff; direction: ltr; }
.pc-hero p { margin: 0; font-size: 14px; color: var(--pc-on-deep); }

.pc-tabs > .tab-wrapper { padding: 0; margin-bottom: 26px; height: auto; border: 0; }
.pc-tabs > .tab-wrapper::after { display: none; }
.pc-tabs [role=tablist] { height: auto; border: 0; gap: 4px; }
.pc-tabs [role=tablist]::after { display: none; }
.pc-tabs .tab-container button { padding: 0 22px; font-size: 16px; }  /* גם העותק הנסתר, ש-Gradio מודד לפיו מה נכנס */
.pc-tabs [role=tablist] button { min-height: 50px; border-radius: 12px 12px 0 0; color: var(--pc-on-deep); }
.pc-tabs [role=tablist] button:hover { background: var(--pc-deep-soft); color: #fff; }
.pc-tabs [role=tablist] button.selected { background: var(--pc-bg); color: var(--pc-primary); font-weight: 700; }
.pc-tabs [role=tablist] button.selected::after { display: none; }
.pc-tabs .tabitem { padding: 0; }

/* תיבות וכפתורים של Gradio */
.gradio-container .pc-panel :is(.block, .form, .styler) { background: none !important; border: 0 !important; box-shadow: none !important; overflow: visible; }
.gradio-container .pc-panel .block { padding: 0 !important; }
.gradio-container .pc-panel .form { gap: 16px; }
.gradio-container [data-testid="block-info"] { display: block; direction: rtl; text-align: right; background: none; padding: 0; margin-bottom: 4px; font-size: 14px; font-weight: 400; color: var(--pc-muted); }
.gradio-container .pc-panel .info-text { font-size: 14px; color: var(--pc-muted); direction: rtl; text-align: right; }
.gradio-container .pc-panel :is(input:not([type=radio]):not([type=checkbox]):not([role=combobox]), textarea), .gradio-container .pc-panel .wrap:has(> .wrap-inner) {
  border: 1px solid var(--pc-edge) !important; border-radius: 10px; background: var(--pc-card) !important; box-shadow: none !important; min-height: 46px; }
.gradio-container .pc-panel label:has(> input:is([type=radio], [type=checkbox])) { min-height: 44px; padding: 0 16px; border: 1px solid var(--pc-edge); border-radius: 22px;
  background: var(--pc-card); color: var(--pc-ink); box-shadow: none; }
.gradio-container .pc-panel label:has(> input:is([type=radio], [type=checkbox]):checked) { background: var(--pc-deep); border-color: var(--pc-deep); color: #fff; font-weight: 700; }
.gradio-container .pc-panel label > input:is([type=radio], [type=checkbox]) { position: absolute; opacity: 0; }
.gradio-container .pc-panel label:has(> input:focus-visible) { outline: 3px solid var(--pc-short); outline-offset: 2px; }
.gradio-container .pc-panel .wrap-inner { padding: 4px 12px; }
.gradio-container .pc-panel .icon-wrap { right: auto; left: 0; }
.gradio-container .pc-panel :is(.row, .form) { align-items: end; }
.gradio-container .pc-stack label { width: 100%; border-radius: 14px !important; }
.gradio-container button.primary { background: var(--pc-deep); border: 0; box-shadow: none; color: #fff; font-weight: 700; min-height: 50px; border-radius: 12px; }
.gradio-container button.primary:hover { background: var(--pc-deep-soft); }
.gradio-container button.secondary { background: var(--pc-card); border: 1px solid var(--pc-edge); box-shadow: none; color: var(--pc-ink); min-height: 44px; border-radius: 10px; }
.pc-upload { width: fit-content !important; align-self: flex-start; padding: 0 16px; font-size: 14.5px; }
.pc-suggest { border-radius: 22px !important; font-size: 14.5px !important; }
.gradio-container button.pc-next { width: 100%; margin-top: 12px; }
.gradio-container .pc-panel .row.pc-top-row { align-items: start; }
#pc-proposal, #pc-report, #pc-risk-note, #pc-risk-level, #pc-waiting { scroll-margin-top: 16px; }
.pc-line { justify-content: space-between; align-items: center; }
.pc-line > :last-child { flex: 0 0 180px !important; min-width: 0 !important; }
@media (min-width: 900px) { .pc-side { position: sticky; top: 16px; } }
@media (max-width: 640px) { .pc-tabs .tab-container { gap: 0; } .pc-tabs .tab-container button { padding: 0 7px; font-size: 14px; } .pc-card, .pc-panel, .pc-big { padding: 18px !important; }
  .gradio-container .pc-line > * { flex: 1 1 100% !important; } }

/* כרטיסים */
.pc-card, .pc-panel { direction: rtl; text-align: right; background: var(--pc-card) !important; color: var(--pc-ink); border-radius: 18px !important; padding: 22px 24px !important; }
.pc-card + .pc-card { margin-top: 18px; }
.pc-card-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 14px; }
.pc-card h3, .pc-form-title { margin: 0; font-size: 20px; font-weight: 700; color: var(--pc-ink); }
.pc-card h4 { margin: 18px 0 4px; font-size: 16px; font-weight: 700; color: var(--pc-ink); }
.pc-card h4:first-child { margin-top: 0; }
.pc-card ul { margin: 0; padding-inline-start: 20px; line-height: 1.7; }
.pc-card summary { cursor: pointer; padding: 12px 0; font-weight: 500; color: var(--pc-primary); }
.pc-columns { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); gap: 18px 36px; }
.pc-columns.pc-cards { grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr)); gap: 18px; margin-top: 18px; }
.pc-columns > .pc-card { margin-top: 0; }
.pc-muted { color: var(--pc-muted) !important; font-weight: 400 !important; }
.pc-empty { color: var(--pc-muted); font-size: 14.5px; line-height: 1.6; padding: 4px 0; }

/* שורת "נתון: ערך" */
.pc-row { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 16px; padding: 9px 0; border-bottom: 1px solid var(--pc-line); }
.pc-row:last-child { border-bottom: none; }
.pc-row > span:first-child { color: var(--pc-muted); }
.pc-value { font-weight: 700; color: var(--pc-ink); text-align: left; margin-inline-start: auto; }

/* פסים */
.pc-track { height: 10px; border-radius: 5px; background: var(--pc-track); overflow: hidden; }
.pc-track i { display: block; height: 100%; border-radius: 5px; background: var(--pc-bar); }
.pc-bar { padding: 7px 0; }
.pc-bar-text { display: flex; gap: 12px; align-items: baseline; margin-bottom: 4px; }
.pc-bar-text .pc-share { min-width: 52px; text-align: left; font-size: 14px; color: var(--pc-muted); }
.pc-bar .pc-empty { font-size: 13.5px; }

/* המספר הגדול */
.pc-big + .pc-card { margin-top: 18px; }
.pc-big { direction: rtl; text-align: right; background: var(--pc-deep); color: #fff; border-radius: 18px; padding: 26px 28px; }
.pc-big p { margin: 0; color: var(--pc-on-deep); }
.pc-big .pc-total { font-size: clamp(36px, 5vw, 52px); line-height: 1.2; font-weight: 800; color: #fff; }
.pc-big .pc-row { border-color: var(--pc-deep-soft); }
.pc-big .pc-row > span, .pc-big .pc-value { color: #fff !important; }
.pc-big .pc-track { height: 14px; border-radius: 7px; background: var(--pc-deep-soft); margin: 8px 0; }
.pc-big .pc-track i { background: var(--pc-short); border-radius: 7px; }
.pc-ends { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 12px; font-weight: 700; color: #fff !important; }
.pc-ends span { color: var(--pc-short-text); font-weight: 400; }

.pc-preview { direction: rtl; text-align: right; margin-bottom: 10px; }
.pc-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.pc-chip { display: inline-block; padding: 4px 12px; border-radius: 999px; font-size: 13.5px; font-weight: 600; }
.pc-chip-ok { background: var(--pc-ok-soft); color: var(--pc-ok); }
.pc-chip-wait { background: var(--pc-warn-soft); color: var(--pc-warn); }
.pc-chip-idle, .pc-chip-soft { background: var(--pc-primary-soft); color: var(--pc-primary); }
.pc-risk-low { background: #e0efff; color: #1d4f94; }
.pc-risk-mid { background: #e6f5c8; color: #00604f; }
.pc-risk-high { background: #ffe9d6; color: #8f3f00; }
.pc-unconfirmed { outline: 2px dashed currentColor; outline-offset: 1px; }
.pc-quote { margin-top: 14px; padding: 12px 14px; background: var(--pc-primary-soft); border-radius: 10px; line-height: 1.6; color: var(--pc-ink); }

.pc-banner { direction: rtl; text-align: right; padding: 10px 14px; border-radius: 12px; margin-bottom: 12px; font-size: 14.5px; font-weight: 500; }
.pc-banner-ok { background: var(--pc-ok-soft); color: var(--pc-ok); }
.pc-banner-err { background: var(--pc-err-soft); color: var(--pc-err); }
.pc-banner-info { background: var(--pc-primary-soft); color: var(--pc-primary); }
.pc-banner-warn { background: var(--pc-warn-soft); color: var(--pc-warn); }
.pc-banner-warn ul { margin: 6px 0 0; padding-inline-start: 20px; }

.pc-scroll { overflow-x: auto; }
.gradio-container .pc-table { width: 100%; margin: 0; border-collapse: collapse; border: 0 !important; font-size: 15px; }
.gradio-container .pc-table :is(tr, th, td) { border: 0; background: none; }
.gradio-container .pc-table :is(th, td) { text-align: right; padding: 11px 8px; border-bottom: 1px solid var(--pc-line); color: var(--pc-ink); white-space: nowrap; }
.gradio-container .pc-table th { font-size: 14px; font-weight: 400; color: var(--pc-muted); }
.gradio-container .pc-table tr:last-child td { border-bottom: 0; }
"""


def hero_html() -> str:
    return (
        '<div class="pc-hero">'
        "<h1>Portfolio Copilot</h1>"
        "<p>פרויקט אקדמי · לא ייעוץ השקעות או פנסיה מורשה</p></div>"
    )


def banner_html(prefix: str) -> str:
    """הודעת מצב קצרה מעל תוכן. ✅ הצלחה, ❌ שגיאה, אחרת מידע."""
    if not prefix:
        return ""
    kind = "ok" if prefix.startswith("✅") else "err" if prefix.startswith("❌") else "info"
    text = prefix.lstrip("✅❌ ").strip()
    return f'<div class="pc-banner pc-banner-{kind}">{esc(text)}</div>'


PAYSLIP_WARNINGS_TITLE = "⚠️ בדיקת החשבון בתלוש מצאה פערים. בדוק את השדות ותקן לפני החישוב:"


def payslip_status_html(message: str, warnings: list[str] | None = None) -> str:
    """הודעת הקריאה של תלוש, ומתחתיה האזהרות של בדיקת החשבון (check_payslip), אם יש."""
    out = banner_html(message)
    if warnings:
        items = "".join(f"<li>{esc(w)}</li>" for w in warnings)
        out += f'<div class="pc-banner pc-banner-warn">{esc(PAYSLIP_WARNINGS_TITLE)}<ul>{items}</ul></div>'
    return out


def _row(label: str, inner: str) -> str:
    return f'<div class="pc-row"><span>{esc(label)}</span>{inner}</div>'


def _bar(label: str, value: str, percent: float, share: str = "", detail: str = "") -> str:
    """שורה עם פס. percent הוא רק אורך הפס; כל המספרים שכתובים בה מגיעים מוכנים."""
    share_html = f'<span class="pc-share">{esc(share)}</span>' if share else ""
    detail_html = f'<div class="pc-empty">{esc(detail)}</div>' if detail else ""
    return (f'<div class="pc-bar"><div class="pc-bar-text"><span>{esc(label)}</span>{_value(value)}{share_html}</div>'
            f'{_track(percent)}{detail_html}</div>')


def _track(percent: float) -> str:
    return f'<div class="pc-track"><i style="width:{min(max(percent, 0), 100):.1f}%"></i></div>'


def _value(text, muted: bool = False) -> str:
    cls = "pc-value pc-muted" if muted else "pc-value"
    return f'<span class="{cls}">{esc(text)}</span>'


def _chips(items, cls: str = "pc-chip-soft") -> str:
    return '<div class="pc-chips">' + "".join(f'<span class="pc-chip {cls}">{esc(i)}</span>' for i in items) + "</div>"


RISK_CLASS = {"שמרני": "pc-risk-low", "מאוזן": "pc-risk-mid", "אגרסיבי": "pc-risk-high"}


def profile_html(profile: InvestorProfile) -> str:
    if profile.is_complete():
        status = '<span class="pc-chip pc-chip-ok">מוכן לחישוב</span>'
    elif profile.recommended_risk_level and not profile.risk_confirmed:
        status = '<span class="pc-chip pc-chip-wait">ממתין לאישור שלך</span>'
    else:
        status = '<span class="pc-chip pc-chip-idle">בבנייה</span>'

    stage = profile.life_stage or ""
    if profile.age is not None:
        stage = f"{stage} · גיל {profile.age}" if stage else f"גיל {profile.age}"
    stage_html = _value(stage) if stage else _value("—", muted=True)

    amounts = []
    if profile.initial_amount:
        amounts.append(f"ראשוני {format_money(profile.initial_amount)}")
    if profile.monthly_deposit:
        amounts.append(f"חודשי {format_money(profile.monthly_deposit)}")
    amount_html = _value(" · ".join(amounts)) if amounts else _value("—", muted=True)

    if profile.needs_cashflow is None:
        cash_html = _value("—", muted=True)
    else:
        cash_html = _value("משיכה חודשית" if profile.needs_cashflow else "צבירה לעתיד")

    if profile.recommended_risk_level:
        cls = RISK_CLASS.get(profile.recommended_risk_level, "pc-chip-idle")
        unconf = "" if profile.risk_confirmed else " pc-unconfirmed"
        suffix = "" if profile.risk_confirmed else " (הצעה)"
        risk_html = f'<span><span class="pc-chip {cls}{unconf}">{esc(profile.recommended_risk_level + suffix)}</span></span>'
    else:
        risk_html = _value("—", muted=True)

    horizon_html = (_value(f"{profile.investment_horizon_years} שנים")
                    if profile.investment_horizon_years else _value("—", muted=True))

    vehicles = _chips(profile.relevant_vehicles) if profile.relevant_vehicles else _value("—", muted=True)
    restrictions = (_chips(profile.restrictions, "pc-chip-wait") if profile.restrictions
                    else _value("אין", muted=True))

    reasoning = (f'<div class="pc-quote">{esc(profile.agent_reasoning)}</div>' if profile.agent_reasoning
                 else '<div class="pc-empty">רמת הסיכון היא הבחירה שלך, ואפשר לשנות אותה בטופס או בשיחה עם הסוכן.</div>')

    return (
        '<div class="pc-card">'
        f'<div class="pc-card-head"><h3>הפרופיל שלי</h3>{status}</div>'
        '<div>'
        + _row("שלב בחיים", stage_html)
        + _row("היקף השקעה", amount_html)
        + _row("רמת סיכון", risk_html)
        + _row("אופק השקעה", horizon_html)
        + _row("אופי התיק", cash_html)
        + _row("מכשירים רלוונטיים", vehicles)
        + _row("מגבלות שלי", restrictions)
        + (_row("יעדים", _chips(map(goal_text, profile.goals))) if profile.goals else "")
        + (_row("מקורות הכנסה", _chips(map(income_source_text, profile.income_sources)))
           if profile.income_sources else "")
        + (_row("מה קרוב בחיים", _chips(profile.life_notes)) if profile.life_notes else "")
        + "</div>" + reasoning + "</div>"
    )


MONTH_NAMES = ("ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר")


def month_label(period: str) -> str:
    """"2026-12" -> "דצמבר 2026"."""
    year, month = period.split("-")
    return f"{MONTH_NAMES[int(month) - 1]} {year}"


def deposit_note_html(explanation: str, warning: str | None = None) -> str:
    """ההסבר מתחת ל"כמה אפשר להשקיע כל חודש", והאזהרה (לא חסימה) כשהסכום מעל העודף."""
    out = f'<div class="pc-empty">{esc(explanation)}</div>'
    return out + (f'<div class="pc-banner pc-banner-warn">{esc(warning)}</div>' if warning else "")


def payslip_gap_html(slip_period: str | None, report_period: str | None) -> str:
    """הודעה (לא שגיאה) כשהתלוש מחודש אחר מחודש הדיווח. אותו חודש, או חודש לא ידוע: ריק."""
    if not slip_period or not report_period or slip_period == report_period:
        return ""
    return banner_html(f"התלוש הוא מ{month_label(slip_period)}. הדיווח הוא ל{month_label(report_period)}. "
                       "נתוני התלוש משמשים כהערכה לחודש הזה. אפשר לשנות את חודש הדיווח.")


def payslip_pair_html(own_period: str | None, partner_period: str | None) -> str:
    """אזהרה בלבד, בלי חסימה, כששני התלושים מחודשים שונים."""
    if not own_period or not partner_period or own_period == partner_period:
        return ""
    text = (f"התלוש שלך מ{month_label(own_period)} והתלוש של בן/בת הזוג מ{month_label(partner_period)}. "
            "מומלץ תלושים מאותו חודש.")
    return f'<div class="pc-banner pc-banner-warn">{esc(text)}</div>'


PLANNED_CHIP = ' <span class="pc-chip pc-chip-wait">מתוכנן</span>'


def salary_history_html(events: list[dict], prefix: str = "") -> str:
    head = banner_html(prefix)
    if not events:
        return head + '<div class="pc-card"><div class="pc-card-head"><h3>היסטוריה</h3></div><div class="pc-empty">עדיין לא נרשמו משכורות.</div></div>'
    cells = ("household_net", "total_pension", "total_study_fund", "set_aside", "emergency")
    rows = "".join(
        f'<tr><td>{esc(month_label(r["period"]))}{PLANNED_CHIP if r["planned"] else ""}</td>' + "".join(f"<td>{_amount(r[k])}</td>" for k in cells) + "</tr>"
        for r in map(history_row, events))
    return head + ('<div class="pc-card"><div class="pc-card-head"><h3>היסטוריה</h3></div>'
                   '<div class="pc-scroll"><table class="pc-table"><tr><th>חודש</th><th>נטו משותף</th><th>פנסיה</th><th>השתלמות</th>'
                   '<th>הופקד</th><th>מזה לקרן חירום</th></tr>' + rows + "</table></div></div>")


# השדות ש-InvestorProfile.missing_fields() מחזיר, בסדר שהסוכן שואל עליהם
PROFILE_FIELD_LABELS = {
    "age": "גיל או שלב בחיים",
    "marital_status": "מצב משפחתי",
    "children_count": "מספר ילדים",
    "spouse_monthly_net_income": "הכנסת בן/בת זוג",
    "employment_status": "מצב תעסוקתי",
    "monthly_net_income": "הכנסה נטו חודשית",
    "monthly_expenses": "הוצאות חודשיות, בלי החזרים",
    "monthly_deposit": "כמה אפשר להשקיע כל חודש",
    "liquid_savings": "כסף נזיל",
    "monthly_debt_payments": "החזרי הלוואות ומשכנתא",
    "pension_balance": "יתרת פנסיה",
    "study_fund_balance": "יתרת השתלמות",
    "other_assets": "נכסים אחרים",
    "investment_goal": "יעד",
    "investment_horizon_years": "אופק השקעה",
    "recommended_risk_level": "רמת סיכון מוצעת",
    "risk_confirmed": "אישור רמת הסיכון",
}


def preview_label_html(unsaved: bool) -> str:
    """התווית הקטנה מעל כרטיס הסיכום."""
    kind, text = ("wait", "תצוגה מקדימה. עדיין לא נשמר.") if unsaved else ("ok", "נשמר")
    return f'<div class="pc-preview"><span class="pc-chip pc-chip-{kind}">{text}</span></div>'


def intake_progress_html(profile: InvestorProfile, unsaved: bool = False) -> str:
    """מה כבר נאסף בטופס ההיכרות (או תוקן בשיחה) ומה עוד חסר. unsaved: הפרופיל הוא תצוגה מקדימה של הטופס."""
    missing = set(profile.missing_fields())
    if not profile.risk_confirmed:  # missing_fields מדלג על האישור כל עוד אין רמת סיכון
        missing.add("risk_confirmed")
    if not missing:
        head = banner_html("הטופס מלא. כדי לשמור, לחץ \"שמור והמשך\"." if unsaved else
                           "✅ הפרופיל מלא ונשמר. אפשר לעבור לשלב הבא: מצב והצעה.")
        status = '<span class="pc-chip pc-chip-ok">הושלם</span>'
    else:
        head = ""
        status = f'<span class="pc-chip pc-chip-wait">חסרים {len(missing)}</span>'
    asked = [key for key in PROFILE_FIELD_LABELS
             if (key != "spouse_monthly_net_income" or profile.is_partnered())
             and (key != "children_count" or profile.asks_children())]
    todo = [PROFILE_FIELD_LABELS[key] for key in asked if key in missing]
    done = ["✓ " + PROFILE_FIELD_LABELS[key] for key in asked if key not in missing]
    return head + ('<div class="pc-card"><div class="pc-card-head"><h3>התקדמות ההיכרות</h3>' + status + "</div>"
                   + _track(100 * len(done) / len(asked))
                   + (f'<h4>מה עוד חסר</h4>{_chips(todo, "pc-chip-wait")}' if todo else "")
                   + (f"<details><summary>מה כבר מלא ({len(done)})</summary>{_chips(done, 'pc-chip-ok')}</details>" if done else "")
                   + "</div>")


def form_errors_html(errors: dict[str, str]) -> str:
    """מה לתקן בטופס, לפי שם השדה. הטופס לא נשמר עד שהכול תקין."""
    items = [f"{PROFILE_FIELD_LABELS.get(field, field)}: {reason}" for field, reason in errors.items()]
    return banner_html("❌ הטופס עוד לא נשמר. מה צריך לתקן:") + _card("לתיקון", _bullets(items))


def income_source_text(source: IncomeSource) -> str:
    """מקור הכנסה בשורה אחת: "עצמאי/ת: תיקון מחשבים, ₪1,500 בחודש, משתנה"."""
    parts = [source.description] if source.description else []
    parts.append(f"{format_money(source.monthly_net)} בחודש" if source.monthly_net is not None else "בלי סכום")
    if source.variable is not None:
        parts.append("משתנה" if source.variable else "קבועה")
    return f"{source.kind}: " + ", ".join(parts)


def goal_text(goal: Goal) -> str:
    return goal.description + (f", בעוד {goal.years:g} שנים" if goal.years is not None else "")


def details_html(details: IntakeDetails, warnings: list[str]) -> str:
    """"כך הבנתי": מה חולץ מהטקסט החופשי, לפני שהמשתמש מאשר."""
    blocks = [(title, items) for title, items in (
        ("שלב בחיים", [details.life_stage] if details.life_stage else []),
        ("יעדים", [goal_text(g) for g in details.goals]),
        ("מצב תעסוקתי", [" + ".join(details.employment_status)] if details.employment_status else []),
        ("מקורות הכנסה", [income_source_text(s) for s in details.income_sources]),
        ("מגבלות", [restriction_text(item) for item in details.no_buy]),
        ("מה עוד משפיע", details.life_notes),
        ("כדאי לבדוק", warnings),
        ("שאלה אליך", [details.question] if details.question else [])) if items]
    if not blocks:
        return ""
    return _card("כך הבנתי ממה שכתבת", "".join(f"<h4>{esc(title)}</h4>" + _bullets(items) for title, items in blocks))


def cushion_html(safety: SafetySection | None) -> str:
    """כמה כבר יש בקרן החירום מתוך היעד. ריק כשהיעד או החוסר לא ידועים. הסכומים חושבו ב-proposal.py."""
    if safety is None or not safety.emergency_target_amount or safety.shortfall is None:
        return ""
    target, shortfall = safety.emergency_target_amount, safety.shortfall
    covered = target - shortfall
    left = f"חסר {format_money(shortfall)}" if shortfall else "הקרן מלאה"
    return (f'<div><p>קרן חירום</p>{_track(100 * covered / target)}'
            f'<div class="pc-ends">{esc(format_money(covered))} מתוך {esc(format_money(target))}<span>{esc(left)}</span></div></div>')


def _situation_row(row: dict, total: float | None) -> str:
    """שורה בתמונת המצב. לנכס עם ערך יש גם פס: החלק שלו מתוך כל הנכסים (total ריק = לא נכס)."""
    detail = row.get("detail") or ""
    if total and row["value"] is not None:
        share = 100 * row["value"] / total
        return _bar(row["label"], row["display"], share, f"{share:.0f}%", detail)
    return (_row(row["label"], _value(row["display"], muted=row["value"] is None))
            + (f'<div class="pc-empty">{esc(detail)}</div>' if detail else ""))


def situation_html(view: dict, prefix: str = "", safety: SafetySection | None = None) -> str:
    """מציג את תמונת המצב של שלב 2 (situation.build_situation). הערכים והמקורות כבר מחושבים שם."""
    total = (f'<div class="pc-total">{format_money(view["total"])}</div>' if view.get("total") is not None
             else "<p>עדיין אין נכסים ידועים לסיכום.</p>")
    top = f'<div class="pc-big pc-columns"><div><p>סך הנכסים הידועים שלך</p>{total}</div>{cushion_html(safety)}</div>'
    cards = "".join(
        _card(section["title"], "".join(
            _situation_row(r, view["total"] if r["key"] in ASSET_KEYS else None) for r in section["rows"]))
        for section in view["sections"])
    if view.get("gaps"):
        cards += _card("מה עוד חסר לתמונה מלאה", _bullets(view["gaps"]))
    used = [r[k] for s in view["sections"] for r in s["rows"] for k in ("source", "added_source") if r.get(k)]
    sources = f'<div class="pc-empty">מקור הנתונים: {esc(", ".join(dict.fromkeys(used)))}</div>' if used else ""
    return banner_html(prefix) + top + f'<div class="pc-columns pc-cards">{cards}</div>' + sources


# --- קבל הצעה (proposal.build_proposal) ---
def _amount(x) -> str:
    return format_money(x) if x is not None else "—"


def _card(title: str, inner: str) -> str:
    return f'<div class="pc-card"><div class="pc-card-head"><h3>{esc(title)}</h3></div>{inner}</div>'


def _bullets(items) -> str:
    return "<ul>" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>"


def waiting_html(message: str) -> str:
    """תזכורת בראש "מצב והצעה" על משהו שנשאר פתוח בהיכרות. ריק = אין."""
    return f'<div id="pc-waiting"><div class="pc-banner pc-banner-warn">{esc(message)}</div></div>' if message else ""


def risk_fit_html(fit: RiskFit) -> str:
    """כרטיס "נקודה למחשבה". ההודעה נכתבה על ידי המודל, ולכן היא עוברת escape. השורה שמתחתיה קבועה בקוד."""
    return _card("נקודה למחשבה", f'<p>{esc(fit.message)}</p>'
                 '<div class="pc-empty">זו הערה בלבד ולא ייעוץ. ההחלטה שלך, ושום דבר לא השתנה בפרופיל.</div>')


NOT_COMPUTED = '<div class="pc-empty">לא חושב: חסרים נתונים (ראה "מה חסר").</div>'


def proposal_html(p: Proposal) -> str:
    """מציג את ההצעה בשלושה חלקים. כל המספרים והמשפטים כבר חושבו ב-proposal.py."""
    # 1. ביטחון
    s = p.safety
    if s is None:
        safety = NOT_COMPUTED
    else:
        fields = []
        if s.emergency_target_months is not None:
            fields += [_row("יעד קרן חירום", _value(f"{s.emergency_target_months} חודשים · {_amount(s.emergency_target_amount)}")),
                       _row("מכוסה היום", _value(f"{s.current_months} חודשים" if s.current_months is not None else "—")),
                       _row("חסר", _value(_amount(s.shortfall))),
                       _row("זמן למילוי", _value(f"כ-{s.months_to_fill} חודשים" if s.months_to_fill else "—"))]
        if s.debt_ratio is not None:
            fields.append(_row("החזר חובות מהנטו", _value(f"{s.debt_ratio:.0%}")))
        safety = "".join(fields)
        safety += (_bullets(s.steps) if s.steps else '<div class="pc-empty">אין צעד ביטחון דחוף.</div>')

    # 2. ההון הקיים
    c = p.capital
    if c is None:
        capital = NOT_COMPUTED
    else:
        widest = max((line.percent for line in c.allocation), default=0) or 1
        capital = (_row("מניות בתמהיל", _value(f"{c.equity_percent:g}%"))
                   + _row("עודף נזיל להשקעה", _value(_amount(c.liquid_surplus)))
                   + _row("הפקדה חודשית", _value(_amount(c.monthly_deposit)))
                   + "<h4>כך מתחלקת ההפקדה החודשית</h4>"
                   + "".join(_bar(line.asset_class, _amount(line.monthly_amount), 100 * line.percent / widest,
                                  f"{line.percent:g}%",
                                  f"מהעודף הנזיל: {_amount(line.existing_amount)}" if line.existing_amount else "")
                             for line in c.allocation))

    # 3. פנסיה והשתלמות
    pension = NOT_COMPUTED if p.pension is None else (
        f'{_row("קרן פנסיה: מסלול", _value(p.pension.pension_track))}'
        f'{_row("קרן השתלמות: מסלול", _value(p.pension.study_fund_track))}'
        '<div class="pc-empty">המלצה על מסלול השקעה, לא על קופה או חברה מסוימת.</div>')

    missing = ""
    if p.missing:
        labels = [PROFILE_FIELD_LABELS.get(m, m) for m in p.missing]
        missing = _card("מה חסר כדי להשלים את ההצעה", _bullets(labels))
    notes = f"<h4>הערות</h4>{_bullets(p.notes)}" if p.notes else ""
    reasons = f"<details><summary>על מה ההצעה מבוססת</summary>{_bullets(p.reasons)}</details>" if p.reasons else ""
    return missing + _card("ההצעה שלך", (
        '<div class="pc-empty">הצעה בסוגי נכסים, מחושבת בקוד לפי הטופס והדיווחים החודשיים. ההחלטה שלך.</div>'
        f'<div class="pc-columns"><div><h4>1. ביטחון: קרן חירום וחובות</h4>{safety}'
        f"</div><div><h4>2. ההון הקיים</h4>{capital}</div>"
        f"<div><h4>3. פנסיה והשתלמות</h4>{pension}{notes}</div></div>{reasons}"))


# --- התאמות מוצעות (adjustments.py) ---
ADJUSTMENT_STATUS = {
    "pending": ('<span class="pc-chip pc-chip-wait">ממתינה לאישור שלך</span>',
                "ההתאמה לא בתוקף עד שתאשר אותה. בלי אישור, ההצעה הבסיסית והדוח החודשי לא משתנים."),
    "approved": ('<span class="pc-chip pc-chip-ok">אישרת: בתוקף</span>',
                 "הדוח החודשי והסוכן משתמשים בהצעה המותאמת. הפרופיל שלך לא השתנה."),
}
NO_ADJUSTMENT_TEXT = "לא נמצא בנתונים שלך גורם שמצדיק התאמה. ההצעה הבסיסית בתוקף."


def _before_after_rows(base: Proposal, adjusted: Proposal) -> str:
    rows = []

    def row(label, before, after):
        mark = ' style="font-weight:700"' if before != after else ""
        rows.append(f"<tr><td>{esc(label)}</td><td>{esc(before)}</td><td{mark}>{esc(after)}</td></tr>")

    if base.capital and adjusted.capital:
        row("מניות בתמהיל", f"{base.capital.equity_percent:g}%", f"{adjusted.capital.equity_percent:g}%")
        for b, a in zip(base.capital.allocation, adjusted.capital.allocation):
            row(b.asset_class, f"{b.percent:g}%", f"{a.percent:g}%")
        row("עודף נזיל להשקעה", _amount(base.capital.liquid_surplus), _amount(adjusted.capital.liquid_surplus))
    if base.safety and adjusted.safety and base.safety.emergency_target_months is not None:
        bs, ad = base.safety, adjusted.safety
        row("יעד קרן חירום", f"{bs.emergency_target_months} חודשים · {_amount(bs.emergency_target_amount)}",
            f"{ad.emergency_target_months} חודשים · {_amount(ad.emergency_target_amount)}")
        row("חסר בקרן החירום", _amount(bs.shortfall), _amount(ad.shortfall))
    if base.safety and adjusted.safety and base.safety.steps:
        row("הצעד הראשון", base.safety.steps[0].split(":")[0], (adjusted.safety.steps or ["—"])[0].split(":")[0])
    return "".join(rows)


def adjustments_html(view: AdjustmentView, prefix: str = "") -> str:
    """בלוק "מה השפיע עליך" ובלוק "הצעה מותאמת" (לפני/אחרי) לצד ההצעה הבסיסית. כל המספרים חושבו ב-adjustments.py.
    הסיבות נכתבו על ידי המודל, ולכן הן עוברות escape ומוצגות כטקסט בלבד."""
    head = banner_html(prefix) if prefix else ""
    if view.status == "none" or view.adjustments is None or view.adjusted is None:
        return head + _card("הצעה מותאמת", f'<div class="pc-empty">{esc(NO_ADJUSTMENT_TEXT)}</div>')
    adj = view.adjustments
    chip, explain = ADJUSTMENT_STATUS[view.status]
    factors = _chips([FACTOR_LABELS[f] for f in adj.factors])
    reasons = _bullets(adj.reasons) if adj.reasons else '<div class="pc-empty">המודל לא פירט סיבות.</div>'
    influence = _card("מה השפיע עליך", f'<div style="margin-bottom:8px">{factors}</div>{reasons}'
                      '<div class="pc-empty">הגורמים נבחרו מתוך רשימה סגורה, והקוד חתך את ההתאמה לגבולות קבועים.</div>')
    replace = ('<div class="pc-empty">יש כבר התאמה מאושרת. אישור של זו יחליף אותה.</div>'
               if view.replaces_approved else "")
    table = ('<div class="pc-scroll"><table class="pc-table"><tr><th></th><th>הצעה בסיסית</th><th>הצעה מותאמת</th></tr>'
             + _before_after_rows(view.base, view.adjusted) + "</table></div>")
    adjusted = (f'<div class="pc-card"><div class="pc-card-head"><h3>הצעה מותאמת</h3>{chip}</div>'
                f'<div class="pc-empty">{esc(explain)}</div>{replace}{table}</div>')
    return head + influence + adjusted


# --- דיווח חודשי (proposal.monthly_report) ---
def monthly_report_html(r: MonthlyReport, safety: SafetySection | None = None) -> str:
    """מה לעשות עם הסכום להשקעה החודש, ולמה. כל המספרים חושבו ב-monthly.py. safety: קרן החירום אחרי הדיווח."""
    a = r.allocation
    targets = []
    if a.emergency_amount:
        targets.append((f"קרן חירום ({a.emergency_asset_class})", a.emergency_amount))
    targets += [(line.asset_class, line.amount) for line in (a.lines or []) if line.amount]
    if a.unallocated:
        targets.append(("לא חולק (חסרים נתונים)", a.unallocated))
    top = (f'<div class="pc-big"><p>מה לעשות עם הכסף של {esc(month_label(r.period))}</p>'
           f'<div class="pc-total">{format_money(r.set_aside)}</div>'
           + "".join(_row(label, _value(format_money(amount))) for label, amount in targets)
           + (f"<p>מתוכנן: הסכומים ייכנסו למצב שלך כשיגיע {esc(month_label(r.period))}.</p>" if is_planned(r.period) else "")
           + cushion_html(safety) + "</div>")

    facts = [("נטו", format_money(r.household_net))]
    if any(v is not None for v in (r.partner_net, r.partner_pension, r.partner_study_fund)):
        facts = [("נטו: שלך · בן/בת הזוג · משותף",
                  f"{format_money(r.net)} · {_amount(r.partner_net)} · {format_money(r.household_net)}"),
                 ("פנסיה: שלך · בן/בת הזוג · סה\"כ",
                  f"{format_money(r.pension_contributions)} · {_amount(r.partner_pension)} · {format_money(r.total_pension)}"),
                 ("השתלמות: שלך · בן/בת הזוג · סה\"כ",
                  f"{format_money(r.study_fund_contributions)} · {_amount(r.partner_study_fund)} · {format_money(r.total_study_fund)}")]
    if r.percent_base:
        facts.append(("האחוז חושב על", r.percent_base))
    facts += [("נשאר להוצאות", format_money(r.free_to_spend)),
              ("הפקדות לפנסיה ולהשתלמות", f"{format_money(r.total_pension)} · {format_money(r.total_study_fund)}"),
              ("סך החיסכון החודש", format_money(r.total_saved_this_month))]
    missing = ("<h4>מה חסר בפרופיל</h4>" + _bullets([PROFILE_FIELD_LABELS.get(m, m) for m in a.missing])
               if a.missing else "")
    return top + _card(f"דיווח חודשי: {month_label(r.period)}", (
        "".join(_row(label, _value(value)) for label, value in facts) + missing
        + f"<details><summary>למה דווקא ככה</summary>{_bullets(a.reasons)}</details>"
        '<div class="pc-empty">הצעה לאישור, בסוגי נכסים. לא בוצע כלום, ואין הצעות מכירה.</div>'))
