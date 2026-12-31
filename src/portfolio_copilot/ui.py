"""עיצוב הממשק: CSS ופונקציות שמייצרות HTML. בלי תלות ב-Gradio, כדי שיהיה קל לבדוק."""
import html
import inspect

from portfolio_copilot.adjustments import AdjustmentView
from portfolio_copilot.intake import IntakeDetails, detail_values, details_token
from portfolio_copilot.monthly import MonthlyReport, history_row, is_planned
from portfolio_copilot.proposal import DEBTS_UNKNOWN_NOTE, GoalMix, Proposal, SafetySection
from portfolio_copilot.restrictions import (ASSET_CLASSES, CORP_BONDS, GOV_BONDS, MONEY_MARKET, US_EQUITY, WORLD_EQUITY,
                                            restriction_text)
from portfolio_copilot.risk_fit import SaveNotes
from portfolio_copilot.schemas import (DEBT_PAYMENTS_TEXT, EXPENSES_TEXT, Goal, IncomeSource, InvestorProfile,
                                       PlannedGoal, format_money, rounded_to_total)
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
  --pc-c1:#007a55; --pc-c2:#d98a1f; --pc-c3:#2f73b0; --pc-c4:#7a9f2f; --pc-c5:#a0609a;
}
.dark {
  --pc-bg:#0e1714; --pc-card:#17231f; --pc-ink:#ecf3ef; --pc-muted:#a5b7b0; --pc-line:#2a3a34; --pc-edge:#40544c;
  --pc-primary:#a9d9c5; --pc-primary-soft:#1f3a31; --pc-track:#2a3a34; --pc-bar:#5fa777; --pc-bar-2:#a9cf8f;
  --pc-ok:#b9e0a0; --pc-ok-soft:#1f3a31; --pc-warn:#f2c879; --pc-warn-soft:#3a2d10; --pc-err:#ffb4ab; --pc-err-soft:#3d1a1a;
  --pc-c1:#2fa088; --pc-c2:#c9822a; --pc-c3:#4f8fd0; --pc-c4:#7d9f35; --pc-c5:#b573ae;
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
#pc-proposal, #pc-report, #pc-risk-level, #pc-deposit, #pc-waiting, #pc-form-errors { scroll-margin-top: 16px; }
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

/* ההצעה */
.pc-num { direction: ltr; unicode-bidi: isolate; font-variant-numeric: tabular-nums; white-space: nowrap; }
.pc-lead { margin: 0; font-size: 18px; line-height: 1.7; max-width: 62ch; color: var(--pc-ink); }
.pc-three { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 330px), 1fr)); gap: 18px; margin: 18px 0; }
.pc-three > .pc-card, .pc-prop > .pc-card { margin-top: 0; }
.pc-prop .pc-card { padding: 26px 28px !important; }
.pc-prop h4.pc-step { margin: 0 0 14px; font-size: 18px; }
.pc-key { font-size: 26px; font-weight: 800; line-height: 1.3; margin-bottom: 8px; color: var(--pc-ink); }
.pc-prop .pc-empty { margin-top: 8px; }
.pc-prop .pc-ends, .pc-prop .pc-ends span { color: var(--pc-ink) !important; margin-top: 6px; font-weight: 500; }
.pc-donut { display: block; width: 168px; height: 168px; margin: 4px auto 16px; }
.pc-donut circle { fill: none; stroke-width: 5; }
.pc-donut text { text-anchor: middle; fill: var(--pc-ink); direction: rtl; }
.pc-c1 { --c: var(--pc-c1); } .pc-c2 { --c: var(--pc-c2); } .pc-c3 { --c: var(--pc-c3); } .pc-c4 { --c: var(--pc-c4); } .pc-c5 { --c: var(--pc-c5); } .pc-c0 { --c: var(--pc-edge); }
.pc-donut circle[class] { stroke: var(--c); }
.pc-swatch { display: inline-block; width: 12px; height: 12px; border-radius: 3px; background: var(--c); margin-inline-end: 8px; flex: none; }
.pc-legend { display: grid; grid-template-columns: 1fr auto auto; gap: 0 16px; }
.pc-legend > div { display: grid; grid-template-columns: subgrid; grid-column: 1 / -1; align-items: baseline; padding: 8px 0; border-bottom: 1px solid var(--pc-line); }
.pc-legend > div:last-child { border-bottom: 0; }
.pc-legend .pc-num { text-align: left; }
.pc-legend b.pc-num { font-weight: 700; }
.pc-stackbar { display: flex; gap: 2px; height: 16px; margin: 4px 0 14px; }
.pc-stackbar i { background: var(--c); min-width: 3px; }
.pc-stackbar i:first-child { border-radius: 0 4px 4px 0; } .pc-stackbar i:last-child { border-radius: 4px 0 0 4px; }
.gradio-container .pc-deposit :is(th, td) { padding: 13px 12px; }
.gradio-container .pc-deposit :is(th, td):is(:nth-child(2), :nth-child(3)) { text-align: left; }
.gradio-container .pc-deposit td:last-child { white-space: normal; color: var(--pc-muted); }
.gradio-container .pc-deposit tfoot td { font-weight: 700; border-top: 2px solid var(--pc-edge); border-bottom: 0; }
.pc-compare .pc-num { font-weight: inherit; }
/* לפי רוחב הכרטיס ולא המסך: בדוח החודשי הטבלה בעמודה צרה גם במחשב */
.pc-deposit-box { container-type: inline-size; }
@container (max-width: 600px) {
  .gradio-container .pc-deposit, .gradio-container .pc-deposit :is(tbody, tfoot) { display: block; }
  .gradio-container .pc-deposit thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .gradio-container .pc-deposit tr { display: grid; grid-template-columns: 1fr 62px 76px; gap: 2px 8px; padding: 12px 0; border-bottom: 1px solid var(--pc-line); }
  .gradio-container .pc-deposit tfoot tr { border-top: 2px solid var(--pc-edge); border-bottom: 0; }
  .gradio-container .pc-deposit td { padding: 0; border: 0 !important; white-space: normal; }
  .gradio-container .pc-deposit td:last-child { grid-column: 1 / -1; font-size: 14px; }
  .gradio-container .pc-deposit tfoot td:last-child { display: none; }
}
@media (max-width: 640px) {
  .gradio-container .pc-compare :is(th, td) { white-space: normal; padding: 10px 4px; font-size: 14px; }
}

/* הכרטיס "כך הבנתי" */
.pc-understood ul { list-style: none; padding: 0; }
.pc-understood li { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 4px 0; border-bottom: 1px solid var(--pc-line); }
.pc-understood li:last-child { border-bottom: 0; }
.pc-x { flex: none; width: 36px; height: 36px; border: 1px solid var(--pc-edge); border-radius: 50%; background: none; color: var(--pc-ink); font-size: 18px; line-height: 1; cursor: pointer; }
.pc-x:hover { background: var(--pc-err-soft); color: var(--pc-err); }
.pc-x:focus-visible, #pc-modal button:focus-visible { outline: 3px solid var(--pc-short); outline-offset: 2px; }

/* מטרות: בטופס ובהצעה */
.pc-goal-name { font-weight: 700; font-size: 16px; }
.gradio-container .pc-goal-row { padding: 12px 0 4px; border-top: 1px solid var(--pc-line); }
.pc-goals { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr)); gap: 16px; }
.pc-goals .pc-stackbar { margin-top: 14px; }
.pc-card + .pc-card:has(+ .pc-goals), .pc-goals { margin-top: 16px; }
.pc-goals > .pc-card { margin: 0; }

/* חודשים שדווחו */
.gradio-container ul.pc-months { list-style: none; padding: 0; margin: 0 0 12px; }
.pc-months li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 20px; padding: 10px 0; border-bottom: 1px solid var(--pc-line); }
.pc-month-name { flex: 1 1 180px; font-weight: 700; }
.pc-month-actions { display: flex; gap: 8px; }
.pc-mini { min-height: 38px; padding: 6px 14px; border: 1px solid var(--pc-edge); border-radius: 10px; background: var(--pc-card); color: var(--pc-ink); font: inherit; font-size: 14px; cursor: pointer; }
.pc-mini:hover { border-color: var(--pc-ink); }
.pc-mini:focus-visible { outline: 3px solid var(--pc-short); outline-offset: 2px; }

/* החלון שאחרי "שמור והמשך" */
#pc-modal { position: fixed !important; inset: 0; z-index: 1000; margin: 0; padding: 16px; background: rgba(6, 20, 16, .62); align-items: center; justify-content: center; }
#pc-modal:not(.hide) { display: flex !important; }
html:has(#pc-modal:not(.hide)) { overflow: hidden; }
#pc-modal > .pc-modal-card { direction: rtl; flex: 0 1 auto !important; height: auto !important; width: min(480px, 100%) !important; min-width: 0 !important; max-height: calc(100dvh - 32px); overflow-y: auto; background: var(--pc-card); border-radius: 18px; padding: 24px; box-shadow: 0 20px 60px rgba(0, 0, 0, .35); }
.pc-modal-text h3 { margin: 0 0 12px; font-size: 22px; color: var(--pc-ink); }
.pc-modal-text p { margin: 0 0 10px; font-size: 16.5px; line-height: 1.65; color: var(--pc-ink); }
.pc-modal-text { direction: rtl; text-align: right; }
.gradio-container #pc-save[disabled] { opacity: .75; cursor: progress; }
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

    several = profile.has_several_goals()
    horizon_html = (_value(f"{min(g.years for g in profile.goal_plan)} עד {profile.investment_horizon_years} שנים") if several else
                    _value(f"{profile.investment_horizon_years} שנים")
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
        + (_row("מטרות", _chips(map(planned_goal_text, profile.goal_plan))) if several else "")
        + (_row("יעדים", _chips(map(goal_text, profile.goals))) if profile.goals else "")
        + (_row("מקורות הכנסה", _chips(map(income_source_text, profile.income_sources)))
           if profile.income_sources else "")
        + (_row("מה קרוב בחיים", _chips(profile.life_notes)) if profile.life_notes else "")
        + (_row("לא ידוע", _chips([PROFILE_FIELD_LABELS[f] for f in profile.unknown_fields], "pc-chip-idle"))
           if profile.unknown_fields else "")
        + (_row("הערה על מה שלא ידוע", _value(profile.unknown_note)) if profile.unknown_note else "")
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


EDITED_CHIP = ' <span class="pc-chip pc-chip-idle">נערך</span>'


def _month_actions(row: dict) -> str:
    """שורה ב"חודשים שדווחו". הכפתורים הם HTML, ולכן הם מפעילים כפתורים נסתרים (WATCH_PAGE_JS)."""
    month, name = esc(row["period"]), esc(month_label(row["period"]))
    chips = (PLANNED_CHIP if row["planned"] else "") + (EDITED_CHIP if row["edited"] else "")
    buttons = "".join(f'<button type="button" class="pc-mini" data-{action}="{month}" aria-label="{label}: {name}">{label}</button>'
                      for action, label in (("edit", "ערוך"), ("delete", "מחק דיווח")))
    return (f'<li><span class="pc-month-name">{name}{chips}</span><span>הופקד {_num(_amount(row["set_aside"]))}</span>'
            f'<span class="pc-month-actions">{buttons}</span></li>')


def salary_history_html(events: list[dict], prefix: str = "") -> str:
    head = banner_html(prefix)
    title = '<div class="pc-card"><div class="pc-card-head"><h3>חודשים שדווחו</h3></div>'
    if not events:
        return head + title + '<div class="pc-empty">עדיין לא דווח על אף חודש.</div></div>'
    history = [history_row(e) for e in events]
    cells = ("household_net", "total_pension", "total_study_fund", "set_aside", "emergency")
    rows = "".join(
        f'<tr><td>{esc(month_label(r["period"]))}{PLANNED_CHIP if r["planned"] else ""}</td>' + "".join(f"<td>{_amount(r[k])}</td>" for k in cells) + "</tr>"
        for r in history)
    return head + (f'{title}<ul class="pc-months">{"".join(map(_month_actions, history))}</ul>'
                   '<details><summary>כל הפרטים בטבלה</summary>'
                   '<div class="pc-scroll"><table class="pc-table"><tr><th>חודש</th><th>נטו משותף</th><th>פנסיה</th><th>השתלמות</th>'
                   '<th>הופקד</th><th>מזה לקרן חירום</th></tr>' + rows + "</table></div></details></div>")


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


# הכותרות של תיבות הסכומים בטופס. אותן כותרות מופיעות ברשימה "לא יודע/ת אחד הנתונים?"
FORM_LABELS = {
    "monthly_net_income": "הכנסה נטו שלך, מכל המקורות יחד",
    "spouse_monthly_net_income": "הכנסה נטו של בן/בת הזוג",
    "monthly_expenses": EXPENSES_TEXT,
    "monthly_debt_payments": DEBT_PAYMENTS_TEXT,
    "monthly_deposit": "כמה אפשר להשקיע כל חודש",
    "liquid_savings": "כסף נזיל וחסכונות בבנק",
    "pension_balance": "קרן פנסיה",
    "study_fund_balance": "קרן השתלמות",
    "other_assets": 'נכסים אחרים (נדל"ן, רכב ועוד)',
}


def form_field_id(name: str) -> str:
    """מזהה התיבה בדף, כדי שאפשר יהיה לחזור אליה מהחלון."""
    return {"monthly_deposit": "pc-deposit"}.get(name, f"pc-field-{name}")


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
    return (f'<div id="pc-form-errors">{banner_html("❌ הטופס עוד לא נשמר. מה צריך לתקן:")}'
            f'{_card("לתיקון", _bullets(items))}</div>')


def income_source_text(source: IncomeSource) -> str:
    """מקור הכנסה בשורה אחת: "עצמאי/ת: תיקון מחשבים, ₪1,500 בחודש, משתנה"."""
    parts = [source.description] if source.description else []
    parts.append(f"{format_money(source.monthly_net)} בחודש" if source.monthly_net is not None else "בלי סכום")
    if source.variable is not None:
        parts.append("משתנה" if source.variable else "קבועה")
    return f"{source.kind}: " + ", ".join(parts)


def goal_text(goal: Goal) -> str:
    return goal.description + (f", בעוד {goal.years:g} שנים" if goal.years is not None else "")


def planned_goal_text(goal: PlannedGoal) -> str:
    return f"{goal.description}: {goal.years} שנים, {goal.share:g}% מההפקדה"


def goal_title_html(goal: str) -> str:
    """כותרת השורה של מטרה בטופס."""
    return f'<div class="pc-goal-name">{esc(goal)}</div>'


def shares_note_html(note: str) -> str:
    return f'<div class="pc-banner pc-banner-warn">{esc(note)}</div>' if note else ""


DETAIL_TITLES = {"life_stage": "שלב בחיים", "goals": "יעדים", "employment_status": "מצב תעסוקתי",
                 "income_sources": "מקורות הכנסה", "no_buy": "מגבלות", "life_notes": "מה עוד משפיע"}
DETAIL_TEXT = {"goals": goal_text, "income_sources": income_source_text, "no_buy": restriction_text}


def details_html(text: IntakeDetails | None, chat: IntakeDetails | None, warnings: list[str]) -> str:
    """"כך הבנתי": מה חולץ מהתיבות (text) ומהצ'אט (chat), עם כפתור הסרה לכל פרט. "שמור והמשך" שומר את מה שנשאר.
    data-shown: מזהה התוכן, כדי שיישמר רק מה שהוצג. הפרטים נכתבו על ידי המודל, ולכן הם עוברים escape."""
    groups: dict[str, list[str]] = {}
    for source, details in (("text", text), ("chat", chat)):
        for field, index, value in detail_values(details) if details else []:
            shown = esc(DETAIL_TEXT.get(field, str)(value))
            groups.setdefault(field, []).append(
                f'<li><span>{shown}</span><button type="button" class="pc-x" data-remove="{source}.{field}.{index}" '
                f'aria-label="הסר: {shown}" title="הסר">×</button></li>')
    questions = [d.question for d in (text, chat) if d and d.question]
    if not groups and not questions:
        return ""
    body = "".join(f"<h4>{esc(title)}</h4><ul>{''.join(groups[f])}</ul>" for f, title in DETAIL_TITLES.items() if f in groups)
    extra = "".join(f"<h4>{title}</h4>" + "".join(f"<p>{esc(i)}</p>" for i in items)
                    for title, items in (("כדאי לבדוק", warnings), ("שאלה אליך", questions)) if items)
    note = ('<div class="pc-empty">לחיצה על "שמור והמשך" תוסיף את זה לפרופיל. מה שלא נכון, אפשר להסיר ב-×.</div>' if groups else "")
    return (f'<div class="pc-card pc-understood" data-shown="{details_token(text, chat)}"><div class="pc-card-head">'
            f"<h3>כך הבנתי ממה שכתבת</h3></div>{note}{body}{extra}</div>")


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
    if row["value"] is None:
        empty = "לא ידוע" if row["status"] == "unknown" else "עוד לא מולא"
        return _row(row["label"], _value(empty, muted=True)) + (f'<div class="pc-empty">{esc(detail)}</div>' if detail else "")
    if row["kind"] == "money" and not row["value"]:
        return _row(row["label"], _value("אין", muted=True)) + (f'<div class="pc-empty">{esc(detail)}</div>' if detail else "")
    if total:
        share = 100 * row["value"] / total
        return _bar(row["label"], row["display"], share, f"{share:.0f}%", detail)
    return (_row(row["label"], _value(row["display"]))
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
        cards += _card("מה עוד חסר", _bullets(view["gaps"]))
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


def save_notes_html(notes: SaveNotes) -> str:
    """תוכן החלון שאחרי "שמור והמשך". ההודעה על הסיכון נכתבה על ידי המודל, ולכן היא עוברת escape.
    data-back: לאן חוזרים ב"אני רוצה לשנות"."""
    messages = [notes.zero, notes.risk.note_text() if notes.risk else None,
                f"כמה להשקיע כל חודש: {notes.deposit}" if notes.deposit else None]
    if notes.risk_goals:  # ההערה אחת, והמטרות שהיא עליהן מגיעות מהקוד
        about = ", ".join(f"{g.description} ({g.years} שנים)" for g in notes.risk_goals)
        messages.insert(1, f"{'מדובר במטרות' if len(notes.risk_goals) > 1 else 'מדובר במטרה'}: {about}.")
    footer = "הטופס נשמר כמו שמילאת." + ("" if notes.risk else " זו הערה בלבד ולא ייעוץ, וההחלטה שלך.")
    back = form_field_id(notes.zero_field) if notes.zero_field else "pc-risk-level" if notes.risk else "pc-deposit"
    return (f'<div class="pc-modal-text" data-back="{back}"><h3 id="pc-modal-title">נקודה למחשבה</h3>'
            + "".join(f"<p>{esc(m)}</p>" for m in messages if m)
            + f'<div class="pc-empty">{footer}</div></div>')


def save_buttons(notes: SaveNotes | None) -> tuple[str, str]:
    """הכיתוב על כפתורי החלון: (נשארים, חוזרים). כשהשאלה היחידה היא על 0, הכפתורים עונים עליה."""
    if notes and notes.zero and not notes.risk and not notes.deposit:
        return "0 הוא נכון", "אני רוצה לתקן"
    return "אני מבין, נשאר עם הבחירה שלי", "אני רוצה לשנות"


NOT_COMPUTED = '<div class="pc-empty">לא חושב: חסרים נתונים (ראה "מה חסר").</div>'

# הסבר של שורה אחת לכל סוג נכס, בלי הבטחת תשואה
ASSET_WHY = {
    US_EQUITY: "הרבה חברות אמריקאיות יחד. עולה ויורד, ומתאים לטווח ארוך",
    WORLD_EQUITY: "חברות ממדינות רבות, כדי לא להיות תלויים בשוק אחד",
    GOV_BONDS: "הלוואה למדינה. בדרך כלל תנודות קטנות יותר ממניות",
    CORP_BONDS: "הלוואה לחברות. בדרך כלל רגוע ממניות, ומסוכן יותר מאג\"ח ממשלתי",
    MONEY_MARKET: "החלק היציב והזמין, למקרה שצריך כסף בקרוב",
}
EMERGENCY_WHY = "קודם ממלאים את קרן החירום, ורק אחר כך משקיעים"
UNALLOCATED_WHY = "חסרים פרטים בטופס כדי לחלק את הסכום הזה"
BASE_CHIP = '<span class="pc-chip pc-chip-idle">בסיס</span>'
ADJUSTED_CHIP = '<span class="pc-chip pc-chip-ok">מותאם לך</span>'


def _num(text) -> str:
    """מספר, סכום או אחוז: תמיד משמאל לימין, כדי שה-₪ לא יידבק לטקסט שלידו."""
    return f'<bdi class="pc-num" dir="ltr">{esc(text)}</bdi>'


def _months(n: int) -> str:
    return {0: "פחות מחודש", 1: "חודש אחד", 2: "חודשיים"}.get(n, f"{n} חודשים")


def _color(asset_class: str) -> str:
    """הצבע שייך לסוג הנכס, ולכן הוא זהה בכל הגרפים."""
    return f"pc-c{ASSET_CLASSES.index(asset_class) + 1}" if asset_class in ASSET_CLASSES else "pc-c0"


def donut_html(lines: list[tuple[str, float]], center: str, caption: str) -> str:
    """טבעת SVG של חלוקה באחוזים. lines: (סוג נכס, אחוז). המספרים כתובים גם במקרא שלידה, ולא רק בצבע."""
    shown = [(name, pct) for name, pct in lines if pct]
    gap = 0.8 if len(shown) > 1 else 0
    arcs, start = "", 25.0  # 25: מתחילים מלמעלה
    for name, pct in shown:
        arcs += (f'<circle class="{_color(name)}" cx="21" cy="21" r="15.9155" stroke-dasharray="{max(pct - gap, 0.4):.2f} '
                 f'{100 - max(pct - gap, 0.4):.2f}" stroke-dashoffset="{start:.2f}"><title>{esc(name)}: {pct:g}%</title></circle>')
        start -= pct
    label = esc(", ".join(f"{name} {pct:g}%" for name, pct in shown))
    return (f'<svg class="pc-donut" viewBox="0 0 42 42" role="img" aria-label="{esc(caption)}: {label}">{arcs}'
            f'<text x="21" y="21.5" font-size="7" font-weight="800">{esc(center)}</text>'
            f'<text x="21" y="26" font-size="3.2">{esc(caption)}</text></svg>')


def deposit_table_html(rows: list[tuple[str, str, float, str]], total: float) -> str:
    """הטבלה של ההפקדה החודשית, בהצעה ובדוח החודשי. rows: (רכיב, סוג הנכס לצבע, סכום, למה). מעליה פס מוערם.
    העיגול לתצוגה שומר על הסכום: השורות מסתכמות בדיוק לסך שבתחתית."""
    rows = [r for r in rows if r[2]]
    amounts = rounded_to_total([r[2] for r in rows], total)
    shares = rounded_to_total([100 * r[2] / total for r in rows], 100, 2)
    bar = "".join(f'<i class="{_color(asset)}" style="flex:{share:g}" title="{esc(name)}: {share:g}%"></i>'
                  for (name, asset, _, _), share in zip(rows, shares))
    body = "".join(
        f'<tr><td><span class="pc-swatch {_color(asset)}"></span>{esc(name)}</td><td>{_num(f"{share:g}%")}</td>'
        f"<td>{_num(format_money(amount))}</td><td>{esc(why)}</td></tr>"
        for (name, asset, _, why), share, amount in zip(rows, shares, amounts))
    return (f'<div class="pc-deposit-box"><div class="pc-stackbar" aria-hidden="true">{bar}</div><table class="pc-table pc-deposit">'
            "<thead><tr><th>רכיב</th><th>אחוז</th><th>סכום לחודש</th><th>למה</th></tr></thead>"
            f'<tbody>{body}</tbody><tfoot><tr><td>סך הכול</td><td>{_num("100%")}</td><td>{_num(format_money(total))}</td><td></td></tr>'
            "</tfoot></table></div>")


def _proposal_deposit(p: Proposal) -> str:
    """החלוקה של ההפקדה החודשית לפי ההצעה. ריק כשאין הפקדה או תמהיל."""
    if p.capital is None or not p.capital.monthly_deposit:
        return ""
    return deposit_table_html([(line.asset_class, line.asset_class, line.monthly_amount or 0, ASSET_WHY[line.asset_class])
                               for line in p.capital.allocation], p.capital.monthly_deposit)


def _opening(p: Proposal) -> str:
    """משפט הפתיחה, בעברית פשוטה. רק מה שכבר חושב ב-proposal.py."""
    s, c = p.safety, p.capital
    if s is not None and s.reduce_debt_first:
        return "ההחזר החודשי על החובות שלך גבוה ביחס להכנסה, ולכן כדאי קודם להקטין אותו, ורק אחר כך להשקיע."
    if s is not None and s.shortfall:
        pace = f" בקצב ההפקדה שלך זה ייקח בערך {_months(s.months_to_fill)}." if s.months_to_fill else ""
        return (f"קודם בונים כרית ביטחון: חסרים בה {format_money(s.shortfall)}.{pace} "
                "רק אחרי שהיא מלאה, מתחילים להשקיע את הכסף של כל חודש.")
    if c is None:
        return "עוד אי אפשר להשלים את ההצעה, כי חסרים כמה פרטים."
    mix = ("הכול הולך לאפיקים רגועים, בלי מניות." if not c.equity_percent else
           "הכול הולך למניות, שעולות ויורדות לאורך הדרך." if c.equity_percent == 100 else
           f"{c.equity_percent:g}% הולכים למניות, שעולות ויורדות לאורך הדרך, והשאר לאפיקים רגועים יותר.")
    full = "כרית הביטחון שלך מלאה, ולכן אפשר להשקיע. " if s is not None and s.shortfall == 0 else ""
    return full + mix


NO_EMERGENCY_WHY = {"monthly_expenses": "לא ידוע לנו כמה אתה מוציא בחודש", "liquid_savings": "לא ידוע לנו כמה כסף נזיל יש לך"}


def _safety_card(p: Proposal) -> str:
    s = p.safety
    why = " וגם ".join(text for field, text in NO_EMERGENCY_WHY.items() if field in p.missing)
    out = _row("קרן חירום", "") + f'<div class="pc-empty">לא חושבה: {esc(why)}.</div>' if why else ""
    if DEBTS_UNKNOWN_NOTE in p.notes:
        out += f'<div class="pc-empty">{esc(DEBTS_UNKNOWN_NOTE)}</div>'
    if s is None:
        return out or NOT_COMPUTED
    if s.emergency_target_months is not None and s.emergency_target_amount:
        covered = s.emergency_target_amount - (s.shortfall or 0)
        out += (f'<div class="pc-key">{"חסרים " + _num(format_money(s.shortfall)) if s.shortfall else "הקרן מלאה"}</div>'
               + _track(100 * covered / s.emergency_target_amount)
               + f'<div class="pc-ends"><span>יש {_num(format_money(covered))} מתוך {_num(format_money(s.emergency_target_amount))}</span></div>'
               + _row("היעד", _value(f"{_months(s.emergency_target_months)} של הוצאות")))
        if s.current_months is not None:
            out += _row("הכסף הנזיל היום מכסה", _value(_months(int(s.current_months))))
        if s.months_to_fill:
            out += _row("הקרן תתמלא בעוד", _value(f"כ-{s.months_to_fill} חודשים" if s.months_to_fill > 2 else _months(s.months_to_fill)))
    if s.debt_ratio:
        out += _row("החזרי הלוואות מתוך הנטו", _value(f"{s.debt_ratio:.0%}"))
    return out + (f"<h4>מה עושים קודם</h4>{_bullets(s.steps)}" if s.steps else "")


def _capital_card(p: Proposal) -> str:
    c = p.capital
    if c is None:
        return NOT_COMPUTED
    if c.liquid_surplus:
        head = f'<div class="pc-key">{_num(format_money(c.liquid_surplus))} להשקעה</div><div class="pc-empty">מה שנשאר מהכסף הנזיל מעבר לקרן החירום.</div>'
    elif c.liquid_surplus == 0:
        head = '<div class="pc-key">עוד אין עודף להשקעה</div><div class="pc-empty">כל הכסף הנזיל שייך כרגע לקרן החירום. זו החלוקה להמשך.</div>'
    else:
        head = '<div class="pc-empty">זו החלוקה המוצעת. כדי לחשב סכומים חסרים נתונים.</div>'
    lines = [line for line in c.allocation if line.percent]
    amounts = (rounded_to_total([line.existing_amount or 0 for line in lines], c.liquid_surplus) if c.liquid_surplus
               else [None] * len(lines))
    legend = "".join(
        f'<div><span><span class="pc-swatch {_color(line.asset_class)}"></span>{esc(line.asset_class)}</span>'
        f'{_num(f"{line.percent:g}%")}{f"<b>{_num(format_money(a))}</b>" if a is not None else "<span></span>"}</div>'
        for line, a in zip(lines, amounts))
    return (head + donut_html([(line.asset_class, line.percent) for line in lines], f"{c.equity_percent:g}%", "במניות")
            + f'<div class="pc-legend">{legend}</div>')


def _goal_card(goal: GoalMix) -> str:
    """כרטיס קטן למטרה אחת: האופק, החלק מההפקדה והתמהיל שלה."""
    lines = [(name, goal.percents[name]) for name in ASSET_CLASSES if goal.percents[name]]
    bar = "".join(f'<i class="{_color(name)}" style="flex:{pct:g}" title="{esc(name)}: {pct:g}%"></i>' for name, pct in lines)
    legend = "".join(f'<div><span><span class="pc-swatch {_color(name)}"></span>{esc(name)}</span>{_num(f"{pct:g}%")}<span></span></div>'
                     for name, pct in lines)
    share = _num(f"{goal.share:g}%") + (f" ({_num(format_money(goal.monthly_amount))} בחודש)" if goal.monthly_amount else "")
    target = _row("סכום היעד", _value(format_money(goal.target_amount))) if goal.target_amount else ""
    return (f'<div class="pc-card pc-goal"><h4 class="pc-step">{esc(goal.description)}</h4>'
            + _row("בעוד", _value("שנה אחת" if goal.years == 1 else "שנתיים" if goal.years == 2 else f"{goal.years} שנים"))
            + _row("חלק מההפקדה", f'<span class="pc-value">{share}</span>') + target
            + f'<div class="pc-stackbar" aria-hidden="true">{bar}</div><div class="pc-legend">{legend}</div></div>')


def _goal_cards(p: Proposal) -> str:
    """כרטיס לכל מטרה, מתחת לגרף ולטבלה של התמהיל הכולל. מטרה אחת: אין כרטיסים."""
    if not p.goals:
        return ""
    return ('<div class="pc-card"><div class="pc-card-head"><h3>החלוקה לפי מטרה</h3></div><div class="pc-empty">'
            "התמהיל למעלה הוא הממוצע של המטרות, לפי החלק של כל אחת בהפקדה. הדוח החודשי עובד לפיו, בלי מעקב נפרד לכל מטרה."
            f'</div></div><div class="pc-goals">{"".join(map(_goal_card, p.goals))}</div>')


TRACK_WHY = {
    "100% מנייתי": "כל הכסף במניות. עולה ויורד, ויש הרבה שנים עד הפרישה",
    "מנייתי": "רוב הכסף במניות",
    "כללי": "שילוב של מניות ואפיקים רגועים יותר",
    'אג"ח/שמרני': "בעיקר אפיקים רגועים",
}


def _pension_card(p: Proposal) -> str:
    if p.pension is None:
        return NOT_COMPUTED
    track, study = p.pension.pension_track, p.pension.study_fund_track
    rows = [("קרן פנסיה", track), ("קרן השתלמות", study)]
    why = dict.fromkeys(TRACK_WHY[t] for t in (track, study) if t in TRACK_WHY)
    return ("".join(_row(label, _value(f"מסלול {t}")) for label, t in rows)
            + "".join(f'<div class="pc-empty">{esc(w)}.</div>' for w in why)
            + '<div class="pc-empty">זה סוג המסלול, ולא קופה או חברה מסוימת.</div>')


def proposal_html(p: Proposal) -> str:
    """ההצעה הבסיסית: פתיחה, שלושה חלקים, וטבלת ההפקדה החודשית. כל המספרים כבר חושבו ב-proposal.py.
    ההסבר על מה היא מבוססת נמצא בבלוק שאחריה (adjustments_html)."""
    missing = ""
    if p.missing:
        labels = [PROFILE_FIELD_LABELS.get(m, m) for m in p.missing]
        missing = _card("מה חסר כדי להשלים את ההצעה", _bullets(labels))
    part = lambda title, inner: f'<div class="pc-card"><h4 class="pc-step">{esc(title)}</h4>{inner}</div>'
    deposit = _proposal_deposit(p)
    if deposit:
        wait = ('<div class="pc-empty">עד שקרן החירום מלאה, ההפקדות הולכות קודם אליה. אחרי זה, כך:</div>'
                if p.safety and p.safety.shortfall else "")
        deposit = _card("ההפקדה של כל חודש", wait + deposit)
    general = [n for n in p.notes if n != DEBTS_UNKNOWN_NOTE]  # מוצגת בכרטיס הביטחון
    notes = _card("כדאי לדעת", _bullets(general)) if general else ""
    return ('<div class="pc-prop">' + missing + (
        f'<div class="pc-card"><div class="pc-card-head"><h3>ההצעה שלך</h3>{BASE_CHIP}</div>'
        f'<p class="pc-lead">{esc(_opening(p))}</p>'
        '<div class="pc-empty">חושב לפי הטופס והדיווחים החודשיים. ההחלטה שלך.</div></div>'
        '<div class="pc-three">' + part("1. ביטחון", _safety_card(p)) + part("2. ההון הקיים", _capital_card(p))
        + part("3. פנסיה והשתלמות", _pension_card(p)) + "</div>") + deposit + _goal_cards(p) + notes + "</div>")


# --- למה דווקא ההצעה הזאת: ההתאמה האישית (adjustments.py) ---
ADJUSTMENT_STATUS = {
    "pending": ('<span class="pc-chip pc-chip-wait">ממתינה לאישור שלך</span>',
                "היא מופיעה כאן, ואתה מחליט אם לאשר אותה. עד אז ההצעה הבסיסית היא זו שבתוקף."),
    "approved": ('<span class="pc-chip pc-chip-ok">אישרת: בתוקף</span>',
                 "אישרת אותה, ולכן הדוח החודשי והסוכן משתמשים בה. אפשר לחזור להצעה הבסיסית בכל רגע."),
}
NO_ADJUSTMENT_TEXT = "ההצעה מבוססת על הנתונים שהזנת, בלי התאמות אישיות."
FACTOR_TEXT = {
    "unstable_income": "ההכנסה שלך משתנה מחודש לחודש",
    "self_employed": "את/ה עצמאי/ת, וההכנסה יכולה להשתנות",
    "dependents": "יש מי שתלוי בהכנסה שלך",
    "high_debt_service": "ההחזר החודשי על החובות גבוה",
    "near_term_goal": "יש הוצאה גדולה או יעד בשנים הקרובות",
    "health_or_family_risk": "יש מצב בריאותי או משפחתי שעלול לפגוע בהכנסה",
}


def _reasons_details(p: Proposal) -> str:
    return f"<details><summary>על מה ההצעה מבוססת</summary>{_bullets(p.reasons)}</details>" if p.reasons else ""


def _before_after_rows(base: Proposal, adjusted: Proposal) -> str:
    rows = []
    shown = lambda text: esc(text) if any("א" <= c <= "ת" for c in text) else _num(text)  # "6 חודשים" נשאר מימין לשמאל

    def row(label, before, after):
        mark = ' style="font-weight:700"' if before != after else ""
        rows.append(f"<tr><td>{esc(label)}</td><td>{shown(before)}</td><td{mark}>{shown(after)}</td></tr>")

    if base.capital and adjusted.capital:
        row("מניות, סך הכול", f"{base.capital.equity_percent:g}%", f"{adjusted.capital.equity_percent:g}%")
        for b, a in zip(base.capital.allocation, adjusted.capital.allocation):
            if b.percent or a.percent:
                row(b.asset_class, f"{b.percent:g}%", f"{a.percent:g}%")
        if base.capital.liquid_surplus or adjusted.capital.liquid_surplus:
            row("כסף קיים להשקעה", *(format_money(c.liquid_surplus) if c.liquid_surplus else "אין"
                                      for c in (base.capital, adjusted.capital)))
    if base.safety and adjusted.safety and base.safety.emergency_target_months is not None:
        both = (base.safety, adjusted.safety)
        row("יעד קרן החירום", *(_months(s.emergency_target_months) for s in both))
        row("סכום היעד", *(format_money(s.emergency_target_amount) for s in both))
        row("חסר בקרן החירום", *(format_money(s.shortfall) if s.shortfall else "הקרן מלאה" for s in both))
    if base.safety and adjusted.safety and base.safety.steps and adjusted.safety.steps:
        first = [s.steps[0].split(":")[0] for s in (base.safety, adjusted.safety)]
        if first[0] != first[1]:
            row("הצעד הראשון", *first)
    return "".join(rows)


def adjustments_html(view: AdjustmentView, prefix: str = "") -> str:
    """סוף ההצעה: האם הוצעה התאמה אישית, למה, ומה היא משנה. נאמר שכלי AI התערב רק כשיש התאמה בפועל.
    כל המספרים חושבו ב-adjustments.py. הסיבות נכתבו על ידי המודל, ולכן הן עוברות escape ומוצגות כטקסט בלבד."""
    head = banner_html(prefix) if prefix else ""
    if view.status == "none" or view.adjustments is None or view.adjusted is None:
        return head + _card(WHY_TITLE, f"<p>{esc(NO_ADJUSTMENT_TEXT)}</p>{_reasons_details(view.base)}")
    adj = view.adjustments
    chip, explain = ADJUSTMENT_STATUS[view.status]
    factors = [FACTOR_TEXT[f] for f in adj.factors if f in FACTOR_TEXT]
    because = f"בגלל המצב שלך ({'; '.join(factors)})" if factors else "לפי הנתונים שלך"
    reasons = (f'<h4>מה כלי ה-AI ראה בנתונים שלך</h4>{_bullets(adj.reasons)}' if adj.reasons else "")
    replace = ('<div class="pc-empty">יש כבר התאמה מאושרת. אישור של זו יחליף אותה.</div>'
               if view.replaces_approved else "")
    table = (f'<table class="pc-table pc-compare"><thead><tr><th></th><th>{BASE_CHIP}</th><th>{ADJUSTED_CHIP}</th></tr></thead>'
             + _before_after_rows(view.base, view.adjusted) + "</table>")
    deposit = _proposal_deposit(view.adjusted)
    deposit = f"<details><summary>ההפקדה של כל חודש, לפי ההצעה המותאמת</summary>{deposit}</details>" if deposit else ""
    return head + (
        f'<div class="pc-card"><div class="pc-card-head"><h3>{WHY_TITLE}</h3>{chip}</div>'
        f"<p>ההצעה הבסיסית נבנתה לפי הכללים שלנו. {esc(because)} כלי AI הציע התאמה אישית. {esc(explain)}</p>"
        + reasons + replace
        + f"<h4>מה משתנה</h4>{table}{deposit}{_reasons_details(view.adjusted)}"
        '<div class="pc-empty">הקוד מגביל את ההתאמה לשינוי קטן, ומחשב את כל המספרים. ההחלטה תמיד שלך.</div></div>')


WHY_TITLE = "למה דווקא ההצעה הזאת"


# --- דיווח חודשי (proposal.monthly_report) ---
def monthly_report_html(r: MonthlyReport, safety: SafetySection | None = None) -> str:
    """מה לעשות עם הסכום להשקעה החודש, ולמה. כל המספרים חושבו ב-monthly.py. safety: קרן החירום אחרי הדיווח."""
    a = r.allocation
    rows = [(f"קרן חירום ({a.emergency_asset_class})", a.emergency_asset_class, a.emergency_amount, EMERGENCY_WHY)]
    rows += [(line.asset_class, line.asset_class, line.amount, ASSET_WHY[line.asset_class]) for line in a.lines or []]
    rows.append(("לא חולק (חסרים נתונים)", "", a.unallocated, UNALLOCATED_WHY))
    top = (f'<div class="pc-big"><p>מה לעשות עם הכסף של {esc(month_label(r.period))}</p>'
           f'<div class="pc-total">{format_money(r.set_aside)}</div>'
           + (f"<p>מתוכנן: הסכומים ייכנסו למצב שלך כשיגיע {esc(month_label(r.period))}.</p>" if is_planned(r.period) else "")
           + cushion_html(safety) + "</div>" + _card("לאן הולך הכסף", deposit_table_html(rows, r.set_aside)))

    def shared(label, own, partner, total):
        """שורה לכל סכום. בלי סכום של בן/בת הזוג שורה אחת, וסכום 0 לא מוצג."""
        rows = ([(label, total)] if not partner else
                [(f"{label}: שלך", own), (f"{label}: בן/בת הזוג", partner), (f"{label}: משותף", total)])
        return [(name, format_money(amount)) for name, amount in rows if amount]

    facts = [*shared("נטו", r.net, r.partner_net, r.household_net),
             *shared("הפקדה לפנסיה", r.pension_contributions, r.partner_pension, r.total_pension),
             *shared("הפקדה להשתלמות", r.study_fund_contributions, r.partner_study_fund, r.total_study_fund)]
    if r.percent_base:
        facts.append(("האחוז חושב על", r.percent_base))
    facts += [("נשאר להוצאות", format_money(r.free_to_spend)),
              ("סך החיסכון החודש", format_money(r.total_saved_this_month))]
    missing = ("<h4>מה חסר בפרופיל</h4>" + _bullets([PROFILE_FIELD_LABELS.get(m, m) for m in a.missing])
               if a.missing else "")
    return top + _card(f"דיווח חודשי: {month_label(r.period)}", (
        "".join(_row(label, _value(value)) for label, value in facts) + missing
        + f"<details><summary>למה דווקא ככה</summary>{_bullets(a.reasons)}</details>"
        '<div class="pc-empty">הצעה לאישור, בסוגי נכסים. לא בוצע כלום, ואין הצעות מכירה.</div>'))
