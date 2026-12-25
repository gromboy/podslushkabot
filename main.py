import json
import hashlib
import logging
import time
import datetime as dt
import asyncio
from typing import Optional

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    InputMediaPhoto,
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
)
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from telegram.error import TelegramError, RetryAfter, TimedOut, NetworkError, BadRequest, Forbidden
import os
from pathlib import Path
import io
import re

from dotenv import load_dotenv

from card_renderer import DEFAULT_THEME, THEMES, render_cards

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("podslushkabot")

BASE_DIR = Path(__file__).resolve().parent


def _resolve_data_dir() -> Path:
    env_dir = os.getenv("DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    data_mount = Path("/data")
    if data_mount.is_dir() and os.access(data_mount, os.W_OK):
        return data_mount
    return BASE_DIR


DATA_DIR = _resolve_data_dir()
ENV_PATH = BASE_DIR / ".env"
DATA_FILE = DATA_DIR / "users_data.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
BANS_FILE = DATA_DIR / "bans.json"

BAN_DURATION_SECONDS = 3 * 3600
BROADCAST_CONCURRENCY = 10
ALBUM_DEBOUNCE_SECONDS = 0.8
ALBUM_MAX_WAIT_SECONDS = 4.0

BTN_SEND = "✉️ Отправить сообщение"
BTN_CANCEL = "❌ Отмена"
BTN_HELP = "ℹ️ Помощь"
BTN_THEME = "🎨 Тема канала"

users_data = []
pending_messages = set()
settings = {"theme": DEFAULT_THEME}
bans = {}
_ban_salt = ""
pending_albums = {}
rejected_media_groups = {}
_background_tasks = set()

USER_COMMANDS = [
    BotCommand("send", "Отправить анонимное сообщение или фото"),
    BotCommand("help", "Справка о боте"),
]
ADMIN_COMMANDS = [
    BotCommand("send", "Отправить анонимное сообщение или фото"),
    BotCommand("theme", "Выбрать тему карточек канала"),
    BotCommand("admin", "Управление правами администратора"),
    BotCommand("help", "Справка о боте"),
]

help_text = (
    "Это бот подслушки для анонимных сообщений.\n\n"
    "Здесь можно анонимно отправить админам текст, фото или целый альбом — "
    "просто нажмите «✉️ Отправить сообщение» внизу или введите /send.\n\n"
    "По любым вопросам и предложениям пишите в сообщения канала. Приятного пользования!"
)


def log(a):
    logger.info(a)


def build_main_keyboard(user_id: int) -> ReplyKeyboardMarkup:
    if user_id in users_data:
        rows = [[BTN_SEND], [BTN_THEME, BTN_HELP]]
    else:
        rows = [[BTN_SEND], [BTN_HELP]]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)


def build_sending_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True, is_persistent=True)


def load_bans():
    global bans
    if BANS_FILE.exists():
        try:
            with open(BANS_FILE, 'r', encoding='utf-8') as file:
                loaded = json.load(file)
            now = time.time()
            bans = {
                str(k): float(v)
                for k, v in loaded.items()
                if isinstance(v, (int, float)) and float(v) > now
            }
        except (OSError, json.JSONDecodeError, AttributeError, ValueError):
            bans = {}
    else:
        bans = {}
    logger.info('Bans loaded (%d active)', len(bans))


def save_bans():
    BANS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(BANS_FILE, 'w', encoding='utf-8') as file:
        json.dump(bans, file, indent=4)
    logger.info('Bans saved (%d active)', len(bans))


def get_sender_hash(user_id: int) -> str:
    return hashlib.blake2b(f"{_ban_salt}:{user_id}".encode("utf-8"), digest_size=12).hexdigest()


def is_banned(user_id: int) -> Optional[int]:
    sender_h = get_sender_hash(user_id)
    expires_at = bans.get(sender_h)
    if expires_at is None:
        return None
    remaining = int(expires_at - time.time())
    if remaining <= 0:
        bans.pop(sender_h, None)
        save_bans()
        return None
    return remaining


def format_remaining(seconds: int) -> str:
    if seconds < 60:
        return "меньше минуты"
    minutes = (seconds + 59) // 60
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours} ч {mins} мин"
    if hours:
        return f"{hours} ч"
    return f"{mins} мин"


def build_ban_keyboard(sender_h: str, banned: bool = False) -> InlineKeyboardMarkup:
    if banned:
        btn = InlineKeyboardButton(
            text="🔓 Забанен на 3 ч · Разбанить",
            callback_data=f"unban:{sender_h}",
        )
    else:
        btn = InlineKeyboardButton(
            text="🚫 Забанить на 3 ч",
            callback_data=f"ban:{sender_h}",
        )
    return InlineKeyboardMarkup([[btn]])


KNOWN_LINK_DOMAINS = (
    "t.me", "telegram.me", "vk.com", "vk.cc", "youtube.com", "youtu.be",
    "instagram.com", "tiktok.com", "twitter.com", "x.com", "github.com",
    "ya.ru", "yandex.ru", "google.com", "rutube.ru", "twitch.tv",
    "discord.gg", "discord.com", "ozon.ru", "wildberries.ru", "wb.ru", "avito.ru",
)
LINK_PATTERN = re.compile(
    r"(?<![@\w])("
    r"https?://[^\s]+"
    r"|www\.[^\s]+"
    r"|(?:" + "|".join(re.escape(d) for d in KNOWN_LINK_DOMAINS) + r")(?:/[^\s]*)?(?=$|[\s.,!?;:…'\"»”)\]}])"
    r")",
    re.IGNORECASE,
)
_CLOSING_TO_OPENING = {")": "(", "]": "[", "}": "{"}


def _split_url_trailing(raw: str):
    trailing = ""
    while raw:
        ch = raw[-1]
        if ch in ".,!?;:…'\"»”":
            trailing = ch + trailing
            raw = raw[:-1]
        elif ch in _CLOSING_TO_OPENING:
            opener = _CLOSING_TO_OPENING[ch]
            if raw.count(ch) > raw.count(opener):
                trailing = ch + trailing
                raw = raw[:-1]
            else:
                break
        else:
            break
    return raw, trailing


def links_slice(s):
    links = []

    def repl(match):
        raw = match.group(1)
        url, trailing = _split_url_trailing(raw)
        if not url:
            return raw
        idx = len(links)
        links.append(url)
        return f"\x00LINK_{idx}\x00{trailing}"

    replaced = LINK_PATTERN.sub(repl, s)
    if not links:
        return s, ""
    if len(links) == 1:
        replaced = replaced.replace("\x00LINK_0\x00", "[ссылка]")
        return replaced, f"🔗 {links[0]}"
    for idx in range(len(links)):
        replaced = replaced.replace(f"\x00LINK_{idx}\x00", f"[ссылка {idx + 1}]")
    formatted = [f"🔗 {idx + 1}. {url}" for idx, url in enumerate(links)]
    return replaced, "\n".join(formatted)


def load_users_data():
    global users_data
    if DATA_FILE.exists():
        with open(DATA_FILE, 'r', encoding='utf-8') as file:
            users_data = json.load(file)
    else:
        users_data = []
    log('Admins info loaded')


def save_users_data():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(DATA_FILE, 'w', encoding='utf-8') as file:
        json.dump(users_data, file, indent=4)
    log('Admins info saved')


def load_settings():
    global settings
    default_settings = {"theme": DEFAULT_THEME}
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as file:
                loaded = json.load(file)
            theme = loaded.get("theme") or loaded.get("default_theme") or DEFAULT_THEME
            if theme not in THEMES:
                theme = DEFAULT_THEME
            settings = {"theme": theme}
        except (OSError, json.JSONDecodeError, AttributeError):
            settings = default_settings
    else:
        settings = default_settings
    log('Settings loaded')


def save_settings():
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(SETTINGS_FILE, 'w', encoding='utf-8') as file:
        json.dump({"theme": settings["theme"]}, file, ensure_ascii=False, indent=4)
    log('Settings saved')


def get_current_theme() -> str:
    theme = settings.get("theme", DEFAULT_THEME)
    return theme if theme in THEMES else DEFAULT_THEME


def build_theme_keyboard() -> InlineKeyboardMarkup:
    active = get_current_theme()
    buttons = [
        InlineKeyboardButton(
            text=f"✓ {cfg['label']}" if key == active else cfg["label"],
            callback_data=f"theme:{key}",
        )
        for key, cfg in THEMES.items()
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    return InlineKeyboardMarkup(rows)


def build_theme_text() -> str:
    active = get_current_theme()
    return f"Текущая тема карточек канала: {THEMES[active]['label']}\n\nВыберите тему:"


async def sync_commands(bot) -> None:
    try:
        await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeDefault())
    except TelegramError as e:
        log(f'Failed to set default commands: {e}')
    for admin_id in users_data[:]:
        try:
            await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=admin_id))
        except TelegramError:
            pass


async def post_init(app) -> None:
    await sync_commands(app.bot)


async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    admin_key = context.bot_data.get("admin_key") or load_admin_key()
    user = update.effective_user
    username = user.username if user else None
    user_id = update.message.chat_id
    if not context.args:
        a = ''
        if user_id in users_data:
            a = '\n\n👉 Вы уже являетесь админом 👈'
        await update.message.reply_text(
            f'Введите код администратора в формате /admin <key>\n\nЧтобы снять с себя админку /admin 0{a}')
    else:
        if context.args[0] == admin_key:
            if user_id not in users_data:
                users_data.append(user_id)
                save_users_data()
                try:
                    await context.bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=user_id))
                except TelegramError:
                    pass
                logger.info('@%s зашёл как админ', username)
                await update.message.reply_text(
                    'Регистрация в качестве администратора выполнена успешно!',
                    reply_markup=build_main_keyboard(user_id),
                )
            else:
                await update.message.reply_text(
                    'Вы уже являетесь администратором',
                    reply_markup=build_main_keyboard(user_id),
                )
            try:
                await update.message.delete()
            except TelegramError:
                pass
        elif context.args[0] == '0':
            if user_id in users_data:
                users_data.remove(user_id)
                save_users_data()
                try:
                    await context.bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=user_id))
                except TelegramError:
                    pass
                logger.info('@%s больше не админ', username)
                await update.message.reply_text(
                    'Вы больше не получаете анонимные сообщения пользователей',
                    reply_markup=build_main_keyboard(user_id),
                )
                try:
                    await update.message.delete()
                except TelegramError:
                    pass
            else:
                await update.message.reply_text(
                    'Вы и так не являетесь администратором',
                    reply_markup=build_main_keyboard(user_id),
                )
        else:
            await update.message.reply_text('Неверный код')


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user_id = update.message.chat_id
    remaining = is_banned(user_id)
    if remaining is not None:
        await update.message.reply_text(
            f"⛔ Вы временно не можете отправлять сообщения. Осталось: {format_remaining(remaining)}.",
            reply_markup=build_main_keyboard(user_id),
        )
        return
    pending_messages.add(user_id)
    await update.message.reply_text(
        "Отправьте сообщение, фото или альбом 👇",
        reply_markup=build_sending_keyboard(),
    )


async def cancel_sending(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user_id = update.message.chat_id
    pending_messages.discard(user_id)
    await update.message.reply_text(
        "Отправка отменена.",
        reply_markup=build_main_keyboard(user_id),
    )


async def send_photo_with_retry(bot, chat_id, photo_file, caption, reply_markup=None, retries=5) -> str:
    """Отправка фото с повторной попыткой. Возвращает 'ok', 'forbidden' или 'failed'."""
    safe_caption = caption[:1024] if caption else None
    for attempt in range(retries):
        try:
            photo_payload = io.BytesIO(photo_file) if isinstance(photo_file, bytes) else photo_file
            await bot.send_photo(
                chat_id=chat_id,
                photo=photo_payload,
                caption=safe_caption,
                reply_markup=reply_markup,
            )
            logger.info("Photo sent successfully to %s", chat_id)
            return "ok"
        except RetryAfter as e:
            delay = e.retry_after.total_seconds() if isinstance(e.retry_after, dt.timedelta) else e.retry_after
            logger.warning("Rate limit exceeded for %s. Retry after %s seconds.", chat_id, delay)
            await asyncio.sleep(delay)
        except Forbidden as e:
            logger.warning("Forbidden for %s (will remove from admins): %s", chat_id, e)
            return "forbidden"
        except BadRequest as e:
            logger.warning("BadRequest for %s: %s", chat_id, e)
            return "failed"
        except (TimedOut, NetworkError) as e:
            logger.warning("Network error for %s: %s. Retrying in 5 seconds...", chat_id, e)
            await asyncio.sleep(5)
        except TelegramError as e:
            logger.warning("Failed to send photo to %s. Error: %s", chat_id, e)
            return "failed"
    logger.warning("Failed to send photo to %s after %d attempts.", chat_id, retries)
    return "failed"


async def send_media_group_with_retry(bot, chat_id, file_ids, caption, ban_markup=None, retries=5) -> str:
    """Отправка альбома фото с повторной попыткой. Возвращает 'ok', 'forbidden' или 'failed'."""
    safe_caption = caption[:1024] if caption else None
    media = [
        InputMediaPhoto(media=fid, caption=safe_caption if idx == 0 else None)
        for idx, fid in enumerate(file_ids)
    ]
    for attempt in range(retries):
        try:
            sent_msgs = await bot.send_media_group(chat_id=chat_id, media=media)
            logger.info("Album (%d photos) sent successfully to %s", len(file_ids), chat_id)
            if ban_markup and sent_msgs:
                try:
                    await bot.send_message(
                        chat_id=chat_id,
                        text="📎 Альбом",
                        reply_to_message_id=sent_msgs[0].message_id,
                        reply_markup=ban_markup,
                    )
                except TelegramError as e:
                    logger.warning("Failed to send album action button to %s: %s", chat_id, e)
            return "ok"
        except RetryAfter as e:
            delay = e.retry_after.total_seconds() if isinstance(e.retry_after, dt.timedelta) else e.retry_after
            logger.warning("Rate limit exceeded for %s. Retry after %s seconds.", chat_id, delay)
            await asyncio.sleep(delay)
        except Forbidden as e:
            logger.warning("Forbidden for %s (will remove from admins): %s", chat_id, e)
            return "forbidden"
        except BadRequest as e:
            logger.warning("BadRequest for %s: %s", chat_id, e)
            return "failed"
        except (TimedOut, NetworkError) as e:
            logger.warning("Network error for %s: %s. Retrying in 5 seconds...", chat_id, e)
            await asyncio.sleep(5)
        except TelegramError as e:
            logger.warning("Failed to send album to %s. Error: %s", chat_id, e)
            return "failed"
    logger.warning("Failed to send album to %s after %d attempts.", chat_id, retries)
    return "failed"


async def broadcast_to_admins(coro_factory) -> None:
    targets = users_data[:]
    if not targets:
        logger.warning('No admins in users_data; message not delivered')
        return
    semaphore = asyncio.Semaphore(BROADCAST_CONCURRENCY)

    async def worker(target_id: int):
        async with semaphore:
            return target_id, await coro_factory(target_id)

    results = await asyncio.gather(*(worker(tid) for tid in targets), return_exceptions=True)
    to_remove = []
    for res in results:
        if isinstance(res, Exception):
            logger.error("Unexpected broadcast error: %s", res)
            continue
        target_id, status = res
        if status == "forbidden":
            to_remove.append(target_id)

    if to_remove:
        removed_any = False
        for tid in to_remove:
            if tid in users_data:
                users_data.remove(tid)
                removed_any = True
        if removed_any:
            save_users_data()
            logger.info("Removed %d blocked admin(s) from users_data", len(to_remove))


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user_id = update.message.chat_id
    remaining = is_banned(user_id)
    if remaining is not None:
        pending_messages.discard(user_id)
        await update.message.reply_text(
            f"⛔ Вы временно не можете отправлять сообщения. Осталось: {format_remaining(remaining)}.",
            reply_markup=build_main_keyboard(user_id),
        )
        return
    if user_id in pending_messages:
        pending_messages.discard(user_id)
        text_to_send, links = links_slice(update.message.text)
        theme = get_current_theme()
        cards = await asyncio.to_thread(render_cards, text_to_send, theme)
        if len(cards) > 1:
            confirm_text = f"✅ Сообщение отправлено ({len(cards)} ч.) ✅"
        else:
            confirm_text = "✅ Сообщение отправлено ✅"
        await update.message.reply_text(confirm_text, reply_markup=build_main_keyboard(user_id))
        ban_markup = build_ban_keyboard(get_sender_hash(user_id))
        snippet = update.message.text[:40]

        async def send_cards_to_admin(target_id: int) -> str:
            logger.info('Trying to send "%s" (%d card(s)) to %s', snippet, len(cards), target_id)
            last_status = "ok"
            total = len(cards)
            for idx, card_bytes in enumerate(cards):
                is_last = idx == total - 1
                status = await send_photo_with_retry(
                    context.bot,
                    chat_id=target_id,
                    photo_file=card_bytes,
                    caption=links if is_last else "",
                    reply_markup=ban_markup if is_last else None,
                )
                last_status = status
                if status in ("forbidden", "failed"):
                    break
            return last_status

        await broadcast_to_admins(send_cards_to_admin)
    else:
        await update.message.reply_text(
            f"Нажмите «{BTN_SEND}» или введите /send, чтобы отправить сообщение",
            reply_markup=build_main_keyboard(user_id),
        )


def _prune_rejected_groups(now: float) -> None:
    expired = [k for k, ts in rejected_media_groups.items() if now - ts > 60.0]
    for k in expired:
        rejected_media_groups.pop(k, None)


async def _flush_album(user_id: int, mgid: str, bot, origin_message) -> None:
    key = (user_id, mgid)
    started = time.monotonic()
    while True:
        album = pending_albums.get(key)
        if album is None:
            return
        now = time.monotonic()
        if now - album["last_seen"] >= ALBUM_DEBOUNCE_SECONDS or now - started >= ALBUM_MAX_WAIT_SECONDS:
            break
        await asyncio.sleep(0.2)

    album = pending_albums.pop(key, None)
    if not album or not album["items"]:
        return

    items = sorted(album["items"], key=lambda x: x[0])[:10]
    file_ids = [item[1] for item in items]
    caption = next((item[2] for item in items if item[2]), "")

    await origin_message.reply_text(
        f"✅ Альбом ({len(file_ids)} фото) отправлен ✅",
        reply_markup=build_main_keyboard(user_id),
    )
    ban_markup = build_ban_keyboard(get_sender_hash(user_id))

    async def send_album(target_id: int) -> str:
        logger.info('Trying to send album (%d photos) to %s', len(file_ids), target_id)
        return await send_media_group_with_retry(
            bot,
            chat_id=target_id,
            file_ids=file_ids,
            caption=caption,
            ban_markup=ban_markup,
        )

    await broadcast_to_admins(send_album)


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user_id = update.message.chat_id
    mgid = update.message.media_group_id

    if mgid is not None:
        key = (user_id, mgid)
        now = time.monotonic()
        _prune_rejected_groups(now)
        if key in pending_albums:
            pending_albums[key]["items"].append((
                update.message.message_id,
                update.message.photo[-1].file_id,
                update.message.caption or "",
            ))
            pending_albums[key]["last_seen"] = now
            return

        remaining = is_banned(user_id)
        if remaining is not None:
            pending_messages.discard(user_id)
            if key not in rejected_media_groups:
                rejected_media_groups[key] = now
                await update.message.reply_text(
                    f"⛔ Вы временно не можете отправлять сообщения. Осталось: {format_remaining(remaining)}.",
                    reply_markup=build_main_keyboard(user_id),
                )
            return

        if user_id not in pending_messages:
            if key not in rejected_media_groups:
                rejected_media_groups[key] = now
                await update.message.reply_text(
                    f"Нажмите «{BTN_SEND}» или введите /send, чтобы отправить фото или альбом",
                    reply_markup=build_main_keyboard(user_id),
                )
            return

        pending_messages.discard(user_id)
        pending_albums[key] = {
            "items": [(
                update.message.message_id,
                update.message.photo[-1].file_id,
                update.message.caption or "",
            )],
            "last_seen": now,
        }
        task = asyncio.create_task(_flush_album(user_id, mgid, context.bot, update.message))
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)
        return

    remaining = is_banned(user_id)
    if remaining is not None:
        pending_messages.discard(user_id)
        await update.message.reply_text(
            f"⛔ Вы временно не можете отправлять сообщения. Осталось: {format_remaining(remaining)}.",
            reply_markup=build_main_keyboard(user_id),
        )
        return

    if user_id in pending_messages:
        pending_messages.discard(user_id)
        photo_file = update.message.photo[-1].file_id
        desc = update.message.caption or ''
        await update.message.reply_text("✅ Фото отправлено ✅", reply_markup=build_main_keyboard(user_id))
        ban_markup = build_ban_keyboard(get_sender_hash(user_id))

        async def send_single_photo(target_id: int) -> str:
            logger.info('Trying to send photo to %s', target_id)
            return await send_photo_with_retry(
                context.bot,
                chat_id=target_id,
                photo_file=photo_file,
                caption=desc,
                reply_markup=ban_markup,
            )

        await broadcast_to_admins(send_single_photo)
    else:
        await update.message.reply_text(
            f"Нажмите «{BTN_SEND}» или введите /send, чтобы отправить фото",
            reply_markup=build_main_keyboard(user_id),
        )


async def ban_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    admin_id = query.message.chat_id if query.message else (query.from_user.id if query.from_user else None)
    if admin_id is None or admin_id not in users_data:
        await query.answer("Доступно только администраторам", show_alert=True)
        return

    action, sender_h = query.data.split(":", 1)
    if action == "ban":
        bans[sender_h] = time.time() + BAN_DURATION_SECONDS
        save_bans()
        await query.answer("Отправитель забанен на 3 часа")
        new_markup = build_ban_keyboard(sender_h, banned=True)
    elif action == "unban":
        bans.pop(sender_h, None)
        save_bans()
        await query.answer("Бан снят")
        new_markup = build_ban_keyboard(sender_h, banned=False)
    else:
        await query.answer()
        return

    try:
        await query.edit_message_reply_markup(reply_markup=new_markup)
    except BadRequest:
        pass


async def helpbot(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user_id = update.message.chat_id
    await update.message.reply_text(help_text, reply_markup=build_main_keyboard(user_id))


async def theme_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user_id = update.message.chat_id
    if user_id not in users_data:
        await update.message.reply_text("Эта команда доступна только администраторам.")
        return
    await update.message.reply_text(
        build_theme_text(),
        reply_markup=build_theme_keyboard(),
    )


async def theme_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    user_id = query.message.chat_id if query.message else (query.from_user.id if query.from_user else None)
    if user_id is None or user_id not in users_data:
        await query.answer("Доступно только администраторам", show_alert=True)
        return

    action = query.data.split(":", 1)[1]
    if action in THEMES:
        settings["theme"] = action
        save_settings()
        await query.answer(f"Тема канала: {THEMES[action]['label']}")
    else:
        await query.answer()
        return

    try:
        await query.edit_message_text(
            build_theme_text(),
            reply_markup=build_theme_keyboard(),
        )
    except BadRequest:
        pass


def load_bot_token() -> str:
    load_dotenv(ENV_PATH)
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "Не задан BOT_TOKEN. Укажите токен бота в файле .env (см. .env.example) "
            "или в переменной окружения BOT_TOKEN."
        )
    return token


def load_admin_key() -> str:
    load_dotenv(ENV_PATH)
    key = os.getenv("ADMIN_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "Не задан ADMIN_KEY. Укажите ключ администратора в файле .env (см. .env.example) "
            "или в переменной окружения ADMIN_KEY."
        )
    return key


def load_ban_salt(token: str, admin_key: str) -> str:
    salt = os.getenv("BAN_SALT", "").strip()
    if salt:
        return salt
    return hashlib.sha256(f"{token}:{admin_key}".encode("utf-8")).hexdigest()


def main():
    global _ban_salt
    token = load_bot_token()
    admin_key = load_admin_key()
    _ban_salt = load_ban_salt(token, admin_key)

    load_users_data()
    load_settings()
    load_bans()

    app = ApplicationBuilder().token(token).post_init(post_init).build()
    app.bot_data["admin_key"] = admin_key

    logger.info('App started')

    app.add_handler(CommandHandler(["start", 'send'], start))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("help", helpbot))
    app.add_handler(CommandHandler("theme", theme_command))
    app.add_handler(CallbackQueryHandler(theme_callback, pattern=r"^theme:"))
    app.add_handler(CallbackQueryHandler(ban_callback, pattern=r"^(ban|unban):[0-9a-f]+$"))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(f"^{re.escape(BTN_SEND)}$"), start))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(f"^{re.escape(BTN_CANCEL)}$"), cancel_sending))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(f"^{re.escape(BTN_HELP)}$"), helpbot))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(f"^{re.escape(BTN_THEME)}$"), theme_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))

    app.run_polling()


if __name__ == "__main__":
    main()
