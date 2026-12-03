import argparse
import inspect
import os
import sys

import gradio as gr

from portfolio_copilot.adjustments import (adjustment_view, adjustments_enabled, approve, approved_adjustments,
                                           propose_adjustment, reject)
from portfolio_copilot.agent import chat_step, read_payslip, suggest_proposal_adjustments
from portfolio_copilot.db import ALL_HISTORY, Store
from portfolio_copilot.monthly import default_savings_percent, emergency_deposited, monthly_report
from portfolio_copilot.proposal import build_proposal
from portfolio_copilot.schemas import InvestorProfile
from portfolio_copilot.situation import load_situation
from portfolio_copilot.ui import (CSS, adjustments_html, banner_html, hero_html, intake_progress_html, payslip_status_html,
                                  monthly_report_html, profile_html, proposal_html, salary_history_html,
                                  situation_html, stages_html, supported)

USER_NAME = "demo"  # בהמשך אפשר להחליף בהתחברות אמיתית; כל הקוד כבר עובד לפי user_id
# --share: הסיסמה (וגם שם המשתמש, אם הוגדר) נקראים מ-.env ולא כתובים בקוד
SHARE_PASSWORD_ENV = "SHARE_PASSWORD"
SHARE_USERNAME_ENV = "SHARE_USERNAME"
DEFAULT_SHARE_USERNAME = "family"
NOCHANGE = getattr(gr, "skip", gr.update)
SUGGESTIONS = [
    "מה ההצעה שלי ולמה?",
    "כמה חסר לי בקרן החירום?",
    "איך כדאי לחלק השקעה של 2,000 ₪ החודש?",
    "איזה מסלול מתאים לי בפנסיה ובהשתלמות?",
]
INTAKE_GREETING = ("שלום! אני Portfolio Copilot. כמה שאלות קצרות, אחת בכל פעם, כדי שהתוכנית תתאים לך. "
                   "אפשר לתקן כל פרט בהמשך השיחה. נתחיל: מה הגיל שלך?")
INTAKE_DONE_GREETING = "הפרופיל שלך כבר מלא. אפשר לעדכן כאן כל פרט, או לעבור לשלב הבא."


# ---------- מצב ושלבים ----------
def stage_flags(store: Store, user_id: int) -> dict:
    """היכרות ו"המצב שלי" בוצעו כשהפרופיל מלא, ואז נפתח הניהול החודשי. הוא בוצע אחרי דיווח חודשי ראשון."""
    profile_complete = not store.load_profile(user_id).missing_fields()
    return {
        "intake": profile_complete,
        "picture": profile_complete,
        "monthly": profile_complete and bool(store.list_salary_events(user_id)),
    }


# ---------- שיחה עם הסוכן (משותף לשלב 1 ולטאב הצד) ----------
def chat_turn(store: Store, user_id: int, user_input: str, chat_history, profile_state):
    """תור אחד מול הסוכן. הפרופיל מתעדכן רק דרך הכלים שהסוכן מפעיל, ונשמר בסוף התור."""
    chat_history = list(chat_history or [])
    if profile_state is None:
        profile_state = store.load_profile(user_id)
    chat_history.append({"role": "user", "content": user_input})
    try:
        bot_reply, updated_profile = chat_step(chat_history, profile_state, store, user_id)
    except Exception as e:
        bot_reply = f"שגיאה בתקשורת עם הסוכן: {e}"
        updated_profile = profile_state
    chat_history.append({"role": "assistant", "content": bot_reply})
    store.save_profile(user_id, updated_profile)
    return chat_history, updated_profile


# ---------- שלב 1: שיחת היכרות ----------
def intake_opening(profile: InvestorProfile) -> list[dict]:
    """ההודעה הראשונה בשיחה. נכתבת בקוד, בלי קריאה למודל."""
    text = INTAKE_DONE_GREETING if not profile.missing_fields() else INTAKE_GREETING
    return [{"role": "assistant", "content": text}]


def intake_panel_html(profile: InvestorProfile) -> str:
    return intake_progress_html(profile) + profile_html(profile)


def make_intake_chat_handler(store: Store, user_id: int):
    """שלב 1 לפי תרחיש 2: הסוכן שואל שאלה אחת בכל פעם ושומר את הפרופיל דרך הכלים, עד שהוא מלא."""
    def send(user_input, chat_history, profile_state):
        if not user_input or not user_input.strip():
            profile = profile_state if profile_state is not None else store.load_profile(user_id)
            return ("", chat_history, profile, intake_panel_html(profile), profile_html(profile),
                    stages_html(stage_flags(store, user_id)))
        history, profile = chat_turn(store, user_id, user_input, chat_history, profile_state)
        return ("", history, profile, intake_panel_html(profile), profile_html(profile),
                stages_html(stage_flags(store, user_id)))

    return send


# ---------- שלב 2: המצב שלי ----------
def current_situation(store: Store, user_id: int) -> dict:
    """תמונת המצב: הפרופיל ועוד כל הדיווחים החודשיים. ההיסטוריה נקראת כאן ומועברת ל-situation.py."""
    return load_situation(store, user_id, store.list_salary_events(user_id, limit=ALL_HISTORY))


def make_refresh_handler(store: Store, user_id: int):
    def refresh():
        return situation_html(current_situation(store, user_id)), stages_html(stage_flags(store, user_id))

    return refresh


def make_proposal_handler(store: Store, user_id: int):
    """קבל הצעה: הפרופיל השמור -> build_proposal (קוד בלבד) -> HTML."""
    def show():
        return proposal_html(build_proposal(store.load_profile(user_id)))

    return show


# ---------- התאמות מוצעות (adjustments.py): ה-LLM מציע, הקוד מחליט, המשתמש מאשר ----------
APPROVED_MSG = "✅ אישרת את ההצעה המותאמת. מעכשיו הדוח החודשי והסוכן משתמשים בה."
REJECTED_MSG = "ההצעה הבסיסית בתוקף. ההתאמה לא נשמרה."
NOTHING_PENDING_MSG = "❌ אין התאמה שממתינה לאישור. לחץ קודם על \"קבל הצעה\"."


def _adjustment_view(store: Store, user_id: int, pending):
    profile = store.load_profile(user_id)
    return adjustment_view(build_proposal(profile), profile, pending, approved_adjustments(store, user_id))


def make_adjustments_handler(store: Store, user_id: int):
    """אחרי "קבל הצעה": הצעת התאמה (propose_adjustment, קריאה אחת ל-LLM) לצד ההצעה הבסיסית.
    מחזיר (HTML, ההתאמה שממתינה לאישור או None). השכבה כבויה: ריק, בלי קריאה ל-LLM."""
    def suggest():
        if not adjustments_enabled():
            return "", None
        profile = store.load_profile(user_id)
        pending = propose_adjustment(profile, build_proposal(profile), suggest_proposal_adjustments)
        return adjustments_html(_adjustment_view(store, user_id, pending)), pending

    return suggest


def make_approve_handler(store: Store, user_id: int):
    """כפתור "אשר": רק כאן התאמה נכנסת לתוקף. נשמרת ב-Store עם הסיבות. הפרופיל לא משתנה."""
    def approve_pending(pending):
        if pending is None or not adjustments_enabled():
            return adjustments_html(_adjustment_view(store, user_id, None), prefix=NOTHING_PENDING_MSG), None
        approve(store, user_id, pending)
        return adjustments_html(_adjustment_view(store, user_id, None), prefix=APPROVED_MSG), None

    return approve_pending


def make_reject_handler(store: Store, user_id: int):
    """כפתור "השאר בסיסית": מוחק התאמה ממתינה וגם התאמה מאושרת, אם יש."""
    def reject_all(_pending=None):
        reject(store, user_id)
        return adjustments_html(_adjustment_view(store, user_id, None), prefix=REJECTED_MSG), None

    return reject_all


# ---------- ניהול חודשי ----------
PERCENT_MODE, FIXED_MODE = "אחוז מהנטו", "סכום קבוע בשקלים"
AMOUNT_MODES = {PERCENT_MODE: "percent", FIXED_MODE: "fixed"}
AMOUNT_LABEL = "אחוז מהנטו שלך (או מהנטו המשותף, אם הוזן נטו בן/בת הזוג), או סכום בשקלים"
PARTNER_COMPONENTS = 4  # נטו, פנסיה, השתלמות ותלוש של בן/בת הזוג


def make_monthly_defaults_handler(store: Store, user_id: int):
    """ערכי פתיחה לדף הניהול החודשי מהפרופיל: מצב "אחוז מהנטו", האחוז מהראיון (או ריק) עם הסבר,
    ושדות בן/בת הזוג רק למי שנשוי/בזוגיות. בלי חישוב משלו."""
    def defaults():
        profile = store.load_profile(user_id)
        pct = default_savings_percent(profile)
        shown = profile.is_partnered()
        return (gr.update(value=PERCENT_MODE), gr.update(value=pct.value, info=pct.explanation),
                *[gr.update(visible=shown) for _ in range(PARTNER_COMPONENTS)])

    return defaults


def make_monthly_handler(store: Store, user_id: int):
    """דיווח חודשי: הפרופיל השמור + מה שהוזן + מה שכבר הופנה לקרן החירום בהיסטוריה
    -> monthly_report (קוד בלבד) -> HTML, ונשמר בהיסטוריה."""
    def run(net, pension, study, mode_label, value, partner_net=None, partner_pension=None, partner_study=None):
        try:
            already = emergency_deposited(store.list_salary_events(user_id, limit=ALL_HISTORY))
            report = monthly_report(store.load_profile(user_id), net, pension, study,
                                    AMOUNT_MODES.get(mode_label, ""), value,
                                    partner_net=partner_net, already_in_emergency=already,
                                    partner_pension=partner_pension, partner_study_fund=partner_study,
                                    adjustments=approved_adjustments(store, user_id))
        except ValueError as e:
            return salary_history_html(store.list_salary_events(user_id), prefix=f"❌ {e}")
        store.add_salary_event(user_id, report.model_dump(mode="json"))
        return monthly_report_html(report) + salary_history_html(store.list_salary_events(user_id))

    return run


def _read_payslip(store: Store, user_id: int, file):
    """קורא תלוש בקוד הקיים ושומר אותו. מחזיר (המסמך שנקרא, None) או (None, הודעת שגיאה)."""
    try:
        doc = read_payslip(getattr(file, "name", file))
    except Exception as e:
        return None, banner_html(f"❌ {e}")
    store.save_document(user_id, doc)
    return doc, None


PAYSLIP_OK = "✅ התלוש נקרא והשדות מולאו. בדוק אותם לפני החישוב."
PARTNER_PAYSLIP_OK = "✅ התלוש של בן/בת הזוג נקרא. האחוז יחושב על הנטו המשותף."


def make_payslip_handler(store: Store, user_id: int, success_message: str = PAYSLIP_OK):
    """העלאת תלוש (אופציונלי), שלך או של בן/בת הזוג (success_message=PARTNER_PAYSLIP_OK): נקרא, נשמר,
    וממלא נטו, פנסיה והשתלמות. אפשר לתקן לפני החישוב. התלוש לא משנה את הפרופיל."""
    def upload(file):
        if not file:
            return NOCHANGE(), NOCHANGE(), NOCHANGE(), ""
        doc, error = _read_payslip(store, user_id, file)
        if error:
            return NOCHANGE(), NOCHANGE(), NOCHANGE(), error
        s = doc["summary"]
        return (s.get("net_to_bank"), s.get("pension_monthly_total"), s.get("study_fund_monthly_total"),
                payslip_status_html(success_message, doc.get("warnings")))

    return upload


# ---------- צ'אט: כלי צדדי ----------
def make_chat_handler(store: Store, user_id: int):
    def user_message(user_input, chat_history, profile_state):
        if not user_input or not user_input.strip():
            return "", chat_history, profile_state, profile_html(profile_state)
        chat_history, updated_profile = chat_turn(store, user_id, user_input, chat_history, profile_state)
        return "", chat_history, updated_profile, profile_html(updated_profile)

    return user_message


# ---------- בניית הממשק ----------
def build_demo(store: Store, user_id: int):
    """בונה את הממשק. מחזיר (demo, launch_kwargs)."""
    theme = gr.themes.Soft(primary_hue="indigo", neutral_hue="slate",
                           font=[gr.themes.GoogleFont("Heebo"), "Segoe UI", "Arial", "sans-serif"])
    style = {"theme": theme, "css": CSS}
    if "css" in inspect.signature(gr.Blocks.launch).parameters:
        blocks_kwargs, launch_kwargs = {}, dict(style)
    else:
        blocks_kwargs, launch_kwargs = dict(style), {}

    initial_profile = store.load_profile(user_id)

    with gr.Blocks(title="Portfolio Copilot", **supported(gr.Blocks, **blocks_kwargs)) as demo:
        gr.HTML(f"<style>{CSS}</style>" + hero_html())
        stages_display = gr.HTML(stages_html(stage_flags(store, user_id)))
        profile_state = gr.State(initial_profile)

        with gr.Tabs() as tabs:
            # --- 1. היכרות ---
            with gr.Tab("1. היכרות", id="intake"):
                gr.HTML('<div class="pc-card"><div class="pc-card-head"><h3>שיחת היכרות</h3></div><div class="pc-empty">'
                        'הסוכן ישאל שאלה אחת בכל פעם עד שהפרופיל מלא. כל פרט נבדק ונשמר בקוד, '
                        'ורמת הסיכון נקבעת רק אחרי שתאשר אותה.</div></div>')
                with gr.Row(equal_height=False):
                    with gr.Column(scale=5):
                        intake_chatbot = gr.Chatbot(**supported(
                            gr.Chatbot, value=intake_opening(initial_profile), label="שיחת היכרות", height=440, rtl=True))
                        with gr.Row():
                            intake_msg = gr.Textbox(**supported(gr.Textbox, placeholder="כתוב תשובה ולחץ Enter...", show_label=False,
                                                                container=False, scale=6, lines=1, max_lines=4, rtl=True))
                            intake_send = gr.Button("שליחה", variant="primary", scale=1)
                        to_picture_btn = gr.Button("המשך לשלב הבא: המצב שלי", variant="secondary")
                    with gr.Column(scale=3):
                        intake_panel = gr.HTML(intake_panel_html(initial_profile))

            # --- 2. המצב שלי ---
            with gr.Tab("2. המצב שלי", id="picture"):
                gr.HTML('<div class="pc-card"><div class="pc-card-head"><h3>כל המידע במקום אחד</h3></div><div class="pc-empty">'
                        'הנתונים מגיעים משיחת ההיכרות.</div></div>')
                picture_display = gr.HTML(situation_html(current_situation(store, user_id)))
                with gr.Row():
                    refresh_btn = gr.Button("רענן תמונת מצב", variant="secondary")
                    to_monthly_btn = gr.Button("המשך לניהול חודשי", variant="primary")
                proposal_btn = gr.Button("קבל הצעה", variant="primary")
                proposal_display = gr.HTML("")
                # התאמות מוצעות: מוצגות לצד ההצעה הבסיסית, ונכנסות לתוקף רק באישור. הדגל כבוי: לא מוצגות בכלל
                adjustments_on = adjustments_enabled()
                pending_adjustment = gr.State(None)
                adjustment_display = gr.HTML("", visible=adjustments_on)
                with gr.Row(visible=adjustments_on):
                    approve_btn = gr.Button("אשר את ההצעה המותאמת", variant="primary")
                    reject_btn = gr.Button("השאר את ההצעה הבסיסית", variant="secondary")

            # --- 3. ניהול חודשי ---
            with gr.Tab("3. ניהול חודשי", id="monthly") as monthly_tab:
                gr.HTML('<div class="pc-card"><div class="pc-card-head"><h3>דיווח חודשי</h3></div><div class="pc-empty">'
                        'הזן את נתוני החודש, או העלה תלוש שימלא אותם. רמת הסיכון והתמהיל נלקחים מהפרופיל.<br>'
                        'האחוז ההתחלתי מחושב מהראיון: ההפקדה החודשית חלקי הנטו שלך, ולנשוי/ה או בזוגיות שמסר/ה '
                        'הכנסת בן/בת זוג, חלקי הנטו המשותף. כשמזינים החודש נטו של בן/בת הזוג, האחוז חל על הנטו המשותף.'
                        '</div></div>')
                payslip_in = gr.File(label="תלוש שכר PDF (לא חובה)", file_types=[".pdf"])
                payslip_status = gr.HTML("")
                with gr.Row():
                    net_in = gr.Number(label="נטו החודש (₪)")
                    pension_m_in = gr.Number(label="הפקדה לפנסיה (₪)")
                    study_m_in = gr.Number(label="הפקדה להשתלמות (₪)")
                monthly_profile = store.load_profile(user_id)
                partner_shown = monthly_profile.is_partnered()
                default_pct = default_savings_percent(monthly_profile)
                partner_slip_in = gr.File(label="תלוש של בן/בת הזוג PDF (לא חובה)", file_types=[".pdf"],
                                          visible=partner_shown)
                with gr.Row():
                    partner_net_in = gr.Number(label="נטו בן/בת הזוג החודש (₪, לא חובה)", visible=partner_shown)
                    partner_pension_in = gr.Number(label="פנסיה בן/בת הזוג החודש (₪, לא חובה)", visible=partner_shown)
                    partner_study_in = gr.Number(label="השתלמות בן/בת הזוג החודש (₪, לא חובה)", visible=partner_shown)
                partner_status = gr.HTML("")
                with gr.Row():
                    amount_mode_in = gr.Radio(list(AMOUNT_MODES), value=PERCENT_MODE, label="כמה להשקיע החודש")
                    amount_in = gr.Number(**supported(gr.Number, label=AMOUNT_LABEL, value=default_pct.value,
                                                      info=default_pct.explanation))
                salary_btn = gr.Button("חשב חלוקה", variant="primary")
                salary_display = gr.HTML(salary_history_html(store.list_salary_events(user_id)))
                to_chat_btn = gr.Button("יש לי שאלה? דבר עם הסוכן", variant="secondary")

            # --- שאל את הסוכן ---
            with gr.Tab("שאל את הסוכן", id="chat"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=5):
                        chatbot = gr.Chatbot(**supported(
                            gr.Chatbot, label="שיחה", height=480, rtl=True,
                            placeholder="<strong>שאלות על ההצעה, קרן החירום או ההשקעה החודשית</strong><br>הסוכן מכיר את הפרופיל שלך, והמספרים מחושבים בקוד."))
                        with gr.Row():
                            suggestion_buttons = [gr.Button(t, size="sm", variant="secondary", elem_classes="pc-suggest") for t in SUGGESTIONS]
                        with gr.Row():
                            msg_input = gr.Textbox(**supported(gr.Textbox, placeholder="כתוב כאן הודעה ולחץ Enter...", show_label=False,
                                                               container=False, scale=6, lines=1, max_lines=4, rtl=True))
                            send_btn = gr.Button("שליחה", variant="primary", scale=1)
                        clear_btn = gr.Button("שיחה חדשה", size="sm", variant="secondary")
                    with gr.Column(scale=3):
                        profile_display = gr.HTML(profile_html(initial_profile))

        # --- חיווט ---
        intake_chat = make_intake_chat_handler(store, user_id)
        intake_outputs = [intake_msg, intake_chatbot, profile_state, intake_panel, profile_display, stages_display]
        intake_send.click(fn=intake_chat, inputs=[intake_msg, intake_chatbot, profile_state], outputs=intake_outputs)
        intake_msg.submit(fn=intake_chat, inputs=[intake_msg, intake_chatbot, profile_state], outputs=intake_outputs)
        refresh = make_refresh_handler(store, user_id)
        to_picture_btn.click(fn=lambda: gr.Tabs(selected="picture"), inputs=None, outputs=tabs).then(
            fn=refresh, inputs=None, outputs=[picture_display, stages_display])
        refresh_btn.click(fn=refresh, inputs=None, outputs=[picture_display, stages_display])
        proposal_click = proposal_btn.click(fn=make_proposal_handler(store, user_id), inputs=None,
                                            outputs=proposal_display)
        if adjustments_on:
            # קודם ההצעה הבסיסית (מיד, בלי LLM), ואז ההתאמה המוצעת לצידה
            proposal_click.then(fn=make_adjustments_handler(store, user_id), inputs=None,
                                outputs=[adjustment_display, pending_adjustment])
            approve_btn.click(fn=make_approve_handler(store, user_id), inputs=pending_adjustment,
                              outputs=[adjustment_display, pending_adjustment])
            reject_btn.click(fn=make_reject_handler(store, user_id), inputs=pending_adjustment,
                             outputs=[adjustment_display, pending_adjustment])
        monthly_defaults = make_monthly_defaults_handler(store, user_id)
        defaults_outputs = [amount_mode_in, amount_in, partner_net_in, partner_pension_in, partner_study_in,
                            partner_slip_in]
        to_monthly_btn.click(fn=lambda: gr.Tabs(selected="monthly"), inputs=None, outputs=tabs).then(
            fn=monthly_defaults, inputs=None, outputs=defaults_outputs)
        monthly_tab.select(fn=monthly_defaults, inputs=None, outputs=defaults_outputs)
        to_chat_btn.click(fn=lambda: gr.Tabs(selected="chat"), inputs=None, outputs=tabs)
        salary_btn.click(fn=make_monthly_handler(store, user_id),
                         inputs=[net_in, pension_m_in, study_m_in, amount_mode_in, amount_in, partner_net_in,
                                 partner_pension_in, partner_study_in],
                         outputs=salary_display).then(
            fn=refresh, inputs=None, outputs=[picture_display, stages_display])
        partner_slip_in.upload(fn=make_payslip_handler(store, user_id, PARTNER_PAYSLIP_OK), inputs=partner_slip_in,
                               outputs=[partner_net_in, partner_pension_in, partner_study_in, partner_status])
        payslip_in.upload(fn=make_payslip_handler(store, user_id), inputs=payslip_in,
                          outputs=[net_in, pension_m_in, study_m_in, payslip_status])

        chat = make_chat_handler(store, user_id)
        chat_outputs = [msg_input, chatbot, profile_state, profile_display]
        send_btn.click(fn=chat, inputs=[msg_input, chatbot, profile_state], outputs=chat_outputs)
        msg_input.submit(fn=chat, inputs=[msg_input, chatbot, profile_state], outputs=chat_outputs)
        for button, text in zip(suggestion_buttons, SUGGESTIONS):
            button.click(fn=lambda t=text: t, inputs=None, outputs=msg_input)
        clear_btn.click(fn=lambda: [], inputs=None, outputs=chatbot)

    return demo, supported(gr.Blocks.launch, inbrowser=True, **launch_kwargs)

def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Portfolio Copilot")
    parser.add_argument("--fresh", action="store_true",
                        help="מסד נתונים בזיכרון בלבד: כל הרצה מתחילה נקייה ושום דבר לא נשמר ב-data/portfolio.db")
    parser.add_argument("--share", action="store_true",
                        help=f"קישור ציבורי (Gradio share) עם סיסמה מ-{SHARE_PASSWORD_ENV}. בלי הדגל: מקומי בלבד")
    return parser.parse_args(argv)


def share_settings(share: bool, env=None) -> dict:
    """הגדרות השיתוף ל-launch. בלי --share: מקומי בלבד. עם --share: שם משתמש וסיסמה ממשתני סביבה
    (.env נטען ב-agent.py). אין סיסמה -> ValueError, והאפליקציה לא עולה."""
    if not share:
        return {"share": False}
    env = os.environ if env is None else env
    password = (env.get(SHARE_PASSWORD_ENV) or "").strip()
    if not password:
        raise ValueError(f"--share דורש סיסמה: הגדר {SHARE_PASSWORD_ENV} ב-.env. האפליקציה לא הופעלה.")
    username = (env.get(SHARE_USERNAME_ENV) or "").strip() or DEFAULT_SHARE_USERNAME
    return {"share": True, "auth": (username, password)}


def open_store(fresh: bool) -> Store:
    """עם --fresh: מסד בזיכרון שנעלם בסוף ההרצה. בלי: הקובץ הרגיל data/portfolio.db."""
    return Store(":memory:") if fresh else Store()


def utf8_console(*streams) -> None:
    """מעביר את הפלט ל-UTF-8, כדי שהדפסות בעברית לא ייכשלו ב-Windows (cp1252) כשהפלט מנותב לקובץ."""
    for stream in streams or (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def main(argv=None):
    utf8_console()
    args = parse_args(argv)
    try:
        sharing = share_settings(args.share)
    except ValueError as e:
        raise SystemExit(f"[app] {e}")
    store = open_store(args.fresh)
    if args.fresh:
        print("[app] --fresh: מסד נתונים בזיכרון. שום דבר מההרצה הזו לא יישמר.")
    user_id = store.get_or_create_user(USER_NAME)

    demo, launch_kwargs = build_demo(store, user_id)
    launch_kwargs.update(sharing)
    demo.launch(**launch_kwargs)


if __name__ == "__main__":
    main()