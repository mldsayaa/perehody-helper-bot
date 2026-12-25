
import os
import asyncio
import logging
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

# =========================
# НАСТРОЙКИ
# =========================

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_IDS = {
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}

GROUP_URL = "https://t.me/pomoshhhhp"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

# =========================
# ДАННЫЕ В ПАМЯТИ
# =========================

campaigns = []
active_campaign_index = None
next_campaign_index = 0

admin_states = {}
followup_tasks = {}

# =========================
# КНОПКИ
# =========================

main_keyboard = ReplyKeyboardMarkup(
    [
        ["🛍 Помочь участнику"],
        ["📖 Правила группы"],
    ],
    resize_keyboard=True,
)

admin_keyboard = ReplyKeyboardMarkup(
    [
        ["➕ Добавить новую ссылку"],
        ["🚀 Запустить ссылку"],
        ["⏭ Следующая ссылка"],
        ["⏸ Остановить переходы"],
        ["👥 Очередь ссылок"],
        ["⬅️ Главное меню"],
    ],
    resize_keyboard=True,
)

# =========================
# ПРОВЕРКА ССЫЛКИ
# =========================

def valid_market_link(link):
    try:
        parsed = urlparse(link.strip())

        if parsed.scheme != "https":
            return False

        host = (parsed.hostname or "").lower()

        allowed_domains = (
            "yandex.ru",
            "yandex.com",
            "ya.cc",
        )

        return any(
            host == domain or host.endswith("." + domain)
            for domain in allowed_domains
        )

    except Exception:
        return False


# =========================
# СТАРТ
# =========================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    context.user_data.clear()

    await update.message.reply_text(
        "❤️ ДОБРО ПОЖАЛОВАТЬ В НАШУ КОМАНДУ!\n\n"
        "Здесь мы помогаем друг другу получать переходы "
        "по ссылкам Яндекс Маркета.\n\n"
        "🤝 Выбирай участника, переходи по его ссылке "
        "и помогай команде!",
        reply_markup=main_keyboard,
    )


# =========================
# АДМИН-ПАНЕЛЬ
# =========================

async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user_id = update.effective_user.id

    if user_id not in ADMIN_IDS:
        await update.message.reply_text("У тебя нет доступа.")
        return

    admin_states.pop(user_id, None)

    await update.message.reply_text(
        "⚙️ ПАНЕЛЬ АДМИНИСТРАТОРА\n\n"
        "Выбери нужное действие:",
        reply_markup=admin_keyboard,
    )


# =========================
# ПОМОЩЬ УЧАСТНИКУ
# =========================

async def help_member(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    global active_campaign_index

    if active_campaign_index is None:
        await update.message.reply_text(
            "❤️ Сейчас нет активной ссылки.\n\n"
            "Попробуй немного позже!",
            reply_markup=main_keyboard,
        )
        return

    if active_campaign_index >= len(campaigns):
        await update.message.reply_text(
            "Сейчас нет активной ссылки.",
            reply_markup=main_keyboard,
        )
        return

    campaign = campaigns[active_campaign_index]

    user_id = update.effective_user.id
    chat_id = update.effective_chat.id

    old_task = followup_tasks.get(user_id)

    if old_task:
        old_task.cancel()

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🛍 Перейти в Маркет",
                    url=campaign["link"],
                )
            ]
        ]
    )

    await update.message.reply_text(
        "🔥 СЕЙЧАС ПОМОГАЕМ УЧАСТНИКУ!\n\n"
        f"👤 Участник: {campaign['name']}\n\n"
        "1. Нажми «Перейти в Маркет».\n"
        "2. Перейди по ссылке.\n"
        "3. Вернись сюда и подтверди помощь.\n\n"
        "❤️ После подтверждения ты тоже сможешь "
        "добавить свою ссылку и получить поддержку команды!",
        reply_markup=keyboard,
    )

    task = context.application.create_task(
        send_confirm_message(
            context,
            chat_id,
            user_id,
        )
    )

    followup_tasks[user_id] = task


# =========================
# СООБЩЕНИЕ ЧЕРЕЗ 15 СЕКУНД
# =========================

async def send_confirm_message(
    context,
    chat_id,
    user_id,
):
    try:
        await asyncio.sleep(15)

        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "✅ Я перешёл",
                        callback_data="confirm",
                    )
                ]
            ]
        )

        await context.bot.send_message(
            chat_id=chat_id,
            text=(
                "❤️ Надеемся, ты перешёл по ссылке!\n\n"
                "Вернись из Маркета и подтверди помощь.\n\n"
                "🎉 После подтверждения ты сможешь "
                "добавить свою ссылку и тоже получить "
                "поддержку команды!"
            ),
            reply_markup=keyboard,
        )

    except asyncio.CancelledError:
        pass

    except Exception:
        logging.exception("Ошибка отправки сообщения")


# =========================
# ПОДТВЕРЖДЕНИЕ ПЕРЕХОДА
# =========================

async def confirm(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id

    context.user_data["can_submit_link"] = True

    await query.edit_message_reply_markup(
        reply_markup=None
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🔗 Добавить свою ссылку",
                    callback_data="add_user_link",
                )
            ]
        ]
    )

    await query.message.reply_text(
        "🎉 ОТЛИЧНО! ТЕПЕРЬ ТВОЯ ОЧЕРЕДЬ! ❤️\n\n"
        "❤️ Спасибо за помощь участнику!\n\n"
        "Твой переход подтверждён.\n\n"
        "🔗 Теперь ты можешь добавить свою ссылку "
        "на Яндекс Маркет!\n\n"
        "Отправь её сюда, и мы проверим ссылку, "
        "чтобы ты тоже мог получить поддержку команды! 🤝\n\n"
        "🔥 Вместе помогаем — вместе достигаем!",
        reply_markup=keyboard,
    )


# =========================
# ДОБАВЛЕНИЕ СВОЕЙ ССЫЛКИ
# =========================

async def add_user_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    if not context.user_data.get("can_submit_link"):
        await query.message.reply_text(
            "Сначала подтверди помощь участнику."
        )
        return

    context.user_data["waiting_for_user_link"] = True

    await query.message.reply_text(
        "🔗 ТЕПЕРЬ ТВОЯ ОЧЕРЕДЬ ПОЛУЧАТЬ ПЕРЕХОДЫ! ❤️\n\n"
        "🔥 Не откладывай — отправляй свою ссылку "
        "на Яндекс Маркет прямо сейчас!\n\n"
        "Жми, копируй свою ссылку и присылай её сюда! "
        "Мы проверим её формат, чтобы участники команды "
        "смогли помочь и тебе приблизиться к своей цели! 🤝\n\n"
        "ТВОЯ ССЫЛКА — ТВОЙ ШАНС ПОЛУЧИТЬ ПОДДЕРЖКУ! ❤️"
    )


async def save_user_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not context.user_data.get("waiting_for_user_link"):
        return

    link = update.message.text.strip()

    if not valid_market_link(link):
        await update.message.reply_text(
            "❌ Похоже, это не ссылка Яндекс Маркета.\n\n"
            "Отправь правильную ссылку ещё раз."
        )
        return

    # Ссылка проверяется, но нигде не сохраняется.
    context.user_data["waiting_for_user_link"] = False
    context.user_data["can_submit_link"] = False

    await update.message.reply_text(
        "🎉 ТВОЯ ССЫЛКА УЖЕ В КОМАНДЕ! ❤️\n\n"
        "Всё готово! Твоя ссылка принята.\n\n"
        "🤝 Теперь участники смогут помочь тебе "
        "собрать переходы и приблизиться к своей цели!\n\n"
        "🔥 Вместе помогаем — вместе достигаем!\n\n"
        "❤️ Теперь очередь команды поддержать тебя!",
        reply_markup=main_keyboard,
    )

    group_keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "❤️ ВСТУПИТЬ В НАШУ ГРУППУ ❤️",
                    url=GROUP_URL,
                )
            ]
        ]
    )

    await update.message.reply_text(
        "🎉 ТЫ ТЕПЕРЬ ЧАСТЬ НАШЕЙ КОМАНДЫ! ❤️\n\n"
        "🔥 Твоя ссылка принята! Теперь пришло время получать поддержку!\n\n"
        "🤝 Присоединяйся к нашей группе, знакомься с участниками, "
        "общайся и помогай друг другу получать переходы!\n\n"
        "🛍 У нас главное — взаимопомощь, а не просто цифры!\n\n"
        "⚠️ ВАЖНО!\n"
        "🚫 Рассылки и рекламный спам запрещены!\n\n"
        "❤️ Только живое общение, взаимная поддержка "
        "и помощь друг другу!\n\n"
        "🔥 Чем больше нас — тем сильнее наша команда!\n\n"
        "👇 ЖДЁМ ТЕБЯ В НАШЕЙ КОМАНДЕ!",
        reply_markup=group_keyboard,
    )


# =========================
# АДМИН: ДОБАВИТЬ ССЫЛКУ
# =========================

async def add_campaign_start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user_id = update.effective_user.id

    if user_id not in ADMIN_IDS:
        return

    admin_states[user_id] = "campaign_name"

    await update.message.reply_text(
        "✏️ Отправь имя участника:"
    )


async def save_campaign(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
):
    global campaigns

    state = admin_states.get(user_id)

    if state == "campaign_name":
        admin_states[user_id] = {
            "state": "campaign_link",
            "name": update.message.text.strip(),
        }

        await update.message.reply_text(
            "🔗 Теперь отправь ссылку Яндекс Маркета:"
        )
        return

    if isinstance(state, dict) and state.get("state") == "campaign_link":
        link = update.message.text.strip()

        if not valid_market_link(link):
            await update.message.reply_text(
                "❌ Неправильная ссылка.\n\n"
                "Отправь ссылку Яндекс Маркета ещё раз."
            )
            return

        campaigns.append(
            {
                "name": state["name"],
                "link": link,
            }
        )

        admin_states.pop(user_id, None)

        await update.message.reply_text(
            "✅ Ссылка добавлена в очередь!\n\n"
            f"👤 Участник: {state['name']}\n\n"
            "Чтобы показать её участникам, нажми "
            "«🚀 Запустить ссылку».",
            reply_markup=admin_keyboard,
        )


# =========================
# АДМИН: ЗАПУСТИТЬ ССЫЛКУ
# =========================

async def start_campaign(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    global active_campaign_index
    global next_campaign_index

    if update.effective_user.id not in ADMIN_IDS:
        return

    if not campaigns:
        await update.message.reply_text(
            "Очередь пока пустая."
        )
        return

    if active_campaign_index is not None:
        campaign = campaigns[active_campaign_index]

        await update.message.reply_text(
            "Уже есть активная ссылка:\n"
            f"👤 {campaign['name']}\n\n"
            "Для смены нажми «⏭ Следующая ссылка»."
        )
        return

    if next_campaign_index >= len(campaigns):
        await update.message.reply_text(
            "Все ссылки из очереди уже использованы."
        )
        return

    active_campaign_index = next_campaign_index

    campaign = campaigns[active_campaign_index]

    await update.message.reply_text(
        "🚀 ССЫЛКА ЗАПУЩЕНА!\n\n"
        f"👤 Участник: {campaign['name']}\n\n"
        "Теперь участники могут помогать ему.",
        reply_markup=admin_keyboard,
    )


# =========================
# АДМИН: СЛЕДУЮЩАЯ ССЫЛКА
# =========================

async def next_campaign(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    global active_campaign_index
    global next_campaign_index

    if update.effective_user.id not in ADMIN_IDS:
        return

    if not campaigns:
        await update.message.reply_text(
            "Очередь пока пустая."
        )
        return

    if active_campaign_index is not None:
        next_campaign_index = active_campaign_index + 1

    active_campaign_index = None

    if next_campaign_index >= len(campaigns):
        await update.message.reply_text(
            "Все ссылки из очереди закончились.",
            reply_markup=admin_keyboard,
        )
        return

    active_campaign_index = next_campaign_index

    campaign = campaigns[active_campaign_index]

    await update.message.reply_text(
        "⏭ ЗАПУЩЕН СЛЕДУЮЩИЙ УЧАСТНИК!\n\n"
        f"👤 Участник: {campaign['name']}",
        reply_markup=admin_keyboard,
    )


# =========================
# АДМИН: ОСТАНОВИТЬ
# =========================

async def stop_campaign(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    global active_campaign_index

    if update.effective_user.id not in ADMIN_IDS:
        return

    active_campaign_index = None

    await update.message.reply_text(
        "⏸ Переходы остановлены.\n\n"
        "Чтобы снова запустить ссылку, нажми "
        "«🚀 Запустить ссылку».",
        reply_markup=admin_keyboard,
    )


# =========================
# АДМИН: ОЧЕРЕДЬ
# =========================

async def show_queue(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if update.effective_user.id not in ADMIN_IDS:
        return

    if not campaigns:
        await update.message.reply_text(
            "👥 Очередь пока пустая."
        )
        return

    lines = ["👥 ОЧЕРЕДЬ ССЫЛОК:\n"]

    for index, campaign in enumerate(campaigns):
        if index == active_campaign_index:
            status = "🟢 АКТИВНА"
        elif index < next_campaign_index:
            status = "✅ Завершена"
        else:
            status = "⏳ Ожидает"

        lines.append(
            f"{index + 1}. {campaign['name']} — {status}"
        )

    await update.message.reply_text(
        "\n".join(lines),
        reply_markup=admin_keyboard,
    )


# =========================
# ПРАВИЛА ГРУППЫ
# =========================

async def show_rules(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text(
        "📖 ПРАВИЛА НАШЕЙ КОМАНДЫ ❤️\n\n"
        "1. Помогаем друг другу переходами.\n"
        "2. Уважаем всех участников команды.\n"
        "3. Не отправляем рекламные рассылки и спам.\n"
        "4. Не публикуем посторонние ссылки.\n"
        "5. Соблюдаем взаимопомощь и доброжелательность.\n\n"
        "🤝 Вместе помогаем — вместе достигаем!",
        reply_markup=main_keyboard,
    )


# =========================
# ОБРАБОТКА ТЕКСТА
# =========================

async def receive_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user_id = update.effective_user.id
    message = update.message.text.strip()

    if user_id in ADMIN_IDS:
        state = admin_states.get(user_id)

        if state == "campaign_name" or isinstance(state, dict):
            await save_campaign(update, context, user_id)
            return

        if message == "➕ Добавить новую ссылку":
            await add_campaign_start(update, context)
            return

        if message == "🚀 Запустить ссылку":
            await start_campaign(update, context)
            return

        if message == "⏭ Следующая ссылка":
            await next_campaign(update, context)
            return

        if message == "⏸ Остановить переходы":
            await stop_campaign(update, context)
            return

        if message == "👥 Очередь ссылок":
            await show_queue(update, context)
            return

        if message == "⬅️ Главное меню":
            admin_states.pop(user_id, None)

            await update.message.reply_text(
                "Главное меню:",
                reply_markup=main_keyboard,
            )
            return

    if context.user_data.get("waiting_for_user_link"):
        await save_user_link(update, context)
        return

    if message == "🛍 Помочь участнику":
        await help_member(update, context)
        return

    if message == "📖 Правила группы":
        await show_rules(update, context)
        return


# =========================
# CALLBACK-КНОПКИ
# =========================

async def callbacks(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query

    if query.data == "confirm":
        await confirm(update, context)
        return

    if query.data == "add_user_link":
        await add_user_link(update, context)
        return


# =========================
# ЗАПУСК БОТА
# =========================

def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    if not ADMIN_IDS:
        raise RuntimeError("Не заданы ADMIN_IDS")

    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("admin", admin_command))

    application.add_handler(
        CallbackQueryHandler(callbacks)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_text,
        )
    )

    application.run_polling()


if __name__ == "__main__":
    main()
