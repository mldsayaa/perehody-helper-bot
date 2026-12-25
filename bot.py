import os
import sqlite3
import logging
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ChatMemberHandler,
    ContextTypes,
)

TOKEN = os.getenv("BOT_TOKEN")
GROUP_ID = int(os.getenv("GROUP_ID", "0"))

logging.basicConfig(level=logging.INFO)

db = sqlite3.connect("bot.db", check_same_thread=False)
db.execute("""
CREATE TABLE IF NOT EXISTS links (
    link TEXT PRIMARY KEY,
    user_id INTEGER
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS joins (
    user_id INTEGER PRIMARY KEY,
    inviter_id INTEGER
)
""")
db.commit()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! 🤝 Я бот взаимопомощи!\n\n"
        "Напиши /invite, чтобы получить свою ссылку."
    )


async def invite(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    try:
        link = await context.bot.create_chat_invite_link(
            chat_id=GROUP_ID,
            name=f"Приглашение {user.id}"
        )

        db.execute(
            "INSERT OR REPLACE INTO links VALUES (?, ?)",
            (link.invite_link, user.id)
        )
        db.commit()

        await update.message.reply_text(
            "🎉 Твоя личная ссылка готова!\n\n"
            f"{link.invite_link}\n\n"
            "Приглашай друзей и следи за своими результатами!"
        )

    except Exception as e:
        logging.exception(e)
        await update.message.reply_text(
            "Не удалось создать ссылку. "
            "Проверь, что бот является администратором группы."
        )


async def track_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    event = update.chat_member
    if not event:
        return

    old_status = event.old_chat_member.status
    new_status = event.new_chat_member.status

    if new_status not in ("member", "administrator", "creator"):
        return

    if old_status in ("member", "administrator", "creator"):
        return

    if not event.invite_link:
        return

    link = event.invite_link.invite_link
    user_id = event.new_chat_member.user.id

    result = db.execute(
        "SELECT user_id FROM links WHERE link = ?", (link,)
    ).fetchone()

    if result:
        inviter_id = result[0]
        db.execute(
            "INSERT OR IGNORE INTO joins VALUES (?, ?)",
            (user_id, inviter_id)
        )
        db.commit()


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    result = db.execute(
        "SELECT COUNT(*) FROM joins WHERE inviter_id = ?",
        (user_id,)
    ).fetchone()

    await update.message.reply_text(
        f"📊 Твоя статистика:\n\n"
        f"👥 Приглашено участников: {result[0]}"
    )


def main():
    if not TOKEN or not GROUP_ID:
        raise ValueError("Укажи BOT_TOKEN и GROUP_ID!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("invite", invite))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(
        ChatMemberHandler(track_join, ChatMemberHandler.CHAT_MEMBER)
    )

    app.run_polling(
        allowed_updates=["message", "chat_member"]
    )


if __name__ == "__main__":
    main()
