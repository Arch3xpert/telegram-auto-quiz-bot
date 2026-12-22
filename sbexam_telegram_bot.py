#!/usr/bin/env python3
"""SBEXAM Telegram Quiz Bot.

One bot, many groups/channels: every group or channel that adds the bot is
registered and receives the same scheduled quiz broadcast (native Telegram
quiz polls with the correct answer hidden until a student taps an option).

The bot token is read from the BOT_TOKEN environment variable (or a local
.env file next to this script). Never commit your real token to GitHub.
See README.md for the full step-by-step setup.
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "bot_state.sqlite3"
QUIZ_BANK = BASE / "quiz_bank.jsonl"
IMPORTANT_QUEUE = BASE / "important_messages.jsonl"
CONFIG_PATH = BASE / "config.json"
PENDING_PHONE_PATH = BASE / "pending_phone.json"
IST = ZoneInfo("Asia/Kolkata")


def load_env():
    """Load KEY=VALUE pairs from a local .env file (if present) into the
    environment. Existing environment variables win."""
    env_path = BASE / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_config():
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text())
    return {}


load_env()
CONFIG = load_config()

# Quiz schedule (IST): har time 2 quiz, 5 minute gap = roz kul 8 quiz.
# Change these in config.json ("quiz_slots": [[6, 0], [6, 5], ...]).
# Empty list [] = no scheduled quizzes (manual/on-demand only).
SLOTS = [tuple(slot) for slot in CONFIG.get(
    "quiz_slots",
    [[6, 0], [6, 5], [11, 0], [11, 5], [15, 0], [15, 5], [19, 30], [19, 35]],
)]
CONTACT = CONFIG.get("contact", "+91 9934718633")
GROUP_LINK = CONFIG.get("group_link", "https://t.me/sbexamchat")
BOT_LINK = CONFIG.get("bot_link", "https://t.me/SBExam_Bot?start=join")
REPO_LINK = CONFIG.get("repo_link", "https://github.com/Arch3xpert/telegram-auto-quiz-bot")
COURSE_FEE = CONFIG.get("course_fee", "₹1,000")
WHATSAPP_LINK = "https://wa.me/" + "".join(ch for ch in CONTACT if ch.isdigit())


def slot_text():
    if not SLOTS:
        return "quiz schedule jald hi announce hoga"
    times = []
    for hour, minute in SLOTS:
        suffix = "AM" if hour < 12 else "PM"
        h12 = hour % 12 or 12
        times.append(f"{h12}:{minute:02d} {suffix}")
    return ", ".join(times) + " IST"
SHARE_TEXT = (
    f"📚 Roz Jharkhand Samanya Gyaan quiz — {slot_text()}\n"
    "SBEXAM Classes ke quiz group se judein aur apne doston ko bhi share karein! 🙏\n\n"
    f"👉 Group: {GROUP_LINK}\n"
    f"👉 Bot: {BOT_LINK}"
)
SHARE_BUTTONS = [
    [{"text": "📚 Quiz group join karein", "url": GROUP_LINK},
     {"text": "🤖 Bot start karein", "url": BOT_LINK}],
    [{"text": "🔗 Doston ko share karein",
      "url": "https://t.me/share/url?url=https%3A%2F%2Ft.me%2Fsbexamchat"
             "&text=Roz%204%20Jharkhand%20Samanya%20Gyaan%20quiz%20ke%20liye"
             "%20SBEXAM%20Classes%20group%20join%20karein!"}],
]

FORK_TEXT = (
    "🍴 Apna khud ka Telegram Auto Quiz Bot banao!\n\n"
    "Kuch banane ki zaroorat nahi hai — bas fork karo, apna token daalo, "
    "aur tumhara bot ready ho jayega.\n\n"
    "1️⃣ Neeche 'Fork karo' button dabakar code apne GitHub par le lo\n"
    "2️⃣ @BotFather se /newbot karke apna bot token lo\n"
    "3️⃣ .env file mein token daalo aur chalao:\n"
    "     python3 sbexam_telegram_bot.py\n\n"
    "Bas! Tumhara bot bhi roz auto quiz dega, jo bolo wo publish karega, "
    "aur students ki enquiry bhi lega. Poora step-by-step guide README mein hai.\n\n"
    "⚠️ Apna token kisi ko mat bhejo — is bot ko bhi nahi."
)
FORK_BUTTONS = [
    [{"text": "🍴 Fork karo — apna bot banao", "url": REPO_LINK + "/fork"}],
    [{"text": "📖 Step-by-step setup guide", "url": REPO_LINK + "#readme"},
     {"text": "💻 Code dekho", "url": REPO_LINK}],
]

WELCOME = (
    "Namaste! SBEXAM Daily Quiz is group mein activate ho gaya hai. "
    f"Roz quiz aayenge: {slot_text()}. "
    "Band karne ke liye group admin /quiz_off bhej sakta hai, "
    "wapas chalu karne ke liye /quiz_on."
)
HELP = (
    "SBEXAM Daily Quiz Bot\n"
    f"Roz quiz: {slot_text()}\n"
    "/quiz_on - quiz chalu karo (admin)\n"
    "/quiz_off - quiz band karo (admin)\n"
    f"SBEXAM Classes contact: {CONTACT}"
)
IMPORTANT_WORDS = (
    "urgent", "admission", "fees", "fee", "complaint", "problem", "doubt",
    "help", "galat", "wrong", "refund", "payment", "join karna", "joining",
)
AUTO_REPLIES = (
    (("admission", "join karna", "joining", "fees", "fee"),
     f"Admission/fees ki jaankari ke liye SBEXAM Classes se sampark karein: {CONTACT}"),
    (("notes", "pdf", "material"),
     "Notes/PDF ke liye apna topic yahin likh dein, sir tak message pahuncha diya jayega."),
    (("class timing", "timing", "class kab"),
     "Class timing ki confirm jaankari ke liye sir ko message karein: " + CONTACT),
    (("contact", "number", "phone"),
     f"SBEXAM Classes contact number: {CONTACT}"),
)


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS groups(
            chat_id INTEGER PRIMARY KEY, title TEXT, chat_type TEXT,
            active INTEGER DEFAULT 1, quiz_enabled INTEGER DEFAULT 1,
            joined_at TEXT, updated_at TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS sent_slots(
            slot_key TEXT PRIMARY KEY, quiz_id TEXT, sent_at TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS subscribers(
            chat_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            active INTEGER DEFAULT 1, joined_at TEXT, updated_at TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS topic_prefs(
            chat_id INTEGER PRIMARY KEY, category TEXT, value TEXT,
            times TEXT, updated_at TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS personal_sent(
            chat_id INTEGER, quiz_id TEXT, PRIMARY KEY(chat_id, quiz_id))"""
    )
    cols = [r[1] for r in conn.execute("PRAGMA table_info(groups)")]
    if "welcomed" not in cols:
        conn.execute("ALTER TABLE groups ADD COLUMN welcomed INTEGER DEFAULT 0")
    return conn


def register_group(conn, chat, active=True):
    now = datetime.now(IST).isoformat()
    conn.execute(
        """INSERT INTO groups(chat_id,title,chat_type,active,quiz_enabled,joined_at,updated_at)
           VALUES(?,?,?,?,1,?,?)
           ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title,
             chat_type=excluded.chat_type, active=excluded.active,
             updated_at=excluded.updated_at""",
        (chat["id"], chat.get("title", ""), chat.get("type", ""),
         1 if active else 0, now, now),
    )
    conn.commit()


def set_quiz_enabled(conn, chat_id, enabled):
    conn.execute("UPDATE groups SET quiz_enabled=? WHERE chat_id=?",
                 (1 if enabled else 0, chat_id))
    conn.commit()


def active_groups(conn):
    return [r[0] for r in conn.execute(
        "SELECT chat_id FROM groups WHERE active=1 AND quiz_enabled=1")]


def register_subscriber(conn, user, chat_id):
    """Remember everyone who messages the bot privately, so Manish can
    broadcast to them. A bot can only DM people who started it first."""
    now = datetime.now(IST).isoformat()
    conn.execute(
        """INSERT INTO subscribers(chat_id,username,first_name,active,joined_at,updated_at)
           VALUES(?,?,?,1,?,?)
           ON CONFLICT(chat_id) DO UPDATE SET username=excluded.username,
             first_name=excluded.first_name, active=1, updated_at=excluded.updated_at""",
        (chat_id, (user.get("username") or "").lower(),
         user.get("first_name", ""), now, now))
    conn.commit()


def broadcast_message(tg, conn, text, usernames=None, buttons=None):
    """Owner broadcast. No usernames: every active group + every private
    subscriber. With usernames: only subscribers matching them (people who
    never started the bot cannot be messaged and are reported back)."""
    sent, failed, missing = 0, 0, []
    if usernames:
        targets = []
        for name in usernames:
            row = conn.execute(
                "SELECT chat_id FROM subscribers WHERE username=? AND active=1",
                (name.lstrip("@").lower(),)).fetchone()
            if row:
                targets.append(row[0])
            else:
                missing.append(name)
    else:
        # Broadcast goes to every active group/channel, even where quizzes
        # are switched off (quiz_enabled only controls the quiz schedule).
        targets = [r[0] for r in conn.execute(
            "SELECT chat_id FROM groups WHERE active=1")] + \
            [r[0] for r in conn.execute(
                "SELECT chat_id FROM subscribers WHERE active=1")]
    for chat_id in dict.fromkeys(targets):
        result = tg.send_message(chat_id, text, buttons=buttons)
        if result.get("ok"):
            sent += 1
        else:
            failed += 1
            desc = str(result.get("description", "")).lower()
            if any(s in desc for s in ("blocked", "chat not found", "deactivated")):
                conn.execute("UPDATE subscribers SET active=0 WHERE chat_id=?",
                             (chat_id,))
                conn.commit()
        time.sleep(0.05)
    return sent, failed, missing


class Telegram:
    def call(self, method, payload=None):
        token = os.environ.get("BOT_TOKEN", "").strip()
        if token.startswith("bot"):
            token = token[3:]  # accept both "123:ABC" and "bot123:ABC"
        url = f"https://api.telegram.org/bot{token}/{method}"
        data = json.dumps(payload or {}).encode()
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            try:
                return json.loads(exc.read().decode())
            except Exception:
                return {"ok": False, "description": f"HTTP {exc.code}"}

    def send_message(self, chat_id, text, reply_to=None, buttons=None, keyboard=None):
        payload = {"chat_id": chat_id, "text": text}
        if reply_to:
            payload["reply_parameters"] = {"message_id": reply_to}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        if keyboard:
            payload["reply_markup"] = keyboard
        return self.call("sendMessage", payload)

    def send_quiz(self, chat_id, quiz, anonymous=False):
        return self.call("sendPoll", {
            "chat_id": chat_id,
            "question": quiz["question"][:300],
            "options": [str(o)[:100] for o in quiz["options"][:4]],
            "type": "quiz",
            "correct_option_id": int(quiz["correct_option_id"]),
            # Channel polls must be anonymous (Telegram rejects otherwise).
            "is_anonymous": anonymous,
            "explanation": str(quiz.get("explanation", ""))[:200],
        })


def load_quizzes():
    if not QUIZ_BANK.exists():
        return []
    out = []
    for line in QUIZ_BANK.read_text().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def next_quiz(conn, value=None):
    used = {r[0] for r in conn.execute("SELECT quiz_id FROM sent_slots")}
    for quiz in load_quizzes():
        if quiz["id"] in used:
            continue
        if value and not quiz_matches(quiz, value):
            continue
        return quiz
    return None


def broadcast_quiz(tg, conn, quiz):
    """Send one quiz to every registered group; drop groups that removed us."""
    sent, failed = 0, 0
    for chat_id in active_groups(conn):
        row = conn.execute("SELECT chat_type FROM groups WHERE chat_id=?",
                           (chat_id,)).fetchone()
        result = tg.send_quiz(chat_id, quiz,
                              anonymous=bool(row and row[0] == "channel"))
        if result.get("ok"):
            sent += 1
            # Manish 2026-12-21: only the quiz, never any message below it.
        else:
            failed += 1
            desc = str(result.get("description", "")).lower()
            if any(s in desc for s in ("kicked", "chat not found", "blocked",
                                        "not a member", "deactivated")):
                conn.execute("UPDATE groups SET active=0 WHERE chat_id=?", (chat_id,))
                conn.commit()
        time.sleep(0.1)  # stay well under Telegram bulk limits
    return sent, failed


def maybe_send_scheduled(tg, conn, now=None):
    now = now or datetime.now(IST)
    for hour, minute in owner_slots(conn):
        if (now.hour, now.minute) >= (hour, minute):
            slot_key = f"{now.date().isoformat()} {hour:02d}:{minute:02d}"
            done = conn.execute("SELECT 1 FROM sent_slots WHERE slot_key=?",
                                (slot_key,)).fetchone()
            # Only fire inside a 30-minute window so a restart never dumps
            # stale quizzes hours late.
            late = (now.hour * 60 + now.minute) - (hour * 60 + minute)
            if not done and late <= 30:
                quiz = next_quiz(conn, owner_topic(conn))
                if quiz is None:
                    print(f"[{slot_key}] quiz bank empty, skipped", flush=True)
                    conn.execute("INSERT OR IGNORE INTO sent_slots VALUES(?,?,?)",
                                 (slot_key, "EMPTY", now.isoformat()))
                    conn.commit()
                    continue
                sent, failed = broadcast_quiz(tg, conn, quiz)
                conn.execute("INSERT OR IGNORE INTO sent_slots VALUES(?,?,?)",
                             (slot_key, quiz["id"], now.isoformat()))
                conn.commit()
                print(f"[{slot_key}] quiz {quiz['id']} sent={sent} failed={failed}",
                      flush=True)




# ---------------------------------------------------------------------------
# Options / setup menu: auto quiz on a topic, a subject or an exam, set the
# time, or add a quiz manually. /options kholo aur button dabao.
# ---------------------------------------------------------------------------
PENDING_MANUAL_PATH = BASE / "pending_manual.json"

TOPIC_OPTIONS = ["Samvidhan", "Jharkhand GK", "Bharat GK", "Itihaas", "Bhugol"]
SUBJECT_OPTIONS = ["Maths", "Reasoning", "Science", "English", "Hindi", "Computer"]
EXAM_OPTIONS = ["JTET", "SSC GD", "Railway", "Banking", "UPSC", "JAC Board"]

TIME_PRESETS = {
    "1": ("Roz 1 baar — subah 7 baje", [[7, 0]]),
    "2": ("Roz 2 baar — 7 AM aur 7 PM", [[7, 0], [19, 0]]),
    "4": ("Roz 4 baar — 6 AM, 11 AM, 3 PM, 7:30 PM",
          [[6, 0], [11, 0], [15, 0], [19, 30]]),
    "off": ("Auto quiz band karo", []),
}

# Quiz bank mein topic dhundhne ke shabd (subject + question mein match hota hai)
TOPIC_KEYWORDS = {
    "Samvidhan": ("samvidhan", "anuchhed", "article", "constitution", "anusuchi"),
    "Jharkhand GK": ("jharkhand",),
    "Bharat GK": ("bharat", "india"),
    "Itihaas": ("itihaas", "itihas", "history"),
    "Bhugol": ("bhugol", "geography", "nadi", "parvat"),
    "Maths": ("maths", "ganit", "pratishat", "percentage"),
    "Reasoning": ("reasoning", "tark"),
    "Science": ("science", "vigyaan", "vigyan"),
    "English": ("english", "grammar"),
    "Hindi": ("hindi", "vyakaran"),
    "Computer": ("computer", "internet", "software"),
    "JTET": ("jtet", "jharkhand"),
    "SSC GD": ("ssc",),
    "Railway": ("railway", "rrb"),
    "Banking": ("banking", "bank", "rbi"),
    "UPSC": ("upsc", "samvidhan", "bharat"),
    "JAC Board": ("jac", "jharkhand"),
}

OPTIONS_TEXT = (
    "⚙️ Options — apna auto quiz set karo\n\n"
    "🎯 Kisi topic par auto quiz chahiye?\n"
    "📖 Kisi subject par?\n"
    "🏆 Kisi exam ki taiyaari ke liye?\n"
    "🕐 Quiz kis time aaye, ye bhi set karo.\n"
    "✍️ Ya apna quiz khud manual daalo.\n\n"
    "Neeche button dabakar chuno 👇"
)
OPTIONS_BUTTONS = [
    [{"text": "🎯 Topic par Auto Quiz", "callback_data": "opt:topic"}],
    [{"text": "📖 Subject par Auto Quiz", "callback_data": "opt:subject"}],
    [{"text": "🏆 Exam par Auto Quiz", "callback_data": "opt:exam"}],
    [{"text": "🕐 Time Set Karo — kab kab quiz aaye", "callback_data": "opt:time"}],
    [{"text": "✍️ Manual Quiz Daalo", "callback_data": "opt:manual"}],
    [{"text": "📚 Abhi Ek Quiz Do", "callback_data": "opt:now"}],
]

MANUAL_FORMAT = (
    "✍️ Apna quiz is format mein bhejo (sab ek hi message mein, | se alag karke):\n\n"
    "Sawaal | Option A | Option B | Option C | Option D | Sahi option number (1-4) | Jawab ki detail\n\n"
    "Example:\n"
    "Jharkhand ki rajdhani kahan hai? | Ranchi | Dhanbad | Jamshedpur | Bokaro | 1 | "
    "Sahi jawab: A. Ranchi Jharkhand ki rajdhani hai."
)


def category_buttons(category, options):
    rows, row = [], []
    for value in options:
        row.append({"text": value, "callback_data": f"quizcat:{category}:{value}"})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": "✏️ Apna Khud Likho",
                  "callback_data": f"custom:{category}"}])
    rows.append([{"text": "⬅️ Wapas Options", "callback_data": "opt:menu"}])
    return rows


def save_pref(conn, chat_id, category=None, value=None, times=None):
    now = datetime.now(IST).isoformat()
    conn.execute(
        "INSERT INTO topic_prefs(chat_id,category,value,times,updated_at) "
        "VALUES(?,?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET "
        "category=COALESCE(excluded.category, topic_prefs.category), "
        "value=COALESCE(excluded.value, topic_prefs.value), "
        "times=COALESCE(excluded.times, topic_prefs.times), "
        "updated_at=excluded.updated_at",
        (chat_id, category, value,
         json.dumps(times) if times is not None else None, now))
    conn.commit()


def get_pref(conn, chat_id):
    row = conn.execute(
        "SELECT category,value,times FROM topic_prefs WHERE chat_id=?",
        (chat_id,)).fetchone()
    if not row:
        return None
    return {"category": row[0], "value": row[1],
            "times": json.loads(row[2]) if row[2] else []}


def quiz_matches(quiz, value):
    words = TOPIC_KEYWORDS.get(value, (value.lower(),))
    haystack = (quiz.get("subject", "") + " " + quiz.get("question", "")).lower()
    return any(w in haystack for w in words)


def pick_quiz(conn, chat_id, value=None):
    """Ek quiz chuno jo is user ko pehle nahi gaya; value diya hai to usi
    topic/subject/exam ka. Kuch na mile to None."""
    sent = {r[0] for r in conn.execute(
        "SELECT quiz_id FROM personal_sent WHERE chat_id=?", (chat_id,))}
    quizzes = load_quizzes()
    if value:
        quizzes = [q for q in quizzes if quiz_matches(q, value)]
    for quiz in quizzes:
        if quiz["id"] not in sent:
            return quiz
    return quizzes[0] if quizzes else None


def send_personal_quiz(tg, conn, chat_id, value=None):
    quiz = pick_quiz(conn, chat_id, value)
    if quiz is None:
        return False
    result = tg.send_quiz(chat_id, quiz)
    if result.get("ok"):
        conn.execute("INSERT OR IGNORE INTO personal_sent VALUES(?,?)",
                     (chat_id, quiz["id"]))
        conn.commit()
        return True
    return False


def load_pending_manual():
    try:
        return json.loads(PENDING_MANUAL_PATH.read_text())
    except Exception:
        return {}


def save_pending_manual(pending):
    PENDING_MANUAL_PATH.write_text(json.dumps(pending, ensure_ascii=False))


def add_manual_quiz(text, subject="Manual"):
    """'Sawaal | A | B | C | D | 1 | detail' format parse karke quiz bank
    mein jodo. Galat format par (None, wajah) wapas karo."""
    parts = [p.strip() for p in text.split("|")]
    if len(parts) < 6:
        return None, "Format pura nahi hai. Sawaal, 4 option aur sahi number — sab | se alag karke bhejo."
    question, options = parts[0], parts[1:5]
    if not question or not all(options):
        return None, "Sawaal aur chaaro option bharna zaroori hai."
    if len(question) > 300:
        return None, "Sawaal 300 character se bada hai, chhota karo."
    if any(len(o) > 100 for o in options):
        return None, "Koi option 100 character se bada hai, chhota karo."
    try:
        correct = int(parts[5]) - 1
        assert 0 <= correct <= 3
    except Exception:
        return None, "Sahi option ka number 1 se 4 ke beech likho."
    explanation = parts[6][:200] if len(parts) > 6 else ""
    quiz = {
        "id": "manual-" + datetime.now(IST).strftime("%Y%m%d%H%M%S"),
        "subject": subject, "difficulty": "manual",
        "question": question, "options": options,
        "correct_option_id": correct, "explanation": explanation,
    }
    with QUIZ_BANK.open("a") as fh:
        fh.write(json.dumps(quiz, ensure_ascii=False) + "\n")
    return quiz, ""


def maybe_send_personal(tg, conn, now=None):
    """Jis user ne time set kiya hai, use uske topic ka quiz usi time par
    private chat mein bhejo (roz, ek time par ek baar)."""
    now = now or datetime.now(IST)
    for chat_id, value, times_json in conn.execute(
            "SELECT chat_id,value,times FROM topic_prefs"):
        if not times_json:
            continue
        for hour, minute in json.loads(times_json):
            if (now.hour, now.minute) != (hour, minute):
                continue
            key = f"personal:{chat_id}:{now.date().isoformat()}:{hour:02d}:{minute:02d}"
            if conn.execute("SELECT 1 FROM kv WHERE key=?", (key,)).fetchone():
                continue
            conn.execute("INSERT OR IGNORE INTO kv VALUES(?,?)", (key, "1"))
            conn.commit()
            send_personal_quiz(tg, conn, chat_id, value)



# ---------------------------------------------------------------------------
# Khud set karo: user apna topic/subject/exam aur apna time khud likh sakta
# hai, owner apne bot ka exam aur broadcast time khud set kar sakta hai.
# Jo set hoga, bot use automate kar dega.
# ---------------------------------------------------------------------------
PENDING_CUSTOM_PATH = BASE / "pending_custom.json"


def load_pending_custom():
    try:
        return json.loads(PENDING_CUSTOM_PATH.read_text())
    except Exception:
        return {}


def save_pending_custom(pending):
    PENDING_CUSTOM_PATH.write_text(json.dumps(pending, ensure_ascii=False))


def parse_times(text):
    """'7:30 AM, 9 PM' / '06:00 19:30' jaise time parse karo.
    Galat format par None."""
    import re
    found = re.findall(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text.lower())
    times = []
    for hour_s, minute_s, suffix in found:
        hour, minute = int(hour_s), int(minute_s or 0)
        if suffix == "pm" and hour < 12:
            hour += 12
        elif suffix == "am" and hour == 12:
            hour = 0
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        if [hour, minute] not in times:
            times.append([hour, minute])
    return times or None


def times_text(times):
    out = []
    for hour, minute in times:
        suffix = "AM" if hour < 12 else "PM"
        out.append(f"{hour % 12 or 12}:{minute:02d} {suffix}")
    return ", ".join(out) + " IST"


def kv_get(conn, key):
    row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def kv_set(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (key, value))
    conn.commit()


def owner_slots(conn):
    raw = kv_get(conn, "owner_slots")
    if raw:
        return [tuple(t) for t in json.loads(raw)]
    return SLOTS


def owner_topic(conn):
    return kv_get(conn, "owner_topic") or None


SETUP_TEXT = (
    "🛠️ Bot Setup — sab kuch khud set karo, automation mera kaam hai\n\n"
    "🏆 Exam / Topic set karo — group/channel mein usi par quiz jayega\n"
    "🕐 Broadcast time set karo — quiz kab kab jaye\n"
    "✍️ Manual quiz daalo — apna sawaal khud jodo\n"
    "📚 Abhi quiz bhejo — sab groups/channels mein turant\n\n"
    "Jo set karoge, bot use roz auto chala dega. 👇"
)
SETUP_BUTTONS = [
    [{"text": "🏆 Exam / Topic Khud Set Karo", "callback_data": "setup:topic"}],
    [{"text": "🕐 Broadcast Time Khud Set Karo", "callback_data": "setup:time"}],
    [{"text": "✍️ Manual Quiz Daalo", "callback_data": "opt:manual"}],
    [{"text": "📚 Abhi Sab Jagah Quiz Bhejo", "callback_data": "setup:now"}],
    [{"text": "⚙️ User Options Dekho", "callback_data": "opt:menu"}],
]


def queue_important(chat, message):
    sender = message.get("from", {})
    record = {
        "at": datetime.now(IST).isoformat(),
        "group": chat.get("title", ""),
        "chat_id": chat["id"],
        "sender": " ".join(filter(None, [sender.get("first_name"),
                                         sender.get("last_name")])),
        "username": sender.get("username", ""),
        "text": message.get("text", ""),
        "message_id": message.get("message_id"),
        "delivered": False,
    }
    with IMPORTANT_QUEUE.open("a") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_pending_phone():
    try:
        return json.loads(PENDING_PHONE_PATH.read_text())
    except Exception:
        return {}


def save_pending_phone(pending):
    PENDING_PHONE_PATH.write_text(json.dumps(pending, ensure_ascii=False))


def is_group_admin(tg, chat_id, user_id):
    result = tg.call("getChatMember", {"chat_id": chat_id, "user_id": user_id})
    if result.get("ok"):
        return result["result"].get("status") in ("creator", "administrator")
    return False


def handle_message(tg, conn, message, config, bot_username):
    chat = message.get("chat", {})
    text = (message.get("text") or "").strip()
    if chat.get("type") not in ("group", "supergroup"):
        register_subscriber(conn, message.get("from", {}), chat["id"])
        # Owner-only broadcast commands (Manish messaging his own bot):
        #   /broadcast <message>                  -> all groups + subscribers
        #   /send @user1 @user2 | <message>       -> only those subscribers
        sender_id = message.get("from", {}).get("id")
        if sender_id and sender_id == config.get("owner_telegram_id"):
            if text.startswith("/users"):
                rows = conn.execute(
                    "SELECT username, first_name, joined_at FROM subscribers "
                    "WHERE active=1 ORDER BY joined_at DESC LIMIT 15").fetchall()
                total = conn.execute(
                    "SELECT COUNT(*) FROM subscribers WHERE active=1").fetchone()[0]
                lines = [f"👥 Bot subscribers: {total}", "Sabse naye users:"]
                for username, first_name, joined_at in rows:
                    lines.append(f"• {first_name or ''} "
                                 f"{('@' + username) if username else ''} "
                                 f"({str(joined_at)[:10]})")
                tg.send_message(chat["id"], "\n".join(lines))
                return
            if text.startswith("/shareall"):
                sent, failed, _ = broadcast_message(
                    tg, conn, SHARE_TEXT, buttons=SHARE_BUTTONS)
                tg.send_message(chat["id"],
                                f"✅ Share message {sent} jagah gaya, {failed} fail.")
                return
            if text.startswith("/broadcast"):
                body = text[len("/broadcast"):].strip()
                if not body:
                    tg.send_message(chat["id"],
                                    "Format: /broadcast <message>\n"
                                    "Ye sab groups aur bot subscribers ko jayega.")
                    return
                sent, failed, _ = broadcast_message(tg, conn, body)
                tg.send_message(chat["id"],
                                f"✅ Broadcast ho gaya: {sent} jagah gaya, {failed} fail.")
                return
            if text.startswith("/send"):
                rest = text[len("/send"):].strip()
                names_part, sep, body = rest.partition("|")
                names = [w for w in names_part.split() if w.startswith("@")]
                if not sep or not names or not body.strip():
                    tg.send_message(chat["id"],
                                    "Format: /send @username1 @username2 | <message>\n"
                                    "Sirf unhi ko jayega jinhone bot ko pehle message kiya hai.")
                    return
                sent, failed, missing = broadcast_message(
                    tg, conn, body.strip(), usernames=names)
                reply = f"✅ {sent} ko gaya, {failed} fail."
                if missing:
                    reply += ("\n❌ Inko nahi gaya (bot ko pehle message nahi kiya): "
                              + ", ".join(missing))
                tg.send_message(chat["id"], reply)
                return
        if text.startswith("/share"):
            tg.send_message(chat["id"], SHARE_TEXT, buttons=SHARE_BUTTONS)
            return
        if text.startswith("/fork"):
            tg.send_message(chat["id"], FORK_TEXT, buttons=FORK_BUTTONS)
            return
        if text.startswith("/setup"):
            if sender_id == config.get("owner_telegram_id"):
                topic = owner_topic(conn) or "set nahi hai (sab quiz jayenge)"
                slots = owner_slots(conn)
                tg.send_message(
                    chat["id"],
                    SETUP_TEXT + f"\n\nAbhi set hai:\n🏆 Exam/Topic: {topic}\n"
                    f"🕐 Time: {times_text([list(t) for t in slots]) if slots else 'band hai'}",
                    buttons=SETUP_BUTTONS)
            else:
                tg.send_message(chat["id"], OPTIONS_TEXT, buttons=OPTIONS_BUTTONS)
            return
        if text.startswith(("/options", "/menu")):
            tg.send_message(chat["id"], OPTIONS_TEXT, buttons=OPTIONS_BUTTONS)
            return
        # Khud likha hua topic/exam/time (pending custom setup)
        pending_custom = load_pending_custom()
        custom_kind = pending_custom.get(str(chat["id"]))
        if custom_kind and text and not text.startswith("/"):
            pending_custom.pop(str(chat["id"]), None)
            save_pending_custom(pending_custom)
            if custom_kind == "time":
                times = parse_times(text)
                if not times:
                    tg.send_message(chat["id"],
                                    "❌ Time samajh nahi aaya. Aise likho: "
                                    "7:30 AM, 9 PM\n/options se dobara try karo.")
                    return
                save_pref(conn, chat["id"], times=times)
                pref = get_pref(conn, chat["id"]) or {}
                tg.send_message(
                    chat["id"],
                    f"✅ Time set ho gaya: {times_text(times)}.\n"
                    + (f"Roz usi time par {pref['value']} ka quiz auto aa jayega. 🤖"
                       if pref.get("value") else
                       "Ab /options se apna topic/exam bhi chun lo, phir sab auto chalega. 🤖"),
                    buttons=OPTIONS_BUTTONS)
                return
            if custom_kind in ("topic", "subject", "exam"):
                value = text.strip()[:60]
                save_pref(conn, chat["id"], category=custom_kind, value=value)
                if send_personal_quiz(tg, conn, chat["id"], value):
                    note = f"✅ Set ho gaya! Ab tumhe {value} par auto quiz milega. Pehla quiz upar hai 👆"
                else:
                    queue_important(
                        {**chat, "title": "Auto quiz demand (custom)"},
                        {**message, "text": f"Auto quiz chahiye: {custom_kind} = {value}"})
                    note = (f"✅ {value} set ho gaya! Is par quiz taiyaar hote hi "
                            "tumhe auto aana shuru ho jayega. Demand note kar li hai. 📚")
                tg.send_message(chat["id"], note, buttons=OPTIONS_BUTTONS)
                return
            if custom_kind == "owner_topic":
                if sender_id != config.get("owner_telegram_id"):
                    return
                value = text.strip()[:60]
                kv_set(conn, "owner_topic", value)
                tg.send_message(
                    chat["id"],
                    f"✅ Exam/Topic set ho gaya: {value}.\n"
                    "Ab group/channel mein roz auto quiz isi par jayega. 🤖\n"
                    "Time badalna ho to /setup mein time set karo.",
                    buttons=SETUP_BUTTONS)
                return
            if custom_kind == "owner_time":
                if sender_id != config.get("owner_telegram_id"):
                    return
                times = parse_times(text)
                if not times:
                    tg.send_message(chat["id"],
                                    "❌ Time samajh nahi aaya. Aise likho: 6 AM, 11 AM, 7:30 PM")
                    return
                kv_set(conn, "owner_slots", json.dumps(times))
                tg.send_message(
                    chat["id"],
                    f"✅ Broadcast time set ho gaya: {times_text(times)}.\n"
                    "Roz inhi time par quiz sab groups/channels mein auto jayega. 🤖",
                    buttons=SETUP_BUTTONS)
                return
        # Manual quiz: owner ne format bheja hai to quiz bank mein jodo.
        pending_manual = load_pending_manual()
        if str(chat["id"]) in pending_manual and text and not text.startswith("/"):
            if sender_id != config.get("owner_telegram_id"):
                pending_manual.pop(str(chat["id"]), None)
                save_pending_manual(pending_manual)
                tg.send_message(chat["id"],
                                "Manual quiz sirf bot owner daal sakta hai. "
                                "Apna sawaal bhej do, sir tak pahuncha dunga. 🙏")
                queue_important({**chat, "title": "Manual quiz suggestion"}, message)
                return
            pref = get_pref(conn, chat["id"]) or {}
            quiz, error = add_manual_quiz(text, pref.get("value") or "Manual")
            if quiz is None:
                tg.send_message(chat["id"], "❌ " + error + "\n\n" + MANUAL_FORMAT)
                return
            pending_manual.pop(str(chat["id"]), None)
            save_pending_manual(pending_manual)
            tg.send_message(chat["id"],
                            "✅ Quiz jud gaya! Ab ye auto quiz mein aayega.\n\n"
                            "Preview ke liye wahi quiz tumhe bhej raha hoon 👇")
            send_personal_quiz(tg, conn, chat["id"], quiz["subject"])
            return
        if text.startswith("/addquiz"):
            body = text[len("/addquiz"):].strip()
            if body:
                pending_manual[str(chat["id"])] = True
                save_pending_manual(pending_manual)
                # body ko hi quiz maan kar upar wala flow chalao
                message = {**message, "text": body}
                return handle_message(tg, conn, message, config, bot_username)
            pending_manual[str(chat["id"])] = True
            save_pending_manual(pending_manual)
            tg.send_message(chat["id"], MANUAL_FORMAT)
            return
        lower_private = text.lower()
        if lower_private.startswith("/morequiz") or any(
                w in lower_private for w in
                ("more quiz", "extra quiz", "aur quiz", "quiz bhejo",
                 "quiz do", "more questions")):
            queue_important(chat, message)
            tg.send_message(chat["id"],
                            "Demand note kar li hai, sir ko bata diya hai. 📚",
                            message.get("message_id"))
            return
        # Student sharing their phone after choosing a course.
        pending = load_pending_phone()
        course = pending.get(str(chat.get("id")))
        phone = (message.get("contact") or {}).get("phone_number", "")
        digits = "".join(ch for ch in (phone or text) if ch.isdigit())
        if course and len(digits) >= 10:
            phone = digits[-10:]
            queue_important(
                {**chat, "title": "Bot course enquiry + phone"},
                {**message, "text": f"Course: {course} | Phone: {phone}"})
            pending.pop(str(chat["id"]), None)
            save_pending_phone(pending)
            tg.send_message(
                chat["id"],
                f"✅ Dhanyavaad! Aapka number {phone} mil gaya hai.\n"
                f"Sir aapko {course} course ke liye jald hi contact karenge. 🙏",
                keyboard={"remove_keyboard": True})
            return
        if course and text and not text.startswith("/"):
            tg.send_message(
                chat["id"],
                "Kripya apna sahi 10-digit mobile number bhejein, "
                "sir aapko contact karenge. 📞")
            return
        # Anyone contacting the bot privately: forward it to Manish on
        # the important-message queue (important_messages.jsonl), and acknowledge.
        if text.startswith("/help"):
            tg.send_message(chat["id"], HELP)
        if text and not text.startswith("/help"):
            queue_important({**chat, "title": "Bot private message"}, message)
            tg.send_message(
                chat["id"],
                "🙏 SBEXAM Classes mein aapka swagat hai!\n"
                "Aapka message mil gaya hai, sir jald hi reply karenge.\n"
                f"📚 Admission / course ki jaankari ke liye call ya WhatsApp karein: {CONTACT}\n"
                "👉 Turant sampark: @sbexam_classes\n\n"
                "Thanks\n"
                "SBExam Classes",
                buttons=[
                    [{"text": "⚙️ Options — Auto Quiz Set Karo",
                      "callback_data": "opt:menu"}],
                    [{"text": "📚 Kaun sa course chahiye? 👇",
                      "callback_data": "course_menu"}],
                    [{"text": "Sahayak Acharya", "callback_data": "course:Sahayak Acharya"},
                     {"text": "BEO", "callback_data": "course:BEO"}],
                    [{"text": "SSC GD", "callback_data": "course:SSC GD"},
                     {"text": "JAC Class 10", "callback_data": "course:JAC Class 10"}],
                    [{"text": "JAC Class 11th", "callback_data": "course:JAC Class 11th"},
                     {"text": "JAC Class 12th", "callback_data": "course:JAC Class 12th"}],
                    [{"text": "📚 Quiz group join karein",
                      "url": GROUP_LINK},
                     {"text": "🔗 Doston ko share karein",
                      "url": SHARE_BUTTONS[1][0]["url"]}],
                    [{"text": "💬 WhatsApp par baat karein",
                      "url": WHATSAPP_LINK},
                     {"text": "👉 @sbexam_classes",
                      "url": "https://t.me/sbexam_classes"}],
                ])
        return
    register_group(conn, chat)
    lower = text.lower()
    command = lower.split()[0].split("@")[0] if lower.startswith("/") else ""
    sender_id = message.get("from", {}).get("id")

    if command in ("/start", "/help"):
        tg.send_message(chat["id"], HELP, message.get("message_id"))
        return
    if command == "/morequiz":
        queue_important(chat, message)
        tg.send_message(chat["id"], "Demand note kar li hai, sir ko bata diya hai. 📚",
                        message.get("message_id"))
        return
    if command in ("/options", "/menu", "/setup"):
        tg.send_message(chat["id"],
                        "⚙️ Auto quiz options set karne ke liye bot ko private "
                        "message mein /options bhejo — topic, subject, exam, "
                        "time, sab wahi set hoga. 👉 " + BOT_LINK,
                        message.get("message_id"))
        return
    if command == "/fork":
        tg.send_message(chat["id"], FORK_TEXT, message.get("message_id"),
                        buttons=FORK_BUTTONS)
        return
    if command in ("/quiz_on", "/quiz_off"):
        if sender_id and is_group_admin(tg, chat["id"], sender_id):
            enabled = command == "/quiz_on"
            set_quiz_enabled(conn, chat["id"], enabled)
            tg.send_message(chat["id"],
                            f"Daily quiz chalu ho gaya. Roz quiz: {slot_text()}."
                            if enabled else
                            "Daily quiz band kar diya gaya. /quiz_on se wapas chalu hoga.",
                            message.get("message_id"))
        else:
            tg.send_message(chat["id"], "Ye command sirf group admin use kar sakta hai.",
                            message.get("message_id"))
        return

    own_group = chat["id"] == config.get("owner_chat_id")
    mentioned = bot_username and f"@{bot_username.lower()}" in lower
    if (own_group or mentioned) and any(
            w in lower for w in ("more quiz", "extra quiz", "aur quiz",
                                 "quiz bhejo", "quiz do")):
        queue_important(chat, message)
        tg.send_message(chat["id"], "Demand note kar li hai, sir ko bata diya hai. 📚",
                        message.get("message_id"))
        return
    # Full auto-reply only in Manish's own group; in other people's groups the
    # bot stays quiet unless mentioned, so it never spams their members.
    if own_group or mentioned:
        for words, reply in AUTO_REPLIES:
            if any(w in lower for w in words):
                tg.send_message(chat["id"], reply, message.get("message_id"))
                break
    # Student doubt in Manish's group: tag him so he sees it, and queue it
    # in important_messages.jsonl for the owner to review.
    doubt_words = ("doubt", "samajh nahi", "samajh nhi", "question hai",
                   "sawaal", "sawal", "confusion", "clear karo", "batao sir",
                   "sir bataiye", "help karo")
    if own_group and (any(w in lower for w in doubt_words) or "?" in text):
        tg.send_message(
            chat["id"],
            "@sbexam_classes sir, ek doubt aaya hai, kripya reply karein. "
            "Student, apna doubt saaf shabdon mein likh dein.",
            message.get("message_id"))
        queue_important(chat, message)
    elif own_group and any(w in lower for w in IMPORTANT_WORDS):
        queue_important(chat, message)


def handle_my_chat_member(tg, conn, update):
    chat = update.get("chat", {})
    if chat.get("type") not in ("group", "supergroup", "channel"):
        return
    new_status = update.get("new_chat_member", {}).get("status", "")
    old_status = update.get("old_chat_member", {}).get("status", "")
    if new_status in ("member", "administrator"):
        register_group(conn, chat, active=True)
        # Welcome sirf pehli baar, jab bot pehli dafa group mein add ho.
        # Uske baad kabhi repeat nahi (re-add/admin banne par bhi nahi).
        row = conn.execute("SELECT welcomed FROM groups WHERE chat_id=?",
                           (chat["id"],)).fetchone()
        # Channels get quizzes silently, no welcome post.
        if chat.get("type") != "channel" and \
                old_status in ("left", "kicked", "") and row and not row[0]:
            tg.send_message(chat["id"], WELCOME)
            conn.execute("UPDATE groups SET welcomed=1 WHERE chat_id=?",
                         (chat["id"],))
            conn.commit()
    elif new_status in ("left", "kicked"):
        register_group(conn, chat, active=False)


def handle_callback(tg, conn, query, config):
    data = query.get("data", "")
    chat = query.get("message", {}).get("chat", {})
    tg.call("answerCallbackQuery", {"callback_query_id": query["id"]})
    chat_id = chat.get("id")
    if data == "opt:menu" and chat_id:
        tg.send_message(chat_id, OPTIONS_TEXT, buttons=OPTIONS_BUTTONS)
        return
    if data in ("opt:topic", "opt:subject", "opt:exam") and chat_id:
        category = data.split(":", 1)[1]
        options = {"topic": TOPIC_OPTIONS, "subject": SUBJECT_OPTIONS,
                   "exam": EXAM_OPTIONS}[category]
        label = {"topic": "🎯 Kis topic par auto quiz chahiye?",
                 "subject": "📖 Kis subject par auto quiz chahiye?",
                 "exam": "🏆 Kis exam ki taiyaari ke liye quiz chahiye?"}[category]
        tg.send_message(chat_id, label + "\n\nEk chuno, usi par quiz aana shuru ho jayega 👇",
                        buttons=category_buttons(category, options))
        return
    if data.startswith("quizcat:") and chat_id:
        _, category, value = data.split(":", 2)
        save_pref(conn, chat_id, category=category, value=value)
        pref = get_pref(conn, chat_id) or {}
        times = pref.get("times") or []
        if send_personal_quiz(tg, conn, chat_id, value):
            note = ("✅ Set ho gaya! Ab tumhe " + value + " par auto quiz milega. "
                    "Pehla quiz upar bhej diya hai 👆")
        else:
            queue_important(
                {**chat, "title": "Auto quiz demand"},
                {"message_id": query.get("message", {}).get("message_id"),
                 "from": query.get("from", {}),
                 "text": f"Auto quiz chahiye: {category} = {value}"})
            note = ("✅ " + value + " set ho gaya! Is topic ke quiz taiyaar hote hi "
                    "tumhe aana shuru ho jayenge. Demand sir tak pahuncha di hai. 📚")
        if not times:
            note += "\n\n🕐 Quiz kis time aaye? /options mein 'Time Set Karo' se time bhi set kar lo."
        tg.send_message(chat_id, note, buttons=OPTIONS_BUTTONS)
        return
    if data == "opt:time" and chat_id:
        rows = [[{"text": label, "callback_data": f"opttime:{key}"}]
                for key, (label, _times) in TIME_PRESETS.items()]
        rows.append([{"text": "✏️ Apna Time Khud Likho",
                      "callback_data": "custom:time"}])
        rows.append([{"text": "⬅️ Wapas Options", "callback_data": "opt:menu"}])
        tg.send_message(chat_id, "🕐 Quiz kab kab aaye?\n\nEk time set chuno, roz usi time par tumhare topic ka quiz private chat mein aa jayega 👇",
                        buttons=rows)
        return
    if data.startswith("opttime:") and chat_id:
        label, times = TIME_PRESETS[data.split(":", 1)[1]]
        save_pref(conn, chat_id, times=times)
        pref = get_pref(conn, chat_id) or {}
        value = pref.get("value")
        if times:
            note = "✅ Time set ho gaya: " + label + "."
            note += (" Tumhe " + value + " par quiz milega." if value else
                     " Ab /options se topic/subject/exam bhi chun lo.")
        else:
            note = "🔕 Auto quiz band kar diya. Kabhi bhi /options se wapas chalu kar sakte ho."
        tg.send_message(chat_id, note, buttons=OPTIONS_BUTTONS)
        return
    if data == "opt:manual" and chat_id:
        if query.get("from", {}).get("id") != config.get("owner_telegram_id"):
            tg.send_message(chat_id,
                            "✍️ Manual quiz sirf bot owner daal sakta hai.\n"
                            "Tum apna sawaal yahin likhkar bhej do, sir tak "
                            "pahuncha dunga — pasand aaya to quiz bank mein jud jayega. 🙏")
            return
        pending_manual = load_pending_manual()
        pending_manual[str(chat_id)] = True
        save_pending_manual(pending_manual)
        tg.send_message(chat_id, MANUAL_FORMAT)
        return
    if data == "opt:now" and chat_id:
        pref = get_pref(conn, chat_id) or {}
        if not send_personal_quiz(tg, conn, chat_id, pref.get("value")):
            tg.send_message(chat_id,
                            "Abhi is topic ka quiz taiyaar nahi hai. "
                            "/options se dusra topic chun lo, ya demand note kar li hai. 📚",
                            buttons=OPTIONS_BUTTONS)
        return
    if data.startswith("custom:") and chat_id:
        kind = data.split(":", 1)[1]
        pending_custom = load_pending_custom()
        pending_custom[str(chat_id)] = kind
        save_pending_custom(pending_custom)
        prompts = {
            "topic": "🎯 Apna topic khud likhkar bhejo.\nExample: Samvidhan, Jharkhand ka Itihaas, PESA Act",
            "subject": "📖 Apna subject khud likhkar bhejo.\nExample: Maths, Computer, English Grammar",
            "exam": "🏆 Apna exam khud likhkar bhejo.\nExample: JTET, SSC GD, Railway NTPC, UPSC",
            "time": "🕐 Apna time khud likhkar bhejo.\nExample: 7:30 AM, 9 PM\n(Jitne time likhoge, roz utni baar quiz aayega)",
        }
        tg.send_message(chat_id, prompts.get(kind, "Likho 👇"))
        return
    if data in ("setup:topic", "setup:time", "setup:now") and chat_id:
        if query.get("from", {}).get("id") != config.get("owner_telegram_id"):
            tg.send_message(chat_id, "Ye setup sirf bot owner ke liye hai. "
                                     "Tum /options se apna quiz set karo. 🙏")
            return
        if data == "setup:now":
            quiz = next_quiz(conn, owner_topic(conn))
            if quiz is None:
                tg.send_message(chat_id, "Quiz bank mein is topic ka naya quiz nahi hai. "
                                         "Manual quiz daalo ya topic badlo. 📚",
                                buttons=SETUP_BUTTONS)
                return
            sent, failed = broadcast_quiz(tg, conn, quiz)
            conn.execute("INSERT OR IGNORE INTO sent_slots VALUES(?,?,?)",
                         (f"manual-{datetime.now(IST).isoformat()}", quiz["id"],
                          datetime.now(IST).isoformat()))
            conn.commit()
            tg.send_message(chat_id, f"✅ Quiz bhej diya: {sent} jagah gaya, {failed} fail.",
                            buttons=SETUP_BUTTONS)
            return
        pending_custom = load_pending_custom()
        pending_custom[str(chat_id)] = "owner_topic" if data == "setup:topic" else "owner_time"
        save_pending_custom(pending_custom)
        tg.send_message(
            chat_id,
            "🏆 Apna exam ya topic khud likhkar bhejo.\n"
            "Example: JTET / Samvidhan / Jharkhand GK\n"
            "Jo likhoge, group/channel mein roz auto quiz usi par jayega."
            if data == "setup:topic" else
            "🕐 Broadcast ka time khud likhkar bhejo.\n"
            "Example: 6 AM, 11 AM, 3 PM, 7:30 PM\n"
            "Roz inhi time par quiz sab jagah auto jayega.")
        return
    if data.startswith("course:") and chat.get("id"):
        course = data.split(":", 1)[1]
        fake_message = {
            "message_id": query.get("message", {}).get("message_id"),
            "from": query.get("from", {}),
            "text": f"Course chahiye: {course}",
        }
        queue_important({**chat, "title": "Bot course enquiry"}, fake_message)
        pending = load_pending_phone()
        pending[str(chat["id"])] = course
        save_pending_phone(pending)
        tg.send_message(
            chat["id"],
            f"✅ Dhanyavaad! Aapne {course} course chuna hai.\n"
            f"💰 Course Fees: {COURSE_FEE}\n\n"
            "📞 Apna phone number daalein, sir aapko contact karenge.\n"
            "Niche button dabakar number share karein, ya apna 10-digit "
            "mobile number yahin likhkar bhejein.",
            keyboard={
                "keyboard": [[{"text": "📞 Apna number share karein",
                               "request_contact": True}]],
                "resize_keyboard": True,
                "one_time_keyboard": True,
            })


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        global DB_PATH
        DB_PATH = Path(tempfile.mkdtemp()) / "self_test.sqlite3"
    conn = db()
    if args.self_test:
        register_group(conn, {"id": -1001, "title": "Test A", "type": "supergroup"})
        register_group(conn, {"id": -1002, "title": "Test B", "type": "group"})
        register_group(conn, {"id": -1002, "title": "Test B", "type": "group"}, active=False)
        assert active_groups(conn) == [-1001], active_groups(conn)
        quiz = next_quiz(conn)
        assert quiz and len(quiz["options"]) == 4, quiz
        print("self-test ok: multi-group registry + quiz bank")
        return

    if not os.environ.get("BOT_TOKEN", "").strip():
        raise SystemExit(
            "BOT_TOKEN set nahi hai. .env file mein BOT_TOKEN=<BotFather token> "
            "likho ya environment variable set karo. README.md dekho.")
    tg = Telegram()
    config = load_config()
    me = tg.call("getMe")
    if not me.get("ok"):
        raise SystemExit(f"getMe failed: {me.get('description')}")
    bot_username = me["result"].get("username", "")
    print(f"bot @{bot_username} running; groups={len(active_groups(conn))}", flush=True)

    row = conn.execute("SELECT value FROM kv WHERE key='offset'").fetchone()
    offset = int(row[0]) if row else 0
    while True:
        try:
            maybe_send_scheduled(tg, conn)
            maybe_send_personal(tg, conn)
            result = tg.call("getUpdates", {
                "offset": offset, "timeout": 25,
                "allowed_updates": ["message", "my_chat_member", "callback_query"],
            })
            if result.get("ok"):
                for update in result["result"]:
                    offset = update["update_id"] + 1
                    if "callback_query" in update:
                        handle_callback(tg, conn, update["callback_query"], config)
                    elif "message" in update:
                        handle_message(tg, conn, update["message"], config, bot_username)
                    elif "my_chat_member" in update:
                        handle_my_chat_member(tg, conn, update["my_chat_member"])
                conn.execute("INSERT OR REPLACE INTO kv VALUES('offset',?)", (str(offset),))
                conn.commit()
            else:
                print("getUpdates error:", result.get("description"), flush=True)
                time.sleep(5)
        except Exception as exc:  # keep the service alive across blips
            print("loop error:", repr(exc), flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
