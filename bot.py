import os
import json
import logging
from datetime import timedelta

from dotenv import load_dotenv
from telegram import Update, ChatPermissions
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATA_FILE = "data.json"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"warnings": {}, "banned_words": {}}


def save_data(data: dict) -> None:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    member = await context.bot.get_chat_member(
        update.effective_chat.id, update.effective_user.id
    )
    return member.status in ("administrator", "creator")


async def resolve_target(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Return the target User from a reply or a numeric ID argument."""
    if update.message.reply_to_message:
        return update.message.reply_to_message.from_user
    if context.args:
        try:
            user_id = int(context.args[0])
            member = await context.bot.get_chat_member(
                update.effective_chat.id, user_id
            )
            return member.user
        except ValueError:
            logger.warning("resolve_target: '%s' is not a valid integer ID", context.args[0])
        except Exception as e:
            logger.warning("resolve_target: failed to fetch user %s: %s", context.args[0], e)
    return None


def parse_duration(text: str) -> int:
    """Parse a duration string into seconds.

    Supported suffixes: s (seconds), m (minutes), h (hours), d (days).
    A bare integer is treated as minutes.
    """
    text = text.strip().lower()
    if text.endswith("s"):
        return int(text[:-1])
    if text.endswith("m"):
        return int(text[:-1]) * 60
    if text.endswith("h"):
        return int(text[:-1]) * 3600
    if text.endswith("d"):
        return int(text[:-1]) * 86400
    return int(text) * 60  # bare number → minutes


def seconds_to_human(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} сек."
    if seconds < 3600:
        return f"{seconds // 60} мин."
    if seconds < 86400:
        return f"{seconds // 3600} ч."
    return f"{seconds // 86400} дн."


# ---------------------------------------------------------------------------
# /warn
# ---------------------------------------------------------------------------

async def warn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    target = await resolve_target(update, context)
    if not target:
        await update.message.reply_text(
            "❌ Укажите пользователя: ответьте на его сообщение или передайте ID."
        )
        return

    data = load_data()
    chat_id = str(update.effective_chat.id)
    user_id = str(target.id)

    data["warnings"].setdefault(chat_id, {})
    data["warnings"][chat_id][user_id] = (
        data["warnings"][chat_id].get(user_id, 0) + 1
    )
    count = data["warnings"][chat_id][user_id]
    save_data(data)

    await update.message.reply_text(
        f"⚠️ Пользователь {target.mention_html()} получил предупреждение.\n"
        f"Всего предупреждений: {count}",
        parse_mode="HTML",
    )


# ---------------------------------------------------------------------------
# /unwarn
# ---------------------------------------------------------------------------

async def unwarn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    target = await resolve_target(update, context)
    if not target:
        await update.message.reply_text(
            "❌ Укажите пользователя: ответьте на его сообщение или передайте ID."
        )
        return

    data = load_data()
    chat_id = str(update.effective_chat.id)
    user_id = str(target.id)

    current = data.get("warnings", {}).get(chat_id, {}).get(user_id, 0)
    if current == 0:
        await update.message.reply_text(
            f"ℹ️ У {target.mention_html()} нет предупреждений.", parse_mode="HTML"
        )
        return

    data["warnings"][chat_id][user_id] = current - 1
    if data["warnings"][chat_id][user_id] == 0:
        del data["warnings"][chat_id][user_id]
    save_data(data)

    await update.message.reply_text(
        f"✅ Предупреждение снято с {target.mention_html()}.", parse_mode="HTML"
    )


# ---------------------------------------------------------------------------
# /ban
# ---------------------------------------------------------------------------

async def ban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    target = await resolve_target(update, context)
    if not target:
        await update.message.reply_text(
            "❌ Укажите пользователя: ответьте на его сообщение или передайте ID."
        )
        return

    try:
        await context.bot.ban_chat_member(update.effective_chat.id, target.id)
        await update.message.reply_text(
            f"🔨 Пользователь {target.mention_html()} заблокирован.", parse_mode="HTML"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка: {e}")


# ---------------------------------------------------------------------------
# /unban
# ---------------------------------------------------------------------------

async def unban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    if not context.args:
        await update.message.reply_text("❌ Укажите ID пользователя: /unban <ID>")
        return

    try:
        user_id = int(context.args[0])
        await context.bot.unban_chat_member(update.effective_chat.id, user_id)
        await update.message.reply_text(f"✅ Пользователь {user_id} разблокирован.")
    except ValueError:
        await update.message.reply_text("❌ Некорректный ID пользователя.")
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка: {e}")


# ---------------------------------------------------------------------------
# /mute
# ---------------------------------------------------------------------------

async def mute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    target = None
    duration_seconds = 5 * 60  # default: 5 minutes

    if update.message.reply_to_message:
        target = update.message.reply_to_message.from_user
        if context.args:
            try:
                duration_seconds = parse_duration(context.args[0])
            except ValueError:
                await update.message.reply_text(
                    "❌ Некорректный формат времени. Примеры: 5m, 1h, 30s, 2d"
                )
                return
    elif context.args:
        try:
            user_id = int(context.args[0])
            member = await context.bot.get_chat_member(update.effective_chat.id, user_id)
            target = member.user
        except ValueError:
            await update.message.reply_text("❌ Некорректный ID пользователя — ожидается число.")
            return
        except Exception as e:
            logger.warning("mute: failed to fetch user %s: %s", context.args[0], e)
            await update.message.reply_text("❌ Не удалось найти пользователя по указанному ID.")
            return
        if len(context.args) > 1:
            try:
                duration_seconds = parse_duration(context.args[1])
            except ValueError:
                await update.message.reply_text(
                    "❌ Некорректный формат времени. Примеры: 5m, 1h, 30s, 2d"
                )
                return

    if not target:
        await update.message.reply_text(
            "❌ Укажите пользователя: ответьте на его сообщение или передайте ID."
        )
        return

    try:
        muted_permissions = ChatPermissions(can_send_messages=False)
        until_date = update.message.date + timedelta(seconds=duration_seconds)
        await context.bot.restrict_chat_member(
            update.effective_chat.id,
            target.id,
            permissions=muted_permissions,
            until_date=until_date,
        )
        await update.message.reply_text(
            f"🔇 Пользователь {target.mention_html()} замучен на "
            f"{seconds_to_human(duration_seconds)}.",
            parse_mode="HTML",
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка: {e}")


# ---------------------------------------------------------------------------
# /unmute
# ---------------------------------------------------------------------------

async def unmute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    target = await resolve_target(update, context)
    if not target:
        await update.message.reply_text(
            "❌ Укажите пользователя: ответьте на его сообщение или передайте ID."
        )
        return

    try:
        full_permissions = ChatPermissions(
            can_send_messages=True,
            can_send_polls=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True,
            can_change_info=False,
            can_invite_users=True,
            can_pin_messages=False,
        )
        await context.bot.restrict_chat_member(
            update.effective_chat.id,
            target.id,
            permissions=full_permissions,
        )
        await update.message.reply_text(
            f"🔊 Пользователь {target.mention_html()} размучен.", parse_mode="HTML"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка: {e}")


# ---------------------------------------------------------------------------
# /add_word
# ---------------------------------------------------------------------------

async def add_word(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    if not context.args:
        await update.message.reply_text("❌ Укажите слово: /add_word <слово>")
        return

    word = context.args[0].lower()
    data = load_data()
    chat_id = str(update.effective_chat.id)
    data["banned_words"].setdefault(chat_id, [])

    if word in data["banned_words"][chat_id]:
        await update.message.reply_text(f"ℹ️ Слово «{word}» уже в списке.")
        return

    data["banned_words"][chat_id].append(word)
    save_data(data)
    await update.message.reply_text(f"✅ Слово «{word}» добавлено в список запрещённых.")


# ---------------------------------------------------------------------------
# /del_word
# ---------------------------------------------------------------------------

async def del_word(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    if not context.args:
        await update.message.reply_text("❌ Укажите слово: /del_word <слово>")
        return

    word = context.args[0].lower()
    data = load_data()
    chat_id = str(update.effective_chat.id)

    if word not in data.get("banned_words", {}).get(chat_id, []):
        await update.message.reply_text(f"ℹ️ Слово «{word}» не найдено в списке.")
        return

    data["banned_words"][chat_id].remove(word)
    save_data(data)
    await update.message.reply_text(f"✅ Слово «{word}» удалено из списка запрещённых.")


# ---------------------------------------------------------------------------
# /list_words
# ---------------------------------------------------------------------------

async def list_words(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await is_admin(update, context):
        await update.message.reply_text("❌ У вас нет прав для использования этой команды.")
        return

    data = load_data()
    chat_id = str(update.effective_chat.id)
    words = data.get("banned_words", {}).get(chat_id, [])

    if not words:
        await update.message.reply_text("ℹ️ Список запрещённых слов пуст.")
        return

    word_list = "\n".join(f"• {w}" for w in sorted(words))
    await update.message.reply_text(f"🚫 Запрещённые слова:\n{word_list}")


# ---------------------------------------------------------------------------
# /warns
# ---------------------------------------------------------------------------

async def warns(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    data = load_data()
    chat_id = str(update.effective_chat.id)

    # Show warnings for a specific user
    if update.message.reply_to_message or context.args:
        target = await resolve_target(update, context)
        if not target:
            await update.message.reply_text("❌ Не удалось найти пользователя.")
            return
        count = data.get("warnings", {}).get(chat_id, {}).get(str(target.id), 0)
        await update.message.reply_text(
            f"⚠️ Предупреждения {target.mention_html()}: {count}", parse_mode="HTML"
        )
        return

    # Show all warnings in the chat
    chat_warns = data.get("warnings", {}).get(chat_id, {})
    if not chat_warns:
        await update.message.reply_text("ℹ️ Нет активных предупреждений.")
        return

    lines = ["⚠️ <b>Предупреждения в чате:</b>"]
    for uid, count in chat_warns.items():
        try:
            member = await context.bot.get_chat_member(
                update.effective_chat.id, int(uid)
            )
            name = member.user.full_name
        except Exception:
            name = f"ID {uid}"
        lines.append(f"• {name}: {count}")

    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


# ---------------------------------------------------------------------------
# /help
# ---------------------------------------------------------------------------

HELP_TEXT = (
    "🤖 <b>Команды бота-модератора:</b>\n\n"
    "<b>Модерация пользователей:</b>\n"
    "/warn — выдать предупреждение\n"
    "/unwarn — снять предупреждение\n"
    "/ban — заблокировать пользователя\n"
    "/unban &lt;ID&gt; — разблокировать пользователя\n"
    "/mute [время] — замутить (по умолчанию 5 мин)\n"
    "/unmute — размутить\n\n"
    "<b>Управление словами:</b>\n"
    "/add_word &lt;слово&gt; — добавить запрещённое слово\n"
    "/del_word &lt;слово&gt; — удалить слово из списка\n"
    "/list_words — показать список запрещённых слов\n\n"
    "<b>Информация:</b>\n"
    "/warns [ID] — показать предупреждения\n"
    "/rules — правила чата\n"
    "/help — показать эту справку\n\n"
    "💡 <i>Форматы времени для /mute: 30s, 5m, 2h, 1d</i>\n"
    "💡 <i>Для большинства команд — ответьте на сообщение пользователя или укажите его ID.</i>"
)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(HELP_TEXT, parse_mode="HTML")


# ---------------------------------------------------------------------------
# /rules
# ---------------------------------------------------------------------------

RULES_TEXT = (
    "📋 <b>Правила чата:</b>\n\n"
    "1. Запрещён спам и флуд.\n"
    "2. Запрещена нецензурная лексика.\n"
    "3. Запрещена реклама без разрешения администрации.\n"
    "4. Уважайте других участников чата.\n"
    "5. Запрещён офтоп в тематических разделах.\n\n"
    "⚠️ За нарушение правил — предупреждение, мут или бан."
)


async def rules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(RULES_TEXT, parse_mode="HTML")


# ---------------------------------------------------------------------------
# Auto-filter messages containing banned words
# ---------------------------------------------------------------------------

async def filter_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    data = load_data()
    chat_id = str(update.effective_chat.id)
    banned_words = data.get("banned_words", {}).get(chat_id, [])

    if not banned_words:
        return

    text_lower = update.message.text.lower()
    for word in banned_words:
        if word in text_lower:
            try:
                await update.message.delete()
                user = update.effective_user
                await context.bot.send_message(
                    update.effective_chat.id,
                    f"🚫 Сообщение {user.mention_html()} удалено — содержит запрещённое слово.",
                    parse_mode="HTML",
                )
            except Exception as e:
                logger.warning("Не удалось удалить сообщение: %s", e)
            return


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    if not BOT_TOKEN:
        raise ValueError(
            "BOT_TOKEN не задан. Создайте файл .env с содержимым: BOT_TOKEN=ваш_токен"
        )

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("warn", warn))
    app.add_handler(CommandHandler("unwarn", unwarn))
    app.add_handler(CommandHandler("ban", ban))
    app.add_handler(CommandHandler("unban", unban))
    app.add_handler(CommandHandler("mute", mute))
    app.add_handler(CommandHandler("unmute", unmute))
    app.add_handler(CommandHandler("add_word", add_word))
    app.add_handler(CommandHandler("del_word", del_word))
    app.add_handler(CommandHandler("list_words", list_words))
    app.add_handler(CommandHandler("warns", warns))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, filter_message))

    logger.info("Бот запущен. Нажмите Ctrl+C для остановки.")
    app.run_polling()


if __name__ == "__main__":
    main()
