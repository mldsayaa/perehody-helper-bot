import os
import sqlite3
import logging
from datetime import datetime

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)

db = sqlite3.connect("bot.db", check_same_thread=False)

db.execute("""
CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    link TEXT NOT NULL,
    owner INTEGER NOT NULL,
    created TEXT NOT NULL
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS confirmations (
    campaign_id INTEGER,
    user_id INTEGER,
    PRIMARY KEY (campaign_id, user_id)
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS user_links (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    link TEXT,
    submitted TEXT
)
""")

db.commit()


async def is_admin(update, context):
    chat = update.effective_chat
    user = update.effective_user

    if chat.type == "private":
        return False

    member = await context.bot.get_chat_member(
        chat.id, user.id
    )

    return member.status in ("administrator", "creator")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Привет! Добро пожаловать в бот взаимопомощи!\n\n"
        "📌 Доступные команды:\n"
        "/help — помощь\n"
        "/mystats — моя статистика\n"
        "/submitlink ССЫЛКА — сохранить свою ссылку\n\n"
        "Помогаем друг другу честно! 🤝"
    )


async def help_command(update, context):
    await update.message.reply_text(
        "🤝 КАК РАБОТАЕТ БОТ\n\n"
        "1. Администратор публикует ссылку участника.\n"
        "2. Ты нажимаешь «🛍 Перейти».\n"
        "3. Возвращаешься и нажимаешь «✅ Я перешёл».\n"
        "4. Подтверждение учитывается в статистике.\n\n"
        "📊 /mystats — твоя статистика\n"
        "🔗 /submitlink ССЫЛКА — сохранить свою ссылку\n\n"
        "Важно: подтверждение основано на честном "
        "самостоятельном нажатии."
    )


async def setlink(update, context):
    if not await is_admin(update, context):
        await update.message.reply_text(
            "⛔ Команда доступна только администраторам."
        )
        return

    if not context.args:
        await update.message.reply_text(
            "Использование:\n/setlink https://ссылка"
        )
        return

    link = context.args[0]

    if not link.startswith(("https://", "http://")):
        await update.message.reply_text(
            "❌ Нужна полноценная ссылка, начинающаяся с https://"
        )
        return

    cursor = db.execute(
        "INSERT INTO campaigns (link, owner, created) VALUES (?, ?, ?)",
        (link, update.effective_user.id,
         datetime.now().isoformat())
    )

    campaign_id = cursor.lastrowid
    db.commit()

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🛍 Перейти", url=link)],
        [InlineKeyboardButton(
            "✅ Я перешёл",
            callback_data=f"confirm:{campaign_id}"
        )]
    ])

    await update.message.reply_text(
        "🔥 СЕЙЧАС ПОМОГАЕМ УЧАСТНИКУ!\n\n"
        f"👤 Участник: {update.effective_user.first_name}\n\n"
        "Переходим по ссылке, а затем возвращаемся "
        "и нажимаем кнопку подтверждения.\n\n"
        "🤝 Каждый честный переход важен!",
        reply_markup=keyboard
    )


async def confirm(update, context):
    query = update.callback_query
    await query.answer()

    campaign_id = int(query.data.split(":")[1])
    user_id = query.from_user.id

    exists = db.execute(
        "SELECT id FROM campaigns WHERE id = ?",
        (campaign_id,)
    ).fetchone()

    if not exists:
        await query.message.reply_text(
            "Эта акция уже недоступна."
        )
        return

    try:
        db.execute(
            "INSERT INTO confirmations VALUES (?, ?)",
            (campaign_id, user_id)
        )
        db.commit()

        count = db.execute(
            "SELECT COUNT(*) FROM confirmations WHERE campaign_id = ?",
            (campaign_id,)
        ).fetchone()[0]

        await query.message.reply_text(
            f"❤️ Спасибо за помощь!\n\n"
            f"Подтверждений у участника: {count}"
        )

    except sqlite3.IntegrityError:
        await query.answer(
            "Ты уже подтвердил участие! ❤️",
            show_alert=True
        )


async def mystats(update, context):
    user_id = update.effective_user.id

    result = db.execute("""
        SELECT COUNT(*)
        FROM confirmations c
        JOIN campaigns a ON a.id = c.campaign_id
        WHERE a.owner = ?
    """, (user_id,)).fetchone()[0]

    await update.message.reply_text(
        f"📊 ТВОЯ СТАТИСТИКА\n\n"
        f"❤️ Получено подтверждений помощи: {result}"
    )


async def submitlink(update, context):
    if not context.args:
        await update.message.reply_text(
            "Напиши:\n/submitlink https://твоя-ссылка"
        )
        return

    link = context.args[0]

    if not link.startswith(("https://", "http://")):
        await update.message.reply_text(
            "❌ Проверь ссылку."
        )
        return

    user = update.effective_user

    db.execute("""
        INSERT OR REPLACE INTO user_links
        VALUES (?, ?, ?, ?)
    """, (
        user.id,
        user.username or user.first_name,
        link,
        datetime.now().isoformat()
    ))

    db.commit()

    await update.message.reply_text(
        "✅ Твоя ссылка сохранена!\n\n"
        "Она доступна организаторам для учёта."
    )


async def stats(update, context):
    if not await is_admin(update, context):
        await update.message.reply_text(
            "⛔ Только для администраторов."
        )
        return

    campaigns = db.execute("""
        SELECT id, owner FROM campaigns
        ORDER BY id DESC
    """).fetchall()

    if not campaigns:
        await update.message.reply_text(
            "Пока нет опубликованных ссылок."
        )
        return

    message = "📊 ОБЩАЯ СТАТИСТИКА\n\n"

    for campaign_id, owner in campaigns:
        count = db.execute(
            "SELECT COUNT(*) FROM confirmations WHERE campaign_id = ?",
            (campaign_id,)
        ).fetchone()[0]

        message += (
            f"Участник ID: {owner}\n"
            f"Подтверждений: {count}\n\n"
        )

    await update.message.reply_text(message)


def main():
    if not TOKEN:
        raise ValueError("Не задан BOT_TOKEN!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("setlink", setlink))
    app.add_handler(CommandHandler("mystats", mystats))
    app.add_handler(CommandHandler("submitlink", submitlink))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CallbackQueryHandler(confirm, pattern=r"^confirm:\d+$"))

    app.run_polling()

if __name__ == "__main__":
    main()
