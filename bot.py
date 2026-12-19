from datetime import datetime
import asyncio
import logging
import os
import random

import aiosqlite
from aiogram import Bot, Dispatcher, Router, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.exceptions import (
    TelegramForbiddenError,
    TelegramBadRequest,
    TelegramRetryAfter,
)

# =========================
# НАСТРОЙКИ
# =========================

# ADMIN_ID и прочие настройки читаются из файла .env рядом с этим скриптом.
# BOT_TOKEN хранится зашифрованным в «Диспетчере учётных данных» Windows
# (через библиотеку keyring) и не лежит в открытом виде на диске.
def _load_env_file() -> None:
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

    if not os.path.isfile(env_path):
        return

    with open(env_path, encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()

            if not line or line.startswith("#") or "=" not in line:
                continue

            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")

            if key and key not in os.environ:
                os.environ[key] = value


def _get_bot_token() -> str | None:
    # 1. Сначала пробуем зашифрованное хранилище Windows (keyring).
    try:
        import keyring

        stored = keyring.get_password("secretbook_bot", "BOT_TOKEN")
        if stored:
            return stored
    except Exception:
        pass

    # 2. Резервный вариант — переменная окружения (.env или окружение).
    return os.getenv("BOT_TOKEN")


_load_env_file()

BOT_TOKEN = _get_bot_token()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DEFAULT_SEASON_NAME = "Текущий сезон"
RULES_TEXT = """📜 Правила книжного Тайного Санты

Как работает система: участники регистрируются в сезоне чтения. После окончания регистрации система назначает каждому участнику его подопечного. 
После этого участники рекомендуют своему подопечному книгу и сами получают рекомендацию. После прочтения участники пишут рецензию в свободной форме о прочитанной книге.
Если совсем не хочется писать рецензию / не умею / не читал - прямо так и напишите, но учтите - тот, кто рекомендовал Вам книгу - ждет на нее рецензию. Не огорчайте людей 😁

А вот и сами правила мероприятия:
1. Книга должна быть интересной лично для Вас. Неважно, что по этому поводу думают остальные.
2. Вы должны прочитать книгу, прежде чем рекомендовать.
3. Ограничений по жанру нет, это может быть что угодно: от фанфика до космической эпопеи с тентаклями. Даже Манга, да. Главное условие - в книге должны быть буквы (или цифры).
4. Лучше рекомендовать одиночные произведения, но если это цикл — обязательно первую его часть.
5. В один момент времени можно участвовать только в одном незавершённом сезоне. Пока не написана рецензия за текущий сезон, записаться в другой нельзя.
"""
def start_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📜 Правила", callback_data="rules")],
            [InlineKeyboardButton(text="📋 Мой статус", callback_data="status")],
            [InlineKeyboardButton(text="🎁 Мой получатель", callback_data="my_receiver")],
            [InlineKeyboardButton(text="📚 Мои рецензии", callback_data="my_reviews")]
        ]
    )

def status_keyboard(giver_assignment, receiver_assignment):
    buttons = []

    if giver_assignment:
        if not giver_assignment["book_title"]:
            buttons.append(
                [InlineKeyboardButton(text="🎁 Выбрать книгу", callback_data="set_book")]
            )
        elif not giver_assignment["review_text"]:
            buttons.append(
                [InlineKeyboardButton(text="🔁 Заменить книгу", callback_data="change_book")]
            )

    if receiver_assignment:
        if receiver_assignment["book_title"] and not receiver_assignment["review_text"]:
            buttons.append(
                [InlineKeyboardButton(text="👀 Я уже читал(а)", callback_data="already_read")]
            )
            buttons.append(
                [InlineKeyboardButton(text="✍️ Написать рецензию", callback_data="write_review")]
            )

    buttons.append(
        [InlineKeyboardButton(text="📚 Мои рецензии", callback_data="my_reviews")]
    )

    buttons.append(
        [InlineKeyboardButton(text="📜 Правила", callback_data="rules")]
    )

    buttons.append(
        [InlineKeyboardButton(text="🎁 Мой получатель", callback_data="my_receiver")]
    )

    buttons.append(
        [InlineKeyboardButton(text="🔄 Обновить статус", callback_data="status")]
    )

    return InlineKeyboardMarkup(inline_keyboard=buttons)

def simple_status_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📋 Мой статус", callback_data="status")]
        ]
    )

def rating_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⭐1", callback_data="rate_review:1"),
                InlineKeyboardButton(text="⭐2", callback_data="rate_review:2"),
                InlineKeyboardButton(text="⭐3", callback_data="rate_review:3"),
                InlineKeyboardButton(text="⭐4", callback_data="rate_review:4"),
                InlineKeyboardButton(text="⭐5", callback_data="rate_review:5"),
            ]
        ]
    )


def after_rating_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💬 Написать комментарий к оценке", callback_data="review_comment")],
            [InlineKeyboardButton(text="🔁 Изменить оценку", callback_data="review_change")],
        ]
    )

def my_receiver_keyboard(giver_assignment):
    buttons = []

    if giver_assignment:
        if not giver_assignment["book_title"]:
            buttons.append(
                [InlineKeyboardButton(text="🎁 Выбрать книгу", callback_data="set_book")]
            )
        elif not giver_assignment["review_text"]:
            buttons.append(
                [InlineKeyboardButton(text="🔁 Заменить книгу", callback_data="change_book")]
            )

    buttons.append(
        [InlineKeyboardButton(text="📋 Мой статус", callback_data="status")]
    )
    buttons.append(
        [InlineKeyboardButton(text="📜 Правила", callback_data="rules")]
    )

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def received_book_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="👀 Я уже читал(а)", callback_data="already_read")],
            [InlineKeyboardButton(text="✍️ Написать рецензию", callback_data="write_review")],
            [InlineKeyboardButton(text="📋 Мой статус", callback_data="status")]
        ]
    )


def giver_book_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔁 Заменить книгу", callback_data="change_book")],
            [InlineKeyboardButton(text="📋 Мой статус", callback_data="status")]
        ]
    )


def draw_notification_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎁 Выбрать книгу", callback_data="set_book")],
            [InlineKeyboardButton(text="📋 Мой статус", callback_data="status")]
        ]
    )

# В Docker путь к базе задаётся через DB_FILE (см. docker-compose.yml),
# локально по умолчанию остаётся файл рядом со скриптом.
DB_FILE = os.getenv("DB_FILE", "book_santa.db")

router = Router()


class BookSantaStates(StatesGroup):
    waiting_for_book = State()
    waiting_for_review = State()
    waiting_for_comment = State()


# =========================
# БАЗА ДАННЫХ
# =========================

async def init_db():
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                in_current_season INTEGER NOT NULL DEFAULT 0
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS assignments (
                giver_id INTEGER PRIMARY KEY,
                receiver_id INTEGER UNIQUE,
                book_title TEXT,
                review_text TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS assignments_archive (
                archive_id INTEGER PRIMARY KEY AUTOINCREMENT,
                archived_at TEXT DEFAULT CURRENT_TIMESTAMP,
                season_label TEXT,
                giver_id INTEGER,
                receiver_id INTEGER,
                book_title TEXT,
                review_text TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        await db.commit()

        # Миграция для старой базы:
        # если колонки in_current_season не было, добавляем её
        # и сразу считаем всех старых пользователей участниками текущего сезона.
        cursor = await db.execute("PRAGMA table_info(users)")
        columns = [row[1] for row in await cursor.fetchall()]

        if "in_current_season" not in columns:
            await db.execute(
                "ALTER TABLE users ADD COLUMN in_current_season INTEGER NOT NULL DEFAULT 0"
            )
            await db.execute("UPDATE users SET in_current_season = 1")
            await db.commit()
        if "blocked" not in columns:
            await db.execute("ALTER TABLE users ADD COLUMN blocked INTEGER NOT NULL DEFAULT 0")
        if "blocked_at" not in columns:
            await db.execute("ALTER TABLE users ADD COLUMN blocked_at TEXT")
        if "last_error" not in columns:
            await db.execute("ALTER TABLE users ADD COLUMN last_error TEXT")
        
        await db.commit()

        cursor = await db.execute("PRAGMA table_info(assignments)")
        a_columns = [row[1] for row in await cursor.fetchall()]

        if "book_file_id" not in a_columns:
            await db.execute("ALTER TABLE assignments ADD COLUMN book_file_id TEXT")

        if "book_file_type" not in a_columns:
            await db.execute("ALTER TABLE assignments ADD COLUMN book_file_type TEXT")

        if "cancelled" not in a_columns:
            await db.execute(
                "ALTER TABLE assignments ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0"
            )

        if "review_rating" not in a_columns:
            await db.execute("ALTER TABLE assignments ADD COLUMN review_rating INTEGER")

        if "review_comment" not in a_columns:
            await db.execute("ALTER TABLE assignments ADD COLUMN review_comment TEXT")

        if "rating_locked" not in a_columns:
            await db.execute(
                "ALTER TABLE assignments ADD COLUMN rating_locked INTEGER NOT NULL DEFAULT 0"
            )

        await db.commit()
        # Если статус сезона еще не задан, задаем его автоматически.
        cursor = await db.execute(
            "SELECT value FROM settings WHERE key = 'season_status'"
        )
        status_row = await cursor.fetchone()

        if status_row is None:
            cursor = await db.execute("SELECT COUNT(*) FROM assignments")
            assignments_count = (await cursor.fetchone())[0]

            initial_status = "active" if assignments_count > 0 else "registration"

            await db.execute(
                "INSERT INTO settings (key, value) VALUES ('season_status', ?)",
                (initial_status,),
            )

            await db.commit()

        # Если название сезона еще не задано, задаем его автоматически.
        cursor = await db.execute(
            "SELECT value FROM settings WHERE key = 'season_name'"
        )
        name_row = await cursor.fetchone()

        if name_row is None:
            await db.execute(
                "INSERT INTO settings (key, value) VALUES ('season_name', ?)",
                (DEFAULT_SEASON_NAME,),
            )

            await db.commit()

        # === Мультисезоны ===
        await db.execute("""
            CREATE TABLE IF NOT EXISTS seasons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'registration',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS season_participants (
                season_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                PRIMARY KEY (season_id, user_id)
            )
        """)

        await db.commit()

        # Если assignments ещё без season_id — переносим данные в multi-season схему.
        cursor = await db.execute("PRAGMA table_info(assignments)")
        a_columns2 = [row[1] for row in await cursor.fetchall()]

        if "season_id" not in a_columns2:
            cursor = await db.execute("SELECT id FROM seasons ORDER BY id LIMIT 1")
            first_season = await cursor.fetchone()

            if first_season is None:
                cursor = await db.execute("SELECT value FROM settings WHERE key = 'season_name'")
                nrow = await cursor.fetchone()
                mig_name = (nrow[0] if nrow and nrow[0] else DEFAULT_SEASON_NAME)

                cursor = await db.execute("SELECT value FROM settings WHERE key = 'season_status'")
                srow = await cursor.fetchone()
                mig_status = (srow[0] if srow and srow[0] else "registration")

                cursor = await db.execute(
                    "INSERT INTO seasons (name, status) VALUES (?, ?)",
                    (mig_name, mig_status),
                )
                mig_season_id = cursor.lastrowid

                await db.execute(
                    """
                    INSERT OR IGNORE INTO season_participants (season_id, user_id)
                    SELECT ?, user_id FROM users WHERE in_current_season = 1
                    """,
                    (mig_season_id,),
                )
                await db.commit()
            else:
                mig_season_id = first_season[0]

            await db.execute("DROP TABLE IF EXISTS assignments_new")

            await db.execute("""
                CREATE TABLE assignments_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    season_id INTEGER NOT NULL,
                    giver_id INTEGER NOT NULL,
                    receiver_id INTEGER NOT NULL,
                    book_title TEXT,
                    book_file_id TEXT,
                    book_file_type TEXT,
                    review_text TEXT,
                    review_rating INTEGER,
                    review_comment TEXT,
                    rating_locked INTEGER NOT NULL DEFAULT 0,
                    cancelled INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(season_id, giver_id),
                    UNIQUE(season_id, receiver_id)
                )
            """)

            await db.execute(
                """
                INSERT INTO assignments_new (
                    season_id, giver_id, receiver_id, book_title, book_file_id,
                    book_file_type, review_text, review_rating, review_comment,
                    rating_locked, cancelled
                )
                SELECT ?, giver_id, receiver_id, book_title, book_file_id,
                       book_file_type, review_text, review_rating, review_comment,
                       COALESCE(rating_locked, 0), COALESCE(cancelled, 0)
                FROM assignments
                """,
                (mig_season_id,),
            )

            await db.execute("DROP TABLE assignments")
            await db.execute("ALTER TABLE assignments_new RENAME TO assignments")
            await db.commit()

async def execute(query: str, params: tuple = (), commit: bool = True):
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(query, params)
        if commit:
            await db.commit()


async def fetch_one(query: str, params: tuple = ()):
    async with aiosqlite.connect(DB_FILE) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(query, params)
        return await cursor.fetchone()


async def fetch_all(query: str, params: tuple = ()):
    async with aiosqlite.connect(DB_FILE) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(query, params)
        return await cursor.fetchall()

async def get_season_status() -> str:
    row = await fetch_one(
        "SELECT value FROM settings WHERE key = 'season_status'"
    )

    if not row:
        return "registration"

    return row["value"]


async def set_season_status(status: str):
    await execute(
        """
        INSERT INTO settings (key, value)
        VALUES ('season_status', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (status,),
    )


async def get_season_name() -> str:
    row = await fetch_one(
        "SELECT value FROM settings WHERE key = 'season_name'"
    )

    if not row or not row["value"]:
        return DEFAULT_SEASON_NAME

    return row["value"]


async def set_season_name(name: str):
    await execute(
        """
        INSERT INTO settings (key, value)
        VALUES ('season_name', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (name,),
    )


# =========================
# ФУНКЦИИ СЕЗОНОВ (мультисезон)
# =========================

async def get_seasons():
    return await fetch_all("SELECT * FROM seasons ORDER BY id")


async def get_season(season_id: int):
    return await fetch_one("SELECT * FROM seasons WHERE id = ?", (season_id,))


async def get_open_seasons():
    return await fetch_all(
        "SELECT * FROM seasons WHERE status = 'registration' ORDER BY id"
    )


async def create_season(name: str) -> int:
    async with aiosqlite.connect(DB_FILE) as db:
        cursor = await db.execute(
            "INSERT INTO seasons (name, status) VALUES (?, 'registration')",
            (name,),
        )
        await db.commit()
        return cursor.lastrowid


async def set_season_status_by_id(season_id: int, status: str):
    await execute(
        "UPDATE seasons SET status = ? WHERE id = ?",
        (status, season_id),
    )


async def get_season_participants(season_id: int):
    rows = await fetch_all(
        "SELECT user_id FROM season_participants WHERE season_id = ?",
        (season_id,),
    )
    return [row["user_id"] for row in rows]


async def add_participant(season_id: int, user_id: int):
    await execute(
        "INSERT OR IGNORE INTO season_participants (season_id, user_id) VALUES (?, ?)",
        (season_id, user_id),
    )


async def is_participant(season_id: int, user_id: int) -> bool:
    row = await fetch_one(
        "SELECT 1 AS ok FROM season_participants WHERE season_id = ? AND user_id = ?",
        (season_id, user_id),
    )
    return row is not None


async def get_busy_season(user_id: int):
    """
    Возвращает сезон, который «держит» пользователя: он участник сезона,
    сезон не завершён, и у него нет рецензии на входящую книгу.
    Если такого нет — пользователь свободен.
    """
    rows = await fetch_all(
        """
        SELECT s.* FROM seasons s
        JOIN season_participants sp ON sp.season_id = s.id AND sp.user_id = ?
        WHERE s.status != 'finished'
        ORDER BY s.id DESC
        """,
        (user_id,),
    )

    for season in rows:
        assignment = await get_assignment_by_receiver(user_id, season["id"])
        if not assignment or not assignment["review_text"]:
            return season

    return None


async def get_season_reviews(season_id: int):
    return await fetch_all(
        """
        SELECT
            'current' AS source,
            s.name AS season_label,
            NULL AS archived_at,
            a.giver_id,
            a.receiver_id,
            a.book_title,
            a.review_text,
            a.review_rating,
            a.review_comment
        FROM assignments a
        JOIN seasons s ON s.id = a.season_id
        WHERE a.season_id = ?
          AND a.review_text IS NOT NULL
          AND a.review_text != ''
        """,
        (season_id,),
    )


async def get_user_by_id(user_id: int):
    return await fetch_one(
        "SELECT * FROM users WHERE user_id = ?",
        (user_id,),
    )


async def get_current_participant_ids():
    rows = await fetch_all(
        "SELECT user_id FROM users WHERE in_current_season = 1"
    )
    return [row["user_id"] for row in rows]


async def set_user_in_current_season(user_id: int, in_current_season: int):
    await execute(
        "UPDATE users SET in_current_season = ? WHERE user_id = ?",
        (in_current_season, user_id),
    )


async def has_progress() -> bool:
    row = await fetch_one(
        """
        SELECT COUNT(*) AS c
        FROM assignments
        WHERE
            (book_title IS NOT NULL AND book_title != '')
            OR
            (review_text IS NOT NULL AND review_text != '')
        """
    )

    return bool(row and row["c"] > 0)


async def count_assignments() -> int:
    row = await fetch_one("SELECT COUNT(*) AS c FROM assignments")
    return row["c"] if row else 0


def season_status_name(status: str) -> str:
    names = {
        "registration": "регистрация открыта",
        "closed": "регистрация закрыта",
        "active": "розыгрыш активен",
        "finished": "сезон завершен",
    }

    return names.get(status, status)


def season_note_for_user(season_status: str, user) -> str:
    in_current = bool(user and user["in_current_season"])

    if season_status == "registration":
        return "📝 Регистрация на текущий сезон открыта."

    if season_status == "closed":
        if in_current:
            return "🔒 Регистрация закрыта. Ты в списке текущего сезона."
        return "🔒 Регистрация закрыта. Ты попадёшь в следующий сезон."

    if season_status == "active":
        if in_current:
            return "🎄 Текущий сезон активен."
        return "🎄 Текущий сезон уже начался. Ты зарегистрирован(а) на следующий сезон."

    if season_status == "finished":
        return "🏁 Текущий сезон завершен. Жди открытия нового сезона."

    return ""

async def archive_current_assignments(label: str):
    """
    Сохраняет текущие назначения, книги и рецензии в архив
    перед очисткой таблицы assignments.
    """

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    full_label = f"{label} | {timestamp}"

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(
            """
            INSERT INTO assignments_archive (
                season_label,
                giver_id,
                receiver_id,
                book_title,
                review_text
            )
            SELECT ?, giver_id, receiver_id, book_title, review_text
            FROM assignments
            WHERE
                (book_title IS NOT NULL AND book_title != '')
                OR
                (review_text IS NOT NULL AND review_text != '')
            """,
            (full_label,),
        )

        await db.commit()

async def archive_assignment_row(row, reason: str):
    """
    Архивирует одну запись из assignments,
    если в ней была книга или рецензия.
    """

    if not row:
        return

    book_title = row["book_title"]
    review_text = row["review_text"]

    if not book_title and not review_text:
        return

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    label = f"{reason} | {timestamp}"

    await execute(
        """
        INSERT INTO assignments_archive (
            season_label,
            giver_id,
            receiver_id,
            book_title,
            review_text
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            label,
            row["giver_id"],
            row["receiver_id"],
            book_title,
            review_text,
        ),
    )

async def get_user_reviews(user_id: int):
    current = await fetch_all(
        """
        SELECT
            'current' AS source,
            s.name AS season_label,
            NULL AS archived_at,
            a.giver_id,
            a.receiver_id,
            a.book_title,
            a.review_text,
            a.review_rating,
            a.review_comment
        FROM assignments a
        JOIN seasons s ON s.id = a.season_id
        WHERE
            a.review_text IS NOT NULL
            AND a.review_text != ''
            AND (a.giver_id = ? OR a.receiver_id = ?)
        ORDER BY s.id DESC
        """,
        (user_id, user_id),
    )

    archived = await fetch_all(
        """
        SELECT
            'archive' AS source,
            season_label,
            archived_at,
            giver_id,
            receiver_id,
            book_title,
            review_text,
            NULL AS review_rating,
            NULL AS review_comment
        FROM assignments_archive
        WHERE
            review_text IS NOT NULL
            AND review_text != ''
            AND (giver_id = ? OR receiver_id = ?)
        ORDER BY archived_at DESC
        """,
        (user_id, user_id),
    )

    return list(current) + list(archived)


async def get_all_reviews():
    current = await fetch_all(
        """
        SELECT
            'current' AS source,
            NULL AS season_label,
            NULL AS archived_at,
            giver_id,
            receiver_id,
            book_title,
            review_text,
            review_rating,
            review_comment
        FROM assignments
        WHERE
            review_text IS NOT NULL
            AND review_text != ''
        """
    )

    archived = await fetch_all(
        """
        SELECT
            'archive' AS source,
            season_label,
            archived_at,
            giver_id,
            receiver_id,
            book_title,
            review_text,
            NULL AS review_rating,
            NULL AS review_comment
        FROM assignments_archive
        WHERE
            review_text IS NOT NULL
            AND review_text != ''
        ORDER BY archived_at DESC
        """
    )

    return list(current) + list(archived)


async def format_review_line(index: int, row, viewer_id: int | None = None) -> str:
    giver_name = await get_user_display_name(row["giver_id"])
    receiver_name = await get_user_display_name(row["receiver_id"])

    if row["source"] == "current":
        source = row["season_label"] or "Текущий сезон"
    else:
        source = row["season_label"] or row["archived_at"] or "Архив"

    book_title = row["book_title"] or "—"
    review_text = row["review_text"] or ""

    lines = [
        f"{index}. {source}"
    ]

    if viewer_id is not None:
        if row["receiver_id"] == viewer_id:
            lines.append("Ты писал(а) эту рецензию.")

        if row["giver_id"] == viewer_id:
            lines.append("Эту рецензию написали на выбранную тобой книгу.")

    lines.append(f"📖 Книга: {book_title}")
    lines.append(f"🎁 Загадал(а): {giver_name}")
    lines.append(f"✍️ Автор рецензии: {receiver_name}")

    rating = row["review_rating"]
    comment = row["review_comment"]

    if rating is not None:
        lines.append(f"⭐ Оценка рецензии: {rating} из 5")

    if comment:
        lines.append(f"💬 Комментарий: {comment}")

    lines.append("")
    lines.append(review_text)

    return "\n".join(lines)


async def action_my_reviews(bot: Bot, chat_id: int, user_id: int):
    rows = await get_user_reviews(user_id)

    if not rows:
        await bot.send_message(
            chat_id,
            "Пока нет рецензий, связанных с тобой.",
            reply_markup=simple_status_keyboard()
        )
        return

    blocks = []

    for i, row in enumerate(rows, 1):
        blocks.append(
            await format_review_line(i, row, viewer_id=user_id)
        )

    text = "📚 Твои рецензии:\n\n" + "\n\n---\n\n".join(blocks)

    await send_long_message(bot, chat_id, text)


async def action_all_reviews(bot: Bot, chat_id: int, season_id: int):
    rows = await get_season_reviews(season_id)

    if not rows:
        await bot.send_message(chat_id, "В этом сезоне пока нет рецензий.")
        return

    blocks = []

    for i, row in enumerate(rows, 1):
        blocks.append(
            await format_review_line(i, row, viewer_id=None)
        )

    text = "📚 Рецензии сезона:\n\n" + "\n\n---\n\n".join(blocks)

    await send_long_message(bot, chat_id, text)

async def save_book_with_file(
    giver_id: int,
    book_title: str,
    book_file_id: str | None,
    book_file_type: str | None
):
    """
    Сохраняет книгу с опциональным файлом.
    """
    await execute(
        """
        UPDATE assignments
        SET book_title = ?, book_file_id = ?, book_file_type = ?
        WHERE giver_id = ?
        """,
        (book_title, book_file_id, book_file_type, giver_id),
    )


async def send_book_to_receiver(
    bot: Bot,
    receiver_id: int,
    book_title: str,
    book_file_id: str | None,
    book_file_type: str | None,
    is_update: bool = False
) -> bool:
    """
    Отправляет книгу получателю с файлом или текстом.
    """
    has_file = bool(book_file_id) and book_file_type in ("photo", "document")

    # Telegram ограничивает подпись к файлу 1024 символами: длинное название
    # режем, иначе отправка падает и получатель не видит вообще ничего.
    caption_title = (
        book_title
        if len(book_title) <= 600
        else book_title[:600].rstrip() + "…"
    )

    # Получатели часто не замечают вложение под текстом, поэтому говорим
    # о нём прямо и подкрепляем эмодзи.
    if has_file:
        if book_file_type == "photo":
            file_note = (
                "🖼️ Книга — на фото выше ☝️\n"
                "Открой картинку, чтобы посмотреть.\n\n"
            )
        else:
            file_note = (
                "📎 Книга — во вложении выше ☝️\n"
                "Открой файл, чтобы начать читать.\n\n"
            )
    else:
        file_note = ""

    try:
        if is_update:
            caption = (
                "🔁 Тайный книжный санта заменил тебе книгу.\n\n"
                f"Стало: {caption_title}\n\n"
                f"{file_note}"
                "Когда прочитаешь, напиши рецензию: /write_review"
            )
        else:
            caption = (
                "🎅📚 Тайный книжный санта назначил тебе книгу:\n\n"
                f"{caption_title}\n\n"
                f"{file_note}"
                "Если ты уже читал(а) её, напиши: /already_read\n"
                "Когда прочитаешь, напиши рецензию: /write_review"
            )

        if has_file and book_file_type == "photo":
            await bot.send_photo(
                receiver_id,
                photo=book_file_id,
                caption=caption,
                reply_markup=received_book_keyboard()
            )

        elif book_file_id and book_file_type == "document":
            await bot.send_document(
                receiver_id,
                document=book_file_id,
                caption=caption,
                reply_markup=received_book_keyboard()
            )

        else:
            await bot.send_message(
                receiver_id,
                caption,
                reply_markup=received_book_keyboard()
            )

        return True

    except Exception as e:
        logging.error(f"Failed to send book to {receiver_id}: {e}")
        return False

# =========================
# ФУНКЦИИ РАБОТЫ С ДАННЫМИ
# =========================

async def add_user(
    user_id: int,
    username: str | None,
    first_name: str | None,
) -> bool:
    """
    Возвращает True, если пользователь раньше числился заблокировавшим бота.
    """
    season_status = await get_season_status()

    async with aiosqlite.connect(DB_FILE) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            "SELECT in_current_season, blocked FROM users WHERE user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()

        if row is None:
            in_current_season = 1 if season_status == "registration" else 0
            was_blocked = False

            await db.execute(
                """
                INSERT INTO users (user_id, username, first_name, in_current_season, blocked)
                VALUES (?, ?, ?, ?, 0)
                """,
                (user_id, username, first_name, in_current_season),
            )
        else:
            in_current_season = row["in_current_season"]
            was_blocked = bool(row["blocked"])

            if season_status == "registration" and in_current_season == 0:
                in_current_season = 1

            await db.execute(
                """
                UPDATE users
                SET username = ?, first_name = ?, in_current_season = ?, blocked = 0,
                    last_error = NULL
                WHERE user_id = ?
                """,
                (username, first_name, in_current_season, user_id),
            )

        await db.commit()

    return was_blocked

async def get_all_user_ids():
    rows = await fetch_all("SELECT user_id FROM users")
    return [row["user_id"] for row in rows]


async def get_user_display_name(user_id: int) -> str:
    row = await fetch_one(
        "SELECT username, first_name FROM users WHERE user_id = ?",
        (user_id,),
    )

    if not row:
        return "участник"

    if row["username"]:
        return f"@{row['username']}"

    if row["first_name"]:
        return row["first_name"]

    return "участник"


async def save_assignments(pairs: list[tuple[int, int]]):
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("DELETE FROM assignments")
        await db.executemany(
            """
            INSERT INTO assignments (giver_id, receiver_id)
            VALUES (?, ?)
            """,
            pairs,
        )
        await db.commit()


async def get_assignment_by_giver(giver_id: int, season_id: int | None = None):
    if season_id is not None:
        return await fetch_one(
            "SELECT * FROM assignments WHERE giver_id = ? AND season_id = ?",
            (giver_id, season_id),
        )

    return await fetch_one(
        "SELECT * FROM assignments WHERE giver_id = ? ORDER BY id DESC LIMIT 1",
        (giver_id,),
    )


async def get_assignment_by_receiver(receiver_id: int, season_id: int | None = None):
    if season_id is not None:
        return await fetch_one(
            "SELECT * FROM assignments WHERE receiver_id = ? AND season_id = ?",
            (receiver_id, season_id),
        )

    return await fetch_one(
        "SELECT * FROM assignments WHERE receiver_id = ? ORDER BY id DESC LIMIT 1",
        (receiver_id,),
    )


async def set_book_for_receiver(giver_id: int, book_title: str):
    await execute(
        """
        UPDATE assignments
        SET book_title = ?
        WHERE giver_id = ?
        """,
        (book_title, giver_id),
    )


async def save_review(receiver_id: int, review_text: str):
    await execute(
        """
        UPDATE assignments
        SET review_text = ?
        WHERE receiver_id = ?
        """,
        (review_text, receiver_id),
    )


async def save_review_rating(giver_id: int, rating: int):
    await execute(
        """
        UPDATE assignments
        SET review_rating = ?
        WHERE giver_id = ?
        """,
        (rating, giver_id),
    )


async def lock_review_rating(giver_id: int):
    await execute(
        "UPDATE assignments SET rating_locked = 1 WHERE giver_id = ?",
        (giver_id,),
    )


async def save_review_comment(giver_id: int, comment: str):
    await execute(
        "UPDATE assignments SET review_comment = ? WHERE giver_id = ?",
        (comment, giver_id),
    )

async def get_participants_status():
    return await fetch_all(
        """
        SELECT
            u.user_id,
            u.username,
            u.first_name,
            u.in_current_season,
            u.blocked,
            a_g.receiver_id AS assigned_receiver_id,
            a_g.book_title AS given_book,
            a_g.cancelled AS given_cancelled,
            a_r.book_title AS received_book,
            a_r.review_text AS review_text
        FROM users u
        LEFT JOIN assignments a_g ON a_g.giver_id = u.user_id
        LEFT JOIN assignments a_r ON a_r.receiver_id = u.user_id
        ORDER BY u.username, u.first_name
        """
    )

async def action_rules(bot: Bot, chat_id: int):
    await send_long_message(bot, chat_id, RULES_TEXT)

async def action_status(bot: Bot, chat_id: int, user_id: int):
    user = await get_user_by_id(user_id)
    busy = await get_busy_season(user_id)

    lines = []

    if not busy:
        lines.append("🎄 Активного сезона нет.")
        open_seasons = await get_open_seasons()
        if open_seasons:
            lines.append(
                f"Открыто для регистрации сезонов: {len(open_seasons)}. Смотри /start."
            )
        else:
            lines.append("Сейчас нет открытых сезонов.")

        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="📜 Правила", callback_data="rules")],
                [InlineKeyboardButton(text="🔄 Обновить статус", callback_data="status")]
            ]
        )
        await send_long_message(bot, chat_id, "\n\n".join(lines), reply_markup=kb)
        return

    season = busy
    lines.append(
        f"🎄 Сезон: «{season['name']}» ({season_status_name(season['status'])})"
    )

    giver_assignment = await get_assignment_by_giver(user_id, season["id"])
    receiver_assignment = await get_assignment_by_receiver(user_id, season["id"])

    if not giver_assignment and not receiver_assignment:
        if season["status"] in ("registration", "closed"):
            lines.append("Ты в списке сезона. Жди, пока админ проведёт розыгрыш.")
        elif season["status"] == "active":
            lines.append("Сезон активен, но у тебя пока нет пары. Обратись к администратору.")
        else:
            lines.append("Сезон завершён.")

        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="📜 Правила", callback_data="rules")],
                [InlineKeyboardButton(text="🔄 Обновить статус", callback_data="status")]
            ]
        )
        await send_long_message(bot, chat_id, "\n\n".join(lines), reply_markup=kb)
        return

    lines.append("Твой статус:")

    if giver_assignment:
        receiver_name = await get_user_display_name(giver_assignment["receiver_id"])

        if giver_assignment["book_title"]:
            file_info = ""
            if giver_assignment["book_file_id"]:
                if giver_assignment["book_file_type"] == "photo":
                    file_info = " 📷 [есть фото]"
                elif giver_assignment["book_file_type"] == "document":
                    file_info = " 📎 [есть файл]"

            lines.append(
                f"🎁 Ты загадал(а) участника {receiver_name}\n"
                f"📖 Твоя книга для него: {giver_assignment['book_title']}{file_info}"
            )

            if not giver_assignment["review_text"]:
                lines.append("🔁 Заменить книгу можно кнопкой ниже или через /change_book")
        else:
            lines.append(
                f"🎁 Ты загадал(а) участника {receiver_name}\n"
                f"Выбери книгу: /set_book или кнопкой ниже"
            )

    if receiver_assignment:
        if receiver_assignment["book_title"]:
            lines.append(
                f"📚 Тебе назначили книгу:\n"
                f"{receiver_assignment['book_title']}"
            )

            if receiver_assignment["review_text"]:
                lines.append("✅ Рецензия уже отправлена.")
            else:
                lines.append("✍️ Напиши рецензию: /write_review или кнопкой ниже")
                lines.append("👀 Если уже читал(а) эту книгу: /already_read или кнопкой ниже")
        else:
            lines.append("⏳ Твой книжный санта еще не выбрал тебе книгу.")

    kb = status_keyboard(giver_assignment, receiver_assignment)

    await send_long_message(
        bot,
        chat_id,
        "\n\n".join(lines),
        reply_markup=kb
    )

async def action_my_receiver(bot: Bot, chat_id: int, user_id: int):
    assignment = await get_assignment_by_giver(user_id)

    if not assignment:
        await bot.send_message(
            chat_id,
            "Пока нет назначения.\nЖди, пока админ проведет розыгрыш.",
            reply_markup=simple_status_keyboard()
        )
        return

    receiver_name = await get_user_display_name(assignment["receiver_id"])

    if assignment["book_title"]:
        text = (
            f"Твой получатель: {receiver_name}\n"
            f"Книга, которую ты ему назначил(а): {assignment['book_title']}"
        )
    else:
        text = (
            f"Твой получатель: {receiver_name}\n"
            f"Теперь выбери книгу."
        )

    kb = my_receiver_keyboard(assignment)

    await bot.send_message(chat_id, text, reply_markup=kb)

async def action_set_book(bot: Bot, chat_id: int, user_id: int, state: FSMContext):
    assignment = await get_assignment_by_giver(user_id)

    if not assignment:
        await bot.send_message(
            chat_id,
            "Сначала админ должен провести розыгрыш.\nПока тебе никто не назначен.",
            reply_markup=simple_status_keyboard()
        )
        return

    if assignment["review_text"]:
        await bot.send_message(
            chat_id,
            "Нельзя выбрать или заменить книгу, потому что получатель уже написал рецензию."
        )
        return

    await state.set_state(BookSantaStates.waiting_for_book)

    if assignment["book_title"]:
        await bot.send_message(
            chat_id,
            f"Текущая книга:\n{assignment['book_title']}\n\n"
            "Отправь новую книгу одним сообщением.\n"
            "Можно добавить ссылку или краткое описание."
        )
    else:
        await bot.send_message(
            chat_id,
            "Отправь название книги одним сообщением.\n"
            "Можно добавить ссылку или краткое описание."
        )

async def action_change_book(bot: Bot, chat_id: int, user_id: int, state: FSMContext):
    assignment = await get_assignment_by_giver(user_id)

    if not assignment:
        await bot.send_message(
            chat_id,
            "Сначала админ должен провести розыгрыш.\nПока тебе никто не назначен.",
            reply_markup=simple_status_keyboard()
        )
        return

    if not assignment["book_title"]:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🎁 Выбрать книгу", callback_data="set_book")]
            ]
        )

        await bot.send_message(
            chat_id,
            "Ты еще не выбрал книгу.\nСначала используй /set_book или кнопку ниже.",
            reply_markup=kb
        )
        return

    if assignment["review_text"]:
        await bot.send_message(
            chat_id,
            "Нельзя заменить книгу, потому что получатель уже написал рецензию."
        )
        return

    await state.set_state(BookSantaStates.waiting_for_book)

    await bot.send_message(
        chat_id,
        f"Текущая книга:\n{assignment['book_title']}\n\n"
        "Отправь новую книгу одним сообщением.\n"
        "Можно добавить ссылку или краткое описание."
    )

async def action_already_read(bot: Bot, chat_id: int, user_id: int):
    assignment = await get_assignment_by_receiver(user_id)

    if not assignment or not assignment["book_title"]:
        await bot.send_message(
            chat_id,
            "Пока тебе не назначена книга.",
            reply_markup=simple_status_keyboard()
        )
        return

    if assignment["review_text"]:
        await bot.send_message(
            chat_id,
            "Ты уже написал(а) рецензию, поэтому замена не нужна."
        )
        return

    giver_id = assignment["giver_id"]
    receiver_name = await get_user_display_name(user_id)
    book_title = assignment["book_title"]

    try:
        await bot.send_message(
            giver_id,
            f"👀 {receiver_name} уже читал(а) книгу:\n\n"
            f"«{book_title}»\n\n"
            "Пожалуйста, замени её: /change_book или кнопкой в статусе."
        )
    except Exception:
        pass

    await bot.send_message(
        chat_id,
        "Я сообщил(а) твоему книжному санте, что ты уже читал(а) эту книгу.\n"
        "Теперь он сможет заменить её.",
        reply_markup=simple_status_keyboard()
    )

async def action_write_review(bot: Bot, chat_id: int, user_id: int, state: FSMContext):
    assignment = await get_assignment_by_receiver(user_id)

    if not assignment:
        await bot.send_message(
            chat_id,
            "Пока тебе не назначена книга.",
            reply_markup=simple_status_keyboard()
        )
        return

    if not assignment["book_title"]:
        await bot.send_message(
            chat_id,
            "Твой книжный санта еще не выбрал тебе книгу."
        )
        return

    if assignment["review_text"]:
        await bot.send_message(
            chat_id,
            "Рецензия уже была отправлена ранее."
        )
        return

    await state.set_state(BookSantaStates.waiting_for_review)

    await bot.send_message(
        chat_id,
        "Напиши рецензию одним сообщением.\n"
        "Её увидит только тот, кто загадал тебе книгу."
    )
# =========================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# =========================

def is_admin(message: Message) -> bool:
    return message.from_user.id == ADMIN_ID


async def send_long_message(
    bot: Bot,
    chat_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None
):
    chunk_size = 4000
    chunks = [text[i:i + chunk_size] for i in range(0, len(text), chunk_size)]

    if not chunks:
        chunks = [""]

    for i, chunk in enumerate(chunks):
        if i == len(chunks) - 1:
            await bot.send_message(chat_id, chunk, reply_markup=reply_markup)
        else:
            await bot.send_message(chat_id, chunk)

async def safe_send(
    bot: Bot,
    chat_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> bool:
    """
    Отправляет сообщение и возвращает True/False.
    Если пользователь заблокировал бота - помечает его в базе.
    """
    for _ in range(2):
        try:
            await bot.send_message(chat_id, text, reply_markup=reply_markup)
            return True

        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 0.5)

        except TelegramForbiddenError:
            await mark_user_blocked(chat_id, "bot was blocked by the user")
            return False

        except TelegramBadRequest as e:
            reason = str(e.message).lower()
            if (
                "chat not found" in reason
                or "deactivated" in reason
                or "deleted" in reason
            ):
                await mark_user_blocked(chat_id, str(e.message)[:200])
                return False

            logging.error("Bad request to %s: %s", chat_id, e.message)
            return False

        except Exception:
            logging.exception("Send failed to %s", chat_id)
            return False

    return False

async def safe_send_long(
    bot: Bot,
    chat_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> bool:
    chunk_size = 4000
    chunks = [text[i:i + chunk_size] for i in range(0, len(text), chunk_size)]

    if not chunks:
        chunks = [""]

    for i, chunk in enumerate(chunks):
        current_markup = reply_markup if i == len(chunks) - 1 else None

        sent = await safe_send(
            bot,
            chat_id,
            chunk,
            reply_markup=current_markup
        )

        if not sent:
            return False

    return True

async def notify_admin(bot: Bot, text: str):
    if not ADMIN_ID:
        return
    await safe_send(bot, ADMIN_ID, text)


def read_review_keyboard(giver_id: int):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📖 Прочитать", callback_data=f"read_review:{giver_id}")]
        ]
    )


async def broadcast_new_review(bot: Bot, giver_id: int, book_title: str, exclude_ids: set[int]):
    """
    Рассылает всем участникам уведомление о новой рецензии
    с кнопкой «Прочитать».
    """
    text = (
        f"📚 Новая рецензия на книгу «{book_title}».\n\n"
        "Хотите прочитать?"
    )

    kb = read_review_keyboard(giver_id)

    all_ids = await get_all_user_ids()
    sent = 0
    failed = []

    for uid in all_ids:
        if uid in exclude_ids:
            continue

        ok = await safe_send(bot, uid, text, reply_markup=kb)

        if ok:
            sent += 1
        else:
            failed.append(uid)

        await asyncio.sleep(0.05)

    return sent, failed


async def broadcast_season_rename(bot: Bot, name: str, exclude_ids: set[int]):
    """
    Рассылает участникам уведомление о новом названии сезона.
    """
    text = (
        f"📚 Сезон переименован: «{name}».\n\n"
        "Подробнее — /status"
    )

    all_ids = await get_all_user_ids()
    sent = 0
    failed = []

    for uid in all_ids:
        if uid in exclude_ids:
            continue

        ok = await safe_send(bot, uid, text)

        if ok:
            sent += 1
        else:
            failed.append(uid)

        await asyncio.sleep(0.05)

    return sent, failed


async def broadcast_season_invite(bot: Bot, season_id: int):
    """
    Приглашает в открытый сезон всех зарегистрированных свободных участников
    (не занятых незавершённым сезоном и ещё не вступивших в этот сезон).
    """
    season = await get_season(season_id)

    if not season:
        return 0, []

    participants = set(await get_season_participants(season_id))
    all_ids = await get_all_user_ids()

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text=f"📝 Вступить в «{season['name']}»",
                callback_data=f"join_season:{season_id}",
            )]
        ]
    )

    text = (
        f"📖 Открыт сезон «{season['name']}»!\n\n"
        "Хочешь поучаствовать в новом сезоне? "
        "Нажми кнопку ниже, чтобы записаться."
    )

    sent = 0
    failed = []

    for uid in all_ids:
        if uid in participants:
            continue

        busy = await get_busy_season(uid)
        if busy:
            continue

        ok = await safe_send(bot, uid, text, reply_markup=kb)

        if ok:
            sent += 1
        else:
            failed.append(uid)

        await asyncio.sleep(0.05)

    return sent, failed


async def mark_user_blocked(user_id: int, reason: str = ""):
    await execute(
        """
        UPDATE users
        SET blocked = 1, blocked_at = CURRENT_TIMESTAMP, last_error = ?
        WHERE user_id = ?
        """,
        (reason, user_id),
    )


async def mark_user_active(user_id: int):
    await execute(
        "UPDATE users SET blocked = 0, last_error = NULL WHERE user_id = ?",
        (user_id,),
    )


# =========================
# КОМАНДЫ ПОЛЬЗОВАТЕЛЯ
# =========================

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()

    was_blocked = await add_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )

    if was_blocked:
        name = await get_user_display_name(message.from_user.id)
        await notify_admin(
            message.bot,
            f"♻️ {name} снова на связи (раньше блокировал бота).\n"
            f"ID: {message.from_user.id}\n"
            "Проверь его пару через /participants."
        )

    user = await get_user_by_id(message.from_user.id)
    busy = await get_busy_season(message.from_user.id)
    open_seasons = await get_open_seasons()

    lines = ["Привет! Это бот для Тайной Книги.", ""]

    if busy:
        lines.append(f"⚠️ Ты участвуешь в сезоне «{busy['name']}» и ещё не написал(а) рецензию.")
        lines.append("Сначала заверши его, чтобы записаться в другой сезон.")
    elif open_seasons:
        lines.append(f"Открыто сезонов для регистрации: {len(open_seasons)}.")
    else:
        lines.append("Сейчас нет открытых сезонов.")

    lines.append("")
    lines.append("Команды:")
    lines.append("/rules — правила")
    lines.append("/status — мой статус")
    lines.append("/season_status — список сезонов")
    lines.append("/my_receiver — кому я загадываю книгу")
    lines.append("/set_book — указать книгу для получателя")
    lines.append("/change_book — заменить книгу")
    lines.append("/already_read — я уже читал(а) полученную книгу")
    lines.append("/write_review — написать рецензию")
    lines.append("/my_reviews — мои рецензии")

    await message.answer("\n".join(lines), reply_markup=start_keyboard())

    if not busy and open_seasons:
        if len(open_seasons) == 1:
            s = open_seasons[0]
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(
                        text=f"📝 Записаться в «{s['name']}»",
                        callback_data=f"join_season:{s['id']}",
                    )]
                ]
            )
            await message.answer(
                f"Открыт сезон «{s['name']}». Хочешь записаться?",
                reply_markup=kb,
            )
        else:
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(
                        text=f"«{s['name']}»",
                        callback_data=f"join_season:{s['id']}",
                    )]
                    for s in open_seasons
                ]
            )
            await message.answer(
                "Выбери сезон для регистрации:",
                reply_markup=kb,
            )

    if is_admin(message):
        await message.answer(
            "Админ — сезоны:\n"
            "/season_new <название> — создать сезон\n"
            "/season_list — список сезонов\n"
            "/season_open <id> — открыть регистрацию\n"
            "/season_close <id> — закрыть регистрацию\n"
            "/season_finish <id> — завершить сезон\n"
            "/draw <id> — розыгрыш сезона\n"
            "/force_draw <id> — принудительный розыгрыш\n\n"
            "Участники/рецензии:\n"
            "/participants <id> — участники сезона\n"
            "/all_reviews <id> — рецензии сезона\n"
            "/add_to_season <id> USER_ID — добавить в сезон\n"
            "/remove_from_season <id> USER_ID — убрать из сезона\n"
            "/drop_user <id> USER_ID [TARGET] — вывести участника\n"
            "/cancel_pair <id> GIVER — отменить пару\n"
            "/assign_pair <id> GIVER RECEIVER — назначить пару\n"
            "/remind_books <id> — напомнить о книге\n"
            "/remind_reviews <id> — напомнить о рецензиях\n"
            "/resend_books <id> — разослать книги\n"
            "/check_delivery <id> — проверить связь\n"
        )


@router.callback_query(F.data.startswith("join_season:"))
async def cb_join_season(callback: CallbackQuery):
    try:
        season_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Ошибка.")
        return

    season = await get_season(season_id)

    if not season or season["status"] != "registration":
        await callback.answer("Регистрация в этот сезон закрыта.", show_alert=True)
        return

    busy = await get_busy_season(callback.from_user.id)

    if busy:
        await callback.answer("Ты занят(а) другим сезоном.", show_alert=True)
        await callback.message.answer(
            f"⚠️ Ты ещё не написал(а) рецензию в сезоне «{busy['name']}».\n"
            "Сначала заверши его, потом сможешь записаться в другой."
        )
        return

    await add_participant(season_id, callback.from_user.id)

    await callback.answer("Ты записан(а)!")
    await callback.message.answer(
        f"📝 Ты записан(а) в сезон «{season['name']}».\n"
        "Жди начала розыгрыша."
    )


@router.message(BookSantaStates.waiting_for_book)
async def receive_book(message: Message, state: FSMContext):
    # Определяем, что отправил пользователь
    book_title = None
    book_file_id = None
    book_file_type = None

    if message.text:
        book_title = message.text.strip()[:3900]

    elif message.caption:
        # Фото или файл с подписью
        book_title = message.caption.strip()[:3900]

        if message.photo:
            book_file_id = message.photo[-1].file_id
            book_file_type = "photo"

        elif message.document:
            book_file_id = message.document.file_id
            book_file_type = "document"

    elif message.photo:
        # Фото без подписи
        book_file_id = message.photo[-1].file_id
        book_file_type = "photo"
        book_title = "[Фото книги без подписи]"

    elif message.document:
        # Файл без подписи
        book_file_id = message.document.file_id
        book_file_type = "document"
        book_title = f"[Файл: {message.document.file_name or 'книга'}]"

    else:
        await message.answer(
            "Пожалуйста, отправь книгу текстом, фото обложки или файл.\n"
            "Можно добавить подпись с описанием."
        )
        return

    if not book_title:
        await message.answer("Название книги не может быть пустым.")
        return

    assignment = await get_assignment_by_giver(message.from_user.id)

    if not assignment:
        await state.clear()
        await message.answer("Не найдено назначение. Обратись к администратору.")
        return

    if assignment["review_text"]:
        await state.clear()
        await message.answer(
            "Нельзя заменить книгу, потому что получатель уже написал рецензию."
        )
        return

    old_book = assignment["book_title"]

    # Сохраняем книгу с файлом
    await save_book_with_file(
        message.from_user.id,
        book_title,
        book_file_id,
        book_file_type
    )

    await state.clear()

    receiver_id = assignment["receiver_id"]

    if old_book:
        changed_text = "Книга заменена и отправлена получателю!"
        if book_file_id:
            changed_text += "\n📎 Отправлена вместе с файлом — у получателя он будет во вложении."

        await message.answer(
            changed_text,
            reply_markup=giver_book_keyboard()
        )

        sent = await send_book_to_receiver(
            message.bot,
            receiver_id,
            book_title,
            book_file_id,
            book_file_type,
            is_update=True
        )

        if not sent:
            receiver_name = await get_user_display_name(receiver_id)
            await notify_admin(
                message.bot,
                f"⚠️ Не удалось отправить книгу получателю {receiver_name} "
                f"(ID {receiver_id}). Вероятно, он заблокировал бота."
            )
            await message.answer(
                "⚠️ Похоже, твой получатель заблокировал бота — сообщение не доставлено."
            )

    else:
        saved_text = "Книга сохранена и отправлена получателю!"
        if book_file_id:
            saved_text += "\n📎 Отправлена вместе с файлом — у получателя он будет во вложении."

        await message.answer(
            saved_text,
            reply_markup=giver_book_keyboard()
        )

        sent = await send_book_to_receiver(
            message.bot,
            receiver_id,
            book_title,
            book_file_id,
            book_file_type,
            is_update=False
        )

        if not sent:
            receiver_name = await get_user_display_name(receiver_id)
            await notify_admin(
                message.bot,
                f"⚠️ Не удалось отправить книгу получателю {receiver_name} "
                f"(ID {receiver_id}). Вероятно, он заблокировал бот."
            )
            await message.answer(
                "⚠️ Похоже, твой получатель заблокировал бота — сообщение не доставлено."
            )

@router.message(BookSantaStates.waiting_for_review)
async def receive_review(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Пожалуйста, отправь рецензию текстом.")
        return

    assignment = await get_assignment_by_receiver(message.from_user.id)

    if not assignment:
        await state.clear()
        await message.answer("Не найдена книга для рецензии.")
        return

    review_text = message.text.strip()

    # Рецензия сначала сохраняется в базу
    await save_review(message.from_user.id, review_text)
    await state.clear()

    receiver_name = await get_user_display_name(message.from_user.id)
    giver_id = assignment["giver_id"]
    book_title = assignment["book_title"] or "книга"

    text = (
        f"✍️ Рецензия от {receiver_name} на книгу «{book_title}»:\n\n"
        f"{review_text}"
    )

    # ВОТ ЗДЕСЬ мы отправляем рецензию дарителю
    # и одновременно проверяем, не заблокировал ли он бота
    sent = await safe_send_long(
        message.bot,
        giver_id,
        text,
        reply_markup=rating_keyboard()
    )

    if not sent:
        giver_name = await get_user_display_name(giver_id)

        await notify_admin(
            message.bot,
            f"⚠️ Рецензия написана, но {giver_name} (ID {giver_id}) её не получил.\n"
            "Скорее всего, он заблокировал бота.\n"
            "Рецензия сохранена в базе и будет видна через /my_reviews, когда он вернётся."
        )

        await message.answer(
            "Рецензия сохранена, но бот не смог доставить её дарителю.\n"
            "Администратор уведомлён."
        )
    else:
        await message.answer(
            "Рецензия отправлена!\n"
            "Её увидит только твой книжный санта.",
            reply_markup=simple_status_keyboard()
        )

    # Рассылаем уведомление о новой рецензии всем участникам,
    # кроме автора рецензии и получателя книги (он уже получил рецензию).
    await broadcast_new_review(
        message.bot,
        giver_id,
        book_title,
        exclude_ids={assignment["receiver_id"], giver_id},
    )


@router.callback_query(F.data.startswith("rate_review:"))
async def cb_rate_review(callback: CallbackQuery):
    try:
        rating = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректная оценка.")
        return

    if rating not in (1, 2, 3, 4, 5):
        await callback.answer("Некорректная оценка.")
        return

    assignment = await get_assignment_by_giver(callback.from_user.id)

    if not assignment or not assignment["review_text"]:
        await callback.answer("Рецензии пока нет.")
        return

    if assignment["rating_locked"]:
        await callback.answer("Оценка уже зафиксирована.")
        return

    await save_review_rating(callback.from_user.id, rating)

    await callback.answer(f"⭐ Твоя оценка: {rating} из 5")

    try:
        await callback.message.edit_reply_markup(reply_markup=after_rating_keyboard())
    except Exception:
        pass


@router.callback_query(F.data == "review_change")
async def cb_review_change(callback: CallbackQuery):
    assignment = await get_assignment_by_giver(callback.from_user.id)

    if not assignment or not assignment["review_text"]:
        await callback.answer("Рецензии нет.")
        return

    if assignment["rating_locked"]:
        await callback.answer("Оценка уже зафиксирована.")
        return

    current = assignment["review_rating"]
    if current:
        await callback.answer(f"Текущая оценка: {current} ⭐")
    else:
        await callback.answer("Выбери оценку")

    try:
        await callback.message.edit_reply_markup(reply_markup=rating_keyboard())
    except Exception:
        pass


@router.callback_query(F.data == "review_comment")
async def cb_review_comment(callback: CallbackQuery, state: FSMContext):
    assignment = await get_assignment_by_giver(callback.from_user.id)

    if not assignment or not assignment["review_text"]:
        await callback.answer("Рецензии нет.")
        return

    if not assignment["review_rating"]:
        await callback.answer("Сначала поставь оценку звёздами.")
        return

    if assignment["rating_locked"]:
        await callback.answer("Оценка уже зафиксирована.")
        return

    await lock_review_rating(callback.from_user.id)
    await state.set_state(BookSantaStates.waiting_for_comment)

    await callback.answer("Оценка зафиксирована. Напиши комментарий.")

    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass

    await callback.message.answer(
        f"Ты поставил(а) оценку: {assignment['review_rating']} ⭐ из 5.\n\n"
        "Теперь напиши комментарий к рецензии одним сообщением."
    )


@router.message(BookSantaStates.waiting_for_comment)
async def receive_comment(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Пожалуйста, отправь комментарий текстом.")
        return

    assignment = await get_assignment_by_giver(message.from_user.id)

    if not assignment:
        await state.clear()
        await message.answer("Не найдено назначение.")
        return

    comment = message.text.strip()
    await save_review_comment(message.from_user.id, comment)
    await state.clear()

    rating = assignment["review_rating"]
    receiver_id = assignment["receiver_id"]
    receiver_name = await get_user_display_name(receiver_id)
    giver_name = await get_user_display_name(message.from_user.id)
    book_title = assignment["book_title"] or "книга"

    # Уведомляем автора рецензии
    await safe_send(
        message.bot,
        receiver_id,
        f"⭐ Твою рецензию на книгу «{book_title}» оценили на {rating} из 5.\n\n"
        f"💬 Комментарий от книжного санты:\n{comment}",
        reply_markup=simple_status_keyboard()
    )

    # Уведомляем админа
    await notify_admin(
        message.bot,
        f"📊 Рецензия получила оценку {rating}/5 и комментарий.\n"
        f"Автор рецензии: {receiver_name} (ID {receiver_id})\n"
        f"Оценил: {giver_name} (ID {message.from_user.id})"
    )

    await message.answer(
        "Готово! Оценка и комментарий сохранены.\n"
        "Автор рецензии получил уведомление.",
        reply_markup=simple_status_keyboard()
    )


@router.callback_query(F.data.startswith("read_review:"))
async def cb_read_review(callback: CallbackQuery):
    try:
        giver_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Ошибка.")
        return

    assignment = await get_assignment_by_giver(giver_id)

    if not assignment or not assignment["review_text"]:
        await callback.answer("Рецензия недоступна.")
        return

    await callback.answer("Открываю рецензию...")

    book_title = assignment["book_title"] or "книга"
    text = f"📖 Книга: {book_title}\n\n{assignment['review_text']}"

    await send_long_message(
        callback.bot,
        get_callback_chat_id(callback),
        text,
    )


@router.message(Command("rules"))
async def cmd_rules(message: Message):
    await action_rules(message.bot, message.chat.id)

@router.message(Command("status"))
async def cmd_status(message: Message):
    await add_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )

    await action_status(
        message.bot,
        message.chat.id,
        message.from_user.id
    )

@router.message(Command("my_receiver"))
async def cmd_my_receiver(message: Message):
    await add_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )

    await action_my_receiver(
        message.bot,
        message.chat.id,
        message.from_user.id
    )

@router.message(Command("set_book"))
async def cmd_set_book(message: Message, state: FSMContext):
    await action_set_book(
        message.bot,
        message.chat.id,
        message.from_user.id,
        state
    )

@router.message(Command("change_book"))
async def cmd_change_book(message: Message, state: FSMContext):
    await action_change_book(
        message.bot,
        message.chat.id,
        message.from_user.id,
        state
    )

@router.message(Command("already_read"))
async def cmd_already_read(message: Message):
    await action_already_read(
        message.bot,
        message.chat.id,
        message.from_user.id
    )


@router.message(Command("write_review"))
async def cmd_write_review(message: Message, state: FSMContext):
    await action_write_review(
        message.bot,
        message.chat.id,
        message.from_user.id,
        state
    )

@router.message(Command("my_reviews"))
async def cmd_my_reviews(message: Message):
    await add_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )

    await action_my_reviews(
        message.bot,
        message.chat.id,
        message.from_user.id
    )


@router.message(Command("all_reviews"))
async def cmd_all_reviews(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer(
            "Использование:\n/all_reviews <season_id>\n\n"
            "Список сезонов: /season_list"
        )
        return

    await action_all_reviews(
        message.bot,
        message.chat.id,
        int(parts[1]),
    )

# =========================
# АДМИН-КОМАНДЫ
# =========================
async def run_draw(bot: Bot, admin_chat_id: int, force: bool = False):
    season_status = await get_season_status()

    # Проверки для обычного розыгрыша
    if not force:
        if season_status not in ("registration", "closed"):
            await bot.send_message(
                admin_chat_id,
                "Сейчас нельзя проводить обычный розыгрыш.\n"
                f"Текущий статус сезона: {season_status_name(season_status)}\n\n"
                "Если хочешь пересоздать сезон, используй /new_season.\n"
                "Если хочешь принудительно пересобрать розыгрыш, используй /force_draw."
            )
            return

        if await has_progress():
            await bot.send_message(
                admin_chat_id,
                "В текущем розыгрыше уже есть выбранные книги или рецензии.\n"
                "Обычный /draw отключен, чтобы не потерять данные.\n\n"
                "Используй /force_draw, если действительно хочешь всё пересоздать."
            )
            return

    # Проверки для принудительного розыгрыша
    else:
        if season_status == "finished":
            await bot.send_message(
                admin_chat_id,
                "Сезон завершен.\n"
                "Для нового сезона используй /new_season."
            )
            return

    participant_ids = await get_current_participant_ids()

    if len(participant_ids) < 2:
        await bot.send_message(
            admin_chat_id,
            "Для розыгрыша нужно минимум 2 участника текущего сезона.\n"
            "Проверь /participants."
        )
        return

    # Если розыгрыш принудительный, сначала архивируем старые данные
    if force:
        await archive_current_assignments(
            f"{await get_season_name()} — принудительный розыгрыш"
        )

    # Перемешиваем участников и создаём пары
    random.shuffle(participant_ids)

    pairs = [
        (participant_ids[i], participant_ids[(i + 1) % len(participant_ids)])
        for i in range(len(participant_ids))
    ]

    # Сохраняем новые пары
    await save_assignments(pairs)

    # Сезон становится активным
    await set_season_status("active")

    # Список участников, которым не удалось отправить сообщение
    failed = []

    # Рассылаем уведомления участникам
    for giver_id, receiver_id in pairs:
        receiver_name = await get_user_display_name(receiver_id)

        sent = await safe_send(
            bot,
            giver_id,
            f"🎲 Розыгрыш проведен! Ты загадал(а) участника {receiver_name}.\n\n"
            "⚠️ Пожалуйста, не блокируй бота до конца сезона.\n"
            "Иначе твой участник не получит книгу, а ты не получишь рецензию.",
            reply_markup=draw_notification_keyboard()
        )

        if not sent:
            failed.append(giver_id)

        await asyncio.sleep(0.05)

    # Сообщаем админу, что розыгрыш проведен
    await bot.send_message(
        admin_chat_id,
        f"Розыгрыш проведен для {len(participant_ids)} участников текущего сезона."
    )

    # Если кому-то не удалось отправить уведомление, сообщаем админу отдельно
    if failed:
        failed_lines = []

        for user_id in failed:
            user_name = await get_user_display_name(user_id)
            failed_lines.append(f"• {user_name} (ID {user_id})")

        await bot.send_message(
            admin_chat_id,
            "⚠️ Не удалось отправить уведомление этим участникам:\n"
            + "\n".join(failed_lines)
            + "\n\nСкорее всего, они заблокировали бота.\n"
            "Проверь их через /participants или /check_delivery."
        )

async def remind_books(bot: Bot, admin_chat_id: int, season_id: int):
    """
    Отправляет напоминание участникам сезона,
    которые ещё не выбрали книгу.
    """

    rows = await fetch_all(
        """
        SELECT
            a.giver_id,
            a.receiver_id,
            u.username,
            u.first_name
        FROM assignments a
        JOIN users u ON u.user_id = a.giver_id
        WHERE
            a.season_id = ?
            AND (a.book_title IS NULL OR a.book_title = '')
            AND COALESCE(a.cancelled, 0) = 0
        """,
        (season_id,),
    )

    if not rows:
        await bot.send_message(
            admin_chat_id,
            "Все участники сезона уже выбрали книги. 🎉"
        )
        return 0, []

    ok = 0
    failed = []

    for row in rows:
        giver_id = row["giver_id"]
        receiver_name = await get_user_display_name(row["receiver_id"])

        sent = await safe_send(
            bot,
            giver_id,
            "📚 Напоминание от книжного Тайного Санты!\n\n"
            f"Ты ещё не выбрал(а) книгу для участника {receiver_name}.\n\n"
            "Пожалуйста, сделай это как можно скорее.\n"
            "Используй /set_book или нажми кнопку ниже.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="🎁 Выбрать книгу", callback_data="set_book")]
                ]
            )
        )

        if sent:
            ok += 1
        else:
            failed.append(giver_id)

        await asyncio.sleep(0.05)

    return ok, failed

async def run_new_season(bot: Bot, admin_chat_id: int, new_name: str = DEFAULT_SEASON_NAME):
    old_name = await get_season_name()
    await archive_current_assignments(old_name)

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("DELETE FROM assignments")
        await db.execute("UPDATE users SET in_current_season = 0")
        await db.commit()

    await set_season_status("registration")
    await set_season_name(new_name or DEFAULT_SEASON_NAME)

    await bot.send_message(
        admin_chat_id,
        f"Новый сезон «{new_name or DEFAULT_SEASON_NAME}» открыт.\n\n"
        "Старые пары, книги и рецензии сохранены в архиве.\n"
        "Все пользователи переведены в статус ожидания.\n"
        "Теперь они должны нажать /start или любую кнопку, чтобы зарегистрироваться в новом сезоне.\n\n"
        "Просмотр рецензий:\n"
        "/my_reviews — для участника\n"
        "/all_reviews — для админа"
    )

async def drop_and_redirect_user(
    bot: Bot,
    user_id: int,
    season_id: int,
    target_id: int | None = None
) -> str:
    """
    Выводит участника из сезона и, если возможно,
    переназначает его входящую книгу другому участнику.
    """

    user = await get_user_by_id(user_id)

    if not user:
        return "Пользователь не найден. Сначала он должен написать /start боту."

    season = await get_season(season_id)

    if not season:
        return "Сезон не найден."

    incoming = await get_assignment_by_receiver(user_id, season_id)
    outgoing = await get_assignment_by_giver(user_id, season_id)

    dropped_name = await get_user_display_name(user_id)

    # Убираем из состава сезона в любом случае.
    await execute(
        "DELETE FROM season_participants WHERE season_id = ? AND user_id = ?",
        (season_id, user_id),
    )

    # Если пар вообще нет, просто выводим из сезона
    if not incoming and not outgoing:
        return (
            f"Пользователь {dropped_name} (ID {user_id}) выведен из сезона.\n"
            "Пар у него не было."
        )

    # Если входящей книги нет, значит переназначать нечего
    if not incoming:
        if outgoing:
            receiver_id = outgoing["receiver_id"]
            receiver_name = await get_user_display_name(receiver_id)

            await execute(
                "DELETE FROM assignments WHERE giver_id = ? AND season_id = ?",
                (user_id, season_id),
            )

            await safe_send(
                bot,
                receiver_id,
                f"⚠️ Твой тайный книжный санта {dropped_name} выбыл из сезона.\n"
                "Администратор подберёт тебе книгу вручную."
            )

            return (
                f"Пользователь {dropped_name} (ID {user_id}) выведен из сезона.\n"
                f"Входящей книги у него не было.\n"
                f"Участник {receiver_name} (ID {receiver_id}) остался без книги.\n"
                "Назначь ему книгу вручную через /assign_pair GIVER_ID RECEIVER_ID."
            )

        return (
            f"Пользователь {dropped_name} (ID {user_id}) выведен из сезона.\n"
            "Пары не найдены."
        )

    # Если входящая книга есть, но неизвестно, кому её передавать
    if target_id is None:
        if outgoing:
            target_id = outgoing["receiver_id"]
        else:
            return (
                f"У пользователя {dropped_name} (ID {user_id}) есть входящая книга, "
                "но нет его получателя.\n\n"
                "Укажи, кому переназначить книгу:\n"
                f"/drop_user {user_id} TARGET_ID"
            )

    if target_id == user_id:
        return "Нельзя переназначить книгу самому себе."

    target_user = await get_user_by_id(target_id)

    if not target_user:
        return "Целевой участник не найден. Сначала он должен написать /start боту."

    if not await is_participant(season_id, target_id):
        return (
            "Целевой участник не находится в этом сезоне.\n"
            f"Сначала добавь его: /add_to_season {season_id} {target_id}"
        )

    incoming_giver_id = incoming["giver_id"]

    if target_id == incoming_giver_id:
        giver_name = await get_user_display_name(incoming_giver_id)

        return (
            "Нельзя переназначить книгу её же дарителю — получится сам себе.\n"
            f"Даритель книги: {giver_name} (ID {incoming_giver_id}).\n\n"
            "Выбери другого участника:\n"
            f"/drop_user {user_id} OTHER_ID"
        )

    # Проверяем, нет ли у целевого участника уже другой входящей книги
    target_incoming = await get_assignment_by_receiver(target_id, season_id)

    if target_incoming and target_incoming["giver_id"] != user_id:
        other_giver_name = await get_user_display_name(target_incoming["giver_id"])

        return (
            "У целевого участника уже есть другая входящая книга.\n"
            f"Её даритель: {other_giver_name} (ID {target_incoming['giver_id']}).\n\n"
            "Автоматическое переназначение отменено, чтобы не сломать другую пару.\n"
            "Выбери другого участника или сначала разберись с этой парой вручную."
        )

    target_name = await get_user_display_name(target_id)
    giver_name = await get_user_display_name(incoming_giver_id)

    # Основная операция:
    # 1. Удаляем исходящую пару выбывшего: X -> Y
    # 2. Удаляем входящую пару цели, если это была пара от X
    # 3. Переназначаем входящую книгу: A -> X превращается в A -> Y
    # 4. Сбрасываем старую рецензию
    # 5. Выводим X из сезона
    async with aiosqlite.connect(DB_FILE) as db:
        if outgoing:
            await db.execute(
                "DELETE FROM assignments WHERE giver_id = ? AND season_id = ?",
                (user_id, season_id),
            )

        await db.execute(
            "DELETE FROM assignments WHERE receiver_id = ? AND giver_id = ? AND season_id = ?",
            (target_id, user_id, season_id),
        )

        await db.execute(
            """
            UPDATE assignments
            SET receiver_id = ?, review_text = NULL,
                review_rating = NULL, review_comment = NULL, rating_locked = 0
            WHERE receiver_id = ? AND season_id = ?
            """,
            (target_id, user_id, season_id),
        )

        await db.commit()

    # Пытаемся отправить файл или текст книги новому получателю
    book_title = incoming["book_title"] or ""
    book_file_id = None
    book_file_type = None

    try:
        if "book_file_id" in incoming.keys():
            book_file_id = incoming["book_file_id"]

        if "book_file_type" in incoming.keys():
            book_file_type = incoming["book_file_type"]
    except Exception:
        pass

    # Уведомляем дарителя книги, что его книга переназначена
    if incoming_giver_id != target_id:
        await safe_send(
            bot,
            incoming_giver_id,
            f"ℹ️ Участник {dropped_name} выбыл из сезона.\n"
            f"Твоя книга теперь назначена участнику {target_name}."
        )

    # Уведомляем нового получателя
    if book_title:
        sent = await send_book_to_receiver(
            bot,
            target_id,
            book_title,
            book_file_id,
            book_file_type,
            is_update=False
        )

        if not sent:
            await notify_admin(
                bot,
                f"⚠️ Не удалось отправить переназначенную книгу участнику "
                f"{target_name} (ID {target_id})."
            )
    else:
        await safe_send(
            bot,
            target_id,
            f"ℹ️ Участник {dropped_name} выбыл из сезона.\n"
            f"Теперь книгу тебе назначит {giver_name}."
        )

    # Уведомляем самого выбывшего участника
    await safe_send(
        bot,
        user_id,
        "Ты выведен(а) из текущего сезона книжного Тайного Санты по решению администратора."
    )

    result = (
        f"Готово.\n\n"
        f"Участник {dropped_name} (ID {user_id}) выведен из сезона.\n"
        f"Книга от {giver_name} (ID {incoming_giver_id}) "
        f"переназначена участнику {target_name} (ID {target_id})."
    )

    # Если выбывший должен был дать книгу другому человеку,
    # а переназначили не ему, предупреждаем админа
    if outgoing and outgoing["receiver_id"] != target_id:
        old_receiver_name = await get_user_display_name(outgoing["receiver_id"])

        result += (
            f"\n\n⚠️ Участник {old_receiver_name} "
            f"(ID {outgoing['receiver_id']}) остался без книги от выбывшего участника."
        )

    return result

async def run_draw_for_season(bot: Bot, admin_chat_id: int, season_id: int, force: bool = False):
    season = await get_season(season_id)

    if not season:
        await bot.send_message(admin_chat_id, "Сезон не найден.")
        return

    if season["status"] != "closed":
        await bot.send_message(
            admin_chat_id,
            f"Розыгрыш сезона «{season['name']}» возможен только после закрытия регистрации.\n"
            f"Текущий статус: {season_status_name(season['status'])}",
        )
        return

    participants = await get_season_participants(season_id)

    if len(participants) < 2:
        await bot.send_message(
            admin_chat_id,
            f"Для розыгрыша сезона «{season['name']}» нужно минимум 2 участника.",
        )
        return

    random.shuffle(participants)

    pairs = [
        (participants[i], participants[(i + 1) % len(participants)])
        for i in range(len(participants))
    ]

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("DELETE FROM assignments WHERE season_id = ?", (season_id,))
        await db.executemany(
            "INSERT INTO assignments (season_id, giver_id, receiver_id) VALUES (?, ?, ?)",
            [(season_id, g, r) for g, r in pairs],
        )
        await db.commit()

    await set_season_status_by_id(season_id, "active")

    failed = []

    for giver_id, receiver_id in pairs:
        receiver_name = await get_user_display_name(receiver_id)
        sent = await safe_send(
            bot,
            giver_id,
            f"🎲 Розыгрыш сезона «{season['name']}» проведён!\n"
            f"Ты загадал(а) участника {receiver_name}.\n\n"
            "⚠️ Пожалуйста, не блокируй бота до конца сезона.",
            reply_markup=draw_notification_keyboard(),
        )
        if not sent:
            failed.append(giver_id)
        await asyncio.sleep(0.05)

    await bot.send_message(
        admin_chat_id,
        f"Розыгрыш сезона «{season['name']}» проведён для {len(participants)} участников.",
    )

    if failed:
        await bot.send_message(
            admin_chat_id,
            "⚠️ Не удалось отправить уведомления: "
            + ", ".join(str(uid) for uid in failed),
        )


@router.message(Command("draw"))
async def cmd_draw(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer(
            "Использование:\n/draw <season_id>\n\n"
            "Список сезонов: /season_list"
        )
        return

    await run_draw_for_season(message.bot, message.chat.id, int(parts[1]), force=False)

@router.message(Command("season_status"))
async def cmd_season_status(message: Message):
    seasons = await get_seasons()

    if not seasons:
        await message.answer("Сезонов пока нет.")
        return

    lines = ["Сезоны:"]

    for s in seasons:
        lines.append(f"«{s['name']}» — {season_status_name(s['status'])}")

    await send_long_message(message.bot, message.chat.id, "\n".join(lines))


@router.message(Command("season_list"))
async def cmd_season_list(message: Message):
    if not is_admin(message):
        return

    seasons = await get_seasons()

    if not seasons:
        await message.answer("Сезонов пока нет.")
        return

    recent = seasons[-5:]

    lines = ["Сезоны (последние 5, id — название — статус):"]

    for s in recent:
        lines.append(f"• id {s['id']} — «{s['name']}» — {season_status_name(s['status'])}")

    await send_long_message(message.bot, message.chat.id, "\n".join(lines))

@router.message(Command("season_name"))
async def cmd_season_name(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer(
            "Использование:\n"
            "/season_name Название сезона\n\n"
            "Название не может быть пустым."
        )
        return

    name = parts[1].strip()[:200]
    await set_season_name(name)
    await message.answer(f"Название сезона изменено на: «{name}»")

    await broadcast_season_rename(
        message.bot, name, exclude_ids={message.from_user.id}
    )

@router.message(Command("season_open"))
async def cmd_season_open(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Использование:\n/season_open <season_id>")
        return

    season_id = int(parts[1])
    season = await get_season(season_id)

    if not season:
        await message.answer("Сезон не найден.")
        return

    await set_season_status_by_id(season_id, "registration")
    await message.answer(f"Регистрация сезона «{season['name']}» открыта.")

    sent, failed = await broadcast_season_invite(message.bot, season_id)

    await message.answer(
        f"Приглашение отправлено свободным участникам: {sent}."
    )

@router.message(Command("season_close"))
async def cmd_season_close(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Использование:\n/season_close <season_id>")
        return

    season_id = int(parts[1])
    season = await get_season(season_id)

    if not season:
        await message.answer("Сезон не найден.")
        return

    await set_season_status_by_id(season_id, "closed")
    await message.answer(
        f"Регистрация сезона «{season['name']}» закрыта.\n"
        f"Теперь можно провести розыгрыш: /draw {season_id}"
    )

@router.message(Command("season_finish"))
async def cmd_season_finish(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Использование:\n/season_finish <season_id>")
        return

    season_id = int(parts[1])
    season = await get_season(season_id)

    if not season:
        await message.answer("Сезон не найден.")
        return

    await set_season_status_by_id(season_id, "finished")
    await message.answer(f"Сезон «{season['name']}» завершён.")

@router.message(Command("season_new"))
async def cmd_season_new(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Использование:\n/season_new Название сезона")
        return

    name = parts[1].strip()[:200]
    season_id = await create_season(name)

    await message.answer(
        f"Сезон «{name}» создан (id {season_id}) и открыт для регистрации."
    )

    sent, failed = await broadcast_season_invite(message.bot, season_id)

    await message.answer(
        f"Приглашение отправлено свободным участникам: {sent}."
    )

@router.message(Command("force_draw"))
async def cmd_force_draw(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Использование:\n/force_draw <season_id>")
        return

    await run_draw_for_season(message.bot, message.chat.id, int(parts[1]), force=True)

@router.message(Command("add_to_season"))
async def cmd_add_to_season(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()

    if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await message.answer("Использование:\n/add_to_season <season_id> USER_ID")
        return

    season_id = int(parts[1])
    user_id = int(parts[2])

    season = await get_season(season_id)
    if not season:
        await message.answer("Сезон не найден.")
        return

    user = await get_user_by_id(user_id)
    if not user:
        await message.answer("Пользователь не найден. Сначала он должен написать /start боту.")
        return

    await add_participant(season_id, user_id)
    await message.answer(f"Пользователь {user_id} добавлен в сезон «{season['name']}».")

@router.message(Command("remove_from_season"))
async def cmd_remove_from_season(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()

    if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await message.answer("Использование:\n/remove_from_season <season_id> USER_ID")
        return

    season_id = int(parts[1])
    user_id = int(parts[2])

    season = await get_season(season_id)
    if not season:
        await message.answer("Сезон не найден.")
        return

    await execute(
        "DELETE FROM season_participants WHERE season_id = ? AND user_id = ?",
        (season_id, user_id),
    )
    await message.answer(f"Пользователь {user_id} убран из сезона «{season['name']}».")

@router.message(Command("reset"))
async def cmd_reset(message: Message):
    if not is_admin(message):
        return

    await message.answer(
        "Команда /reset устарела.\n\n"
        "Используй:\n"
        "/new_season — начать новый сезон\n"
        "/force_draw — принудительно пересоздать текущий розыгрыш"
    )

@router.message(Command("participants"))
async def cmd_participants(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer(
            "Использование:\n/participants <season_id>\n\n"
            "Список сезонов: /season_list"
        )
        return

    season_id = int(parts[1])
    season = await get_season(season_id)

    if not season:
        await message.answer("Сезон не найден.")
        return

    participant_ids = await get_season_participants(season_id)
    assignments = await fetch_all(
        "SELECT * FROM assignments WHERE season_id = ?",
        (season_id,),
    )
    a_by_giver = {a["giver_id"]: a for a in assignments}
    a_by_receiver = {a["receiver_id"]: a for a in assignments}

    lines = [
        f"Сезон «{season['name']}» (id {season_id}) — {season_status_name(season['status'])}",
        f"Участников: {len(participant_ids)}",
        "",
    ]

    for i, uid in enumerate(participant_ids, 1):
        user = await get_user_by_id(uid)

        if user and user["username"]:
            name = f"@{user['username']}"
        elif user and user["first_name"]:
            name = user["first_name"]
        else:
            name = f"ID {uid}"

        status = []

        if user and user["blocked"]:
            status.append("🚫 не получает сообщения")

        a_g = a_by_giver.get(uid)
        a_r = a_by_receiver.get(uid)

        if a_g and a_g["book_title"]:
            status.append("✅ книга выбрана")
        elif a_g:
            status.append("⏳ книга не выбрана")

        if a_r and a_r["review_text"]:
            status.append("рецензия готова")
        elif a_r:
            status.append("⏳ рецензии нет")

        if not a_g and not a_r:
            status.append("без пары")

        lines.append(f"{i}. {name} (ID {uid}) — {', '.join(status)}")

    await send_long_message(message.bot, message.chat.id, "\n".join(lines))

def get_callback_chat_id(callback: CallbackQuery) -> int:
    if callback.message:
        return callback.message.chat.id
    return callback.from_user.id

@router.callback_query(F.data == "rules")
async def cb_rules(callback: CallbackQuery):
    await callback.answer("Правила отправлены")
    await action_rules(callback.bot, get_callback_chat_id(callback))


@router.callback_query(F.data == "status")
async def cb_status(callback: CallbackQuery):
    await callback.answer("Обновляю статус")

    await add_user(
        callback.from_user.id,
        callback.from_user.username,
        callback.from_user.first_name,
    )

    await action_status(
        callback.bot,
        get_callback_chat_id(callback),
        callback.from_user.id
    )


@router.callback_query(F.data == "my_receiver")
async def cb_my_receiver(callback: CallbackQuery):
    await callback.answer()

    await add_user(
        callback.from_user.id,
        callback.from_user.username,
        callback.from_user.first_name,
    )

    await action_my_receiver(
        callback.bot,
        get_callback_chat_id(callback),
        callback.from_user.id
    )


@router.callback_query(F.data == "set_book")
async def cb_set_book(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    await action_set_book(
        callback.bot,
        get_callback_chat_id(callback),
        callback.from_user.id,
        state
    )


@router.callback_query(F.data == "change_book")
async def cb_change_book(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    await action_change_book(
        callback.bot,
        get_callback_chat_id(callback),
        callback.from_user.id,
        state
    )


@router.callback_query(F.data == "already_read")
async def cb_already_read(callback: CallbackQuery):
    await callback.answer()

    await action_already_read(
        callback.bot,
        get_callback_chat_id(callback),
        callback.from_user.id
    )


@router.callback_query(F.data == "write_review")
async def cb_write_review(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    await action_write_review(
        callback.bot,
        get_callback_chat_id(callback),
        callback.from_user.id,
        state
    )

@router.callback_query(F.data == "my_reviews")
async def cb_my_reviews(callback: CallbackQuery):
    await callback.answer()

    await add_user(
        callback.from_user.id,
        callback.from_user.username,
        callback.from_user.first_name,
    )

    await action_my_reviews(
        callback.bot,
        get_callback_chat_id(callback),
        callback.from_user.id
    )

@router.message(Command("check_delivery"))
async def cmd_check_delivery(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer(
            "Использование:\n/check_delivery <season_id>\n\n"
            "Список сезонов: /season_list"
        )
        return

    season_id = int(parts[1])
    season = await get_season(season_id)
    if not season:
        await message.answer("Сезон не найден.")
        return

    ids = await get_season_participants(season_id)

    if not ids:
        await message.answer("Нет участников в сезоне.")
        return

    await message.answer(f"Проверяю связь с {len(ids)} участниками...")

    ok = []
    failed = []

    for uid in ids:
        sent = await safe_send(
            message.bot,
            uid,
            "📡 Проверка связи от бота.\n\n"
            "Если ты это видишь — всё в порядке, бот может тебе писать.\n"
            "Пожалуйста, не блокируй бота до конца сезона: иначе твой участник "
            "не получит книгу, а твой автор не получит рецензию.",
        )

        if sent:
            ok.append(uid)
        else:
            failed.append(uid)

        await asyncio.sleep(0.05)

    text = (
        f"Проверка завершена.\n"
        f"✅ Доставлено: {len(ok)}\n"
        f"🚫 Недоставлено: {len(failed)}"
    )

    if failed:
        lines = []
        for uid in failed:
            name = await get_user_display_name(uid)
            lines.append(f"• {name} (ID {uid})")

        text += (
            "\n\nНедоступные участники:\n"
            + "\n".join(lines)
            + "\n\nОни помечены как недоступные.\n"
            "Варианты: попросить разблокировать бота, "
            "или /cancel_pair ID, или /assign_pair GIVER_ID RECEIVER_ID."
        )

    await send_long_message(message.bot, message.chat.id, text)

@router.message(Command("cancel_pair"))
async def cmd_cancel_pair(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()

    if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await message.answer(
            "Использование:\n"
            "/cancel_pair <season_id> GIVER_ID\n"
            "GIVER_ID — тот, кто должен был выбирать книгу."
        )
        return

    season_id = int(parts[1])
    giver_id = int(parts[2])

    assignment = await get_assignment_by_giver(giver_id, season_id)

    if not assignment:
        await message.answer("Пара не найдена в этом сезоне.")
        return

    await execute(
        "UPDATE assignments SET cancelled = 1 WHERE giver_id = ? AND season_id = ?",
        (giver_id, season_id),
    )

    receiver_id = assignment["receiver_id"]
    giver_name = await get_user_display_name(giver_id)

    await safe_send(
        message.bot,
        receiver_id,
        f"⚠️ Твой тайный книжный санта {giver_name} отключился от сезона.\n\n"
        "Книгу он не выбрал. Напиши администратору — он подберёт тебе книгу сам.",
    )

    await message.answer(
        "Пара помечена как отменённая, получатель уведомлён.\n"
        "Не забудь подобрать ему книгу через /assign_pair или вручную."
    )

@router.message(Command("assign_pair"))
async def cmd_assign_pair(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()

    if len(parts) < 4 or not parts[1].isdigit() or not parts[2].isdigit() or not parts[3].isdigit():
        await message.answer("Использование:\n/assign_pair <season_id> GIVER_ID RECEIVER_ID")
        return

    season_id = int(parts[1])
    giver_id = int(parts[2])
    receiver_id = int(parts[3])

    if giver_id == receiver_id:
        await message.answer("Нельзя назначить участника самому себе.")
        return

    displaced = await fetch_one(
        "SELECT giver_id FROM assignments WHERE receiver_id = ? AND season_id = ?",
        (receiver_id, season_id),
    )

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("DELETE FROM assignments WHERE receiver_id = ? AND season_id = ?", (receiver_id, season_id))
        await db.execute("DELETE FROM assignments WHERE giver_id = ? AND season_id = ?", (giver_id, season_id))
        await db.execute(
            "INSERT INTO assignments (season_id, giver_id, receiver_id) VALUES (?, ?, ?)",
            (season_id, giver_id, receiver_id),
        )
        await db.commit()

    notes = []

    if displaced:
        old_giver = displaced["giver_id"]
        notes.append(
            f"⚠️ Участник {await get_user_display_name(old_giver)} "
            f"(ID {old_giver}) потерял пару — его нужно кому-то назначить."
        )

    receiver_name = await get_user_display_name(receiver_id)

    await safe_send(
        message.bot,
        giver_id,
        f"🎲 Админ обновил розыгрыш. Ты загадал(а) участника {receiver_name}.",
        reply_markup=draw_notification_keyboard(),
    )

    await message.answer(
        f"Пара назначена: {giver_id} → {receiver_id}.\n"
        + ("\n".join(notes) if notes else "")
    )

@router.message(Command("resend_books"))
async def cmd_resend_books(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer(
            "Использование:\n/resend_books <season_id>\n\n"
            "Список сезонов: /season_list"
        )
        return

    season_id = int(parts[1])
    season = await get_season(season_id)
    if not season:
        await message.answer("Сезон не найден.")
        return

    rows = await fetch_all(
        """
        SELECT * FROM assignments
        WHERE season_id = ?
          AND book_title IS NOT NULL
          AND book_title != ''
          AND COALESCE(cancelled, 0) = 0
        """,
        (season_id,),
    )

    if not rows:
        await message.answer("Пока нет выбранных книг.")
        return

    ok = 0
    failed = []

    for row in rows:
        sent = await safe_send(
            message.bot,
            row["receiver_id"],
            "📚 Напоминание: вот твоя книга на этот сезон:\n\n"
            f"{row['book_title']}\n\n"
            "Когда прочитаешь — напиши рецензию: /write_review",
            reply_markup=received_book_keyboard(),
        )

        if sent:
            ok += 1
        else:
            failed.append(row["receiver_id"])

    text = f"Отправлено: {ok}\nНе доставлено: {len(failed)}"

    if failed:
        names = [await get_user_display_name(uid) for uid in failed]
        text += "\n\nНе получили:\n" + "\n".join(f"• {n}" for n in names)

    await message.answer(text)

@router.message(Command("remind_reviews"))
async def cmd_remind_reviews(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer(
            "Использование:\n/remind_reviews <season_id>\n\n"
            "Список сезонов: /season_list"
        )
        return

    season_id = int(parts[1])
    season = await get_season(season_id)
    if not season:
        await message.answer("Сезон не найден.")
        return

    rows = await fetch_all(
        """
        SELECT * FROM assignments
        WHERE season_id = ?
          AND book_title IS NOT NULL
          AND book_title != ''
          AND (review_text IS NULL OR review_text = '')
          AND COALESCE(cancelled, 0) = 0
        """,
        (season_id,),
    )

    if not rows:
        await message.answer("Все, у кого есть книга, уже написали рецензии. 🎉")
        return

    ok = 0
    failed = []

    for row in rows:
        sent = await safe_send(
            message.bot,
            row["receiver_id"],
            "✍️ Напоминание: ты ещё не написал(а) рецензию на книгу:\n\n"
            f"{row['book_title']}\n\n"
            "Это очень важно для твоего книжного санты: /write_review",
            reply_markup=received_book_keyboard(),
        )

        if sent:
            ok += 1
        else:
            failed.append(row["receiver_id"])

    text = f"Напомнил: {ok}\nНе доставлено: {len(failed)}"

    if failed:
        names = [await get_user_display_name(uid) for uid in failed]
        text += (
            "\n\nЭти участники не получают сообщения — скорее всего, заблокировали бота:\n"
            + "\n".join(f"• {n}" for n in names)
        )

    await message.answer(text)

@router.message(Command("remind_books"))
async def cmd_remind_books(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer(
            "Использование:\n/remind_books <season_id>\n\n"
            "Список сезонов: /season_list"
        )
        return

    season_id = int(parts[1])
    season = await get_season(season_id)
    if not season:
        await message.answer("Сезон не найден.")
        return

    await message.answer("Отправляю напоминания о выборе книги...")

    ok, failed = await remind_books(message.bot, message.chat.id, season_id)

    text = f"Напомнил: {ok}\nНе доставлено: {len(failed)}"

    if failed:
        names = [await get_user_display_name(uid) for uid in failed]
        text += (
            "\n\nЭти участники не получают сообщения — "
            "скорее всего, заблокировали бота:\n"
            + "\n".join(f"• {n}" for n in names)
        )

    await message.answer(text)

@router.message(Command("drop_user"))
async def cmd_drop_user(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split()

    if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await message.answer(
            "Использование:\n"
            "/drop_user <season_id> USER_ID\n"
            "/drop_user <season_id> USER_ID TARGET_ID\n\n"
            "USER_ID — участник, которого нужно вывести из сезона.\n"
            "TARGET_ID — необязательно: кому передать книгу выбывшего.\n"
            "Список сезонов: /season_list"
        )
        return

    season_id = int(parts[1])
    user_id = int(parts[2])

    target_id = None

    if len(parts) >= 4 and parts[3].isdigit():
        target_id = int(parts[3])

    await message.answer("Выполняю переназначение...")

    result = await drop_and_redirect_user(
        message.bot,
        user_id,
        season_id,
        target_id
    )

    await send_long_message(message.bot, message.chat.id, result)
# =========================
# ЗАПУСК
# =========================

async def main():
    logging.basicConfig(level=logging.INFO)

    if not BOT_TOKEN:
        raise ValueError(
            "Не найден токен бота (BOT_TOKEN).\n"
            "Сохраните его в хранилище Windows командой:\n"
            "  python -c \"import keyring; keyring.set_password('secretbook_bot', 'BOT_TOKEN', 'ТОКЕН')\""
        )

    await init_db()

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())