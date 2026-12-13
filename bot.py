import os
import re
import sqlite3
import logging
from pathlib import Path

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "kvest.sqlite3"
TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
ADMIN_ID = int(ADMIN_ID_RAW) if ADMIN_ID_RAW.isdigit() else None

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS stages (
                stage_no INTEGER PRIMARY KEY CHECK(stage_no BETWEEN 1 AND 10),
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                link_token TEXT NOT NULL UNIQUE
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS players (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                completed_stage INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def is_admin(update: Update) -> bool:
    return bool(ADMIN_ID and update.effective_user and update.effective_user.id == ADMIN_ID)


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().casefold())


def get_stage(stage_no: int):
    with db() as conn:
        return conn.execute("SELECT * FROM stages WHERE stage_no=?", (stage_no,)).fetchone()


def get_player(user):
    with db() as conn:
        row = conn.execute("SELECT * FROM players WHERE user_id=?", (user.id,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO players(user_id, username, first_name) VALUES(?,?,?)",
                (user.id, user.username or "", user.first_name or ""),
            )
            row = conn.execute("SELECT * FROM players WHERE user_id=?", (user.id,)).fetchone()
        else:
            conn.execute(
                "UPDATE players SET username=?, first_name=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
                (user.username or "", user.first_name or "", user.id),
            )
        return row


async def show_stage(update: Update, stage_no: int):
    stage = get_stage(stage_no)
    if stage is None:
        await update.effective_message.reply_text(
            f"{stage_no}-bosqich hali admin tomonidan kiritilmagan. Keyinroq urinib ko‘ring."
        )
        return
    await update.effective_message.reply_text(
        f"🧩 {stage_no}-BOSQICH\n\n{stage['question']}\n\n"
        "Javobni toping. Keyingi bosqichga o‘tish uchun javobingizga mos maxsus havolani bosing."
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = get_player(user)
    payload = context.args[0] if context.args else ""

    if not payload:
        next_stage = int(player["completed_stage"]) + 1
        if next_stage > 10:
            await update.effective_message.reply_text("🏆 Tabriklaymiz! Siz barcha 10 bosqichni yakunlagansiz.")
        else:
            await update.effective_message.reply_text("Intellektual kvestga xush kelibsiz!")
            await show_stage(update, next_stage)
        return

    with db() as conn:
        source = conn.execute("SELECT * FROM stages WHERE link_token=?", (payload,)).fetchone()

    if source is None or int(source["stage_no"]) >= 10:
        await update.effective_message.reply_text("Bu havola noto‘g‘ri yoki faol emas.")
        return

    source_no = int(source["stage_no"])
    completed = int(player["completed_stage"])

    if completed < source_no - 1:
        await update.effective_message.reply_text(
            "⛔ Bu bosqich siz uchun hali ochilmagan. Avval oldingi bosqichlarni ketma-ket bajaring."
        )
        return

    if completed == source_no - 1:
        with db() as conn:
            conn.execute(
                "UPDATE players SET completed_stage=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
                (source_no, user.id),
            )
        completed = source_no

    next_stage = completed + 1
    if next_stage > 10:
        await update.effective_message.reply_text("🏆 Tabriklaymiz! Siz barcha 10 bosqichni yakunlagansiz.")
    else:
        await update.effective_message.reply_text(f"✅ {source_no}-bosqichdan muvaffaqiyatli o‘tdingiz!")
        await show_stage(update, next_stage)


async def newgame(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    name = update.effective_message.text.partition(" ")[2].strip()

    if not name:
        await update.effective_message.reply_text(
            "O'yin nomini kiriting:\n/newgame Labirint 1-mavsum"
        )
        return

    with db() as conn:
        cursor = conn.execute(
            "INSERT INTO games(name) VALUES(?)",
            (name,)
        )
        game_id = cursor.lastrowid

        conn.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('active_game', ?)",
            (str(game_id),)
        )

    await update.effective_message.reply_text(
        f"✅ Yangi o'yin yaratildi!\n\n"
        f"🎮 Nomi: {name}\n"
        f"🆔 O'yin ID: {game_id}\n\n"
        f"Endi ushbu o'yinga savollar kiritishingiz mumkin."
    )
    
async def setstage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text("Bu buyruq faqat admin uchun.")
        return
    raw = update.effective_message.text.partition(" ")[2]
    parts = [p.strip() for p in raw.split("|", 3)]
    if len(parts) != 4 or not parts[0].isdigit():
        await update.effective_message.reply_text(
            "Foydalanish:\n/setstage 1 | Savol matni | To‘g‘ri javob | havola_kodi\n\n"
            "Masalan:\n/setstage 1 | Fransiya poytaxti qaysi? | Parij | parij"
        )
        return
    stage_no = int(parts[0])
    question, answer, token = parts[1], parts[2], parts[3]
    if not 1 <= stage_no <= 10 or not question or not answer:
        await update.effective_message.reply_text("Bosqich 1 dan 10 gacha bo‘lishi, savol va javob esa bo‘sh bo‘lmasligi kerak.")
        return
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", token):
        await update.effective_message.reply_text("Havola kodi faqat lotin harflari, raqam, _ yoki - dan iborat bo‘lsin (1–64 belgi). Masalan: madagaskar")
        return
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO stages(stage_no, question, answer, link_token) VALUES(?,?,?,?) "
                "ON CONFLICT(stage_no) DO UPDATE SET question=excluded.question, answer=excluded.answer, link_token=excluded.link_token",
                (stage_no, question, answer, token),
            )
        await update.effective_message.reply_text(f"✅ {stage_no}-bosqich saqlandi.")
    except sqlite3.IntegrityError:
        await update.effective_message.reply_text("Bu havola kodi boshqa bosqichda ishlatilgan. Boshqa kod tanlang.")


async def link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text("Bu buyruq faqat admin uchun.")
        return
    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text("Foydalanish: /link 1  (1-bosqichdan 2-bosqichga o‘tish havolasi)")
        return
    stage_no = int(context.args[0])
    if not 1 <= stage_no <= 9:
        await update.effective_message.reply_text("Keyingi bosqich havolasini faqat 1–9-bosqichlar uchun olish mumkin.")
        return
    stage = get_stage(stage_no)
    if stage is None:
        await update.effective_message.reply_text("Avval shu bosqichni /setstage orqali kiriting.")
        return
    me = await context.bot.get_me()
    url = f"https://t.me/{me.username}?start={stage['link_token']}"
    await update.effective_message.reply_text(
        f"{stage_no}-bosqichdan {stage_no + 1}-bosqichga o‘tish uchun umumiy havola:\n{url}\n\n"
        "Bu havolani ishtirokchilarga javobni topish joyida taqdim eting."
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text("Bu buyruq faqat admin uchun.")
        return
    with db() as conn:
        stages = conn.execute("SELECT stage_no FROM stages ORDER BY stage_no").fetchall()
        players = conn.execute("SELECT COUNT(*) AS n FROM players").fetchone()["n"]
        completed = conn.execute("SELECT COUNT(*) AS n FROM players WHERE completed_stage=10").fetchone()["n"]
    ready = {int(r["stage_no"]) for r in stages}
    missing = [str(n) for n in range(1, 11) if n not in ready]
    await update.effective_message.reply_text(
        f"📊 BOT HOLATI\nKiritilgan bosqichlar: {len(ready)}/10\n"
        f"Ishtirokchilar: {players}\nYakunlaganlar: {completed}\n"
        f"Kiritilmagan bosqichlar: {', '.join(missing) if missing else 'yo‘q'}"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    common = "/start — kvestni boshlash yoki davom ettirish\n"
    if is_admin(update):
        common += (
            "\nADMIN BUYRUQLARI\n"
            "/setstage 1 | Savol | Javob | havola_kodi — bosqich yaratish\n"
            "/link 1 — 1-bosqichdan 2-bosqichga o‘tish havolasini olish\n"
            "/status — bot statistikasi\n"
            "/help — yordam"
        )
    await update.effective_message.reply_text(common)
    

async def check_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = get_player(user)

    completed = int(player["completed_stage"])
    stage_no = completed + 1

    if stage_no > 10:
        await update.effective_message.reply_text(
            "🏆 Tabriklaymiz! Siz barcha 10 bosqichni yakunlagansiz."
        )
        return

    stage = get_stage(stage_no)

    if stage is None:
        await update.effective_message.reply_text(
            f"{stage_no}-bosqich hali admin tomonidan kiritilmagan."
        )
        return

    user_answer = normalize(update.effective_message.text)
    correct_answer = normalize(stage["answer"])

    if user_answer == correct_answer:
        with db() as conn:
            conn.execute(
                "UPDATE players SET completed_stage=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
                (stage_no, user.id),
            )

        await update.effective_message.reply_text(
            f"✅ To‘g‘ri javob! {stage_no}-bosqichdan o‘tdingiz!"
        )

        if stage_no == 10:
            await update.effective_message.reply_text(
                "🏆 TABRIKLAYMIZ! Siz barcha 10 bosqichni yakunladingiz!"
            )
        else:
            await show_stage(update, stage_no + 1)
    else:
        await update.effective_message.reply_text(
            "❌ Noto‘g‘ri javob. Yana bir bor urinib ko‘ring!"
        )
        
    
async def players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text("Bu buyruq faqat admin uchun.")
        return

    with db() as conn:
        rows = conn.execute(
            "SELECT first_name, username, completed_stage FROM players ORDER BY completed_stage DESC"
        ).fetchall()

    if not rows:
        await update.effective_message.reply_text("Hozircha ishtirokchilar yo‘q.")
        return

    result = "👥 ISHTIROKCHILAR NATIJASI\n\n"

    for i, row in enumerate(rows, 1):
        name = row["first_name"] or "Nomsiz"
        username = f" (@{row['username']})" if row["username"] else ""
        stage = row["completed_stage"]
        result += f"{i}. {name}{username} — {stage}/10\n"

    await update.effective_message.reply_text(result)
    
def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN kiritilmagan.")

    if not ADMIN_ID:
        raise SystemExit("ADMIN_ID kiritilmagan.")

    
def init_db():
    with db() as conn:
        # Yangi o'yinlar
        conn.execute("""
            CREATE TABLE IF NOT EXISTS games (
                game_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Har bir o'yinning savollari
        conn.execute("""
            CREATE TABLE IF NOT EXISTS game_stages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id INTEGER NOT NULL,
                stage_no INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                link_token TEXT NOT NULL,
                UNIQUE(game_id, stage_no),
                UNIQUE(game_id, link_token),
                FOREIGN KEY(game_id) REFERENCES games(game_id)
            )
        """)

        # Har bir o'yinning ishtirokchilari
        conn.execute("""
            CREATE TABLE IF NOT EXISTS game_players (
                game_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                first_name TEXT,
                completed_stage INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(game_id, user_id),
                FOREIGN KEY(game_id) REFERENCES games(game_id)
            )
        """)

        # Admin tanlagan faol o'yin
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("newgame", newgame))
    app.add_handler(CommandHandler("setstage", setstage))
    app.add_handler(CommandHandler("link", link))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("players", players))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, check_answer))

    log.info("Intellektual kvest bot ishga tushmoqda...")
    app.run_polling()


if __name__ == "__main__":
    main()
