
import os
import re
import sqlite3
import logging
from pathlib import Path
from contextlib import contextmanager

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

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


# =========================
# MA'LUMOTLAR BAZASI
# =========================

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS games (
                game_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS game_stages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id INTEGER NOT NULL,
                stage_no INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                link_token TEXT NOT NULL,
                UNIQUE(game_id, stage_no),
                UNIQUE(game_id, link_token)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS game_players (
                game_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                first_name TEXT,
                completed_stage INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(game_id, user_id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_sessions (
                user_id INTEGER PRIMARY KEY,
                game_id INTEGER NOT NULL
            )
        """)


# =========================
# YORDAMCHI FUNKSIYALAR
# =========================

def is_admin(update: Update) -> bool:
    return bool(
        ADMIN_ID
        and update.effective_user
        and update.effective_user.id == ADMIN_ID
    )


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().casefold())


def get_active_game():
    with db() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'active_game'"
        ).fetchone()

        if row is None:
            return None

        return conn.execute(
            "SELECT * FROM games WHERE game_id = ?",
            (int(row["value"]),)
        ).fetchone()


def get_stage(game_id, stage_no):
    with db() as conn:
        return conn.execute(
            """
            SELECT * FROM game_stages
            WHERE game_id = ? AND stage_no = ?
            """,
            (game_id, stage_no)
        ).fetchone()


def get_player(user, game_id):
    with db() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO game_players
            (game_id, user_id, username, first_name)
            VALUES (?, ?, ?, ?)
            """,
            (game_id, user.id, user.username, user.first_name)
        )

        return conn.execute(
            """
            SELECT * FROM game_players
            WHERE game_id = ? AND user_id = ?
            """,
            (game_id, user.id)
        ).fetchone()


async def show_stage(update, game_id, stage_no):
    stage = get_stage(game_id, stage_no)

    if stage is None:
        await update.effective_message.reply_text(
            f"{stage_no}-bosqich hali admin tomonidan kiritilmagan."
        )
        return

    await update.effective_message.reply_text(
        f"🎯 {stage_no}-BOSQICH\n\n{stage['question']}"
    )


async def set_session(user_id, game_id):
    with db() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO user_sessions(user_id, game_id)
            VALUES (?, ?)
            """,
            (user_id, game_id)
        )


# =========================
# START
# =========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    payload = context.args[0] if context.args else ""

    # Oddiy /start
    if not payload:
        with db() as conn:
            session = conn.execute(
                "SELECT game_id FROM user_sessions WHERE user_id = ?",
                (user.id,)
            ).fetchone()

        if session is None:
            await update.effective_message.reply_text(
                "Kvestga qo‘shilish uchun admin bergan maxsus havolani bosing."
            )
            return

        game_id = int(session["game_id"])
        player = get_player(user, game_id)
        next_stage = int(player["completed_stage"]) + 1

        if next_stage > 10:
            await update.effective_message.reply_text(
                "🏆 Siz barcha 10 bosqichni yakunlagansiz!"
            )
        else:
            await update.effective_message.reply_text(
                "Intellektual kvestga xush kelibsiz!"
            )
            await show_stage(update, game_id, next_stage)
        return

    # O‘yinga qo‘shilish havolasi
    if payload.startswith("game_"):
        try:
            game_id = int(payload.replace("game_", "", 1))
        except ValueError:
            await update.effective_message.reply_text(
                "Noto‘g‘ri o‘yin havolasi."
            )
            return

        with db() as conn:
            game = conn.execute(
                "SELECT * FROM games WHERE game_id = ?",
                (game_id,)
            ).fetchone()

        if game is None:
            await update.effective_message.reply_text(
                "Bunday o‘yin mavjud emas."
            )
            return

        player = get_player(user, game_id)
        await set_session(user.id, game_id)

        next_stage = int(player["completed_stage"]) + 1

        await update.effective_message.reply_text(
            f"🎮 Siz «{game['name']}» o‘yiniga qo‘shildingiz!"
        )

        if next_stage > 10:
            await update.effective_message.reply_text(
                "🏆 Siz barcha 10 bosqichni yakunlagansiz!"
            )
        else:
            await show_stage(update, game_id, next_stage)
        return

    # Muayyan bosqich havolasi
    if payload.startswith("g"):
        try:
            game_id_text, token = payload[1:].split("_", 1)
            game_id = int(game_id_text)
        except ValueError:
            await update.effective_message.reply_text(
                "Noto‘g‘ri havola."
            )
            return

        with db() as conn:
            source = conn.execute(
                """
                SELECT * FROM game_stages
                WHERE game_id = ? AND link_token = ?
                """,
                (game_id, token)
            ).fetchone()

        if source is None:
            await update.effective_message.reply_text(
                "Bu havola noto‘g‘ri yoki faol emas."
            )
            return

        player = get_player(user, game_id)
        source_no = int(source["stage_no"])
        completed = int(player["completed_stage"])

        if completed < source_no - 1:
            await update.effective_message.reply_text(
                "⛔ Avval oldingi bosqichlarni bajaring."
            )
            return

        await set_session(user.id, game_id)

        if completed >= 10:
            await update.effective_message.reply_text(
                "🏆 Siz barcha 10 bosqichni yakunlagansiz!"
            )
            return

        next_stage = completed + 1

        await update.effective_message.reply_text(
            f"🎮 Siz «{source_no}-bosqich» havolasi orqali kirdingiz."
        )

        await show_stage(update, game_id, next_stage)
        return

    await update.effective_message.reply_text(
        "Havola noto‘g‘ri."
    )


# =========================
# YANGI O'YIN YARATISH
# =========================

async def newgame(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    name = update.effective_message.text.partition(" ")[2].strip()

    if not name:
        await update.effective_message.reply_text(
            "O‘yin nomini kiriting:\n/newgame Labirint 1-mavsum"
        )
        return

    with db() as conn:
        cursor = conn.execute(
            "INSERT INTO games(name) VALUES(?)",
            (name,)
        )
        game_id = cursor.lastrowid

        conn.execute(
            """
            INSERT OR REPLACE INTO settings(key, value)
            VALUES('active_game', ?)
            """,
            (str(game_id),)
        )

    await update.effective_message.reply_text(
        f"✅ Yangi o‘yin yaratildi!\n"
        f"🎮 Nomi: {name}\n"
        f"🆔 O‘yin raqami: {game_id}\n"
        f"Bu o‘yin hozir faol."
    )


# =========================
# O'YINLAR RO'YXATI
# =========================

async def games_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    with db() as conn:
        rows = conn.execute(
            """
            SELECT game_id, name, created_at
            FROM games ORDER BY game_id DESC
            """
        ).fetchall()

        active = conn.execute(
            "SELECT value FROM settings WHERE key = 'active_game'"
        ).fetchone()

    if not rows:
        await update.effective_message.reply_text(
            "Hozircha o‘yinlar yaratilmagan."
        )
        return

    active_id = int(active["value"]) if active else None
    result = "🎮 YARATILGAN O‘YINLAR\n\n"

    for row in rows:
        mark = " 🟢 FAOL" if row["game_id"] == active_id else ""
        result += (
            f"🆔 {row['game_id']} — {row['name']}{mark}\n"
            f"📅 {row['created_at']}\n\n"
        )

    await update.effective_message.reply_text(result)


# =========================
# FAOL O'YINNI TANLASH
# =========================

async def selectgame(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text(
            "Foydalanish: /selectgame 1"
        )
        return

    game_id = int(context.args[0])

    with db() as conn:
        game = conn.execute(
            "SELECT * FROM games WHERE game_id = ?",
            (game_id,)
        ).fetchone()

        if game is None:
            await update.effective_message.reply_text(
                "Bunday o‘yin topilmadi."
            )
            return

        conn.execute(
            """
            INSERT OR REPLACE INTO settings(key, value)
            VALUES('active_game', ?)
            """,
            (str(game_id),)
        )

    await update.effective_message.reply_text(
        f"✅ «{game['name']}» o‘yini faol qilindi!"
    )


# =========================
# ISHTIROKCHI O'YINNI ALMASHTIRISHI
# =========================

async def play(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text(
            "Foydalanish: /play 1"
        )
        return

    game_id = int(context.args[0])

    with db() as conn:
        game = conn.execute(
            "SELECT * FROM games WHERE game_id = ?",
            (game_id,)
        ).fetchone()

        player = conn.execute(
            """
            SELECT * FROM game_players
            WHERE game_id = ? AND user_id = ?
            """,
            (game_id, user.id)
        ).fetchone()

    if game is None or player is None:
        await update.effective_message.reply_text(
            "Bu o‘yinda siz hali qatnashmayapsiz. "
            "Avval o‘yin havolasi orqali qo‘shiling."
        )
        return

    await set_session(user.id, game_id)

    next_stage = int(player["completed_stage"]) + 1

    await update.effective_message.reply_text(
        f"🎮 «{game['name']}» o‘yiniga o‘tdingiz!"
    )

    if next_stage > 10:
        await update.effective_message.reply_text(
            "🏆 Siz bu o‘yinning barcha bosqichlarini yakunlagansiz!"
        )
    else:
        await show_stage(update, game_id, next_stage)


# =========================
# O'YINGA QO'SHILISH HAVOLASI
# =========================

async def gamelink(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    game = get_active_game()

    if game is None:
        await update.effective_message.reply_text(
            "Avval /newgame nom buyrug‘i bilan o‘yin yarating."
        )
        return

    me = await context.bot.get_me()
    payload = f"game_{game['game_id']}"
    url = f"https://t.me/{me.username}?start={payload}"

    await update.effective_message.reply_text(
        f"🎮 «{game['name']}» o‘yiniga qo‘shilish havolasi:\n{url}"
    )


# =========================
# BOSQICH KIRITISH
# =========================

async def setstage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    game = get_active_game()

    if game is None:
        await update.effective_message.reply_text(
            "Avval /newgame nom buyrug‘i bilan o‘yin yarating."
        )
        return

    raw = update.effective_message.text.partition(" ")[2]
    parts = [p.strip() for p in raw.split("|", 3)]

    if len(parts) != 4 or not parts[0].isdigit():
        await update.effective_message.reply_text(
            "Foydalanish:\n"
            "/setstage 1 | Savol | Javob | havola_kodi"
        )
        return

    stage_no = int(parts[0])
    question, answer, token = parts[1], parts[2], parts[3]

    if not 1 <= stage_no <= 10 or not question or not answer:
        await update.effective_message.reply_text(
            "Bosqich 1 dan 10 gacha bo‘lsin. "
            "Savol va javob bo‘sh bo‘lmasin."
        )
        return

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", token):
        await update.effective_message.reply_text(
            "Havola kodi 1–32 ta belgidan iborat bo‘lsin. "
            "Faqat lotin harflari, raqam, _ yoki - ishlating."
        )
        return

    try:
        with db() as conn:
            conn.execute(
                """
                INSERT INTO game_stages
                (game_id, stage_no, question, answer, link_token)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(game_id, stage_no)
                DO UPDATE SET
                    question = excluded.question,
                    answer = excluded.answer,
                    link_token = excluded.link_token
                """,
                (game["game_id"], stage_no, question, answer, token)
            )

        await update.effective_message.reply_text(
            f"✅ «{game['name']}» o‘yinida "
            f"{stage_no}-bosqich saqlandi."
        )

    except sqlite3.IntegrityError:
        await update.effective_message.reply_text(
            "Bu havola kodi shu o‘yinning boshqa bosqichida ishlatilgan."
        )


# =========================
# BOSQICH HAVOLASI
# =========================

async def link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    game = get_active_game()

    if game is None:
        await update.effective_message.reply_text(
            "Avval /newgame nom buyrug‘i bilan o‘yin yarating."
        )
        return

    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text(
            "Foydalanish: /link 1"
        )
        return

    stage_no = int(context.args[0])

    if not 1 <= stage_no <= 10:
        await update.effective_message.reply_text(
            "Bosqich raqami 1 dan 10 gacha bo‘lishi kerak."
        )
        return

    stage = get_stage(game["game_id"], stage_no)

    if stage is None:
        await update.effective_message.reply_text(
            f"{stage_no}-bosqich hali kiritilmagan."
        )
        return

    me = await context.bot.get_me()
    payload = f"g{game['game_id']}_{stage['link_token']}"
    url = f"https://t.me/{me.username}?start={payload}"

    if len(payload) > 64:
        await update.effective_message.reply_text(
            "Havola kodi juda uzun. Uni qisqartiring."
        )
        return

    await update.effective_message.reply_text(
        f"🔗 «{game['name']}» o‘yini uchun "
        f"{stage_no}-bosqich havolasi:\n{url}"
    )


# =========================
# O'YIN HOLATI
# =========================

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    game = get_active_game()

    if game is None:
        await update.effective_message.reply_text(
            "Hozircha faol o‘yin yo‘q. /newgame nom buyrug‘i bilan yarating."
        )
        return

    with db() as conn:
        stages = conn.execute(
            """
            SELECT stage_no FROM game_stages
            WHERE game_id = ? ORDER BY stage_no
            """,
            (game["game_id"],)
        ).fetchall()

        players_count = conn.execute(
            """
            SELECT COUNT(*) AS n FROM game_players
            WHERE game_id = ?
            """,
            (game["game_id"],)
        ).fetchone()["n"]

        completed = conn.execute(
            """
            SELECT COUNT(*) AS n FROM game_players
            WHERE game_id = ? AND completed_stage = 10
            """,
            (game["game_id"],)
        ).fetchone()["n"]

    ready = {int(r["stage_no"]) for r in stages}
    missing = [str(n) for n in range(1, 11) if n not in ready]

    await update.effective_message.reply_text(
        f"📊 O‘YIN HOLATI: {game['name']}\n"
        f"Kiritilgan bosqichlar: {len(ready)}/10\n"
        f"Ishtirokchilar: {players_count}\n"
        f"Yakunlaganlar: {completed}\n"
        f"Kiritilmagan bosqichlar: "
        f"{', '.join(missing) if missing else 'yo‘q'}"
    )


# =========================
# ISHTIROKCHILAR NATIJASI
# =========================

async def players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.effective_message.reply_text(
            "Bu buyruq faqat admin uchun."
        )
        return

    game = get_active_game()

    if game is None:
        await update.effective_message.reply_text(
            "Hozircha faol o‘yin yo‘q."
        )
        return

    with db() as conn:
        rows = conn.execute(
            """
            SELECT first_name, username, completed_stage
            FROM game_players
            WHERE game_id = ?
            ORDER BY completed_stage DESC
            """,
            (game["game_id"],)
        ).fetchall()

    if not rows:
        await update.effective_message.reply_text(
            "Hozircha ishtirokchilar yo‘q."
        )
        return

    result = f"👥 {game['name']} — ISHTIROKCHILAR\n\n"

    for i, row in enumerate(rows, 1):
        name = row["first_name"] or "Nomsiz"
        username = f" (@{row['username']})" if row["username"] else ""
        stage = row["completed_stage"]
        result += f"{i}. {name}{username} — {stage}/10\n"

    await update.effective_message.reply_text(result)


# =========================
# YORDAM
# =========================

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    common = (
        "🎮 INTELLEKTUAL KVEST BOT\n\n"
        "/start — kvestni boshlash yoki davom ettirish\n"
        "/play 1 — boshqa o‘yinga o‘tish\n"
        "Maxsus havola — o‘yinga qo‘shilish\n"
    )

    if is_admin(update):
        common += (
            "\n👑 ADMIN BUYRUQLARI\n\n"
            "/newgame O‘yin nomi — yangi o‘yin yaratish\n"
            "/games — barcha o‘yinlarni ko‘rish\n"
            "/selectgame 1 — o‘yinni tanlash\n"
            "/gamelink — o‘yinga qo‘shilish havolasi\n"
            "/setstage 1 | Savol | Javob | kod — bosqich yaratish\n"
            "/link 1 — bosqich havolasini olish\n"
            "/status — faol o‘yin statistikasi\n"
            "/players — ishtirokchilar natijasi\n"
            "/help — yordam\n"
        )

    await update.effective_message.reply_text(common)


# =========================
# JAVOBNI TEKSHIRISH
# =========================

async def check_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    with db() as conn:
        session = conn.execute(
            "SELECT game_id FROM user_sessions WHERE user_id = ?",
            (user.id,)
        ).fetchone()

    if session is None:
        await update.effective_message.reply_text(
            "Kvestni boshlash uchun maxsus o‘yin havolasini bosing."
        )
        return

    game_id = int(session["game_id"])
    player = get_player(user, game_id)

    completed = int(player["completed_stage"])
    stage_no = completed + 1

    if stage_no > 10:
        await update.effective_message.reply_text(
            "🏆 Siz barcha 10 bosqichni yakunlagansiz."
        )
        return

    stage = get_stage(game_id, stage_no)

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
                """
                UPDATE game_players
                SET completed_stage = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE game_id = ? AND user_id = ?
                """,
                (stage_no, game_id, user.id)
            )

        await update.effective_message.reply_text(
            f"✅ To‘g‘ri javob! {stage_no}-bosqichdan o‘tdingiz!"
        )

        if stage_no == 10:
            await update.effective_message.reply_text(
                "🏆 TABRIKLAYMIZ! Siz barcha 10 bosqichni yakunladingiz!"
            )
        else:
            await show_stage(update, game_id, stage_no + 1)

    else:
        await update.effective_message.reply_text(
            "❌ Noto‘g‘ri javob. Yana bir bor urinib ko‘ring!"
        )


# =========================
# BOTNI ISHGA TUSHIRISH
# =========================

def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN kiritilmagan.")

    if not ADMIN_ID:
        raise SystemExit("ADMIN_ID kiritilmagan.")

    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("newgame", newgame))
    app.add_handler(CommandHandler("games", games_list))
    app.add_handler(CommandHandler("selectgame", selectgame))
    app.add_handler(CommandHandler("play", play))
    app.add_handler(CommandHandler("gamelink", gamelink))
    app.add_handler(CommandHandler("setstage", setstage))
    app.add_handler(CommandHandler("link", link))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("players", players))
    app.add_handler(CommandHandler("help", help_command))

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            check_answer
        )
    )

    log.info("Intellektual kvest bot ishga tushmoqda...")
    app.run_polling()


if __name__ == "__main__":
    main()
