
import os
import asyncio
import secrets
from datetime import datetime, timezone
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

GROUP_URL = "https://t.me/pomoshhhhp"

# Главное меню — БЕЗ кнопки добавления ссылки
MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🛍 Помочь участнику"],
        ["📊 Моя статистика"],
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
            "started_at": datetime.now(timezone.utc).isoformat(),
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


# /start — всегда меню без кнопки своей ссылки
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

    await update.message.reply_text(
        "🔥 ДОБРО ПОЖАЛОВАТЬ В КОМАНДУ ВЗАИМОПОМОЩИ! ❤️\n\n"
        "Здесь мы помогаем друг другу собирать переходы "
        "по ссылкам Яндекс Маркета и приближаться к своим целям! 🤝\n\n"
        "🛍 Начни с простого:\n\n"
        "1. Нажми «Помочь участнику».\n"
        "2. Перейди по ссылке участника.\n"
        "3. Вернись в бот и подтверди переход.\n\n"
        "🎁 После подтверждения ты тоже сможешь добавить свою ссылку "
        "и получить помощь от остальных участников!\n\n"
        "Мы помогаем друг другу, потому что вместе "
        "достигать целей намного легче! ❤️",
        reply_markup=MAIN_KEYBOARD,
    )


async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Доступ запрещён.")
        return

    await update.message.reply_text(
        "⚙️ ПАНЕЛЬ ОРГАНИЗАТОРА",
        reply_markup=ADMIN_KEYBOARD,
    )


# Второе сообщение отправляется отдельно через 15 секунд
async def send_confirm_message(
    bot,
    chat_id,
    campaign_id,
):
    await asyncio.sleep(15)

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ Я перешёл",
                callback_data=f"confirm:{campaign_id}",
            )
        ]
    ])

    try:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                "❤️ Надеемся, ты перешёл по ссылке!\n\n"
                "Вернись из Маркета и подтверди помощь.\n\n"
                "🎉 После подтверждения ты сможешь добавить "
                "свою ссылку и тоже получить поддержку команды!"
            ),
            reply_markup=keyboard,
        )
    except Exception as error:
        print("Ошибка отправки подтверждения:", error)


# Помощь участнику
async def help_member(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    campaign = active_campaign()

    if not campaign:
        await update.message.reply_text(
            "⏳ Сейчас нет активной акции. Загляни немного позже ❤️",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    user_id = update.effective_user.id

    # Создаём уникальную ссылку-переходник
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

    # В первом сообщении только одна кнопка
    market_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🛍 Перейти в Маркет",
                url=market_url,
            )
        ]
    ])

    await update.message.reply_text(
        "🔥 СЕЙЧАС ПОМОГАЕМ УЧАСТНИКУ!\n\n"
        f"👤 Участник: {campaign['owner']}\n\n"
        "❤️ Давайте поможем друг другу собрать переходы!\n\n"
        "1. Нажми «Перейти в Маркет».\n"
        "2. Перейди по ссылке участника.\n"
        "3. Вернись сюда и подожди 15 секунд.\n"
        "4. Нажми «Я перешёл», чтобы подтвердить помощь.\n\n"
        "🎉 После подтверждения ты сможешь добавить "
        "свою ссылку и тоже получить поддержку команды!\n\n"
        "🤝 Помогаем друг другу — вместе достигаем целей!",
        reply_markup=market_keyboard,
    )

    context.application.create_task(
        send_confirm_message(
            context.bot,
            update.effective_chat.id,
            campaign["id"],
        )
    )


# Подтверждение перехода
async def confirm(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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

    # Проверяем, зарегистрировал ли переход наш переходник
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
            "❤️ Сначала нажми «Перейти в Маркет», "
            "а затем возвращайся сюда!"
        )
        return

    # Записываем подтверждение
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

    context.user_data["can_submit_link"] = True

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔗 Добавить свою ссылку",
                callback_data="add_link",
            )
        ]
    ])

    await query.message.reply_text(
        "🎉 ОТЛИЧНО! ТЕПЕРЬ ТВОЯ ОЧЕРЕДЬ! ❤️\n\n"
        "❤️ Спасибо за помощь участнику!\n\n"
        "Твой переход подтверждён.\n\n"
        "🔗 Теперь ты можешь добавить свою ссылку "
        "на Яндекс Маркет!\n\n"
        "Отправь её сюда, и мы добавим тебя в очередь, "
        "чтобы другие участники тоже смогли тебе помочь! 🤝\n\n"
        "🔥 Вместе помогаем — вместе достигаем!",
        reply_markup=keyboard,
    )

    print(f"Подтверждений акции {campaign_id}: {len(rows)}")


# Нажатие кнопки добавления своей ссылки
async def add_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()

    if not context.user_data.get("can_submit_link"):
        await query.message.reply_text(
            "❤️ Сначала помоги участнику и подтверди переход."
        )
        return

    context.user_data["waiting_link"] = True

    await query.message.reply_text(
        "🔗 ТЕПЕРЬ ТВОЯ ОЧЕРЕДЬ ПОЛУЧАТЬ ПЕРЕХОДЫ! ❤️\n\n"
        "🔥 Не откладывай — отправляй свою ссылку на Яндекс "
        "Маркет прямо сейчас!\n\n"
        "Жми, копируй свою ссылку и присылай её сюда! "
        "Мы сохраним её, чтобы участники команды смогли "
        "помочь и тебе приблизиться к своей цели! 🤝\n\n"
        "ТВОЯ ССЫЛКА — ТВОЙ ШАНС ПОЛУЧИТЬ ПОДДЕРЖКУ! ❤️"
    )


async def add_campaign(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not is_admin(update.effective_user.id):
        return

    context.user_data["waiting_campaign"] = True

    await update.message.reply_text(
        "➕ Отправь имя и ссылку участника в одном сообщении.\n\n"
        "Пример:\n"
        "Имя | https://market.yandex.ru/cc/XXXXXXXX"
    )


async def save_campaign(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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
        f"✅ Участник добавлен!\n\n"
        f"👤 {owner}\n"
        "Статус: ожидает запуска.",
        reply_markup=ADMIN_KEYBOARD,
    )


async def show_archive(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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
    context: ContextTypes.DEFAULT_TYPE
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


async def start_campaign(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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


async def next_campaign(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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
        "⏭ Предыдущая акция завершена.\n\n"
        "🔥 Теперь помогаем участнику:\n"
        f"👤 {campaign['owner']}"
    )


async def general_stats(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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


async def show_queue(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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


async def my_stats(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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


# Сохранение ссылки участника + приглашение в группу
async def save_user_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user
    link = update.message.text.strip()

    if not context.user_data.get("can_submit_link"):
        context.user_data.pop("waiting_link", None)
        await update.message.reply_text(
            "❤️ Сначала помоги участнику и подтверди переход.",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    if not valid_market_link(link):
        await update.message.reply_text(
            "❗ Пришли полную ссылку Яндекс Маркета, "
            "начинающуюся с https://"
        )
        return

    # Сохраняем ссылку в Supabase
    api(
        "POST",
        "user_links",
        data={
            "user_id": user.id,
            "username": user.username,
            "owner": user.full_name,
            "link": link,
            "status": "pending",
        },
        prefer="return=minimal",
    )

    context.user_data.pop("waiting_link", None)
    context.user_data["can_submit_link"] = False

    # Первое сообщение — ссылка сохранена
    await update.message.reply_text(
        "🎉 ТВОЯ ССЫЛКА УЖЕ В КОМАНДЕ! ❤️\n\n"
        "Всё готово! Твоя ссылка сохранена.\n\n"
        "🤝 Теперь участники смогут помочь тебе собрать переходы "
        "и приблизиться к своей цели!\n\n"
        "🔥 Вместе помогаем — вместе достигаем!\n\n"
        "❤️ Теперь очередь команды поддержать тебя!",
        reply_markup=MAIN_KEYBOARD,
    )

    # Второе сообщение — приглашение в группу
    group_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "❤️ ВСТУПИТЬ В НАШУ ГРУППУ",
                url=GROUP_URL,
            )
        ]
    ])

    await update.message.reply_text(
        "🎉 ТЫ ТЕПЕРЬ ЧАСТЬ НАШЕЙ КОМАНДЫ! ❤️\n\n"
        "🔥 Твоя ссылка сохранена! Теперь пришло время получать поддержку!\n\n"
        "🤝 Присоединяйся к нашей группе, знакомься с участниками, "
        "общайся и помогай друг другу получать переходы!\n\n"
        "🛍 У нас главное — взаимопомощь, а не просто цифры!\n\n"
        "⚠️ ВАЖНО!\n"
        "🚫 Рассылки и рекламный спам запрещены!\n"
        "❤️ Только живое общение, взаимная поддержка "
        "и помощь друг другу!\n\n"
        "🔥 Чем больше нас — тем сильнее наша команда!\n\n"
        "👇 ЖДЁМ ТЕБЯ В НАШЕЙ КОМАНДЕ!",
        reply_markup=group_keyboard,
    )


async def receive_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    text = update.message.text.strip()
    user = update.effective_user
    user_id = user.id

    if context.user_data.get("waiting_campaign"):
        if not is_admin(user_id):
            context.user_data.pop("waiting_campaign", None)
            return

        await save_campaign(update, context)
        return

    if context.user_data.get("waiting_link"):
        await save_user_link(update, context)
        return

    if text == "🛍 Помочь участнику":
        await help_member(update, context)

    elif text == "📊 Моя статистика":
        await my_stats(update, context)

    elif text == "📖 Правила группы":
        await update.message.reply_text(
            "📖 ПРАВИЛА ГРУППЫ\n\n"
            "1. Помогаем участнику, который сейчас активен.\n"
            "2. Сначала нажимаем «Перейти в Маркет».\n"
            "3. Затем возвращаемся в бот и нажимаем «Я перешёл».\n"
            "4. Повторные подтверждения не учитываются.\n"
            "5. Подтверждение проверяется по регистрации перехода "
            "через наш переходник, но не гарантирует, что Яндекс "
            "засчитал переход.\n\n"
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
        CallbackQueryHandler(
            confirm,
            pattern=r"^confirm:\d+$",
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            select_archive_link,
            pattern=r"^archive:\d+$",
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            add_link,
            pattern=r"^add_link$",
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_text,
        )
    )

    print("Бот запущен!")
    app.run_polling()


if __name__ == "__main__":
    main()
