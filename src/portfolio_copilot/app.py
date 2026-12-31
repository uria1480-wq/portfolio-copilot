import argparse
import inspect
import os
import sys
from datetime import date

import gradio as gr

from portfolio_copilot.adjustments import (adjustment_view, adjustments_enabled, approve, approved_adjustments,
                                           propose_adjustment, reject)
from portfolio_copilot.agent import (chat_step, check_risk_choice, intake_chat, read_intake_text, read_payslip,
                                     suggest_proposal_adjustments)
from portfolio_copilot.db import ALL_HISTORY, Store
from portfolio_copilot.intake import (FORM_FIELDS, GOAL_BOXES, GOAL_FIELDS, GOAL_OTHER, MAX_GOAL_TEXT, goal_field,
                                      selected_goals, shares_note, split_shares, MAX_CHAT_MESSAGES, MAX_FREE_TEXT, TEXTS_DONE_KEY, apply_details,
                                      details_token, only_new, remove_detail,
                                      apply_form, deposit_field, deposit_is_manual, form_is_unsaved, details_warnings, form_values, messages_left, preview_profile, texts_for_llm)
from portfolio_copilot.monthly import (can_report, default_savings_percent, delete_report, edit_report,
                                       emergency_deposited, is_planned, is_too_old, month_choices, monthly_report,
                                       report_inputs)
from portfolio_copilot.proposal import build_proposal
from portfolio_copilot.risk_fit import keep_choice, save_notes
from portfolio_copilot.schemas import (CHILDREN_STATUSES, MAX_GOALS, EMPLOYMENT_OPTIONS, MARITAL_OPTIONS, MAX_LIFE_NOTE_LENGTH,
                                       MAX_LIFE_STAGE_TEXT, PARTNERED_STATUSES, UNKNOWN_BOXES, InvestorProfile, current_month)
from portfolio_copilot.situation import load_situation, with_reports
from portfolio_copilot.ui import (CSS, FORM_LABELS, adjustments_html, form_field_id, save_buttons, banner_html, deposit_note_html, details_html,
                                  form_errors_html, goal_title_html, shares_note_html, hero_html, intake_progress_html, month_label,
                                  monthly_report_html, payslip_gap_html, payslip_pair_html,
                                  payslip_status_html, preview_label_html, profile_html, proposal_html, save_notes_html, waiting_html, salary_history_html,
                                  situation_html, supported)

USER_NAME = "demo"  # בהמשך אפשר להחליף בהתחברות אמיתית; כל הקוד כבר עובד לפי user_id
# --share: הסיסמה (וגם שם המשתמש, אם הוגדר) נקראים מ-.env ולא כתובים בקוד
SHARE_PASSWORD_ENV = "SHARE_PASSWORD"
SHARE_USERNAME_ENV = "SHARE_USERNAME"
DEFAULT_SHARE_USERNAME = "family"
# לחיצה על תיבה שכתוב בה 0 מסמנת אותו, כדי שההקלדה תחליף אותו. מספר אחר לא מסומן
REPLACE_ZERO_JS = """() => document.addEventListener("focusin", (e) => {
    if (e.target.matches("input") && e.target.value === "0") setTimeout(() => e.target.select(), 0);
})"""
NOCHANGE = getattr(gr, "skip", gr.update)
SUGGESTIONS = [
    "מה ההצעה שלי ולמה?",
    "כמה חסר לי בקרן החירום?",
    "איך כדאי לחלק השקעה של 2,000 ₪ החודש?",
    "איזה מסלול מתאים לי בפנסיה ובהשתלמות?",
]


# ---------- שיחה עם הסוכן ----------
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


# ---------- שלב 1: טופס היכרות (intake.py): הקוד שומר את התיבות, ה-LLM קורא רק את הטקסט החופשי ----------
FORM_SAVED_MSG = "✅ הטופס נשמר."


def intake_panel_html(profile: InvestorProfile, unsaved: bool = False) -> str:
    """כרטיס הסיכום בצד הטופס, עם תווית: תצוגה מקדימה או נשמר. פרופיל ריק: בלי תווית."""
    label = preview_label_html(unsaved) if unsaved or profile != InvestorProfile() else ""
    return label + intake_progress_html(profile, unsaved) + profile_html(profile)


def form_panel_html(saved: InvestorProfile, values: dict) -> str:
    """כרטיס הסיכום לפי מה שכתוב עכשיו בטופס. לא שומר כלום."""
    return intake_panel_html(preview_profile(saved, values), form_is_unsaved(saved, values))


def _profile_views(profile: InvestorProfile) -> tuple:
    """מה שמתעדכן במסך אחרי כל שינוי בפרופיל: (פרופיל, כרטיס ההיכרות, כרטיס הפרופיל)."""
    return profile, intake_panel_html(profile), profile_html(profile)


# ---------- הכרטיס "כך הבנתי": מה שהמודל חילץ מהתיבות ומהצ'אט, עד שהמשתמש שומר ----------
def _details_card(store: Store, user_id: int, values: dict, text, chat) -> str:
    profile = preview_profile(store.load_profile(user_id), values)
    return details_html(text, chat, [w for d in (text, chat) if d for w in details_warnings(profile, d)])


def _to_show(store: Store, user_id: int, values: dict, details, removed):
    return only_new(store.load_profile(user_id), values["employment_status"], details, removed)


def make_read_text_handler(store: Store, user_id: int):
    """קורא את מה שנכתב במילים (קריאה אחת ל-LLM לכל התיבות יחד), כשיוצאים מהתיבה, ואחרי שמירה אם עוד לא נקרא.
    טקסט שכבר נקרא, או שכבר נשמר מה שיש בו, לא נקרא שוב. שום דבר לא נכנס לפרופיל כאן.
    מחזיר (הפרטים מהתיבות או None, הטקסטים שנקראו, הכרטיס). כשל: הטקסטים לא מסומנים כנקראו."""
    def read(read_texts, _pending, chat, removed, *form):
        values = dict(zip(FORM_FIELDS, form))
        texts = texts_for_llm(values)
        if texts == read_texts:
            return tuple(NOCHANGE() for _ in range(3))
        if not texts or texts == store.get_state(user_id, TEXTS_DONE_KEY):
            return None, texts, _details_card(store, user_id, values, None, chat)
        details = read_intake_text(texts, preview_profile(current_profile(store, user_id), values))
        shown = _to_show(store, user_id, values, details, removed)
        return shown, texts if details else read_texts, _details_card(store, user_id, values, shown, chat)

    return read


def make_remove_detail_handler(store: Store, user_id: int):
    """ה-× שליד פרט. item: "text.life_notes.0" או "chat.no_buy.1". מה שהוסר לא מוצע שוב באותה שיחה.
    מחזיר (הפרטים מהתיבות, הפרטים מהצ'אט, מה הוסר, הכרטיס)."""
    def remove(item, text, chat, removed, *form):
        source, field, index = ((item or "").split(".") + ["", ""])[:3]
        pending = {"text": text, "chat": chat}
        if pending.get(source) is not None and index.isdigit():
            pending[source], gone = remove_detail(pending[source], field, int(index))
            removed = [*removed, gone] if gone else removed
        values = dict(zip(FORM_FIELDS, form))
        return pending["text"], pending["chat"], removed, _details_card(store, user_id, values, **pending)

    return remove


# ---------- הצ'אט שבסוף ההיכרות: השיחה והגבול ב-intake.py, וכאן רק מה שמוצג ----------
CHAT_FAILED_MSG = "❌ לא הצלחתי לקבל תשובה. ההודעה לא נספרה, ואפשר לנסות שוב."
CHAT_FULL_MSG = f"הגעת ל-{MAX_CHAT_MESSAGES} הודעות. בדוק את הכרטיס \"כך הבנתי\" ולחץ \"שמור והמשך\"."
CHAT_CHECK_MSG = "משהו לא מדויק, או שיש עוד מה להוסיף? כתוב בצ'אט."
CHAT_NOTHING_MSG = "אין משהו חדש להוסיף לפרופיל. אפשר ללחוץ \"שמור והמשך\"."


def make_intake_chat_handler(store: Store, user_id: int):
    """הצ'אט בהיכרות. שום דבר לא נשמר בו: מה שהובן עד עכשיו מופיע בכרטיס "כך הבנתי" אחרי כל תשובה.
    מחזיר (תיבת הכתיבה, השיחה, תצוגת השיחה, הודעה, הפרטים מהצ'אט או None, הכרטיס)."""
    def send(message, history, text, removed, *form):
        message, history = (message or "").strip()[:MAX_FREE_TEXT], history or []
        if not message:
            return tuple(NOCHANGE() for _ in range(6))
        if not messages_left(history):
            return message, *(NOCHANGE() for _ in range(5))
        values = dict(zip(FORM_FIELDS, form))
        asked = [*history, {"role": "user", "content": message}]
        turn = intake_chat(asked, values, store.load_profile(user_id))
        if turn is None:
            return message, history, history, banner_html(CHAT_FAILED_MSG), NOCHANGE(), NOCHANGE()
        shown = [*asked, {"role": "assistant", "content": turn.reply}]
        pending = _to_show(store, user_id, values, turn.details, removed)
        left = messages_left(shown)
        info = (f"נשארו {left} הודעות" if not turn.done else CHAT_NOTHING_MSG if pending is None
                else CHAT_CHECK_MSG if left else CHAT_FULL_MSG)
        # הסתיימה בלי פרטים: השיחה מוצגת אבל נסגרה, וההודעה הבאה פותחת חדשה
        kept = [] if turn.done and pending is None else shown
        return "", kept, shown, banner_html(info), pending, _details_card(store, user_id, values, text, pending)

    return send


# ---------- "שמור והמשך" ----------
SAVE_LABEL, CHECKING_LABEL = "שמור והמשך", "בודק..."
SAVE_ID, REMOVE_ID, MODAL_ID, RISK_LEVEL_ID = "pc-save", "pc-remove", "pc-modal", "pc-risk-level"
EDIT_ID, DELETE_ID, MONTH_FORM_ID, DELETE_ASK_ID = "pc-edit", "pc-delete", "pc-month-form", "pc-delete-ask"
# הכפתור ננעל כבר בדפדפן, לפני התשובה מהשרת, ויחד עם הלחיצה נשלח מזהה הכרטיס שהמשתמש ראה באותו רגע
START_SAVE_JS = """() => {
    document.getElementById("%s").disabled = true;
    return [document.querySelector("[data-shown]")?.dataset.shown ?? ""];
}""" % SAVE_ID


def start_save(shown_token):
    return gr.update(value=CHECKING_LABEL, interactive=False), shown_token


def make_save_handler(store: Store, user_id: int):
    """שומר את הטופס, ואיתו את הפרטים שנשארו בכרטיס "כך הבנתי": הלחיצה היא האישור שלהם. בלי LLM, ולכן מיידי.
    shown_token: הכרטיס שהוצג ברגע הלחיצה. פרטים שהגיעו אחריה לא נשמרים, ומחכים לשמירה הבאה.
    מחזיר (הודעה, פרטים מהתיבות, פרטים מהצ'אט, הכרטיס, השיחה, תצוגת השיחה, הודעת הצ'אט, המצב התעסוקתי, *תצוגות הפרופיל)."""
    def save(shown_token, text, chat, read_texts, history, *args):
        values = dict(zip((*FORM_FIELDS, "deposit_manual"), args))
        current = store.load_profile(user_id)
        profile, errors = apply_form(current, values)
        if errors:
            panel = form_panel_html(current_profile(store, user_id), values)  # מה שמולא נשאר מוצג
            return form_errors_html(errors), *(NOCHANGE() for _ in range(7)), current, panel, profile_html(current)
        if shown_token and shown_token == details_token(text, chat):
            for details in (text, chat):
                profile = apply_details(profile, details) if details else profile
            text = chat = None
        store.save_profile(user_id, profile)
        store.mark_reports_in_profile(user_id)  # הסכומים בטופס הם של היום, ולכן הדיווחים עד עכשיו כלולים בהם
        texts = texts_for_llm(values)
        if texts and texts == read_texts and text is None:
            store.set_state(user_id, TEXTS_DONE_KEY, texts)
        talk = history if chat else []
        return (banner_html(FORM_SAVED_MSG), text, chat, _details_card(store, user_id, values, text, chat), talk, talk, "",
                form_values(profile)["employment_status"], *_profile_views(profile))

    return save


def form_is_saved(status_html: str) -> bool:
    return status_html == banner_html(FORM_SAVED_MSG)


NO_NOTES = (gr.update(visible=False), "", None, gr.skip(), gr.skip())


def make_save_notes_handler(store: Store, user_id: int):
    """אחרי כל שמירה תקינה: האם יש הערה לחלון. מחזיר (החלון, התוכן, מה לסמן אם נשארים עם הבחירה, או None,
    הכיתוב על שני הכפתורים)."""
    def check(status_html):
        if not form_is_saved(status_html):
            return NO_NOTES
        profile = current_profile(store, user_id)
        notes = save_notes(profile, build_proposal(profile), store, user_id, check_risk_choice)
        return (gr.update(visible=True), save_notes_html(notes), notes.keys, *save_buttons(notes)) if notes else NO_NOTES

    return check


def next_tab(status_html: str, notes):
    """אחרי שמירה תקינה יש רק שתי אפשרויות: חלון עם הערה, או (מכל סיבה אחרת) מעבר ל"מצב והצעה"."""
    return gr.Tabs(selected="picture") if form_is_saved(status_html) and notes is None else NOCHANGE()


def make_keep_choice_handler(store: Store, user_id: int):
    """"נשאר עם הבחירה שלי": נשמר, ולא מוצג שוב על אותם נתונים."""
    def keep(keys):
        for name, key in (keys or {}).items():
            keep_choice(store, user_id, key, name)
        return NO_NOTES

    return keep


def make_read_after_save_handler(store: Store, user_id: int):
    """אחרי המעבר: טקסט שעוד לא נקרא (למשל כשלחצו מיד אחרי ההקלדה) נקרא עכשיו. המעבר לא מחכה לו."""
    read = make_read_text_handler(store, user_id)

    def run(status_html, *args):
        return read(*args) if form_is_saved(status_html) else tuple(NOCHANGE() for _ in range(3))

    return run


WAITING_DETAILS = ("מצאתי פרטים במה שכתבת, והם מחכים בכרטיס \"כך הבנתי\" בלשונית \"היכרות\". "
                   "הם ייכנסו לפרופיל רק אם תלחץ שם שוב \"שמור והמשך\".")
WAITING_FAILED = "הטופס נשמר, אבל לא הצלחתי לקרוא את מה שכתבת במילים. אפשר ללחוץ שוב \"שמור והמשך\" בלשונית \"היכרות\"."


def waiting_notice(status_html: str, text, chat, read_texts, *form) -> str:
    """מה נשאר פתוח ב"היכרות", לתצוגה ב"מצב והצעה": המעבר לא מחכה לזה, אבל גם לא מסתיר."""
    if not form_is_saved(status_html):
        return ""
    texts = texts_for_llm(dict(zip(FORM_FIELDS, form)))
    return waiting_html(WAITING_DETAILS if text or chat else WAITING_FAILED if texts and texts != read_texts else "")


# אחרי השמירה: פוקוס בחלון, או גלילה לשגיאות, או לתחילת "מצב והצעה" (הכפתור בתחתית דף אחר)
AFTER_SAVE_JS = """() => requestAnimationFrame(() => requestAnimationFrame(() => {
    const modal = document.getElementById("%s"), errors = document.getElementById("pc-form-errors");
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (modal?.getClientRects().length) {
        modal.setAttribute("role", "dialog");
        modal.setAttribute("aria-modal", "true");
        modal.setAttribute("aria-labelledby", "pc-modal-title");
        modal.querySelector("button").focus();
    } else if (errors?.getClientRects().length) {
        errors.scrollIntoView({behavior: calm ? "auto" : "smooth", block: "center"});
    } else window.scrollTo(0, 0);
}))""" % MODAL_ID
# Esc = "אני רוצה לשנות". Tab נשאר בתוך החלון. ה-× של הכרטיס הוא HTML, ולכן הוא מפעיל כפתור נסתר
WATCH_PAGE_JS = """() => {
    document.addEventListener("keydown", (e) => {
        const modal = document.getElementById("%s");
        if (!modal?.getClientRects().length) return;
        const buttons = [...modal.querySelectorAll("button")];
        if (e.key === "Escape") { e.preventDefault(); buttons.at(-1).click(); }
        if (e.key === "Tab") {
            e.preventDefault();
            const step = e.shiftKey ? -1 : 1;
            buttons[(buttons.indexOf(document.activeElement) + step + buttons.length) %% buttons.length].focus();
        }
    });
    document.addEventListener("click", (e) => {
        const item = e.target.closest?.("[data-remove]"), month = e.target.closest?.("[data-edit], [data-delete]");
        if (item) {
            window.pcRemove = item.dataset.remove;
            document.getElementById("%s").click();
        }
        if (month) {
            window.pcMonth = month.dataset.edit ?? month.dataset.delete;
            document.getElementById(month.dataset.edit ? "%s" : "%s").click();
        }
    });
}""" % (MODAL_ID, REMOVE_ID, EDIT_ID, DELETE_ID)
MONTH_JS = "() => [window.pcMonth]"
REMOVE_JS = "(_, ...rest) => [window.pcRemove, ...rest]"
# לאן חוזרים נקרא לפני שהחלון נסגר, ורק אחרי הסגירה גוללים ומעבירים פוקוס
REMEMBER_BACK_JS = """() => { window.pcBack = document.querySelector("#%s [data-back]")?.dataset.back; return []; }""" % MODAL_ID
GO_BACK_JS = """() => requestAnimationFrame(() => requestAnimationFrame(() => {
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const target = document.getElementById(window.pcBack);
    target?.scrollIntoView({behavior: calm ? "auto" : "smooth", block: "start"});
    (target?.querySelector("input:checked") ?? target?.querySelector("input"))?.focus({preventScroll: true});
}))"""


# ---------- איפוס ----------
RESET_QUESTION = "❌ זה ימחק את כל מה שמילאת: הטופס, המגבלות, הצ'אט, הדיווחים החודשיים והתלושים. אי אפשר לשחזר. להמשיך?"


def current_profile(store: Store, user_id: int) -> InvestorProfile:
    """הפרופיל עם הסכומים של היום, כולל מה שהופקד בדיווחים מאז השמירה האחרונה. ממנו הטופס וההצעה."""
    return with_reports(store.load_profile(user_id), store.list_new_reports(user_id))


BALANCE_BOXES = ("liquid_savings", "pension_balance", "study_fund_balance")


def make_form_refresh_handler(store: Store, user_id: int, names=FORM_FIELDS):
    """ערכי הטופס העדכניים. כל השדות בטעינת הדף, ורק הסכומים (BALANCE_BOXES) אחרי דיווח חודשי."""
    def refresh():
        values = form_values(current_profile(store, user_id))
        updates = [gr.update(value=_box_value(values[f])) for f in names]
        return updates

    return refresh


def make_form_sync_handler(store: Store, user_id: int):
    """אחרי תור בשיחה: שדות שהסוכן שינה בפרופיל מתעדכנים גם בטופס, כדי ששמירה חוזרת שלו לא תמחק את התיקון.
    שדות שלא השתנו נשארים כמו שהם, גם אם המשתמש באמצע מילוי. before: הפרופיל לפני התור."""
    def sync(before):
        old, new = form_values(before), form_values(store.load_profile(user_id))
        return [gr.update(value=_box_value(new[f])) if new[f] != old[f] else gr.update() for f in FORM_FIELDS]

    return sync


# ---------- "כמה אפשר להשקיע כל חודש": החישוב ב-intake.py, וכאן רק מה שמוצג ----------
# manual: המשתמש קבע את הסכום בעצמו, ולכן שינוי בהכנסות או בהוצאות לא מחליף אותו
# האירוע input של Gradio נשלח רק בהקשת תו, ולא במחיקה, בהדבקה או במקלדת של טלפון. האירוע של הדפדפן נשלח בכל
# עריכה של המשתמש, ולא כשהקוד ממלא את התיבה. לכן הוא שומר את הערך שהוקלד, וה-change שאחריו נחשב עריכה רק אם זה הערך שבתיבה. סימון בלי ערך היה נשאר תלוי
# אחרי עריכה שלא שינתה כלום, והעדכון הבא של הקוד היה נחשב ידני ועוצר את החישוב
DEPOSIT_BOX_ID = form_field_id("monthly_deposit")
WATCH_DEPOSIT_JS = """() => {
    let before = null;
    const inBox = (e) => e.target.closest?.("#%s");
    document.addEventListener("beforeinput", (e) => { if (inBox(e)) before = e.target.value; }, true);
    document.addEventListener("input", (e) => {
        if (inBox(e) && e.target.value !== before) window.pcDepositTyped = e.target.value;
        before = null;
    }, true);
}""" % DEPOSIT_BOX_ID
DEPOSIT_EDITED_JS = """(_, ...form) => {
    const edited = window.pcDepositTyped === String(form[%d] ?? "");
    if (edited) window.pcDepositTyped = undefined;
    return [edited, ...form];
}""" % FORM_FIELDS.index("monthly_deposit")


def _deposit_views(values: dict, manual: bool) -> tuple:
    """(התיבה, ההסבר והאזהרה, כפתור החזרה לחישוב). תיבה שנערכה ידנית לא משתנה."""
    field = deposit_field(values, manual)
    return (NOCHANGE() if manual else gr.update(value=_box_value(field.value)),
            deposit_note_html(field.explanation, field.warning), gr.update(visible=manual))


def make_live_form_handlers(store: Store, user_id: int):
    """מה שמתעדכן בזמן מילוי הטופס, בלי לשמור כלום: הסכום החודשי וכרטיס הסיכום. מחזיר (refresh_form, edit_deposit,
    reset_deposit). כולן מקבלות את ערכי הטופס ומסיימות ב-(תיבת הסכום, הסבר, כפתור, כרטיס הסיכום)."""
    def views(values: dict, manual: bool) -> tuple:
        box, *rest = _deposit_views(values, manual)
        if not manual:
            shown = values["monthly_deposit"] or None
            values["monthly_deposit"] = box["value"]
            if box["value"] == shown:  # אין מה לעדכן, ולא דורסים הקלדה שהתחילה בינתיים
                box = NOCHANGE()
        return box, *rest, form_panel_html(current_profile(store, user_id), {**values, "deposit_manual": manual})

    def refresh_form(manual, *form):
        """אחרי שינוי בכל שדה, חוץ מהסכום החודשי עצמו."""
        return views(dict(zip(FORM_FIELDS, form)), manual)

    def edit_deposit(edited, *form):
        """תיבת הסכום השתנתה. edited: המשתמש שינה אותה, ולא הקוד. מחזיר (ידני, *views)."""
        if not edited:
            return tuple(NOCHANGE() for _ in range(5))
        return True, *views(dict(zip(FORM_FIELDS, form)), True)

    def reset_deposit(*form):
        """"חזור לחישוב אוטומטי". מבטל גם סימון "לא יודע/ת" של השדה. מחזיר (ידני, מה לא ידוע, *views)."""
        values = dict(zip(FORM_FIELDS, form))
        values["unknown_fields"] = [f for f in values["unknown_fields"] or [] if f != "monthly_deposit"]
        return False, values["unknown_fields"], *views(values, False)

    return refresh_form, edit_deposit, reset_deposit


# ---------- המטרות בטופס: החלוקה והבדיקה ב-intake.py, וכאן רק מה שמוצג ----------
GOAL_INPUTS = ("investment_goal", *GOAL_FIELDS)
SHARE_FIELDS = tuple(goal_field(g, "share") for g in GOAL_BOXES)


def _goal_views(values: dict, force: bool) -> tuple:
    """(שורה לכל מטרה, תיבות החלק, תיבת "אחר", כפתור "חלק שווה", האזהרה על הסכום)."""
    chosen, shares = selected_goals(values), split_shares(values, force)
    several = len(chosen) > 1
    values = {**values, **{f: None for f in SHARE_FIELDS}, **{goal_field(g, "share"): s for g, s in shares.items()}}
    return (*(gr.update(visible=g in chosen) for g in GOAL_BOXES),
            *(gr.update(value=_box_value(values[f]), visible=several) for f in SHARE_FIELDS),
            gr.update(visible=GOAL_OTHER in chosen), gr.update(visible=several), shares_note_html(shares_note(values)))


def show_goals(*form):
    """אחרי סימון או ביטול של מטרה. חלוקה שלמה (למשל זו שנטענה עכשיו) נשארת, ואחרת החלוקה חוזרת להיות שווה."""
    return _goal_views(dict(zip(GOAL_INPUTS, form)), force=False)


def split_equally(*form):
    return _goal_views(dict(zip(GOAL_INPUTS, form)), force=True)


def check_shares(*form):
    return shares_note_html(shares_note(dict(zip(GOAL_INPUTS, form))))


def make_form_load_handler(store: Store, user_id: int):
    """טעינת הדף: (*ערכי הטופס, ידני, הסבר, כפתור, *שורות המטרות, "חלק שווה", אזהרה). הכול באירוע אחד, כדי שהסכום השמור לא
    יוחלף לפני שידוע שהוא ידני. הדף נבנה מהפרופיל שהיה בעליית השרת, ולכן גם מה שמוצג מהמטרות מתעדכן כאן."""
    form_refresh = make_form_refresh_handler(store, user_id)

    def load():
        profile = current_profile(store, user_id)
        values, manual = form_values(profile), deposit_is_manual(profile)
        box, *rest = _deposit_views(values, manual)
        updates = form_refresh()
        if not manual:
            updates[FORM_FIELDS.index("monthly_deposit")] = box
        views = _goal_views(values, force=False)
        rows, shares, (other, equal_btn, note) = views[:len(GOAL_BOXES)], views[len(GOAL_BOXES):-3], views[-3:]
        for field, view in zip((*SHARE_FIELDS, "goal_other"), (*shares, other)):
            updates[FORM_FIELDS.index(field)] = {**updates[FORM_FIELDS.index(field)], **view}
        return *updates, manual, *rest, *rows, equal_btn, note

    return load


def make_chat_sync_handler(store: Store, user_id: int):
    """make_form_sync_handler, ועוד: סכום שנקבע בשיחה נחשב ידני. מחזיר (*ערכי הטופס, ידני)."""
    sync = make_form_sync_handler(store, user_id)

    def run(before, manual):
        new = store.load_profile(user_id)
        if new.monthly_deposit != before.monthly_deposit:
            manual = deposit_is_manual(new)
        return *sync(before), manual

    return run


# ---------- שלב 2: מצב והצעה ----------
def current_situation(store: Store, user_id: int) -> dict:
    """תמונת המצב: הפרופיל ועוד הדיווחים שעדיין לא כלולים בו. ההיסטוריה נקראת כאן ומועברת ל-situation.py."""
    return load_situation(store, user_id, store.list_new_reports(user_id),
                          store.list_salary_events(user_id, ALL_HISTORY))


def current_safety(store: Store, user_id: int):
    """מצב קרן החירום היום, כולל הדיווחים וההתאמה שאושרה (אם יש). None כשחסרים נתונים."""
    profile = current_profile(store, user_id)
    view = adjustment_view(build_proposal(profile), profile, None, approved_adjustments(store, user_id))
    return (view.adjusted or view.base).safety


def make_refresh_handler(store: Store, user_id: int):
    """מה שמשתנה אחרי שמירה, שיחה או דיווח: (תמונת המצב, היסטוריית הדיווחים)."""
    def refresh():
        return (situation_html(current_situation(store, user_id), safety=current_safety(store, user_id)),
                salary_history_html(store.list_salary_events(user_id, ALL_HISTORY)))

    return refresh


def make_proposal_handler(store: Store, user_id: int):
    """קבל הצעה: הפרופיל עם הסכומים של היום -> build_proposal (קוד בלבד) -> HTML."""
    def show():
        return proposal_html(build_proposal(current_profile(store, user_id)))

    return show


# ---------- התאמות מוצעות (adjustments.py): ה-LLM מציע, הקוד מחליט, המשתמש מאשר ----------
APPROVED_MSG = "✅ אישרת את ההצעה המותאמת. מעכשיו הדוח החודשי והסוכן משתמשים בה."
REJECTED_MSG = "ההצעה הבסיסית בתוקף, בלי ההתאמה."
NOTHING_PENDING_MSG = "❌ אין התאמה שממתינה לאישור. לחץ קודם על \"קבל הצעה\"."


def _adjustment_view(store: Store, user_id: int, pending):
    profile = current_profile(store, user_id)
    return adjustment_view(build_proposal(profile), profile, pending, approved_adjustments(store, user_id))


def make_adjustments_handler(store: Store, user_id: int):
    """אחרי "קבל הצעה": הצעת התאמה (propose_adjustment, קריאה אחת ל-LLM) לצד ההצעה הבסיסית.
    מחזיר (HTML, ההתאמה שממתינה לאישור או None). השכבה כבויה: ההסבר על ההצעה הבסיסית, בלי קריאה ל-LLM."""
    def suggest():
        profile = current_profile(store, user_id)
        pending = propose_adjustment(profile, build_proposal(profile), suggest_proposal_adjustments)
        return adjustments_html(_adjustment_view(store, user_id, pending)), pending

    return suggest


def make_adjustment_buttons_handler(store: Store, user_id: int):
    """אילו כפתורים להציג מתחת להצעה: "אשר" רק להתאמה שממתינה, "השאר בסיסית" גם כדי לבטל התאמה שאושרה."""
    def buttons(pending):
        active = pending is not None or approved_adjustments(store, user_id) is not None
        return gr.update(visible=active), gr.update(visible=pending is not None)

    return buttons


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
    def defaults(editing=None):
        if editing:  # באמצע עריכה: מה שבטופס שייך לדיווח שנערך
            return tuple(NOCHANGE() for _ in range(2 + PARTNER_COMPONENTS))
        profile = store.load_profile(user_id)
        pct = default_savings_percent(profile)
        shown = profile.is_partnered()
        return (gr.update(value=PERCENT_MODE), gr.update(value=pct.value, info=pct.explanation),
                *[gr.update(visible=shown) for _ in range(PARTNER_COMPONENTS)])

    return defaults


MONTHLY_EMPTY = '<div class="pc-big"><p>אחרי החישוב יופיע כאן מה לעשות עם הכסף של החודש.</p></div>'
REPLACED_MSG = "✅ הדיווח לחודש {period} עודכן במקום הקודם."
OLD_MONTH_MSG = "אפשר לדווח מ-3 חודשים אחורה ועד 12 חודשים קדימה. חודש שכבר דווח אפשר לערוך ברשימה \"חודשים שדווחו\""
DELETED_MSG = "✅ הדיווח של {period} נמחק."
LATER_MSG = "גם החלוקה של {months} חושבה מחדש, כי מה שהלך לקרן החירום השתנה."
IN_PROFILE_MSG = ("הכסף הנזיל, הפנסיה וההשתלמות לא השתנו: {period} כבר כלול בסכומים ששמרת בהיכרות. "
                  "אם הם לא נכונים, עדכן אותם שם.")


def month_options(today: date | None = None) -> list[tuple[str, str]]:
    """בחירת חודש הדיווח: שם החודש לתצוגה, "YYYY-MM" כערך."""
    return [(month_label(m), m) for m in month_choices(today)]


def refresh_period(selected: str | None = None, last_default: str | None = None, today: date | None = None):
    """חודש הדיווח מול התאריך של עכשיו: רשימת החודשים, והחודש הנוכחי כברירת מחדל. מחזיר (עדכון, ברירת המחדל).
    חודש אחר שהמשתמש בחר בעצמו נשאר, כל עוד אפשר לדווח עליו. בלי ארגומנטים (טעינת עמוד): תמיד החודש הנוכחי."""
    now = current_month(today)
    chosen = selected != last_default and can_report(selected, today)
    return gr.update(choices=month_options(today), value=selected if chosen else now), now


def make_monthly_handler(store: Store, user_id: int):
    """דיווח חודשי: הפרופיל השמור + מה שהוזן + מה שכבר הופנה לקרן החירום בהיסטוריה
    -> monthly_report (קוד בלבד) -> HTML, ונשמר בהיסטוריה. דיווח שני על אותו חודש, או עריכה (editing: החודש
    שנערך), מחליפים את הראשון (monthly.edit_report). חודש ישן אפשר רק לערוך."""
    def run(net, pension, study, mode_label, value, partner_net=None, partner_pension=None, partner_study=None,
            period=None, editing=None):
        period = editing or period or current_month()
        reports, approved = store.reports_in_order(user_id), approved_adjustments(store, user_id)
        try:
            if not editing and not can_report(period):
                raise ValueError(OLD_MONTH_MSG)
            if editing or any(e.get("period") == period for e in reports):
                included, profile = store.reports_in_profile(user_id), store.load_profile(user_id)
                if not editing and not profile.is_partnered():  # ערכים שנשארו בשדות מוסתרים
                    partner_net = partner_pension = partner_study = None
                report, later = edit_report(
                    profile, reports, included, period, net, pension, study,
                    AMOUNT_MODES.get(mode_label, ""), value, approved, partner_net=partner_net,
                    partner_pension=partner_pension, partner_study_fund=partner_study)
                store.rewrite_reports(user_id, [report.model_dump(mode="json"), *later])
                return (banner_html(REPLACED_MSG.format(period=month_label(period)))
                        + _change_notes(period, later, included)
                        + monthly_report_html(report, None if is_planned(period) else current_safety(store, user_id)))
            before = store.list_new_reports(user_id, until=max(period, current_month()))
            already = emergency_deposited([e for e in before if e.get("period") != period])
            report = monthly_report(store.load_profile(user_id), net, pension, study,
                                    AMOUNT_MODES.get(mode_label, ""), value,
                                    partner_net=partner_net, already_in_emergency=already,
                                    partner_pension=partner_pension, partner_study_fund=partner_study,
                                    adjustments=approved, period=period)
        except ValueError as e:
            return banner_html(f"❌ {e}")
        store.add_salary_event(user_id, report.model_dump(mode="json"))
        return monthly_report_html(report, None if is_planned(period) else current_safety(store, user_id))

    return run


def _change_notes(period: str, later: list[dict], included) -> str:
    """מה עוד קרה בעקבות עריכה או מחיקה: חודשים שחושבו מחדש, וסכומים שלא השתנו כי הם כבר בפרופיל."""
    months = ", ".join(month_label(e["period"]) for e in later)
    return (banner_html(LATER_MSG.format(months=months) if later else "")
            + banner_html(IN_PROFILE_MSG.format(period=month_label(period)) if period in included else ""))


# ---------- עריכה ומחיקה של חודש שכבר דווח. החישוב ב-monthly.py, וכאן רק מצב הטופס ----------
REPORT_LABEL, EDIT_LABEL = "חשב חלוקה", "שמור את התיקון"
EDITING_MSG = "עורכים את הדיווח של {period}. השמירה מחליפה אותו, והחודש לא משתנה גם אם מצרפים תלוש."
MODE_LABELS = {mode: label for label, mode in AMOUNT_MODES.items()}
FORM_VIEW_COUNT = 18  # כמה רכיבים מחזירים start_edit ו-end_edit


def _month_form(editing, values: dict, value_info: str, partner: bool) -> tuple:
    """הטופס החודשי כולו: (מה נערך, ההודעה, בחירת החודש, כפתור הביטול, כפתור השמירה, 8 שדות, כפתור התלוש השני,
    חודשי התלושים והודעות הקריאה שלהם)."""
    shown = lambda name: gr.update(value=values.get(name), visible=partner)
    return (editing, banner_html(EDITING_MSG.format(period=month_label(editing)) if editing else ""),
            gr.update(visible=not editing), gr.update(visible=bool(editing)),
            gr.update(value=EDIT_LABEL if editing else REPORT_LABEL),
            values.get("net"), values.get("pension"), values.get("study"),
            MODE_LABELS[values.get("mode", "percent")], gr.update(value=values.get("value"), info=value_info),
            shown("partner_net"), shown("partner_pension"), shown("partner_study"), gr.update(visible=partner),
            None, None, "", "")


def make_edit_handlers(store: Store, user_id: int):
    """(start_edit, end_edit). start_edit: הטופס מלא במה שנשמר לחודש. end_edit: חזרה לדיווח חדש, אחרי שמירה או ביטול."""
    def start_edit(period):
        event = next((e for e in store.reports_in_order(user_id) if period and e.get("period") == period), None)
        if event is None:
            return tuple(NOCHANGE() for _ in range(FORM_VIEW_COUNT))
        values = report_inputs(event)
        partner = store.load_profile(user_id).is_partnered() or values["partner_net"] is not None
        return _month_form(period, values, "מה שהוזן בדיווח השמור", partner)

    def end_edit(editing, report_html=""):
        """report_html: תוצאת השמירה. בשגיאה נשארים בעריכה."""
        if not editing or is_error_html(report_html):
            return tuple(NOCHANGE() for _ in range(FORM_VIEW_COUNT))
        profile = store.load_profile(user_id)
        pct = default_savings_percent(profile)
        return _month_form(None, {"value": pct.value}, pct.explanation, profile.is_partnered())

    return start_edit, end_edit


DELETE_QUESTION = "❌ למחוק את הדיווח של {period}? מה שהוא הוסיף למצב הנכסים יירד. אי אפשר לשחזר."


def ask_delete(period):
    """שאלת האישור לפני מחיקה: (החודש, השאלה, האם להציג)."""
    return period, banner_html(DELETE_QUESTION.format(period=month_label(period))), gr.update(visible=True)


def make_delete_handler(store: Store, user_id: int):
    """"כן, מחק את הדיווח": מחזיר (ההודעה, הסתרת השאלה)."""
    def delete(period):
        included = store.reports_in_profile(user_id)
        try:
            later = delete_report(store.load_profile(user_id), store.reports_in_order(user_id), included, period,
                                  approved_adjustments(store, user_id))
        except ValueError as e:
            return banner_html(f"❌ {e}"), gr.update(visible=False)
        store.rewrite_reports(user_id, later, deleted=period)
        return (banner_html(DELETED_MSG.format(period=month_label(period))) + _change_notes(period, later, included),
                gr.update(visible=False))

    return delete


def make_shown_proposal_handler(store: Store, user_id: int):
    """אחרי שינוי בדיווחים: הצעה שכבר מוצגת מחושבת מחדש, בלי LLM. מחזיר (ההצעה, בלוק ההתאמה)."""
    def update(shown, pending):
        if not shown:
            return NOCHANGE(), NOCHANGE()
        view = _adjustment_view(store, user_id, pending)
        return proposal_html(view.base), adjustments_html(view)

    return update


ASK_ABOUT_MONTH = "הסבר לי את החלוקה החודשית"
PROPOSAL_ID, REPORT_ID = "pc-proposal", "pc-report"


def scroll_to_js(elem_id: str) -> str:
    """גלילה לתוצאה אחרי שהיא הוצגה (שני פריימים, כדי שהדפדפן יסיים לצייר). בלי אנימציה למי שביקש זאת במערכת.
    המרווח מלמעלה הוא scroll-margin-top ב-CSS. הלשונית מקבלת גובה של מסך אחד מתחת לתחילת התוצאה: בלי זה הגלילה
    נעצרת באמצע, כי בתחילתה הדף עוד קצר (ההתאמות וההיסטוריה נוספות אחריה)."""
    return """() => requestAnimationFrame(() => requestAnimationFrame(() => {
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const target = document.getElementById("%s");
    if (!target?.offsetParent) return;
    const tab = target.closest(".tabitem");
    if (tab) tab.style.minHeight = `${target.getBoundingClientRect().top - tab.getBoundingClientRect().top + window.innerHeight}px`;
    target.scrollIntoView({behavior: calm ? "auto" : "smooth", block: "start"});
}))""" % elem_id


SCROLL_TOP_JS = "() => window.scrollTo(0, 0)"  # המעבר הוא מכפתור בתחתית הדף


def is_error_html(report_html: str) -> bool:
    return (report_html or "").startswith('<div class="pc-banner pc-banner-err')


def show_ask_button(report_html: str):
    """הכפתור לסוכן מוצג רק מתחת לדיווח, לא מתחת להודעת שגיאה."""
    return gr.update(visible=bool(report_html) and not is_error_html(report_html))


def _read_payslip(store: Store, user_id: int, file, today: date | None = None, editing: str | None = None):
    """קורא תלוש בקוד הקיים ושומר אותו. מחזיר (המסמך שנקרא, None) או (None, הודעת שגיאה). תלוש ישן לא נשמר,
    חוץ מהתלוש של החודש שנערך."""
    try:
        doc = read_payslip(getattr(file, "name", file))
    except Exception as e:
        return None, banner_html(f"❌ {e}")
    if is_too_old(doc.get("period"), today) and doc.get("period") != editing:
        return None, banner_html(OLD_PAYSLIP_MSG.format(period=month_label(doc["period"])))
    store.save_document(user_id, doc)
    return doc, None


OLD_PAYSLIP_MSG = "❌ זה תלוש מ{period}. העלה תלוש מ-3 החודשים האחרונים."
PERIOD_UNKNOWN_MSG = "לא זוהה חודש בתלוש. בדוק שחודש הדיווח נכון."
PAYSLIP_OK = "✅ התלוש נקרא והשדות מולאו. בדוק אותם לפני החישוב."
PARTNER_PAYSLIP_OK = "✅ התלוש של בן/בת הזוג נקרא. האחוז יחושב על הנטו המשותף."


def make_payslip_handler(store: Store, user_id: int, success_message: str = PAYSLIP_OK):
    """העלאת תלוש (אופציונלי), שלך או של בן/בת הזוג (success_message=PARTNER_PAYSLIP_OK): נקרא, נשמר,
    וממלא נטו, פנסיה והשתלמות. אפשר לתקן לפני החישוב. התלוש לא משנה את הפרופיל ולא את חודש הדיווח.
    מחזיר (נטו, פנסיה, השתלמות, חודש התלוש או None, הודעה)."""
    def upload(file, editing=None, today: date | None = None):
        if not file:
            return NOCHANGE(), NOCHANGE(), NOCHANGE(), NOCHANGE(), ""
        doc, error = _read_payslip(store, user_id, file, today, editing)
        if error:
            return NOCHANGE(), NOCHANGE(), NOCHANGE(), NOCHANGE(), error
        s = doc["summary"]
        period = doc.get("period") if can_report(doc.get("period"), today) or doc.get("period") == editing else None
        note = "" if period else banner_html(PERIOD_UNKNOWN_MSG)
        return (s.get("net_to_bank"), s.get("pension_monthly_total"), s.get("study_fund_monthly_total"),
                period, payslip_status_html(success_message, doc.get("warnings")) + note)

    return upload


def make_slip_months_handler(store: Store, user_id: int):
    """ההודעות על חודשי התלושים מול חודש הדיווח, אחרי העלאה ואחרי שינוי של חודש הדיווח.
    מחזיר (מתחת לתלוש שלך, מתחת לתלוש של בן/בת הזוג). מי שלא בזוגיות: בלי התלוש השני."""
    def notes(report_period, own_period, partner_period, editing=None):
        report_period = editing or report_period
        if not store.load_profile(user_id).is_partnered():
            partner_period = None
        return (payslip_gap_html(own_period, report_period),
                payslip_gap_html(partner_period, report_period) + payslip_pair_html(own_period, partner_period))

    return notes


# ---------- שאל את הסוכן ----------
def make_chat_handler(store: Store, user_id: int):
    """תור בשיחה. מחזיר (תיבה ריקה, היסטוריה, *תצוגות הפרופיל), כי הסוכן יכול לתקן פרטים בפרופיל."""
    def user_message(user_input, chat_history, profile_state):
        if not user_input or not user_input.strip():
            profile = profile_state if profile_state is not None else store.load_profile(user_id)
            return "", chat_history, *_profile_views(profile)
        chat_history, updated_profile = chat_turn(store, user_id, user_input, chat_history, profile_state)
        return "", chat_history, *_profile_views(updated_profile)

    return user_message


# ---------- טופס ההיכרות: הרכיבים ----------
RISK_CHOICES = [("שמרני: חשוב לי בעיקר לא להפסיד", "שמרני"),
                ("מאוזן: מוכן/ה לירידות מתונות בשביל צמיחה", "מאוזן"),
                ("אגרסיבי: מוכן/ה לירידות חדות בשביל תשואה גבוהה לאורך זמן", "אגרסיבי")]
INTAKE_CHAT_PLACEHOLDER = ("<strong>מה התיבות לא תפסו?</strong><br>למשל: אני לא רוצה מניות בארה\"ב. "
                           "או: מתחתנים בעוד שנה, ויש לי גם עסק קטן.")


def _box_value(value):
    """מספר לתצוגה בתיבה: 4500.0 -> "4,500". ערך שאינו מספר מוחזר כמו שהוא."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    return f"{int(value):,}" if value == int(value) else f"{value:,}"


def build_intake_form(profile: InvestorProfile) -> dict:
    """בונה את תיבות הטופס, מלאות במה שכבר שמור. מחזיר {שם שדה: רכיב}. ההצגה בלבד: הבדיקה ב-intake.py."""
    v = form_values(profile)
    fields = {}

    def number(name, label=None, **kwargs):
        # תיבת טקסט ולא gr.Number: gr.Number מציג תיבה ריקה כ-0, ואז "לא מילאתי" נשמר כ"אין לי".
        # ההמרה למספר והבדיקה שלו ב-schemas.py, כמו לכל ערך אחר
        fields[name] = gr.Textbox(label=label or FORM_LABELS[name], value=_box_value(v[name]), max_lines=1,
                                  elem_id=form_field_id(name), **kwargs)

    with gr.Column(elem_classes="pc-panel"):
        gr.HTML('<h3 class="pc-form-title">עליך</h3>')
        with gr.Row():
            number("age", "גיל")
            fields["marital_status"] = gr.Radio(list(MARITAL_OPTIONS), label="מצב משפחתי", scale=2,
                                                value=v["marital_status"])
            number("children_count", "מספר ילדים", info="0 אם אין", visible=profile.asks_children())
        fields["life_stage_text"] = gr.Textbox(
            label="באיזה שלב בחיים אתם נמצאים?", value=v["life_stage_text"], lines=2, max_length=MAX_LIFE_STAGE_TEXT,
            placeholder="למשל: סטודנט, או: הורים לשניים, ואני חוזרת ללימודים אחרי עשר שנות עבודה", rtl=True)
        fields["employment_status"] = gr.CheckboxGroup(
            list(EMPLOYMENT_OPTIONS), label="מצב תעסוקתי", info="אפשר לסמן כמה שמתאימים",
            value=v["employment_status"])
    with gr.Column(elem_classes="pc-panel"):
        gr.HTML('<h3 class="pc-form-title">כסף בחודש (₪)</h3>')
        with gr.Row():
            number("monthly_net_income")
            number("spouse_monthly_net_income", visible=profile.is_partnered())
            number("monthly_expenses")
        with gr.Row(elem_classes="pc-top-row"):
            number("monthly_debt_payments")
            with gr.Column():
                manual = deposit_is_manual(profile)
                deposit = deposit_field(v, manual)
                v["monthly_deposit"] = deposit.value
                number("monthly_deposit")
                fields["deposit_note"] = gr.HTML(deposit_note_html(deposit.explanation, deposit.warning))
                fields["deposit_auto_btn"] = gr.Button("חזור לחישוב אוטומטי", size="sm", variant="secondary",
                                                       visible=manual, elem_classes="pc-upload")
    with gr.Column(elem_classes="pc-panel"):
        gr.HTML('<h3 class="pc-form-title">מה יש היום (₪)</h3>'
                '<div class="pc-empty">כולל מה שכבר הפקדת. מה שנשמר כאן מחליף את הסכומים הקודמים. '
                'כסף שהושקע דרך הניהול החודשי נספר לבד, ולא צריך לכתוב אותו כאן.</div>')
        with gr.Row():
            number("liquid_savings")
            number("pension_balance")
        with gr.Row():
            number("study_fund_balance")
            number("other_assets")
    with gr.Column(elem_classes="pc-panel", elem_id="pc-unknown"):
        gr.HTML('<h3 class="pc-form-title">לא יודע/ת אחד הנתונים?</h3>'
                '<div class="pc-empty">הזן 0 בשדה, וסמן כאן באיזה שדה מדובר. כך נדע שזה "לא יודע" ולא באמת אפס.</div>')
        fields["unknown_fields"] = gr.CheckboxGroup(
            [(FORM_LABELS[f], f) for f in UNKNOWN_BOXES], label="מה לא ידוע לי", show_label=False,
            value=v["unknown_fields"])
        fields["unknown_note"] = gr.Textbox(
            label="רוצה להוסיף משהו? (לא חובה)", value=v["unknown_note"], max_lines=1, max_length=MAX_LIFE_NOTE_LENGTH,
            placeholder="למשל: ההוצאות משתנות מאוד מחודש לחודש", rtl=True)
    with gr.Column(elem_classes="pc-panel", elem_id=RISK_LEVEL_ID):  # היעד, האופק ורמת הסיכון יחד
        gr.HTML('<h3 class="pc-form-title">לאן רוצים להגיע</h3>')
        chosen = selected_goals(v)
        several = len(chosen) > 1
        fields["investment_goal"] = gr.CheckboxGroup(
            list(GOAL_BOXES), label="המטרות שלך", info=f"אפשר לבחור עד {MAX_GOALS}", value=v["investment_goal"])
        fields["goal_other"] = gr.Textbox(label="מה היעד?", value=v["goal_other"], max_lines=2, rtl=True,
                                          max_length=MAX_GOAL_TEXT, visible=GOAL_OTHER in chosen)
        fields["goal_rows"] = []
        for goal in GOAL_BOXES:
            title = "היעד שכתבת" if goal == GOAL_OTHER else goal
            with gr.Column(visible=goal in chosen, elem_classes="pc-goal-row") as row:
                gr.HTML(goal_title_html(title))
                with gr.Row():
                    number(goal_field(goal, "years"), f"{title}: בעוד כמה שנים תצטרך את הכסף")
                    number(goal_field(goal, "target"), "סכום היעד (₪, לא חובה)")
                    number(goal_field(goal, "share"), "חלק מההפקדה החודשית (%)", visible=several)
            fields["goal_rows"].append(row)
        fields["shares_note"] = gr.HTML(shares_note_html(shares_note(v)))
        fields["equal_btn"] = gr.Button("חלק שווה", size="sm", variant="secondary", visible=several, elem_classes="pc-upload")
        fields["recommended_risk_level"] = gr.Radio(RISK_CHOICES, label="רמת סיכון", elem_classes="pc-stack",
                                                    value=v["recommended_risk_level"])
    return fields


# ---------- בניית הממשק ----------
def build_demo(store: Store, user_id: int):
    """בונה את הממשק. מחזיר (demo, launch_kwargs)."""
    theme = gr.themes.Soft(primary_hue="emerald", neutral_hue="stone",
                           font=[gr.themes.GoogleFont("Heebo"), "Segoe UI", "Arial", "sans-serif"])
    style = {"theme": theme, "css": CSS}
    if "css" in inspect.signature(gr.Blocks.launch).parameters:
        blocks_kwargs, launch_kwargs = {}, dict(style)
    else:
        blocks_kwargs, launch_kwargs = dict(style), {}

    initial_profile = store.load_profile(user_id)

    with gr.Blocks(title="Portfolio Copilot", **supported(gr.Blocks, **blocks_kwargs)) as demo:
        gr.HTML(f"<style>{CSS}</style>" + hero_html(), elem_classes="pc-top")
        profile_state = gr.State(initial_profile)
        deposit_manual = gr.State(deposit_is_manual(initial_profile))

        with gr.Tabs(elem_classes="pc-tabs") as tabs:
            # --- היכרות ---
            with gr.Tab("היכרות", id="intake"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=5):
                        form = build_intake_form(current_profile(store, user_id))
                        with gr.Column(elem_classes="pc-panel"):
                            gr.HTML('<h3 class="pc-form-title">צ\'אט (כללי, מגבלות, דברים נוספים)</h3>'
                                    f'<div class="pc-empty">לא חובה. עד {MAX_CHAT_MESSAGES} הודעות. מה שאבין יופיע בכרטיס שמתחת, לפני השמירה.</div>')
                            intake_history, chat_pending = gr.State([]), gr.State(None)
                            intake_chatbot = gr.Chatbot(**supported(
                                gr.Chatbot, label="צ'אט היכרות", show_label=False, height=320, rtl=True,
                                placeholder=INTAKE_CHAT_PLACEHOLDER))
                            with gr.Row():
                                intake_msg = gr.Textbox(**supported(
                                    gr.Textbox, placeholder="כתוב כאן ולחץ Enter...", label="הודעה בצ'אט ההיכרות",
                                    show_label=False, container=False, scale=6, lines=1, max_lines=4,
                                    max_length=MAX_FREE_TEXT, rtl=True))
                                intake_send_btn = gr.Button("שלח", variant="primary", scale=1)
                            chat_info = gr.HTML("")
                        pending_text, read_texts, removed = gr.State(None), gr.State(None), gr.State([])
                        details_card = gr.HTML("")
                        remove_item = gr.Textbox(visible=False)  # מתמלא רק ב-REMOVE_JS
                        remove_btn = gr.Button("הסר פרט", visible="hidden", elem_id=REMOVE_ID)
                        form_status = gr.HTML("")
                        shown_token, shown_at_save = gr.Textbox(visible=False), gr.State("")  # מתמלא רק ב-START_SAVE_JS
                        save_btn = gr.Button(SAVE_LABEL, variant="primary", elem_id=SAVE_ID)
                    with gr.Column(scale=3, elem_classes="pc-side"):
                        reset_btn = gr.Button("איפוס הכול", size="sm", variant="secondary")
                        with gr.Column(visible=False) as reset_confirm:
                            gr.HTML(banner_html(RESET_QUESTION))
                            with gr.Row():
                                reset_yes_btn = gr.Button("כן, מחק הכול", variant="stop")
                                reset_no_btn = gr.Button("ביטול", variant="secondary")
                        intake_panel = gr.HTML(intake_panel_html(initial_profile))

            # --- מצב והצעה ---
            refresh = make_refresh_handler(store, user_id)
            picture_now, history_now = refresh()
            with gr.Tab("מצב והצעה", id="picture") as picture_tab:
                waiting_display = gr.HTML("")
                picture_display = gr.HTML(picture_now)
                proposal_btn = gr.Button("קבל הצעה", variant="primary")
                proposal_display = gr.HTML("", elem_id=PROPOSAL_ID)
                # התאמות מוצעות: מוצגות אחרי ההצעה הבסיסית, ונכנסות לתוקף רק באישור. הדגל כבוי: רק ההסבר, בלי כפתורים
                pending_adjustment = gr.State(None)
                adjustment_display = gr.HTML("")
                with gr.Row(visible=False) as adjustment_buttons:
                    approve_btn = gr.Button("אשר את ההצעה המותאמת", variant="primary")
                    reject_btn = gr.Button("השאר את ההצעה הבסיסית", variant="secondary")
                to_monthly_btn = gr.Button("המשך לניהול החודשי", variant="primary", visible=False, elem_classes="pc-next")

            # --- ניהול חודשי ---
            with gr.Tab("ניהול חודשי", id="monthly") as monthly_tab:
                monthly_profile = store.load_profile(user_id)
                partner_shown = monthly_profile.is_partnered()
                default_pct = default_savings_percent(monthly_profile)
                with gr.Row(equal_height=False):
                    with gr.Column(scale=5, elem_classes="pc-panel", elem_id=MONTH_FORM_ID):
                        editing = gr.State(None)  # החודש שנערך, או None בדיווח חדש
                        edit_note = gr.HTML("")
                        with gr.Row(elem_classes="pc-line"):
                            gr.HTML('<h3 class="pc-form-title">דיווח חודשי</h3><div class="pc-empty">'
                                    'מקלידים את נתוני החודש, או מצרפים תלוש שממלא אותם.</div>')
                            period_in = gr.Dropdown(month_options(), value=current_month(), label="חודש הדיווח",
                                                    elem_classes="pc-month")
                            period_default = gr.State(current_month())  # ברירת המחדל האחרונה שהוצגה
                        with gr.Row():
                            net_in = gr.Number(label="נטו החודש (₪)")
                            pension_m_in = gr.Number(label="הפקדה לפנסיה (₪)")
                            study_m_in = gr.Number(label="הפקדה להשתלמות (₪)")
                        payslip_in = gr.UploadButton("צרף תלוש שלך (PDF, לא חובה)", file_types=[".pdf"], size="sm",
                                                     elem_classes="pc-upload")
                        payslip_status = gr.HTML("")
                        slip_note = gr.HTML("")
                        slip_period = gr.State(None)  # חודש התלוש שלך, או None
                        with gr.Row():
                            partner_net_in = gr.Number(label="נטו בן/בת הזוג החודש (₪, לא חובה)", visible=partner_shown)
                            partner_pension_in = gr.Number(label="פנסיה בן/בת הזוג החודש (₪, לא חובה)", visible=partner_shown)
                            partner_study_in = gr.Number(label="השתלמות בן/בת הזוג החודש (₪, לא חובה)", visible=partner_shown)
                        partner_slip_in = gr.UploadButton("צרף תלוש של בן/בת הזוג (PDF, לא חובה)", file_types=[".pdf"],
                                                          size="sm", elem_classes="pc-upload", visible=partner_shown)
                        partner_status = gr.HTML("")
                        partner_slip_note = gr.HTML("")
                        partner_slip_period = gr.State(None)  # חודש התלוש של בן/בת הזוג, או None
                        with gr.Row():
                            amount_mode_in = gr.Radio(list(AMOUNT_MODES), value=PERCENT_MODE, label="כמה להשקיע החודש")
                            amount_in = gr.Number(**supported(gr.Number, label=AMOUNT_LABEL, value=default_pct.value,
                                                              info=default_pct.explanation))
                        salary_btn = gr.Button(REPORT_LABEL, variant="primary")
                        cancel_edit_btn = gr.Button("בטל עריכה", variant="secondary", visible=False)
                    with gr.Column(scale=3):
                        salary_display = gr.HTML(MONTHLY_EMPTY, elem_id=REPORT_ID)
                        ask_btn = gr.Button("יש לך שאלות? שאל את הסוכן", variant="primary", visible=False,
                                            elem_classes="pc-next")
                with gr.Column(visible=False, elem_id=DELETE_ASK_ID) as delete_confirm:
                    delete_question = gr.HTML("")
                    with gr.Row():
                        delete_yes_btn = gr.Button("כן, מחק את הדיווח", variant="stop")
                        delete_no_btn = gr.Button("ביטול", variant="secondary")
                delete_status = gr.HTML("")
                history_display = gr.HTML(history_now)
                month_item, to_delete = gr.Textbox(visible=False), gr.State(None)  # month_item מתמלא רק ב-MONTH_JS
                edit_btn = gr.Button("ערוך חודש", visible="hidden", elem_id=EDIT_ID)
                delete_btn = gr.Button("מחק חודש", visible="hidden", elem_id=DELETE_ID)

            # --- שאל את הסוכן ---
            with gr.Tab("שאל את הסוכן", id="chat"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=5, elem_classes="pc-panel"):
                        chatbot = gr.Chatbot(**supported(
                            gr.Chatbot, label="שיחה", show_label=False, height=480, rtl=True,
                            placeholder="<strong>שאלות על ההצעה, קרן החירום או ההשקעה החודשית</strong><br>הסוכן מכיר את הפרופיל שלך, והמספרים מחושבים בקוד."))
                        with gr.Row():
                            suggestion_buttons = [gr.Button(t, size="sm", variant="secondary", elem_classes="pc-suggest") for t in SUGGESTIONS]
                        with gr.Row():
                            msg_input = gr.Textbox(**supported(gr.Textbox, placeholder="כתוב כאן הודעה ולחץ Enter...", show_label=False,
                                                               container=False, scale=6, lines=1, max_lines=4, rtl=True))
                            send_btn = gr.Button("שליחה", variant="primary", scale=1)
                        clear_btn = gr.Button("שיחה חדשה", size="sm", variant="secondary")
                    with gr.Column(scale=3, elem_classes="pc-side"):
                        profile_display = gr.HTML(profile_html(initial_profile))

        # החלון שאחרי "שמור והמשך", מחוץ ללשוניות
        save_keys = gr.State(None)  # מה לסמן אם נשארים עם הבחירה. None = אין חלון
        with gr.Column(visible=False, elem_id=MODAL_ID) as modal:
            with gr.Column(elem_classes="pc-modal-card"):
                modal_text = gr.HTML("")
                keep_btn = gr.Button("אני מבין, נשאר עם הבחירה שלי", variant="primary")
                change_btn = gr.Button("אני רוצה לשנות", variant="secondary")

        # --- חיווט ---
        form_inputs = [form[f] for f in FORM_FIELDS]
        refreshed = [picture_display, history_display]
        profile_views = [profile_state, intake_panel, profile_display]
        chat_views = [intake_msg, intake_history, intake_chatbot, chat_info, chat_pending, details_card]
        form["marital_status"].change(fn=lambda status: (gr.update(visible=status in PARTNERED_STATUSES),
                                                         gr.update(visible=status in CHILDREN_STATUSES)),
                                      inputs=form["marital_status"],
                                      outputs=[form["spouse_monthly_net_income"], form["children_count"]])
        deposit_views = [form["monthly_deposit"], form["deposit_note"], form["deposit_auto_btn"]]
        live_views = [*deposit_views, intake_panel]
        refresh_form, edit_deposit, reset_deposit = make_live_form_handlers(store, user_id)
        # תור אחד לכל האירועים של הטופס, כולל השמירה: הקלדה ידנית נרשמת לפני חישוב שהגיע אחריה, ותצוגה מקדימה
        # שחושבה לפני השמירה לא מוצגת אחריה
        form_queue = dict(concurrency_id="form", concurrency_limit=1)
        one_queue = dict(show_progress="hidden", **form_queue)
        form_event = dict(fn=refresh_form, inputs=[deposit_manual, *form_inputs], outputs=live_views, **one_queue)
        # change ולא input: ב-Gradio האירוע input לא נשלח במחיקה, בהדבקה ובמקלדת טלפון. הסכום החודשי, שהקוד ממלא, לא כאן
        gr.on([form[f].change for f in FORM_FIELDS if f != "monthly_deposit"], trigger_mode="always_last", **form_event)
        deposit_edited = gr.Checkbox(visible=False)  # מתמלא רק ב-DEPOSIT_EDITED_JS
        form["monthly_deposit"].change(fn=edit_deposit, js=DEPOSIT_EDITED_JS, inputs=[deposit_edited, *form_inputs],
                                       outputs=[deposit_manual, *live_views], trigger_mode="always_last", **one_queue)
        form["deposit_auto_btn"].click(fn=reset_deposit, inputs=form_inputs,
                                       outputs=[deposit_manual, form["unknown_fields"], *live_views], **one_queue)
        goal_inputs, share_boxes = [form[f] for f in GOAL_INPUTS], [form[f] for f in SHARE_FIELDS]
        # תור נפרד: רק התצוגה של המטרות. בתור של הטופס השורה של מטרה חדשה חיכתה לכל החישובים שלפניה
        goal_queue = dict(concurrency_id="goals", concurrency_limit=1, show_progress="hidden")
        goal_views = dict(inputs=goal_inputs, outputs=[
            *form["goal_rows"], *share_boxes, form["goal_other"], form["equal_btn"], form["shares_note"]], **goal_queue)
        form["investment_goal"].change(fn=show_goals, trigger_mode="always_last", **goal_views)
        form["equal_btn"].click(fn=split_equally, **goal_views)
        gr.on([box.change for box in share_boxes], fn=check_shares, inputs=goal_inputs, outputs=form["shares_note"],
              trigger_mode="always_last", **goal_queue)
        # הטקסט החופשי נקרא כשיוצאים מהתיבה, כדי שהכרטיס "כך הבנתי" יהיה מולך לפני השמירה
        text_state = [read_texts, pending_text, chat_pending, removed, *form_inputs]
        text_views = [pending_text, read_texts, details_card]
        read_queue = dict(concurrency_id="read_text", concurrency_limit=1)
        gr.on([form["life_stage_text"].blur, form["goal_other"].blur], fn=make_read_text_handler(store, user_id),
              inputs=text_state, outputs=text_views, show_progress="hidden", **read_queue)
        remove_btn.click(fn=make_remove_detail_handler(store, user_id), js=REMOVE_JS,
                         inputs=[remove_item, pending_text, chat_pending, removed, *form_inputs],
                         outputs=[pending_text, chat_pending, removed, details_card])
        for event in (intake_send_btn.click, intake_msg.submit):
            event(fn=make_intake_chat_handler(store, user_id),
                  inputs=[intake_msg, intake_history, pending_text, removed, *form_inputs], outputs=chat_views)
        # שמירה מיידית בקוד -> הבדיקה (היחידה שמחכים לה) -> חלון או מעבר -> הכפתור נפתח. רק אחרי זה קוראים טקסט שעוד לא נקרא
        modal_views = [modal, modal_text, save_keys, keep_btn, change_btn]
        save_btn.click(fn=start_save, js=START_SAVE_JS, inputs=shown_token, outputs=[save_btn, shown_at_save],
                       queue=False).then(
            fn=make_save_handler(store, user_id),
            inputs=[shown_at_save, pending_text, chat_pending, read_texts, intake_history, *form_inputs, deposit_manual],
            outputs=[form_status, pending_text, chat_pending, details_card, intake_history, intake_chatbot, chat_info,
                     form["employment_status"], *profile_views], **form_queue).then(
            fn=refresh, inputs=None, outputs=refreshed).then(
            fn=make_save_notes_handler(store, user_id), inputs=form_status, outputs=modal_views).then(
            fn=next_tab, inputs=[form_status, save_keys], outputs=tabs).then(
            fn=lambda: gr.update(value=SAVE_LABEL, interactive=True), inputs=None, outputs=save_btn).then(
            fn=None, js=AFTER_SAVE_JS).then(
            fn=make_read_after_save_handler(store, user_id), inputs=[form_status, *text_state], outputs=text_views,
            show_progress="hidden", **read_queue).then(
            fn=waiting_notice, inputs=[form_status, pending_text, chat_pending, read_texts, *form_inputs],
            outputs=waiting_display)
        keep_btn.click(fn=make_keep_choice_handler(store, user_id), inputs=save_keys, outputs=modal_views).then(
            fn=lambda: gr.Tabs(selected="picture"), inputs=None, outputs=tabs).then(fn=None, js=SCROLL_TOP_JS)
        change_btn.click(fn=lambda: NO_NOTES, js=REMEMBER_BACK_JS, inputs=None, outputs=modal_views).then(
            fn=None, js=GO_BACK_JS)
        reset_btn.click(fn=lambda: gr.update(visible=True), inputs=None, outputs=reset_confirm)
        reset_no_btn.click(fn=lambda: gr.update(visible=False), inputs=None, outputs=reset_confirm)
        # אחרי המחיקה הדף נטען מחדש, וכך כל המסכים (כולל השיחות) מתחילים ריקים
        reset_yes_btn.click(fn=lambda: store.reset_user(user_id), inputs=None, outputs=None).then(
            fn=None, js="() => window.location.reload()")
        picture_tab.select(fn=refresh, inputs=None, outputs=refreshed)
        proposal_click = proposal_btn.click(fn=make_proposal_handler(store, user_id), inputs=None,
                                            outputs=proposal_display)
        # רק אחרי הלחיצה עצמה. ההתאמות ואישור או דחייה שלהן לא גוללים
        proposal_click.then(fn=None, js=scroll_to_js(PROPOSAL_ID))
        proposal_click.success(fn=lambda: gr.update(visible=True), inputs=None, outputs=to_monthly_btn)
        to_monthly_btn.click(fn=lambda: gr.Tabs(selected="monthly"), inputs=None, outputs=tabs).then(
            fn=None, js=SCROLL_TOP_JS)
        ask_btn.click(fn=lambda: (gr.Tabs(selected="chat"), ASK_ABOUT_MONTH), inputs=None,
                      outputs=[tabs, msg_input]).then(fn=None, js=SCROLL_TOP_JS)
        # קודם ההצעה הבסיסית (מיד, בלי LLM), ואז ההתאמה המוצעת לצידה
        adjustment_views = [adjustment_display, pending_adjustment]
        for event in (
            proposal_click.then(fn=make_adjustments_handler(store, user_id), inputs=None, outputs=adjustment_views),
            approve_btn.click(fn=make_approve_handler(store, user_id), inputs=pending_adjustment,
                              outputs=adjustment_views),
            reject_btn.click(fn=make_reject_handler(store, user_id), inputs=pending_adjustment,
                             outputs=adjustment_views)):
            event.then(fn=make_adjustment_buttons_handler(store, user_id), inputs=pending_adjustment,
                       outputs=[adjustment_buttons, approve_btn])
        monthly_defaults = make_monthly_defaults_handler(store, user_id)
        defaults_outputs = [amount_mode_in, amount_in, partner_net_in, partner_pension_in, partner_study_in,
                            partner_slip_in]
        monthly_tab.select(fn=monthly_defaults, inputs=editing, outputs=defaults_outputs)
        monthly_tab.select(fn=refresh_period, inputs=[period_in, period_default], outputs=[period_in, period_default])
        salary_click = salary_btn.click(fn=make_monthly_handler(store, user_id),
                         inputs=[net_in, pension_m_in, study_m_in, amount_mode_in, amount_in, partner_net_in,
                                 partner_pension_in, partner_study_in, period_in, editing],
                         outputs=salary_display)
        salary_click.then(fn=None, js=scroll_to_js(REPORT_ID))
        start_edit, end_edit = make_edit_handlers(store, user_id)
        month_form = [editing, edit_note, period_in, cancel_edit_btn, salary_btn, net_in, pension_m_in, study_m_in,
                      amount_mode_in, amount_in, partner_net_in, partner_pension_in, partner_study_in, partner_slip_in,
                      slip_period, partner_slip_period, payslip_status, partner_status]
        balances = dict(fn=make_form_refresh_handler(store, user_id, BALANCE_BOXES), inputs=None,
                        outputs=[form[f] for f in BALANCE_BOXES])
        shown_proposal = dict(fn=make_shown_proposal_handler(store, user_id),
                              inputs=[proposal_display, pending_adjustment],
                              outputs=[proposal_display, adjustment_display])
        clear_delete = dict(fn=lambda: ("", gr.update(visible=False)), inputs=None, outputs=[delete_status, delete_confirm])
        salary_click.then(
            fn=refresh, inputs=None, outputs=refreshed).then(
            fn=show_ask_button, inputs=salary_display, outputs=ask_btn).then(
            fn=end_edit, inputs=[editing, salary_display], outputs=month_form).then(**balances).then(
            **shown_proposal).then(**clear_delete)
        edit_btn.click(fn=start_edit, js=MONTH_JS, inputs=month_item, outputs=month_form).then(
            fn=None, js=scroll_to_js(MONTH_FORM_ID)).then(**clear_delete)
        cancel_edit_btn.click(fn=end_edit, inputs=editing, outputs=month_form)
        delete_btn.click(fn=ask_delete, js=MONTH_JS, inputs=month_item,
                         outputs=[to_delete, delete_question, delete_confirm]).then(
            fn=None, js=scroll_to_js(DELETE_ASK_ID))
        delete_no_btn.click(**clear_delete)
        # אחרי מחיקה, הדיווח שהוצג למעלה כבר לא מתאר את המצב, וטופס עריכה פתוח נסגר
        delete_yes_btn.click(fn=make_delete_handler(store, user_id), inputs=to_delete,
                             outputs=[delete_status, delete_confirm]).then(
            fn=refresh, inputs=None, outputs=refreshed).then(
            fn=end_edit, inputs=editing, outputs=month_form).then(
            fn=lambda: (MONTHLY_EMPTY, gr.update(visible=False)), inputs=None, outputs=[salary_display, ask_btn]).then(
            **balances).then(**shown_proposal)
        # המסך נבנה פעם אחת בהפעלה, ולכן בכל טעינת דף הכול מתמלא מחדש ממה ששמור
        # אחד אחרי השני ולא במקביל: כולם קוראים מאותו חיבור למסד הנתונים
        demo.load(fn=make_form_load_handler(store, user_id), inputs=None,
                  outputs=[*form_inputs, deposit_manual, *deposit_views[1:],
                           *form["goal_rows"], form["equal_btn"], form["shares_note"]]).then(
            fn=lambda: _profile_views(store.load_profile(user_id)), inputs=None, outputs=profile_views).then(
            **form_event).then(
            fn=refresh, inputs=None, outputs=refreshed)
        demo.load(fn=None, js=REPLACE_ZERO_JS)
        demo.load(fn=None, js=WATCH_DEPOSIT_JS)
        demo.load(fn=None, js=WATCH_PAGE_JS)
        demo.load(fn=refresh_period, inputs=None, outputs=[period_in, period_default])
        slip_months = dict(fn=make_slip_months_handler(store, user_id),
                           inputs=[period_in, slip_period, partner_slip_period, editing], outputs=[slip_note, partner_slip_note])
        period_in.change(**slip_months)
        partner_slip_in.upload(fn=make_payslip_handler(store, user_id, PARTNER_PAYSLIP_OK), inputs=[partner_slip_in, editing],
                               outputs=[partner_net_in, partner_pension_in, partner_study_in, partner_slip_period,
                                        partner_status]).then(**slip_months)
        payslip_in.upload(fn=make_payslip_handler(store, user_id), inputs=[payslip_in, editing],
                          outputs=[net_in, pension_m_in, study_m_in, slip_period, payslip_status]).then(**slip_months)

        chat = make_chat_handler(store, user_id)
        before_turn = gr.State(initial_profile)
        for event in (send_btn.click, msg_input.submit):
            event(fn=lambda profile: profile, inputs=profile_state, outputs=before_turn).then(
                fn=chat, inputs=[msg_input, chatbot, profile_state],
                outputs=[msg_input, chatbot, *profile_views]).then(
                fn=make_chat_sync_handler(store, user_id), inputs=[before_turn, deposit_manual],
                outputs=[*form_inputs, deposit_manual]).then(**form_event).then(
                fn=refresh, inputs=None, outputs=refreshed)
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