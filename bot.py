import os
import sqlite3
import logging
from telegram import (
    Update, InlineKeyboardButton,
    InlineKeyboardMarkup, ReplyKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler,
    CallbackQueryHandler, MessageHandler,
    ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [
    int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x
]

db = sqlite3.connect("bot.db", check_same_thread=False)
db.execute("""
CREATE TABLE IF NOT EXISTS campaign (
    id INTEGER PRIMARY KEY,
    link TEXT,
    owner TEXT
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS confirmations (
    campaign_id INTEGER,
    user_id INTEGER,
    PRIMARY KEY(campaign_id,user_id)
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS user_links (
    user_id INTEGER PRIMARY KEY,
    link TEXT
)
""")
db.commit()

MENU = ReplyKeyboardMarkup(
    [
        ["🛍 Помочь участнику"],
        ["🔗 Моя ссылка", "📊 Моя статистика"],
        ["📖 Правила группы"]
    ],
    resize_keyboard=True
)

def admin(user_id):
    return user_id in ADMIN_IDS

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Добро пожаловать в нашу команду!\n\n"
        "Здесь мы помогаем друг другу собирать переходы "
        "и приближаться к своим целям. 🤝\n\n"
        "Выбирай нужный раздел в меню ниже!",
        reply_markup=MENU
    )

async def help_menu(update, context):
    await update.message.reply_text(
        "📖 ПРАВИЛА ГРУППЫ\n\n"
        "1. Помогаем участникам по очереди.\n"
        "2. Не накручиваем подтверждения.\n"
        "3. Не отправляем чужие ссылки без разрешения.\n"
        "4. Уважаем друг друга.\n\n"
        "Каждое подтверждение — самостоятельное "
        "заявление участника о переходе.",
        reply_markup=MENU
    )

async def help_member(update, context):
    row = db.execute(
        "SELECT id,link,owner FROM campaign ORDER BY id DESC LIMIT 1"
    ).fetchone()

    if not row:
        await update.message.reply_text(
            "⏳ Сейчас нет активной ссылки. Загляни позже!",
            reply_markup=MENU
        )
        return

    cid, link, owner = row

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🛍 Перейти в Маркет", url=link)],
        [InlineKeyboardButton(
            "✅ Я перешёл",
            callback_data=f"confirm:{cid}"
        )]
    ])

    await update.message.reply_text(
        f"🔥 СЕЙЧАС ПОМОГАЕМ УЧАСТНИКУ!\n\n"
        f"👤 Участник: {owner}\n\n"
        "1. Нажми «Перейти в Маркет».\n"
        "2. Вернись сюда.\n"
        "3. Нажми «Я перешёл».\n\n"
        "❤️ Спасибо за взаимопомощь!",
        reply_markup=keyboard
    )

async def confirm(update, context):
    q = update.callback_query
    await q.answer()

    cid = int(q.data.split(":")[1])
    user_id = q.from_user.id

    row = db.execute(
        "SELECT owner FROM campaign WHERE id=?", (cid,)
    ).fetchone()

    if not row:
        await q.message.reply_text("Акция уже завершена.")
        return

    if user_id == int(row[0]) if row[0].isdigit() else False:
        await q.answer("Свою ссылку подтверждать нельзя!", show_alert=True)
        return

    try:
        db.execute(
            "INSERT INTO confirmations VALUES (?,?)",
            (cid,user_id)
        )
        db.commit()

        count = db.execute(
            "SELECT COUNT(*) FROM confirmations WHERE campaign_id=?",
            (cid,)
        ).fetchone()[0]

        await q.message.reply_text(
            f"❤️ Спасибо! Подтверждение учтено.\n"
            f"Всего подтверждений: {count}",
            reply_markup=MENU
        )
    except sqlite3.IntegrityError:
        await q.answer("Ты уже подтверждал переход!", show_alert=True)

async def my_stats(update, context):
    user_id = update.effective_user.id

    count = db.execute("""
        SELECT COUNT(*)
        FROM confirmations c
        JOIN campaign a ON a.id=c.campaign_id
        WHERE a.owner=?
    """, (str(user_id),)).fetchone()[0]

    await update.message.reply_text(
        f"📊 ТВОЯ СТАТИСТИКА\n\n"
        f"❤️ Получено подтверждений: {count}",
        reply_markup=MENU
    )

async def my_link(update, context):
    await update.message.reply_text(
        "🔗 Чтобы сохранить свою ссылку, "
        "отправь её организатору группы.\n\n"
        "Организатор добавит её в очередь.",
        reply_markup=MENU
    )

async def admin_menu(update, context):
    if not admin(update.effective_user.id):
        return

    keyboard = ReplyKeyboardMarkup(
        [
            ["➕ Добавить участника"],
            ["📊 Общая статистика"],
            ["⬅️ Главное меню"]
        ],
        resize_keyboard=True
    )

    await update.message.reply_text(
        "⚙️ ПАНЕЛЬ ОРГАНИЗАТОРА",
        reply_markup=keyboard
    )

async def add_campaign(update, context):
    if not admin(update.effective_user.id):
        return

    await update.message.reply_text(
        "Отправь ссылку в формате:\n\n"
        "Имя | https://ссылка"
    )
    context.user_data["waiting_campaign"] = True

async def receive_text(update, context):
    text = update.message.text
    user_id = update.effective_user.id

    if context.user_data.get("waiting_campaign") and admin(user_id):
        context.user_data["waiting_campaign"] = False

        if "|" not in text:
            await update.message.reply_text("Нужен формат: Имя | ссылка")
            return

        name, link = [x.strip() for x in text.split("|",1)]

        if not link.startswith("https://"):
            await update.message.reply_text("Неверная ссылка.")
            return

        db.execute(
            "INSERT INTO campaign(link,owner) VALUES (?,?)",
            (link,name)
        )
        db.commit()

        await update.message.reply_text(
            f"✅ Участник {name} добавлен в очередь!",
            reply_markup=MENU
        )
        return

    actions = {
        "🛍 Помочь участнику": help_member,
        "📊 Моя статистика": my_stats,
        "📖 Правила группы": help_menu,
        "🔗 Моя ссылка": my_link,
        "⚙️ Управление очередью": admin_menu,
        "📊 Общая статистика": admin_menu,
        "➕ Добавить участника": add_campaign,
        "⬅️ Главное меню": start
    }

    if text in actions:
        await actions[text](update,context)
    elif text == "⚙️ Управление":
        await admin_menu(update,context)

async def post_init(app):
    commands = [
        ("start", "Открыть главное меню")
    ]
    await app.bot.set_my_commands(commands)

def main():
    if not TOKEN:
        raise ValueError("Нет BOT_TOKEN")

    app = Application.builder().token(TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("admin",admin_menu))
    app.add_handler(CallbackQueryHandler(confirm,pattern=r"^confirm:\d+$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,receive_text))

    app.run_polling()

if __name__ == "__main__":
    main()
