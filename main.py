import asyncio
import os
import logging
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.client.default import DefaultBotProperties
from dotenv import load_dotenv
import aiosqlite

# OpenAI-совместимый клиент для Groq
from openai import OpenAI

logging.basicConfig(level=logging.INFO)

# ---------- .env ----------
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("Нет BOT_TOKEN в .env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise RuntimeError("Нет GROQ_API_KEY в .env")

# ---------- Telegram ----------
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

# ---------- Groq client ----------
groq_client = OpenAI(
    api_key=GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1"
)
GROQ_MODEL = "llama-3.1-8b-instant"  # можно заменить на "mixtral-8x7b-32768"

async def get_ai_response(messages: list[dict]) -> str:
    """
    Делает чат-запрос в Groq (OpenAI-совместимый endpoint) и возвращает текст ответа.
    messages — [{"role":"system|user|assistant","content":"..."}]
    """
    try:
        loop = asyncio.get_running_loop()

        def _call():
            return groq_client.chat.completions.create(
                model=GROQ_MODEL,
                messages=messages,
                temperature=0.7,
            )

        resp = await loop.run_in_executor(None, _call)
        return (resp.choices[0].message.content or "").strip()
    except Exception as e:
        logging.exception("Groq API error")
        return f"❌ Ошибка при обращении к ИИ: {e}"

# ---------- БД ----------
DB_PATH = os.getenv("DB_PATH", "ladoshka.db")

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS anxiety_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                level INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS ai_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                is_user BOOLEAN NOT NULL,
                timestamp TEXT NOT NULL
            )
        """)
        await db.commit()

async def save_anxiety(user_id: int, level: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO anxiety_logs (user_id, level, created_at) VALUES (?, ?, ?)",
            (user_id, level, datetime.utcnow().isoformat())
        )
        await db.commit()

async def get_stats(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT level, created_at FROM anxiety_logs WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (user_id,)
        )
        last = await cur.fetchone()

        cur = await db.execute("SELECT COUNT(*) FROM anxiety_logs WHERE user_id=?", (user_id,))
        total = (await cur.fetchone())[0]

        since = (datetime.utcnow() - timedelta(days=7)).isoformat()
        cur = await db.execute(
            "SELECT AVG(level) FROM anxiety_logs WHERE user_id=? AND created_at>=?",
            (user_id, since)
        )
        avg7 = (await cur.fetchone())[0]

        cur = await db.execute(
            "SELECT level FROM anxiety_logs WHERE user_id=? ORDER BY id DESC LIMIT 10",
            (user_id,)
        )
        last10 = [row[0] for row in await cur.fetchall()][::-1]
    return last, total, avg7, last10

async def reset_user_data(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM anxiety_logs WHERE user_id=?", (user_id,))
        await db.execute("DELETE FROM ai_conversations WHERE user_id=?", (user_id,))
        await db.commit()

# ---------- Клавиатуры ----------
def kb_main():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🧪 Оценить тревогу", callback_data="quiz")],
        [InlineKeyboardButton(text="🌬 Техники дыхания", callback_data="breath")],
        [InlineKeyboardButton(text="🧍 Заземление", callback_data="ground")],
        [InlineKeyboardButton(text="📖 Дневник (идеи)", callback_data="journal")],
        [InlineKeyboardButton(text="📊 Мой прогресс", callback_data="progress")],
        [InlineKeyboardButton(text="🤖 Чат с ИИ", callback_data="ai_chat")],
        [InlineKeyboardButton(text="⚡ Экстренно", callback_data="emergency")],
    ])

def kb_back_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
    ])

def kb_anxiety():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="😌 1–3",  callback_data="a_1_3"),
            InlineKeyboardButton(text="😐 4–6",  callback_data="a_4_6"),
            InlineKeyboardButton(text="😟 7–10", callback_data="a_7_10"),
        ],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu")]
    ])

def kb_progress():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🧹 Сбросить мои данные", callback_data="progress_reset")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")],
    ])

def kb_progress_reset_confirm():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Да, удалить", callback_data="progress_reset_yes")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="progress")],
    ])

# ---------- Тексты ----------
TEXT_WELCOME = (
    "👋 Привет! Я <b>Ладошка</b> — бот психологической поддержки.\n"
    "Выбери, что тебе сейчас нужно:"
)
TEXT_BOX = "⬜ <b>Квадратное дыхание</b>\n1) Вдох на 4\n2) Пауза 4\n3) Выдох 4\n4) Пауза 4\n\nПовтори 4–5 раз."
TEXT_21  = "💨 <b>Дыхание 2:1</b>\nВдох на 4 → выдох на 8 (как через соломинку)\nСделай 6–10 циклов."
TEXT_54321 = "🌍 <b>Заземление 5–4–3–2–1</b>\n5 вижу • 4 слышу • 3 ощущаю • 2 запаха • 1 вкус."
TEXT_SUPPORT = "🪑 <b>Опора</b>\nСядь, стопы на пол → сожми ладони 5 сек → медленный выдох."
TEXT_EMERGENCY = "⚡ Если очень тяжело — 8-800-2000-122 (круглосуточно, бесплатно). Бот не заменяет специалиста."

# ---------- Хэндлеры ----------
@dp.message(CommandStart())
async def on_start(m: Message):
    await m.answer(TEXT_WELCOME, reply_markup=kb_main())

@dp.callback_query(F.data == "menu")
async def cb_menu(c: CallbackQuery):
    await c.message.edit_text("Выбери раздел:", reply_markup=kb_main())
    await c.answer()

# --- Оценка тревоги ---
@dp.callback_query(F.data == "quiz")
async def cb_quiz(c: CallbackQuery):
    await c.message.edit_text(
        "🧪 Оцени уровень тревоги:\n😌 1–3 • 😐 4–6 • 😟 7–10\n\nВыбор сохранится в «📊 Мой прогресс».",
        reply_markup=kb_anxiety()
    )
    await c.answer()

@dp.callback_query(F.data == "a_1_3")
async def a13(c: CallbackQuery):
    await save_anxiety(c.from_user.id, 2)
    await c.message.edit_text("😌 Низкая тревога. Запись сохранена.", reply_markup=kb_back_menu())
    await c.answer()

@dp.callback_query(F.data == "a_4_6")
async def a46(c: CallbackQuery):
    await save_anxiety(c.from_user.id, 5)
    await c.message.edit_text("😐 Умеренная тревога. Запись сохранена.", reply_markup=kb_back_menu())
    await c.answer()

@dp.callback_query(F.data == "a_7_10")
async def a710(c: CallbackQuery):
    await save_anxiety(c.from_user.id, 9)
    await c.message.edit_text("😟 Сильная тревога. Запись сохранена.\n\n" + TEXT_BOX + "\n\n" + TEXT_SUPPORT + "\n\n" + TEXT_EMERGENCY,
                              reply_markup=kb_back_menu())
    await c.answer()

# --- Другие разделы ---
@dp.callback_query(F.data == "breath")
async def breath(c: CallbackQuery):
    await c.message.edit_text("🌬 Дыхательные техники:\n\n" + TEXT_BOX + "\n\n" + TEXT_21, reply_markup=kb_back_menu())
    await c.answer()

@dp.callback_query(F.data == "ground")
async def ground(c: CallbackQuery):
    await c.message.edit_text("🧍 Техники заземления:\n\n" + TEXT_54321 + "\n\n" + TEXT_SUPPORT, reply_markup=kb_back_menu())
    await c.answer()

@dp.callback_query(F.data == "journal")
async def journal(c: CallbackQuery):
    await c.message.edit_text("📖 Идеи для дневника:\n• 3 благодарности\n• Что получилось сегодня\n• «Стоп-мысль».", reply_markup=kb_back_menu())
    await c.answer()

@dp.callback_query(F.data == "emergency")
async def emergency(c: CallbackQuery):
    await c.message.edit_text(TEXT_EMERGENCY, reply_markup=kb_back_menu())
    await c.answer()

# --- Прогресс ---
def sparkline(levels: list[int]) -> str:
    blocks = "▁▂▃▄▅▆▇█"
    if not levels:
        return "—"
    return "".join(blocks[min(max(int((v-1)/9*(len(blocks)-1)),0),len(blocks)-1)] for v in levels)

@dp.callback_query(F.data == "progress")
async def progress(c: CallbackQuery):
    last, total, avg7, last10 = await get_stats(c.from_user.id)
    if total == 0:
        text = "Пока нет записей. Пройди «🧪 Оценить тревогу»."
    else:
        last_text = f"последний уровень: <b>{last[0]}</b> (UTC {last[1][:19].replace('T',' ')})"
        avg_text = f"среднее за 7 дней: <b>{round(avg7,1) if avg7 else '—'}</b>"
        hist = f"последние 10: {last10}\n{sparkline(last10)}"
        text = f"📊 <b>Твой прогресс</b>\nВсего записей: <b>{total}</b>\n{last_text}\n{avg_text}\n{hist}"
    await c.message.edit_text(text, reply_markup=kb_progress())
    await c.answer()

@dp.callback_query(F.data == "progress_reset")
async def progress_reset(c: CallbackQuery):
    await c.message.edit_text("Удалить все данные?", reply_markup=kb_progress_reset_confirm())
    await c.answer()

@dp.callback_query(F.data == "progress_reset_yes")
async def progress_reset_yes(c: CallbackQuery):
    await reset_user_data(c.from_user.id)
    await c.message.edit_text("Данные удалены.", reply_markup=kb_back_menu())
    await c.answer()

# --- Чат с ИИ ---
AI_MODE_USERS: dict[int, list[dict]] = {}
MAX_TURNS = 10

@dp.callback_query(F.data == "ai_chat")
async def enter_ai_chat(c: CallbackQuery):
    AI_MODE_USERS[c.from_user.id] = [{
        "role": "system",
        "content": (
            "Ты — поддерживающий ассистент по само-помощи. "
            "Давай мягкие практические советы, избегай диагнозов. "
            "В кризисе напоминай про телефон доверия 8-800-2000-122."
        )
    }]
    await c.message.edit_text("🤖 Режим чата с ИИ включён.\nНапиши сообщение. Чтобы выйти — нажми «⬅️ В меню».",
                              reply_markup=kb_back_menu())
    await c.answer()

@dp.message()
async def any_message(m: Message):
    uid = m.from_user.id
    if uid not in AI_MODE_USERS:
        return

    history = AI_MODE_USERS.get(uid, [])
    history.append({"role": "user", "content": m.text or ""})
    if len(history) > 1 + MAX_TURNS*2:
        history = [history[0]] + history[-MAX_TURNS*2:]
    AI_MODE_USERS[uid] = history

    await m.chat.do("typing")
    answer_text = await get_ai_response(history)

    history.append({"role": "assistant", "content": answer_text})
    AI_MODE_USERS[uid] = history
    await m.answer(answer_text)

# ---------- Запуск ----------
async def main():
    print("✅ Бот запущен…")
    await init_db()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
