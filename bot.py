"""Telegram-бот уникализатор вертикальных видео."""
import asyncio
import logging
import os
import uuid

from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
    BotCommand,
    BotCommandScopeDefault,
    TelegramObject,
)

from config import (
    BOT_TOKEN, MAX_FILE_SIZE_MB, MAX_DURATION_SEC,
    PRESETS, DEFAULT_PRESET, TMP_DIR,
    ALLOWED_USER_IDS, ADMIN_USER_ID,
)
from processor.video import process_video
from processor.analyzer import compare_videos

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("bot")

# Пресет пользователя: {user_id: preset_key}
user_presets: dict[int, str] = {}


class AccessMiddleware(BaseMiddleware):
    """Блокирует всех, кого нет в ALLOWED_USER_IDS. Команда /myid работает для всех."""

    def __init__(self, allowed_ids: set):
        self.allowed = allowed_ids
        self.notified = set()  # чтобы не уведомлять админа повторно

    async def __call__(self, handler, event: TelegramObject, data: dict):
        user = getattr(event, "from_user", None)
        if user is None:
            return await handler(event, data)

        uid = user.id

        # /myid разрешён всегда — чтобы пользователь мог узнать свой ID
        text = getattr(event, "text", "") or ""
        if text.startswith("/myid"):
            return await handler(event, data)

        # Если whitelist пуст — доступ ЗАКРЫТ для всех (безопасный режим)
        if not self.allowed:
            if isinstance(event, Message):
                await event.answer("⛔ Бот в режиме whitelist. Обратись к администратору.")
            logger.warning("Access denied (empty whitelist): user_id=%s @%s", uid, user.username)
            return

        if uid not in self.allowed:
            if isinstance(event, Message):
                await event.answer(
                    f"⛔ Доступ запрещён.\nВаш ID: <code>{uid}</code>\n"
                    "Попросите администратора добавить вас в whitelist.",
                    parse_mode="HTML",
                )
            logger.warning("Access denied: user_id=%s @%s", uid, user.username)

            # Уведомляем админа один раз про каждого нового
            if ADMIN_USER_ID and uid not in self.notified:
                self.notified.add(uid)
                try:
                    bot: Bot = data["bot"]
                    await bot.send_message(
                        ADMIN_USER_ID,
                        f"🔔 Попытка доступа\nID: <code>{uid}</code>\n"
                        f"Username: @{user.username or '—'}\n"
                        f"Имя: {user.full_name}",
                        parse_mode="HTML",
                    )
                except Exception:
                    logger.exception("admin notify failed")
            return

        return await handler(event, data)

# Состояние пользователя для /check: {user_id: {"stage": "awaiting_a"|"awaiting_b", "path_a": "..."}}
check_state: dict[int, dict] = {}


def get_preset_kb() -> InlineKeyboardMarkup:
    """Клавиатура выбора пресета."""
    rows = [
        [
            InlineKeyboardButton(text="🟢 Лёгкий", callback_data="preset:light"),
            InlineKeyboardButton(text="🟡 Средний", callback_data="preset:medium"),
            InlineKeyboardButton(text="🔴 Жёсткий", callback_data="preset:hard"),
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


HELP_TEXT = (
    "📚 <b>Справка по боту</b>\n\n"
    "Я уникализирую вертикальные видео для TikTok / Reels / Shorts — "
    "меняю хэш файла, pHash кадров, аудио-отпечаток и метаданные, "
    "сохраняя визуальное качество.\n\n"
    "<b>Как пользоваться:</b>\n"
    "1. Выбери пресет через /preset\n"
    "2. Пришли вертикальное видео\n"
    "3. Получи уникальную версию\n\n"
    "<b>Пресеты:</b>\n"
    "🟢 <b>Лёгкий</b> — минимум изменений, картинка 1-в-1\n"
    "🟡 <b>Средний</b> — оптимальный баланс (по умолчанию)\n"
    "🔴 <b>Жёсткий</b> — максимум ломает сигнатуры платформ\n\n"
    "<b>Команды:</b>\n"
    "/start — приветствие и выбор пресета\n"
    "/preset — сменить уровень уникализации\n"
    "/check — сравнить оригинал и результат (доказательство работы)\n"
    "/cancel — отменить режим /check\n"
    "/help — эта справка\n\n"
    f"<b>Лимиты:</b> до {MAX_FILE_SIZE_MB} МБ, до {MAX_DURATION_SEC} сек."
)


async def cmd_start(message: Message):
    text = (
        "👋 Привет! Я уникализатор вертикальных видео для TikTok / Reels / Shorts.\n\n"
        "📤 Пришли видео — верну уникальную версию (визуально почти идентичную).\n\n"
        f"⚙️ Текущий пресет: <b>{PRESETS[user_presets.get(message.from_user.id, DEFAULT_PRESET)].name}</b>\n\n"
        "Напиши /help, чтобы узнать подробнее.\n\n"
        "Выбери уровень уникализации:"
    )
    await message.answer(text, reply_markup=get_preset_kb(), parse_mode="HTML")


async def cmd_help(message: Message):
    await message.answer(HELP_TEXT, parse_mode="HTML")


async def cmd_myid(message: Message):
    """Возвращает Telegram ID пользователя. Работает даже без whitelist."""
    u = message.from_user
    await message.answer(
        f"🆔 Ваш Telegram ID: <code>{u.id}</code>\n"
        f"Username: @{u.username or '—'}\n"
        f"Имя: {u.full_name}",
        parse_mode="HTML",
    )


async def cmd_preset(message: Message):
    await message.answer("Выбери пресет:", reply_markup=get_preset_kb())


async def on_preset_chosen(cb: CallbackQuery):
    key = cb.data.split(":", 1)[1]
    if key not in PRESETS:
        await cb.answer("Неизвестный пресет")
        return
    user_presets[cb.from_user.id] = key
    await cb.answer(f"Установлен: {PRESETS[key].name}")
    await cb.message.answer(f"✅ Пресет: <b>{PRESETS[key].name}</b>", parse_mode="HTML")


async def cmd_check(message: Message):
    """Включает режим сравнения двух видео."""
    uid = message.from_user.id
    _cleanup_check_state(uid)
    check_state[uid] = {"stage": "awaiting_a", "path_a": None}
    await message.answer(
        "🔍 <b>Режим сравнения</b>\n\n"
        "Пришли <b>первое</b> видео (оригинал).\n"
        "Затем пришли <b>второе</b> (уникализированное).\n\n"
        "Для отмены — /cancel",
        parse_mode="HTML",
    )


async def cmd_cancel(message: Message):
    uid = message.from_user.id
    if uid in check_state:
        _cleanup_check_state(uid)
        await message.answer("❎ Сравнение отменено.")
    else:
        await message.answer("Нечего отменять.")


def _cleanup_check_state(uid: int):
    st = check_state.pop(uid, None)
    if st:
        _safe_remove(st.get("path_a"))


def _extract_video(message: Message):
    """Возвращает объект video/document с видео или None."""
    return message.video or (
        message.document
        if message.document and (message.document.mime_type or "").startswith("video/")
        else None
    )


async def _download_video(bot: Bot, video, prefix: str = "in") -> str:
    path = os.path.join(TMP_DIR, f"{prefix}_{uuid.uuid4().hex}.mp4")
    file = await bot.get_file(video.file_id)
    await bot.download_file(file.file_path, destination=path)
    return path


async def on_video(message: Message, bot: Bot):
    uid = message.from_user.id
    video = _extract_video(message)
    if not video:
        await message.answer("⚠️ Пришли видео файлом или как видео-сообщение.")
        return

    # Проверки размера/длительности
    if video.file_size and video.file_size > MAX_FILE_SIZE_MB * 1024 * 1024:
        await message.answer(f"⚠️ Файл слишком большой. Лимит: {MAX_FILE_SIZE_MB} МБ.")
        return
    duration = getattr(video, "duration", None)
    if duration and duration > MAX_DURATION_SEC:
        await message.answer(f"⚠️ Видео слишком длинное. Лимит: {MAX_DURATION_SEC} сек.")
        return

    # Если пользователь в режиме /check — отправляем туда
    if uid in check_state:
        await _handle_check_video(message, bot, video)
        return

    # Обычный режим — уникализация
    await _handle_uniqueize(message, bot, video)


async def _handle_uniqueize(message: Message, bot: Bot, video):
    preset_key = user_presets.get(message.from_user.id, DEFAULT_PRESET)
    preset = PRESETS[preset_key]

    status = await message.answer("⏳ Загружаю видео…")

    try:
        input_path = await _download_video(bot, video, prefix="in")
    except Exception as e:
        logger.exception("download failed")
        await status.edit_text(f"❌ Ошибка загрузки: {e}")
        return

    await status.edit_text(f"🔧 Обработка ({preset.name})…")

    try:
        output_path, params = await process_video(input_path, preset)
    except Exception as e:
        logger.exception("processing failed")
        await status.edit_text(f"❌ Ошибка обработки: {e}")
        _safe_remove(input_path)
        return

    await status.edit_text("📤 Отправляю результат…")

    try:
        await message.answer_video(
            FSInputFile(output_path),
            caption=(
                f"✅ Готово ({preset.name})\n"
                f"<code>speed={params.speed:.3f} | pitch={params.pitch:.3f} | "
                f"zoom={params.zoom:.3f} | rot={params.rotate_deg:.2f}°</code>"
            ),
            parse_mode="HTML",
        )
        await status.delete()
    except Exception as e:
        logger.exception("send failed")
        await status.edit_text(f"❌ Ошибка отправки: {e}")
    finally:
        _safe_remove(input_path)
        _safe_remove(output_path)


async def _handle_check_video(message: Message, bot: Bot, video):
    uid = message.from_user.id
    state = check_state.get(uid)
    if not state:
        return

    if state["stage"] == "awaiting_a":
        status = await message.answer("⏳ Загружаю первое видео…")
        try:
            path_a = await _download_video(bot, video, prefix="cmp_a")
        except Exception as e:
            logger.exception("download A failed")
            await status.edit_text(f"❌ Ошибка загрузки: {e}")
            _cleanup_check_state(uid)
            return
        state["path_a"] = path_a
        state["stage"] = "awaiting_b"
        await status.edit_text("✅ Первое видео получено. Теперь пришли <b>второе</b> (уникализированное).",
                               parse_mode="HTML")
        return

    if state["stage"] == "awaiting_b":
        status = await message.answer("⏳ Загружаю второе видео и запускаю анализ…")
        path_b = None
        try:
            path_b = await _download_video(bot, video, prefix="cmp_b")
        except Exception as e:
            logger.exception("download B failed")
            await status.edit_text(f"❌ Ошибка загрузки: {e}")
            _cleanup_check_state(uid)
            return

        try:
            await status.edit_text("🔬 Сравниваю (хэши, pHash кадров, аудио)…")
            report = await compare_videos(state["path_a"], path_b)
            await status.edit_text(report.render(), parse_mode="HTML")
        except Exception as e:
            logger.exception("compare failed")
            await status.edit_text(f"❌ Ошибка анализа: {e}")
        finally:
            _safe_remove(state.get("path_a"))
            _safe_remove(path_b)
            check_state.pop(uid, None)


def _safe_remove(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


async def set_bot_commands(bot: Bot):
    """Регистрирует меню команд, которое отображается в клиенте Telegram."""
    commands = [
        BotCommand(command="start",  description="🚀 Запуск и выбор пресета"),
        BotCommand(command="preset", description="⚙️ Сменить уровень уникализации"),
        BotCommand(command="check",  description="🔍 Сравнить оригинал и результат"),
        BotCommand(command="cancel", description="❎ Отменить текущее действие"),
        BotCommand(command="help",   description="📚 Справка и как пользоваться"),
        BotCommand(command="myid",   description="🆔 Мой Telegram ID"),
    ]
    await bot.set_my_commands(commands, scope=BotCommandScopeDefault())


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is empty. Fill .env file.")

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    # Middleware доступа по whitelist — регистрируем ДО хендлеров
    access_mw = AccessMiddleware(ALLOWED_USER_IDS)
    dp.message.middleware(access_mw)
    dp.callback_query.middleware(access_mw)

    dp.message.register(cmd_start, Command("start"))
    dp.message.register(cmd_help, Command("help"))
    dp.message.register(cmd_myid, Command("myid"))
    dp.message.register(cmd_preset, Command("preset"))
    dp.message.register(cmd_check, Command("check"))
    dp.message.register(cmd_cancel, Command("cancel"))
    dp.callback_query.register(on_preset_chosen, F.data.startswith("preset:"))
    dp.message.register(on_video, F.video | F.document)

    logger.info("Whitelist: %s", sorted(ALLOWED_USER_IDS) or "EMPTY (access closed)")

    await set_bot_commands(bot)
    logger.info("Bot commands menu registered")
    logger.info("Bot started")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
