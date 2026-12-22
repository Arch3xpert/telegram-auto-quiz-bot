# 📚 Telegram Auto Quiz Bot

**Live demo:** [@SBExam_Bot](https://t.me/SBExam_Bot) · **Quiz channel:** [@sbexam](https://t.me/sbexam) · **Group:** [t.me/sbexamchat](https://t.me/sbexamchat)

### You don't have to build anything. Just fork this repo, add your bot token, and your own auto quiz bot is ready.

That's it. No coding, no setup headache:

1. **Fork** this repository.
2. Create a bot with [@BotFather](https://t.me/BotFather) and paste the token into a `.env` file.
3. Run one command — your bot is live.

Want to see it working first? Go to **[@SBExam_Bot](https://t.me/SBExam_Bot)** on Telegram, press **Start**, and send **`/fork`** — the bot itself will send you the fork link and setup steps. Then fork this repo and make yours exactly the same way.

---

## 🤖 What does it do automatically?

- **You give the topics, it gives the quizzes.** Add questions on any topic to the quiz bank — Jharkhand GK, Constitution, Maths, Reasoning, anything — and the bot automatically publishes them as native Telegram quiz polls at the scheduled times, in every group and channel where the bot is added.
- **The answer stays hidden.** Students only see the correct answer after they tap an option. Tap the wrong one, and a popup explains the right answer in detail.
- **Want to publish something? Just tell the bot.** Send `/broadcast <your message>` to your bot in private chat, and it instantly publishes that message to all your groups, channels and subscribers. Announcements, results, notices — one message, published everywhere.
- **Every user gets options.** Send `/options` to the bot and choose: auto quiz on a **topic** (Samvidhan, Jharkhand GK, Bharat GK, Itihaas, Bhugol), on a **subject** (Maths, Reasoning, Science, English, Hindi, Computer), or for an **exam** (JTET, SSC GD, Railway, Banking, UPSC, JAC Board). Then **set the time** — pick a preset (once, twice or four times a day) or **type your own times** like `7:30 AM, 9 PM` — and the bot sends that topic's quiz to your private chat at exactly those times, every day. Don't see your topic, subject or exam in the list? Tap **"✏️ Apna Khud Likho"** and type anything — your own exam, your own topic. Whatever you set, the bot automates it. The owner can also **add a quiz manually** right from Telegram, no file editing needed.
- **Anyone can clone your bot with `/fork`.** When someone sends `/fork` to your bot, it replies with the fork link and simple setup steps, so they can create their own copy in minutes.
- **Students can reach you through the bot.** Anyone who messages the bot privately gets course options, can pick a course and share their phone number. Every enquiry is saved for you automatically.
- **Doubts and important messages are captured** in your main group, and the bot tags you so you never miss one.
- **One bot, unlimited groups.** Any group or channel that adds your bot is registered automatically and starts receiving the same quizzes. Remove the bot, and that group is deactivated automatically.

By default it publishes **8 quizzes a day** (6:00, 6:05, 11:00, 11:05 AM, 3:00, 3:05, 7:30, 7:35 PM IST). Change the times anytime in `config.json`.

> Built by **Manish Ranjan** — Cyber Security · Teacher · Entrepreneur · Founder, [SBExam Classes](https://www.sbexam.com) · [manishranjan.me](https://manishranjan.me)

---

## ✨ Features

- ⚙️ **`/options` menu** — topic / subject / exam auto quiz, time setting (presets or type your own times), type your own topic/exam, manual quiz adding (owner), instant quiz on demand.
- 🛠️ **`/setup` (owner)** — you set everything yourself: which exam/topic the group/channel quiz runs on, and at what times. Type it in your own words; the bot automates the rest.
- 🍴 **`/fork` command** — anyone can get the clone link and setup steps directly from the bot.
- 🕐 **Scheduled quiz broadcast** — quizzes go out automatically at your chosen times (IST).
- 👥 **Multi-group / multi-channel** — every group/channel that adds the bot receives the same quiz.
- 🙋 **Welcome message only once** — sent the first time the bot is added to a group, never repeated.
- 🔕 **Admin control** — group admins can pause with `/quiz_off` and resume with `/quiz_on`.
- 💬 **Course enquiry in private chat** — course buttons (Sahayak Acharya, BEO, SSC GD, JAC Class 10/11/12), phone-number collection, enquiries saved to `important_messages.jsonl`.
- 📣 **Owner broadcast** — `/broadcast` to everyone, `/send @username | message` to selected users, `/users` for your subscriber list, `/shareall` to send the invite message everywhere.
- 🤖 **Auto-replies in your own group** — admission, fees, notes, timing and contact questions answered instantly. In other people's groups the bot stays quiet unless mentioned, so it never spams anyone.
- ❓ **Doubt tagging** — a doubt in your group tags you and gets saved to the queue.
- 🔁 **No repeated quizzes** — sent quiz IDs are stored in the database; every slot picks the next new quiz.
- 🐍 **Zero dependencies** — pure Python standard library. Nothing to `pip install`.

---

## 🛠️ Setup on your own PC / local server (step by step)

### Step 1 — Create your bot with BotFather

1. Open [@BotFather](https://t.me/BotFather) on Telegram and send `/newbot`.
2. Give your bot a name (e.g. `SBExam Classes`) and a unique username (e.g. `YourNameQuizBot` — it must end with `bot`).
3. BotFather will give you a **token**, like `123456789:AAE...xyz`.
4. ⚠️ **Never share your token and never commit it to GitHub.** Whoever has the token controls the bot. The `/fork` flow never asks for your token — if any bot asks you to send your token, do not send it.

> One token can run in **only one place** at a time. Running the same bot on two servers gives a Telegram `409 Conflict` error — so always create your own bot for your own server. A bot also cannot create another bot by itself; only BotFather can issue a new token, which is why the fork flow takes you through BotFather once.

### Step 2 — Get the code

Fork this repo on GitHub (top-right **Fork** button), then clone your fork:

```bash
git clone https://github.com/<your-username>/telegram-auto-quiz-bot.git
cd telegram-auto-quiz-bot
```

You need Python 3.10 or newer. Check with:

```bash
python3 --version
```

### Step 3 — Add your token (.env file)

```bash
cp .env.example .env
```

Open `.env` and paste your token:

```env
BOT_TOKEN=123456789:AAE...your-real-token
```

The `.env` file is listed in `.gitignore`, so it can never be uploaded to GitHub by mistake.

### Step 4 — Configure (config.json)

```bash
cp config.example.json config.json
```

Edit `config.json` with your own details:

| Field | Meaning |
|---|---|
| `bot_username` | Your bot's username, without `@` |
| `owner_telegram_id` | Your own Telegram user ID (unlocks owner commands) |
| `owner_chat_id` | Your main group's chat ID (auto-replies + doubt tagging run there) |
| `contact` | Contact number the bot shows to students |
| `group_link` / `bot_link` | Links to your group and your bot |
| `repo_link` | Your fork's GitHub link (used by the `/fork` command) |
| `course_fee` | Fee shown when a student picks a course |
| `quiz_slots` | Quiz times in IST as `[hour, minute]` pairs. `[]` disables scheduled quizzes |

**Find your Telegram ID:** send `/start` to [@userinfobot](https://t.me/userinfobot).

**Find your group's chat ID:** add your bot to the group, send any message in the group, then open this in your browser (with your token):

```
https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates
```

Look for `"chat":{"id":-1001234567890,...}` — that number is your `owner_chat_id` (group IDs start with `-100`).

### Step 5 — Add your quizzes (your topics)

Quizzes live in `quiz_bank.jsonl` — **one line = one quiz**. Three sample quizzes are included. Add your own topics in the same format:

```json
{"id": "jh-001", "subject": "Jharkhand Samanya Gyaan", "difficulty": "hard", "question": "Your question here?\nQuestion in English?", "options": ["Option A", "Option B", "Option C", "Option D"], "correct_option_id": 2, "explanation": "Correct answer: C. Explain the answer in detail here."}
```

Telegram limits to keep in mind:

- `id` — unique for every quiz (a repeated ID is skipped)
- `question` — maximum **300 characters** (use `\n` for a new line; Hindi on top, English below works great)
- `options` — exactly **4 options**, each maximum **100 characters**
- `correct_option_id` — index of the correct option, starting from **0** (0 = first, 1 = second, 2 = third, 3 = fourth)
- `explanation` — maximum **200 characters**; this is what pops up when a student taps a wrong option

### Step 6 — Test it, then run it

First the self-test (works even without a token):

```bash
python3 sbexam_telegram_bot.py --self-test
# Output: self-test ok: multi-group registry + quiz bank
```

Then start your bot:

```bash
python3 sbexam_telegram_bot.py
# Output: bot @YourBot running; groups=0
```

Now open your bot on Telegram and press **Start** — you should get the welcome message. Send `/fork` to test the clone flow. Add the bot to your group or channel (for a channel it **must be an admin**, otherwise it cannot post quizzes). At the next scheduled time, the quiz will be published automatically.

> 💡 **To let the bot read all group messages** (needed for auto-replies and doubt tagging): either make the bot a **group admin**, or open BotFather → `/setprivacy` → select your bot → **Disable**. Otherwise the bot only sees commands and mentions.

### Step 7 — Keep it running 24×7 (Linux server / VPS)

A ready-made systemd service file is included: `sbexam-telegram-bot.service`

```bash
# 1. Edit the file: set your folder path in WorkingDirectory and ExecStart
nano sbexam-telegram-bot.service

# 2. Install and start the service
sudo cp sbexam-telegram-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now sbexam-telegram-bot

# 3. Check status and live logs
systemctl status sbexam-telegram-bot
journalctl -u sbexam-telegram-bot -f
```

If the bot crashes or the server restarts, the service brings it back automatically.

**On Windows:** run `python sbexam_telegram_bot.py` and keep the window open, or create a startup task in Task Scheduler.

---

## 🔄 Updating your local server

When new code is published in this repo, update your copy with:

```bash
cd telegram-auto-quiz-bot
git pull
sudo systemctl restart sbexam-telegram-bot   # if you use the Linux service
```

Your `.env`, `config.json`, database (`bot_state.sqlite3`) and enquiries (`important_messages.jsonl`) are your local files. Back them up before updating — especially if you added your own quizzes:

```bash
cp bot_state.sqlite3 bot_state.backup.sqlite3
cp quiz_bank.jsonl quiz_bank.backup.jsonl
```

Want to change something yourself? Everything is in one file, `sbexam_telegram_bot.py` — the schedule, welcome/help messages and auto-reply keywords are all near the top and easy to edit. Just restart the bot after any change.

---

## ⌨️ Commands

**For everyone:**

| Command | What it does |
|---|---|
| `/options` | Open the options menu: topic/subject/exam auto quiz, set time, manual quiz |
| `/setup` | **Owner only:** set your bot's exam/topic and broadcast times yourself — type anything, the bot automates it |
| `/addquiz` | Add your own quiz manually (owner only, simple `|` format) |
| `/fork` | Get the clone link + setup steps to make your own bot |
| `/help` | Show the help message |
| `/share` | Get the share/invite message |

**For group admins (inside a group):**

| Command | What it does |
|---|---|
| `/quiz_on` | Start daily quizzes in this group |
| `/quiz_off` | Stop daily quizzes in this group |
| `/morequiz` | Send an extra-quiz demand to the owner |

**For the owner (private chat with your bot, only `owner_telegram_id`):**

| Command | What it does |
|---|---|
| `/broadcast <message>` | Publish a message to all groups, channels and subscribers |
| `/send @user1 @user2 \| <message>` | Message only selected subscribers |
| `/shareall` | Send the share/invite message everywhere |
| `/users` | Subscriber count and newest users |

> Note: a bot can only privately message people who pressed **Start** on it first — that's a Telegram rule.

---

## 📁 Files

| File | Purpose |
|---|---|
| `sbexam_telegram_bot.py` | The complete bot, in a single file |
| `quiz_bank.jsonl` | Your quizzes (one line = one quiz) |
| `.env` | Your bot token (create it from `.env.example`) |
| `config.json` | Your settings (create it from `config.example.json`) |
| `bot_state.sqlite3` | Database: groups, subscribers, sent quizzes (auto-created) |
| `important_messages.jsonl` | Student doubts and course enquiries with phone numbers |
| `sbexam-telegram-bot.service` | systemd service for 24×7 running on Linux |

---

## 🩹 Troubleshooting

| Problem | Fix |
|---|---|
| `BOT_TOKEN set nahi hai` | Did you create `.env`? Is the token pasted correctly after `BOT_TOKEN=`? |
| `getMe failed: Unauthorized` | Wrong token. Copy it again from BotFather. |
| `409 Conflict: terminated by other getUpdates` | The same bot is already running somewhere else. Stop one of them. |
| Quiz didn't arrive at the scheduled time | Are there unused quizzes left in `quiz_bank.jsonl`? Is the bot running? Is the server clock correct? |
| Quiz not posting in a channel | Is the bot an **admin** of the channel with post permission? |
| Auto-replies not working in the group | Is the bot a group admin, or is privacy mode disabled? Is `owner_chat_id` correct? |
| Welcome message didn't come again | That's a feature, not a bug — it is sent only the first time. |

---

## 📜 License

MIT License — use it, change it, share it freely. See [LICENSE](LICENSE).

**Author:** Manish Ranjan · [GitHub @Arch3xpert](https://github.com/Arch3xpert) · [manishranjan.me](https://manishranjan.me) · SBExam Classes — *Code se security, classroom se success.* 🙏

⭐ **Fork this repo and your own Telegram Auto Quiz Bot will be live in minutes.**
