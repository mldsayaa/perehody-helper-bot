
import os
import asyncio
import secrets
from urllib.parse import urlparse

import requests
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

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
REDIRECT_BASE_URL = os.getenv(
    "REDIRECT_BASE_URL",
    "https://perehody-helper-bot.onrender.com"
).rstrip("/")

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
        ["➕ Добавить участника", "🗂 Архив ссылок"],
        ["▶️ Запустить акцию", "⏭ Следующий участник"],
        ["📊 Общая статистика", "👥 Очередь участников"],
        ["⬅️ Главное меню"],
    ],
    resize_keyboard=True,
)


def api(method, table, params=None, data=None, prefer=None):
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("Не настроено подключение к Supabase")

    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }

    if prefer:
        headers["Prefer"] = prefer

    response = requests.request(
        method,
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers=headers,
        params=params,
        json=data,
        timeout=20,
    )

    response.raise_for_status()

    if response.text:
        return response.json()

    return []


def is_admin(user_id):
    return user_id in ADMIN_IDS


def get_setting(name):
    rows = api(
        "GET",
        "settings",
        params={
            "name": f"eq.{name}",
            "select": "value",
        },
    )
    return rows[0]["value"] if rows else None


def set_setting(name, value):
    api(
        "POST",
        "settings",
        params={"on_conflict": "name"},
        data={"name": name, "value": str(value)},
        prefer="resolution=merge-duplicates,return=minimal",
    )


def active_campaign():
    rows = api(
        "GET",
        "campaign",
        params={
            "status": "eq.active",
            "select": "id,link,owner,started_at",
            "order": "id.desc",
            "limit": "1",
        },
    )
    return rows[0] if rows else None


def activate_next():
    old = active_campaign()

    if old:
        api(
            "PATCH",
            "campaign",
            params={"id": f"eq.{old['id']}"},
            data={"status": "finished"},
            prefer="return=minimal",
        )

    rows = api(
        "GET",
        "campaign",
        params={
            "status": "eq.queued",
            "select": "id",
            "order": "id.asc",
            "limit": "1",
        },
    )

    if not rows:
        api(
            "DELETE",
            "settings",
            params={"name": "eq.active_campaign"},
        )
        return None

    campaign_id = rows[0]["id"]

    api(
        "PATCH",
        "campaign",
        params={"id": f"eq.{campaign_id}"},
        data={
            "status": "active",
            "started_at": "now()",
        },
        prefer="return=minimal",
    )

    set_setting("active_campaign", campaign_id)
    return campaign_id


def valid_market_link(link):
    parsed = urlparse(link)
    host = (parsed.hostname or "").lower()

    return (
        parsed.scheme == "https"
        and (host == "yandex.ru" or host.endswith(".yandex.ru"))
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

    await update.message.reply_text(
        "🔥 ДОБРО ПОЖАЛОВАТЬ В КОМАНДУ ВЗАИМОПОМОЩИ! ❤️\n\n"
        "Здесь мы помогаем друг другу собирать переходы "
        "по ссылкам Яндекс Маркета и приближаться к своим целям! 🤝\n\n"
        "🛍 Начни с простого:\n\n"
        "1. Нажми «Помочь участнику».\n"
        "2. Перейди по ссылке участника.\n"
        "3. Вернись в бот.\n\n"
        "🎁 После перехода ты тоже сможешь добавить свою ссылку "
        "и получить помощь от остальных участников!\n\n"
        "Мы помогаем друг другу, потому что вместе "
        "достигать целей намного легче! ❤️",
        reply_markup=MAIN_KEYBOARD,
    )


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Доступ запрещён.")
        return

    await update.message.reply_text(
        "⚙️ ПАНЕЛЬ ОРГАНИЗАТОРА",
        reply_markup=ADMIN_KEYBOARD,
    )


async def help_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    campaign = active_campaign()

    if not campaign:
        await update.message.reply_text(
            "⏳ Сейчас нет активной акции. Загляни немного позже ❤️",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    user_id = update.effective_user.id
    token = secrets.token_urlsafe(24)

    api(
        "POST",
        "redirect_links",
        data={
            "token": token,
            "destination_url": campaign["link"],
            "campaign_id": campaign["id"],
            "visitor_id": user_id,
        },
        prefer="return=minimal",
    )

    market_url = f"{REDIRECT_BASE_URL}/go/{token}"

    market_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🛍 Перейти в Маркет",
                url=market_url,
            )
        ]
    ])

    message = await update.message.reply_text(
        f"🔥 СЕЙЧАС ПОМОГАЕМ УЧАСТНИКУ!\n\n"
        f"👤 Участник: {campaign['owner']}\n\n"
        "1. Нажми «Перейти в Маркет».\n"
        "2. Дождись открытия ссылки.\n"
        "3. Вернись в бот.\n\n"
        "⏳ Через 5 секунд появится кнопка подтверждения.\n\n"
        "❤️ Спасибо за взаимопомощь!",
        reply_markup=market_keyboard,
    )

    await asyncio.sleep(5)

    confirm_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🛍 Перейти в Маркет",
                url=market_url,
            )
        ],
        [
            InlineKeyboardButton(
                "✅ Я перешёл",
                callback_data=f"confirm:{campaign['id']}",
            )
        ],
    ])

    try:
        await message.edit_reply_markup(
            reply_markup=confirm_keyboard
        )
    except Exception as error:
        print(f"Не удалось обновить кнопки: {error}")


async def confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    campaign_id = int(query.data.split(":")[1])
    user_id = query.from_user.id

    current = active_campaign()

    if not current or current["id"] != campaign_id:
        await query.message.reply_text(
            "Эта акция уже завершена. Посмотри, кто сейчас активен ❤️"
        )
        return

    clicks = api(
        "GET",
        "clicks",
        params={
            "campaign_id": f"eq.{campaign_id}",
            "visitor_id": f"eq.{user_id}",
            "select": "id",
            "limit": "1",
        },
    )

    if not clicks:
        await query.message.reply_text(
            "Сначала нажми «Перейти в Маркет», "
            "а затем возвращайся сюда ❤️"
        )
        return

    api(
        "POST",
        "confirmations",
        params={"on_conflict": "campaign_id,user_id"},
        data={
            "campaign_id": campaign_id,
            "user_id": user_id,
        },
        prefer="resolution=ignore-duplicates,return=minimal",
    )

    rows = api(
        "GET",
        "confirmations",
        params={
            "campaign_id": f"eq.{campaign_id}",
            "select": "user_id",
        },
    )

    await query.message.reply_text(
        "❤️ Твоя отметка принята!\n"
        f"Всего подтверждений: {len(rows)}"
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
        await update.message.reply_text("❗ Формат: Имя | ссылка")
        return

    owner, link = [part.strip() for part in text.split("|", 1)]

    if not owner or not valid_market_link(link):
        await update.message.reply_text(
            "❗ Проверь имя и ссылку. Нужна полная ссылка Яндекс Маркета."
        )
        return

    api(
        "POST",
        "campaign",
        data={
            "owner": owner,
            "link": link,
            "status": "queued",
        },
        prefer="return=minimal",
    )

    context.user_data.pop("waiting_campaign", None)

    await update.message.reply_text(
        f"✅ Участник добавлен!\n\n👤 {owner}\nСтатус: ожидает запуска.",
        reply_markup=ADMIN_KEYBOARD,
    )


async def show_archive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    rows = api(
        "GET",
        "user_links",
        params={
            "status": "eq.pending",
            "select": "id,owner,link,username",
            "order": "submitted_at.asc",
            "limit": "20",
        },
    )

    if not rows:
        await update.message.reply_text("📭 Архив пока пуст.")
        return

    for item in rows:
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "➕ Добавить в список участников",
                    callback_data=f"archive:{item['id']}",
                )
            ]
        ])

        await update.message.reply_text(
            f"👤 {item['owner']}\n"
            f"🔗 {item['link']}\n"
            f"Username: @{item['username'] or 'не указан'}",
            reply_markup=keyboard,
        )


async def select_archive_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    if not is_admin(query.from_user.id):
        return

    link_id = int(query.data.split(":")[1])

    rows = api(
        "GET",
        "user_links",
        params={
            "id": f"eq.{link_id}",
            "status": "eq.pending",
            "select": "id,owner,link",
            "limit": "1",
        },
    )

    if not rows:
        await query.message.reply_text("Эта ссылка уже обработана.")
        return

    item = rows[0]

    api(
        "POST",
        "campaign",
        data={
            "owner": item["owner"],
            "link": item["link"],
            "status": "queued",
        },
        prefer="return=minimal",
    )

    api(
        "PATCH",
        "user_links",
        params={"id": f"eq.{link_id}"},
        data={"status": "selected"},
        prefer="return=minimal",
    )

    await query.message.reply_text(
        f"✅ {item['owner']} добавлен в список участников!"
    )


async def start_campaign(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    if active_campaign():
        await update.message.reply_text(
            "⚠️ Сейчас уже идёт акция. "
            "Для переключения нажми «Следующий участник»."
        )
        return

    result = activate_next()

    if not result:
        await update.message.reply_text("📭 Пока нет участников для запуска.")
        return

    campaign = active_campaign()

    await update.message.reply_text(
        f"🔥 Акция запущена!\n\n"
        f"👤 Участник: {campaign['owner']}\n"
        "⏳ Ориентир — до 24 часов.\n"
        "Переключение выполняется вручную."
    )


async def next_campaign(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    result = activate_next()

    if not result:
        await update.message.reply_text(
            "📭 Следующих участников нет. Текущая акция завершена."
        )
        return

    campaign = active_campaign()

    await update.message.reply_text(
        f"⏭ Предыдущая акция завершена.\n\n"
        f"🔥 Теперь помогаем участнику:\n"
        f"👤 {campaign['owner']}"
    )


async def general_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    campaigns = api(
        "GET",
        "campaign",
        params={
            "select": "id,owner,status",
            "order": "id.asc",
        },
    )

    if not campaigns:
        await update.message.reply_text("📭 Участников пока нет.")
        return

    lines = ["📊 ОБЩАЯ СТАТИСТИКА\n"]

    for campaign in campaigns:
        cid = campaign["id"]

        clicks = api(
            "GET",
            "clicks",
            params={
                "campaign_id": f"eq.{cid}",
                "select": "id",
            },
        )

        confirmations = api(
            "GET",
            "confirmations",
            params={
                "campaign_id": f"eq.{cid}",
                "select": "user_id",
            },
        )

        states = {
            "active": "🟢 Активная",
            "finished": "⚫ Завершена",
            "queued": "🕓 Ожидает запуска",
        }

        lines.append(
            f"👤 {campaign['owner']}\n"
            f"Кликов: {len(clicks)}\n"
            f"Подтверждений: {len(confirmations)}\n"
            f"Статус: {states.get(campaign['status'], campaign['status'])}\n"
        )

    await update.message.reply_text("\n".join(lines))


async def show_queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    rows = api(
        "GET",
        "campaign",
        params={
            "status": "eq.queued",
            "select": "owner",
            "order": "id.asc",
        },
    )

    if not rows:
        await update.message.reply_text("📭 Список ожидающих пуст.")
        return

    lines = ["👥 УЧАСТНИКИ, ОЖИДАЮЩИЕ ЗАПУСКА\n"]

    for number, item in enumerate(rows, start=1):
        lines.append(f"{number}. {item['owner']}")

    await update.message.reply_text("\n".join(lines))


async def my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    rows = api(
        "GET",
        "confirmations",
        params={
            "user_id": f"eq.{user_id}",
            "select": "campaign_id",
        },
    )

    await update.message.reply_text(
        f"📊 Твоя статистика\n\n"
        f"Подтверждений помощи: {len(rows)}"
    )


async def receive_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    user = update.effective_user
    user_id = user.id

    if context.user_data.get("waiting_campaign"):
        if not is_admin(user_id):
            context.user_data.clear()
            return
        await save_campaign(update, context)
        return

    if context.user_data.get("waiting_link"):
        if not valid_market_link(text):
            await update.message.reply_text(
                "❗ Пришли полную ссылку Яндекс Маркета, "
                "начинающуюся с https://"
            )
            return

        owner = user.full_name

        api(
            "POST",
            "user_links",
            data={
                "user_id": user_id,
                "username": user.username,
                "owner": owner,
                "link": text,
                "status": "pending",
            },
            prefer="return=minimal",
        )

        context.user_data.pop("waiting_link", None)

        await update.message.reply_text(
            "🎉 ТВОЯ ССЫЛКА УЖЕ В КОМАНДЕ! ❤️\n\n"
            "Всё готово! Твоя ссылка сохранена.\n\n"
            "Теперь участники смогут помочь тебе собрать переходы "
            "и приблизиться к своей цели! 🤝\n\n"
            "🔥 Вместе помогаем — вместе достигаем!",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    if text == "🛍 Помочь участнику":
        await help_member(update, context)

    elif text == "🔗 Моя ссылка":
        context.user_data["waiting_link"] = True
        await update.message.reply_text(
            "🔗 ТЕПЕРЬ ТВОЯ ОЧЕРЕДЬ ПОЛУЧАТЬ ПЕРЕХОДЫ! ❤️\n\n"
            "🔥 Не откладывай — отправляй свою ссылку на Яндекс "
            "Маркет прямо сейчас!\n\n"
            "Жми, копируй свою ссылку и присылай её сюда! "
            "Мы сохраним её, чтобы участники команды смогли "
            "помочь и тебе приблизиться к своей цели! 🤝\n\n"
            "ТВОЯ ССЫЛКА — ТВОЙ ШАНС ПОЛУЧИТЬ ПОДДЕРЖКУ! ❤️"
        )

    elif text == "📊 Моя статистика":
        await my_stats(update, context)

    elif text == "📖 Правила группы":
        await update.message.reply_text(
            "📖 ПРАВИЛА ГРУППЫ\n\n"
            "1. Помогаем участнику, который сейчас активен.\n"
            "2. Сначала нажимаем «Перейти в Маркет».\n"
            "3. Затем возвращаемся в бот и нажимаем «Я перешёл».\n"
            "4. Повторные подтверждения не учитываются.\n"
            "5. Отметка подтверждает открытие ссылки через наш "
            "переходник, но не гарантирует, что Яндекс засчитал переход.\n\n"
            "❤️ Помогаем честно!"
        )

    elif text == "➕ Добавить участника":
        await add_campaign(update, context)

    elif text == "🗂 Архив ссылок":
        await show_archive(update, context)

    elif text == "▶️ Запустить акцию":
        await start_campaign(update, context)

    elif text == "⏭ Следующий участник":
        await next_campaign(update, context)

    elif text == "📊 Общая статистика":
        await general_stats(update, context)

    elif text == "👥 Очередь участников":
        await show_queue(update, context)

    elif text == "⬅️ Главное меню":
        context.user_data.clear()
        await update.message.reply_text(
            "Главное меню ❤️",
            reply_markup=MAIN_KEYBOARD,
        )


def main():
    if not TOKEN:
        raise RuntimeError("Не задан секрет BOT_TOKEN")

    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("Не заданы настройки Supabase")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))

    app.add_handler(
        CallbackQueryHandler(confirm, pattern=r"^confirm:\d+$")
    )
    app.add_handler(
        CallbackQueryHandler(select_archive_link, pattern=r"^archive:\d+$")
    )

    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, receive_text)
    )

    print("Бот запущен!")
    app.run_polling()


if __name__ == "__main__":
    main()
