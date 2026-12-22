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


def next_quiz(conn):
    used = {r[0] for r in conn.execute("SELECT quiz_id FROM sent_slots")}
    for quiz in load_quizzes():
        if quiz["id"] not in used:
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
    for hour, minute in SLOTS:
        if (now.hour, now.minute) >= (hour, minute):
            slot_key = f"{now.date().isoformat()} {hour:02d}:{minute:02d}"
            done = conn.execute("SELECT 1 FROM sent_slots WHERE slot_key=?",
                                (slot_key,)).fetchone()
            # Only fire inside a 30-minute window so a restart never dumps
            # stale quizzes hours late.
            late = (now.hour * 60 + now.minute) - (hour * 60 + minute)
            if not done and late <= 30:
                quiz = next_quiz(conn)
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


def handle_callback(tg, query):
    data = query.get("data", "")
    chat = query.get("message", {}).get("chat", {})
    tg.call("answerCallbackQuery", {"callback_query_id": query["id"]})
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
            result = tg.call("getUpdates", {
                "offset": offset, "timeout": 25,
                "allowed_updates": ["message", "my_chat_member", "callback_query"],
            })
            if result.get("ok"):
                for update in result["result"]:
                    offset = update["update_id"] + 1
                    if "callback_query" in update:
                        handle_callback(tg, update["callback_query"])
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
