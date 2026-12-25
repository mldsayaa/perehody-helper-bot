
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = {
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}

DB = "bot.db"

MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🛍 Помочь участнику"],
        ["🔗 Моя ссылка", "📊 Моя статистика"],
        ["📖 Правила группы"],
    ],
    resize_keyboard=True,
)

ADMIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["➕ Добавить участника"],
        ["▶️ Запустить акцию", "⏭ Следующий участник"],
        ["📊 Общая статистика", "👥 Очередь участников"],
        ["⬅️ Главное меню"],
    ],
    resize_keyboard=True,
)


def db():
    return sqlite3.connect(DB)


def init_db():
    con = db()
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS campaign (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            link TEXT NOT NULL,
            owner TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS confirmations (
            campaign_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_links (
            user_id INTEGER PRIMARY KEY,
            link TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            name TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    # Дополняем старую базу новыми полями
    columns = [
        row[1] for row in cur.execute(
            "PRAGMA table_info(campaign)"
        ).fetchall()
    ]

    if "status" not in columns:
        cur.execute(
            "ALTER TABLE campaign ADD COLUMN status TEXT DEFAULT 'queued'"
        )

    if "created_at" not in columns:
        cur.execute(
            "ALTER TABLE campaign ADD COLUMN created_at TEXT"
        )

    if "started_at" not in columns:
        cur.execute(
            "ALTER TABLE campaign ADD COLUMN started_at TEXT"
        )

    cur.execute("""
        UPDATE campaign
        SET created_at = ?
        WHERE created_at IS NULL
    """, (datetime.now(timezone.utc).isoformat(),))

    # Убираем возможные старые повторные подтверждения
    cur.execute("""
        DELETE FROM confirmations
        WHERE rowid NOT IN (
            SELECT MIN(rowid)
            FROM confirmations
            GROUP BY campaign_id, user_id
        )
    """)

    cur.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
        confirmation_once
        ON confirmations(campaign_id, user_id)
    """)

    con.commit()
    con.close()


def is_admin(user_id):
    return user_id in ADMIN_IDS


def active_campaign():
    con = db()
    cur = con.cursor()

    cur.execute(
        "SELECT value FROM settings WHERE name = 'active_campaign'"
    )
    row = cur.fetchone()

    if not row:
        con.close()
        return None

    campaign_id = int(row[0])

    cur.execute(
        "SELECT id, link, owner, started_at FROM campaign WHERE id = ?",
        (campaign_id,),
    )
    result = cur.fetchone()
    con.close()
    return result


def activate_next():
    con = db()
    cur = con.cursor()

    cur.execute("""
        SELECT value FROM settings
        WHERE name = 'active_campaign'
    """)
    old = cur.fetchone()

    if old:
        cur.execute("""
            UPDATE campaign
            SET status = 'finished'
            WHERE id = ?
        """, (int(old[0]),))

    cur.execute("""
        SELECT id FROM campaign
        WHERE status = 'queued'
        ORDER BY id ASC
        LIMIT 1
    """)
    next_campaign = cur.fetchone()

    if not next_campaign:
        cur.execute("""
            DELETE FROM settings
            WHERE name = 'active_campaign'
        """)
        con.commit()
        con.close()
        return None

    campaign_id = next_campaign[0]
    now = datetime.now(timezone.utc).isoformat()

    cur.execute("""
        UPDATE campaign
        SET status = 'active', started_at = ?
        WHERE id = ?
    """, (now, campaign_id))

    cur.execute("""
        INSERT OR REPLACE INTO settings(name, value)
        VALUES ('active_campaign', ?)
    """, (str(campaign_id),))

    con.commit()
    con.close()
    return campaign_id


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("waiting_campaign", None)

    await update.message.reply_text(
        "🔥 Добро пожаловать!\n\n"
        "Здесь мы помогаем друг другу собирать переходы "
        "по ссылкам Яндекс Маркета.\n\n"
        "Выбирай нужное действие в меню ❤️",
        reply_markup=MAIN_KEYBOARD,
    )


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Эта панель доступна только организатору.")
        return

    await update.message.reply_text(
        "⚙️ ПАНЕЛЬ ОРГАНИЗАТОРА",
        reply_markup=ADMIN_KEYBOARD,
    )


async def help_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    campaign = active_campaign()

    if not campaign:
        await update.message.reply_text(
            "⏳ Сейчас нет активной акции.\n"
            "Загляни немного позже ❤️",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    campaign_id, link, owner, started_at = campaign

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🛍 Перейти в Маркет", url=link)],
        [InlineKeyboardButton(
            "✅ Я перешёл",
            callback_data=f"confirm:{campaign_id}"
        )],
    ])

    await update.message.reply_text(
        f"🔥 СЕЙЧАС ПОМОГАЕМ УЧАСТНИКУ!\n\n"
        f"👤 Участник: {owner}\n\n"
        "1. Нажми «Перейти в Маркет».\n"
        "2. Вернись сюда.\n"
        "3. Нажми «Я перешёл».\n\n"
        "❤️ Спасибо за взаимопомощь!",
        reply_markup=keyboard,
    )


async def confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    campaign_id = int(query.data.split(":")[1])
    user_id = query.from_user.id

    current = active_campaign()

    if not current or current[0] != campaign_id:
        await query.message.reply_text(
            "Эта акция уже завершена. Посмотри, кто сейчас активен ❤️"
        )
        return

    con = db()
    cur = con.cursor()

    cur.execute("""
        INSERT OR IGNORE INTO confirmations(campaign_id, user_id)
        VALUES (?, ?)
    """, (campaign_id, user_id))

    added = cur.rowcount == 1

    cur.execute("""
        SELECT COUNT(*) FROM confirmations
        WHERE campaign_id = ?
    """, (campaign_id,))

    total = cur.fetchone()[0]
    con.commit()
    con.close()

    if added:
        message = "❤️ Спасибо! Подтверждение учтено."
    else:
        message = "❤️ Твоё подтверждение уже учтено!"

    await query.message.reply_text(
        f"{message}\nВсего подтверждений: {total}"
    )


async def add_campaign(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    context.user_data["waiting_campaign"] = True

    await update.message.reply_text(
        "➕ Отправь имя и ссылку участника в одном сообщении.\n\n"
        "Пример:\n"
        "Маша | https://market.yandex.ru/cc/XXXXXXXX"
    )


async def save_campaign(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if "|" not in text:
        await update.message.reply_text(
            "❗ Используй формат:\nИмя | ссылка"
        )
        return

    owner, link = [part.strip() for part in text.split("|", 1)]

    parsed = urlparse(link)
    if (
        not owner
        or parsed.scheme != "https"
        or not parsed.netloc
        or "yandex.ru" not in parsed.netloc
    ):
        await update.message.reply_text(
            "❗ Проверь имя и ссылку Яндекс Маркета.\n"
            "Нужна полная ссылка, начинающаяся с https://"
        )
        return

    con = db()
    cur = con.cursor()

    cur.execute("""
        INSERT INTO campaign(owner, link, status, created_at)
        VALUES (?, ?, 'queued', ?)
    """, (
        owner,
        link,
        datetime.now(timezone.utc).isoformat(),
    ))

    con.commit()
    con.close()

    context.user_data.pop("waiting_campaign", None)

    await update.message.reply_text(
        f"✅ Участник добавлен в очередь!\n\n"
        f"👤 {owner}\n"
        "Статус: ожидает запуска.",
        reply_markup=ADMIN_KEYBOARD,
    )


async def start_campaign(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    if active_campaign():
        await update.message.reply_text(
            "⚠️ Сейчас уже идёт акция.\n"
            "Чтобы переключить участника, нажми «⏭ Следующий участник»."
        )
        return

    result = activate_next()

    if not result:
        await update.message.reply_text("📭 Очередь пока пуста.")
        return

    campaign = active_campaign()

    await update.message.reply_text(
        f"🔥 Акция запущена!\n\n"
        f"👤 Участник: {campaign[2]}\n"
        "⏳ Время акции: до 24 часов.\n"
        "Переключение выполняет администратор вручную."
    )


async def next_campaign(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    result = activate_next()

    if not result:
        await update.message.reply_text(
            "📭 Следующих участников нет.\n"
            "Текущая акция завершена, очередь пуста."
        )
        return

    campaign = active_campaign()

    await update.message.reply_text(
        f"⏭ Предыдущая акция завершена.\n\n"
        f"🔥 Теперь помогаем участнику:\n"
        f"👤 {campaign[2]}"
    )


async def general_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    con = db()
    cur = con.cursor()

    cur.execute("""
        SELECT c.id, c.owner, c.status, COUNT(x.user_id)
        FROM campaign c
        LEFT JOIN confirmations x ON x.campaign_id = c.id
        GROUP BY c.id
        ORDER BY c.id
    """)

    rows = cur.fetchall()
    con.close()

    if not rows:
        await update.message.reply_text("📭 Участников пока нет.")
        return

    lines = ["📊 ОБЩАЯ СТАТИСТИКА\n"]

    for campaign_id, owner, status, count in rows:
        if status == "active":
            state = "🟢 Активная"
        elif status == "finished":
            state = "⚫ Завершена"
        else:
            state = "🕓 В очереди"

        lines.append(
            f"👤 {owner}\n"
            f"Подтверждений: {count}\n"
            f"Статус: {state}\n"
        )

    await update.message.reply_text("\n".join(lines))


async def show_queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    con = db()
    cur = con.cursor()

    cur.execute("""
        SELECT owner, status FROM campaign
        WHERE status = 'queued'
        ORDER BY id
    """)

    rows = cur.fetchall()
    con.close()

    if not rows:
        await update.message.reply_text("📭 Очередь пуста.")
        return

    lines = ["👥 ОЧЕРЕДЬ УЧАСТНИКОВ\n"]

    for number, (owner, _) in enumerate(rows, start=1):
        lines.append(f"{number}. {owner}")

    await update.message.reply_text("\n".join(lines))


async def my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    con = db()
    cur = con.cursor()

    cur.execute("""
        SELECT COUNT(*) FROM confirmations
        WHERE user_id = ?
    """, (user_id,))

    count = cur.fetchone()[0]
    con.close()

    await update.message.reply_text(
        f"📊 Твоя статистика\n\n"
        f"Подтверждений помощи: {count}"
    )


async def receive_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id

    if context.user_data.get("waiting_campaign"):
        if not is_admin(user_id):
            context.user_data.pop("waiting_campaign", None)
            return
        await save_campaign(update, context)
        return

    if text == "🛍 Помочь участнику":
        await help_member(update, context)

    elif text == "🔗 Моя ссылка":
        await update.message.reply_text(
            "🔗 Пришли свою ссылку организатору, "
            "чтобы тебя добавили в очередь."
        )

    elif text == "📊 Моя статистика":
        await my_stats(update, context)

    elif text == "📖 Правила группы":
        await update.message.reply_text(
            "📖 ПРАВИЛА ГРУППЫ\n\n"
            "1. Помогаем участнику, который сейчас активен.\n"
            "2. После перехода возвращаемся в бот и нажимаем "
            "«Я перешёл».\n"
            "3. Не нажимаем подтверждение повторно.\n"
            "4. Уважаем очередь и друг друга.\n"
            "5. Подтверждение в боте — это отметка участника, "
            "а не проверка фактического перехода Маркетом.\n\n"
            "❤️ Помогаем честно!"
        )

    elif text == "➕ Добавить участника":
        await add_campaign(update, context)

    elif text == "▶️ Запустить акцию":
        await start_campaign(update, context)

    elif text == "⏭ Следующий участник":
        await next_campaign(update, context)

    elif text == "📊 Общая статистика":
        await general_stats(update, context)

    elif text == "👥 Очередь участников":
        await show_queue(update, context)

    elif text == "⬅️ Главное меню":
        await update.message.reply_text(
            "Главное меню ❤️",
            reply_markup=MAIN_KEYBOARD,
        )


def main():
    if not TOKEN:
        raise RuntimeError("Не задан секрет BOT_TOKEN")

    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CallbackQueryHandler(confirm, pattern=r"^confirm:\d+$"))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, receive_text)
    )

    print("Бот запущен!")
    app.run_polling()


if __name__ == "__main__":
    main()
