"""שכבת מסד נתונים (SQLite): משתמשים, פרופיל, תלושים שהועלו ודיווחים חודשיים."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from portfolio_copilot.schemas import InvestorProfile, current_month

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    created_at  TEXT NOT NULL
);

-- הפרופיל נשמר כ-JSON אחד לכל משתמש (הסכמה נשארת ב-Pydantic)
CREATE TABLE IF NOT EXISTS profiles (
    user_id     INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    data_json   TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- holdings, deposits, plans: טבלאות מגרסאות קודמות. לא בשימוש, ונשארות כדי לא לשנות מסד קיים.
-- state: ערכים לפי מפתח לכל משתמש (JSON). היום: ההתאמה המאושרת להצעה (adjustments.py), והחודשים שכבר כלולים בפרופיל
CREATE TABLE IF NOT EXISTS holdings (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol      TEXT NOT NULL,
    quantity    REAL NOT NULL,
    avg_cost    REAL,
    updated_at  TEXT NOT NULL,
    UNIQUE (user_id, symbol)
);

CREATE TABLE IF NOT EXISTS deposits (
    id            INTEGER PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount        REAL NOT NULL,
    deposited_at  TEXT NOT NULL,
    note          TEXT
);

-- תלושים שהועלו בדיווח החודשי (רק המספרים שחולצו, לא הקובץ)
CREATE TABLE IF NOT EXISTS documents (
    id           INTEGER PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    doc_type     TEXT NOT NULL,
    period       TEXT,
    data_json    TEXT NOT NULL,
    uploaded_at  TEXT NOT NULL,
    UNIQUE (user_id, doc_type, period)
);

CREATE TABLE IF NOT EXISTS plans (
    user_id     INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    data_json   TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS state (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key         TEXT NOT NULL,
    data_json   TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

-- היסטוריית הדיווחים החודשיים (MonthlyReport כ-JSON)
CREATE TABLE IF NOT EXISTS salary_events (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    period      TEXT,
    net         REAL NOT NULL,
    data_json   TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
"""


USER_TABLES = ("profiles", "documents", "state", "salary_events", "holdings", "deposits", "plans")
ALL_HISTORY = -1  # SQLite: LIMIT -1 הוא בלי הגבלה
IN_PROFILE_KEY = "reports_in_profile"  # טבלת state: החודשים שכבר כלולים בסכומים שבפרופיל


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path = "data/portfolio.db"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # --- משתמשים ---
    def get_or_create_user(self, name: str) -> int:
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO users (name, created_at) VALUES (?, ?)", (name, _now())
            )
        row = self.conn.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
        return row["id"]

    # --- פרופיל ---
    def save_profile(self, user_id: int, profile: InvestorProfile) -> None:
        with self.conn:
            self.conn.execute(
                """INSERT INTO profiles (user_id, data_json, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                       data_json = excluded.data_json, updated_at = excluded.updated_at""",
                (user_id, profile.model_dump_json(), _now()),
            )

    def load_profile(self, user_id: int) -> InvestorProfile:
        row = self.conn.execute(
            "SELECT data_json FROM profiles WHERE user_id = ?", (user_id,)
        ).fetchone()
        return InvestorProfile.model_validate_json(row["data_json"]) if row else InvestorProfile()

    # --- מסמכים ---
    def save_document(self, user_id: int, doc: dict) -> None:
        with self.conn:
            self.conn.execute(
                """INSERT INTO documents (user_id, doc_type, period, data_json, uploaded_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, doc_type, period) DO UPDATE SET
                       data_json = excluded.data_json, uploaded_at = excluded.uploaded_at""",
                (user_id, doc["doc_type"], doc.get("period"), json.dumps(doc, ensure_ascii=False), _now()),
            )

    # --- ערכים לפי מפתח (טבלת state) ---
    def set_state(self, user_id: int, key: str, data: dict) -> None:
        with self.conn:
            self.conn.execute(
                """INSERT INTO state (user_id, key, data_json, updated_at) VALUES (?, ?, ?, ?)
                   ON CONFLICT(user_id, key) DO UPDATE SET
                       data_json = excluded.data_json, updated_at = excluded.updated_at""",
                (user_id, key, json.dumps(data, ensure_ascii=False), _now()),
            )

    def get_state(self, user_id: int, key: str) -> dict | None:
        row = self.conn.execute(
            "SELECT data_json FROM state WHERE user_id = ? AND key = ?", (user_id, key)
        ).fetchone()
        return json.loads(row["data_json"]) if row else None

    def delete_state(self, user_id: int, key: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM state WHERE user_id = ? AND key = ?", (user_id, key))

    def reset_user(self, user_id: int) -> None:
        """מוחק את כל מה שנשמר על המשתמש: פרופיל, הגבלות, דיווחים, תלושים והתאמה מאושרת. אי אפשר לשחזר."""
        with self.conn:
            for table in USER_TABLES:
                self.conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))

    # --- דיווחים חודשיים ---
    # שורה אחת לכל חודש. דיווחים שנשמרו לפני העדכון האחרון של הסכומים בפרופיל כבר כלולים בהם (mark_reports_in_profile)
    def add_salary_event(self, user_id: int, result: dict) -> bool:
        """שומר דיווח. דיווח קודם על אותו חודש מוחלף, גם אם הסכומים שונים. מחזיר האם הוחלף דיווח."""
        with self.conn:
            replaced = self.conn.execute(
                "DELETE FROM salary_events WHERE user_id = ? AND period = ?", (user_id, result.get("period"))).rowcount
            self.conn.execute(
                "INSERT INTO salary_events (user_id, period, net, data_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, result.get("period"), result["net"], json.dumps(result, ensure_ascii=False), _now()),
            )
        return replaced > 0

    def reports_in_order(self, user_id: int) -> list[dict]:
        """כל הדיווחים לפי הסדר שבו דווחו לראשונה. החלוקה של דיווח תלויה באלה שדווחו לפניו (קרן החירום)."""
        rows = self.conn.execute(
            """SELECT data_json FROM salary_events WHERE id IN
                   (SELECT MAX(id) FROM salary_events WHERE user_id = ? GROUP BY COALESCE(period, id))
               ORDER BY id""", (user_id,)).fetchall()
        return [json.loads(r["data_json"]) for r in rows]

    def rewrite_reports(self, user_id: int, updated: list[dict], deleted: str | None = None) -> bool:
        """עריכה ומחיקה של דיווחים קיימים, הכול או כלום. כל חודש נשאר שורה אחת, במקום שלו בסדר הדיווח.
        updated: דיווחים מלאים, לפי period. חודש שלא דווח לא נוצר. deleted: חודש למחיקה. מחזיר האם משהו השתנה."""
        changed = 0
        with self.conn:
            for report in updated:
                row = (user_id, report["period"])
                self.conn.execute("""DELETE FROM salary_events WHERE user_id = ? AND period = ? AND id NOT IN
                    (SELECT MAX(id) FROM salary_events WHERE user_id = ? AND period = ?)""", (*row, *row))
                changed += self.conn.execute(
                    "UPDATE salary_events SET net = ?, data_json = ? WHERE user_id = ? AND period = ?",
                    (report["net"], json.dumps(report, ensure_ascii=False), *row)).rowcount
            if deleted:
                changed += self.conn.execute("DELETE FROM salary_events WHERE user_id = ? AND period = ?",
                                             (user_id, deleted)).rowcount
        return changed > 0

    def list_salary_events(self, user_id: int, limit: int = 12) -> list[dict]:
        """הדיווחים, מהחודש האחרון לראשון. במסד ישן עם כמה שורות לאותו חודש, רק האחרונה שנשמרה נקראת."""
        rows = self.conn.execute(
            """SELECT data_json FROM salary_events WHERE id IN
                   (SELECT MAX(id) FROM salary_events WHERE user_id = ? GROUP BY COALESCE(period, id))
               ORDER BY period DESC, id DESC LIMIT ?""", (user_id, limit)
        ).fetchall()
        return [json.loads(r["data_json"]) for r in rows]

    def mark_reports_in_profile(self, user_id: int) -> None:
        """הסכומים בפרופיל עודכנו עכשיו, ולכן כל הדיווחים שכבר נשמרו כלולים בהם, חוץ מחודשים שעוד לא הגיעו.
        נשמר לפי חודש, כך שגם תיקון מאוחר של דיווח כזה לא מתווסף שוב."""
        periods = [e.get("period") for e in self.list_salary_events(user_id, ALL_HISTORY)
                   if (e.get("period") or "") <= current_month()]
        self.set_state(user_id, IN_PROFILE_KEY, {"periods": periods})

    def reports_in_profile(self, user_id: int) -> list[str]:
        """החודשים שהסכומים שלהם כבר כלולים בפרופיל."""
        return (self.get_state(user_id, IN_PROFILE_KEY) or {}).get("periods", [])

    def list_new_reports(self, user_id: int, until: str | None = None) -> list[dict]:
        """הדיווחים שעדיין לא כלולים בסכומים שבפרופיל. רק הם מתווספים לכסף הנזיל, לפנסיה, להשתלמות ולקרן החירום.
        דיווח על חודש עתידי נכנס רק כשהחודש מגיע. until: חודש מאוחר יותר, כדי לתכנן אותו לפי מה שתוכנן לפניו."""
        until = until or current_month()
        included = self.reports_in_profile(user_id)
        return [e for e in self.list_salary_events(user_id, ALL_HISTORY)
                if e.get("period") not in included and (e.get("period") or "") <= until]
