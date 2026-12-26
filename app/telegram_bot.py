"""
Telegram bot front-end for downloader.py: send a link, pick a quality, get the video back.

TikTok links download without the watermark; everything else downloads as video.

Run: python telegram_bot.py  (needs TELEGRAM_BOT_TOKEN in .env, see .env.example)
"""

import asyncio
import functools
import logging
import os
import tempfile
import time
import uuid

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.error import BadRequest, NetworkError, TimedOut
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import stats
from linkcheck import BlockedLink, check_public_link
from downloader import (
    download_media,
    download_percent,
    download_size,
    format_size,
    get_available_resolutions,
    get_video_info,
    is_tiktok,
    probe_dimensions,
)

load_dotenv()

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")


def parse_allowed_users(text):
    """
    Reads ALLOWED_USERS: Telegram user IDs separated by commas.

    Parameters:
    text (str/None): The setting, e.g. "123456789, 987654321".

    Returns:
    set: The numeric IDs; anything that isn't a positive number is ignored.
    """
    return {int(part) for part in (text or "").split(",") if part.strip().isdigit()}


# Only these Telegram accounts may use the bot. Anyone can find a bot by its
# name, and each download uses this Mac's bandwidth and disk, so an empty
# list lets nobody in: strangers are told their ID so the owner can add it.
ALLOWED_USERS = parse_allowed_users(os.environ.get("ALLOWED_USERS"))

# Same download counts as the web page
STATS_FILE = stats.STATS_FILE

# Max height for the "Low" option (smaller file, faster upload)
FAST_QUALITY_MAX_HEIGHT = os.environ.get("FAST_MODE_MAX_HEIGHT") or "480"

# request_id -> (url, dtype) until a quality button is pressed.
# Needed because callback_data is capped at 64 bytes; in-memory only.
PENDING_LINKS = {}

# Bot API upload limit
MAX_TELEGRAM_UPLOAD_BYTES = 50 * 1024 * 1024
# How far over the limit an estimated size may be and still be offered: estimates
# often run high, and the finished file is checked again before the upload
ESTIMATE_MARGIN = 1.25

UPLOAD_ATTEMPTS = 2

PROGRESS_BAR_LEN = 12
# Telegram drops edits to the same message if they come too fast
MIN_EDIT_INTERVAL = 0.5

DOWNLOADING = "⬇️ Downloading"
OPTIMIZING = "⚙️ Optimizing"

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("video_downloader_bot")


def pick_dtype(url: str) -> str:
    """
    Chooses the download type for a link.

    Login-only links (Vimeo, Reddit, private Instagram/Facebook posts) need a real cookies.txt.

    Parameters:
    url (str): The link.

    Returns:
    str: "tiktok" for TikTok links, otherwise "video".
    """
    return "tiktok" if is_tiktok(url) else "video"


def is_youtube(url: str) -> bool:
    """
    Checks whether a link points to YouTube.

    Parameters:
    url (str): The link.

    Returns:
    bool: True for youtube.com and youtu.be links.
    """
    url = url.lower()
    return "youtube.com" in url or "youtu.be" in url


def with_size(label: str, size) -> str:
    """
    Adds a file size to a button label.

    Parameters:
    label (str): The label, e.g. "720p".
    size (str/None): The size, e.g. "12.3MB".

    Returns:
    str: "720p (12.3MB)", or just the label when size is None.
    """
    return f"{label} ({size})" if size else label


def render_bar(percent: int) -> str:
    """
    Draws a text progress bar.

    Parameters:
    percent (int): 0-100.

    Returns:
    str: The bar, e.g. "▓▓▓░░░░░░░░░".
    """
    filled = int(PROGRESS_BAR_LEN * percent / 100)
    return "▓" * filled + "░" * (PROGRESS_BAR_LEN - filled)


def progress_text(label: str, percent: int) -> str:
    """
    Builds a progress message.

    Parameters:
    label (str): DOWNLOADING or OPTIMIZING.
    percent (int): 0-100.

    Returns:
    str: e.g. "⬇️ Downloading  ▓▓░░░░░░░░░░  20%".
    """
    return f"{label}  {render_bar(percent)}  {percent}%"


def make_progress_hook(status_msg, loop: asyncio.AbstractEventLoop):
    """
    Builds a download_media progress hook that edits a message with a live bar.

    The hook runs in a worker thread, so edits are scheduled on the bot's loop.
    Download fills 0-50% and the re-encode fills 50-100%, as one bar.

    Parameters:
    status_msg (telegram.Message): The message to edit.
    loop (asyncio.AbstractEventLoop): The bot's event loop.

    Returns:
    callable: The progress hook.
    """
    state = {"last_text": None, "last_edit": 0.0}

    def schedule_edit(text: str):
        now = time.monotonic()
        if text == state["last_text"] or now - state["last_edit"] < MIN_EDIT_INTERVAL:
            return
        state["last_text"] = text
        state["last_edit"] = now

        async def do_edit():
            try:
                await status_msg.edit_text(text)
            except BadRequest:
                pass  # e.g. "message is not modified"

        asyncio.run_coroutine_threadsafe(do_edit(), loop)

    def hook(d):
        status = d.get("status")
        if status == "downloading":
            percent = download_percent(d)
            if percent is not None:
                schedule_edit(progress_text(DOWNLOADING, percent // 2))
        elif status == "finished":
            schedule_edit(progress_text(OPTIMIZING, 50))
        elif status == "normalizing":
            schedule_edit(progress_text(OPTIMIZING, 50 + d.get("percent", 0) // 2))

    return hook


def fits_telegram(size, exact: bool) -> bool:
    """
    Checks whether a download is worth offering, given Telegram's upload limit.

    Parameters:
    size (int/None): Bytes, or None when unknown (offered, and checked after downloading).
    exact (bool): Whether the site reported the size; False for an estimate.

    Returns:
    bool: False only when the file is surely, or very likely, too big to send.
    """
    return size is None or size <= MAX_TELEGRAM_UPLOAD_BYTES * (1 if exact else ESTIMATE_MARGIN)


def quality_options(info, dtype: str, youtube: bool):
    """
    Lists the qualities to offer: only those Telegram can send.

    YouTube gets one per resolution plus "Best available". Other sites get Low
    and HIGH; when HIGH is too big, the tallest resolution that fits replaces it.

    Parameters:
    info (dict): yt-dlp info dict.
    dtype (str): "video" or "tiktok".
    youtube (bool): Whether the link is a YouTube one.

    Returns:
    tuple: (options, too_big, smallest). options holds (label, callback prefix) pairs,
    too_big the names of the qualities left out, and smallest the least size
    in bytes among those (None if there are none).
    """
    heights = get_available_resolutions(info)
    if youtube:
        wanted = [(f"{h}p", f"r:{h}", h) for h in heights]
        wanted.append(("⭐ Best available", "r:best", None))
    else:
        wanted = [("🔽 Low", "q:fast", int(FAST_QUALITY_MAX_HEIGHT)), ("🔼 HIGH", "q:full", None)]

    options, too_big, left_out_sizes = [], [], []
    for label, choice, height in wanted:
        size, exact = download_size(info, dtype, height)
        if fits_telegram(size, exact):
            # "Best available" is the top resolution, whose button already shows the size
            shown_size = None if choice == "r:best" else format_size(size)
            options.append((with_size(label, shown_size), choice))
        else:
            left_out_sizes.append(size)
            if choice != "r:best":
                too_big.append(label)

    if not youtube and dtype == "video" and too_big:
        low_fits = bool(options)
        for height in heights:
            # At or below the Low cap, Low is already the best that fits
            if low_fits and height <= int(FAST_QUALITY_MAX_HEIGHT):
                break
            size, exact = download_size(info, dtype, height)
            if fits_telegram(size, exact):
                options.append((with_size(f"🔼 {height}p", format_size(size)), f"r:{height}"))
                break
            left_out_sizes.append(size)

    return options, too_big, min(left_out_sizes, default=None)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Replies to a link with quality buttons (a resolution picker for YouTube).

    Parameters:
    update (Update): The incoming message.
    context (ContextTypes.DEFAULT_TYPE): The bot context.
    """
    text = (update.message.text or "").strip()

    if not text.lower().startswith(("http://", "https://")):
        await update.message.reply_text(
            "Send me a YouTube or TikTok link and I'll send the video back "
            "(TikTok links come back with the watermark removed)."
        )
        return

    try:
        check_public_link(text)
    except BlockedLink as e:
        await update.message.reply_text(str(e))
        return

    await show_quality_picker(update.message, text, pick_dtype(text))


async def show_quality_picker(reply_to_message, url: str, dtype: str) -> None:
    """
    Shows the quality buttons, or says at once that the video is too big to send.

    Parameters:
    reply_to_message (telegram.Message): The message to reply to.
    url (str): The video link.
    dtype (str): "video" or "tiktok".
    """
    youtube = dtype == "video" and is_youtube(url)
    status_msg = await reply_to_message.reply_text("🎬 Checking sizes...")

    try:
        info = await asyncio.to_thread(get_video_info, url)
    except Exception as e:
        logger.exception("Failed to look up %s", url)
        if youtube:
            await status_msg.edit_text(f"❌ Couldn't check this video: {e}")
            return
        info = {}  # other sites: the download may still work, so offer it without sizes

    options, too_big, smallest = await asyncio.to_thread(quality_options, info, dtype, youtube)
    limit = f"{MAX_TELEGRAM_UPLOAD_BYTES // 1024 // 1024}MB"
    if not options:
        await status_msg.edit_text(
            f"❌ This video is too big for Telegram: the smallest quality is about "
            f"{format_size(smallest)}, and bots can't send files over {limit}. "
            "You can still download it on the web page."
        )
        return

    notes = ""
    if youtube and len(get_available_resolutions(info)) <= 1:
        notes += (
            "⚠️ Only low quality is available for this video right now "
            "(an active YouTube restriction, not something this bot controls).\n\n"
        )
    if too_big:
        notes += f"Too big for Telegram's {limit} limit: {', '.join(too_big)}\n\n"

    request_id = uuid.uuid4().hex[:10]
    PENDING_LINKS[request_id] = (url, dtype)
    buttons = [InlineKeyboardButton(label, callback_data=f"{choice}:{request_id}") for label, choice in options]
    rows = [buttons[i:i + 3] for i in range(0, len(buttons), 3)]
    await status_msg.edit_text(f"{notes}Choose the option", reply_markup=InlineKeyboardMarkup(rows))


async def _take_pending(query):
    """
    Answers a button press and takes its link out of PENDING_LINKS.

    Parameters:
    query (telegram.CallbackQuery): The button press.

    Returns:
    tuple/None: (url, dtype, choice), or None if the link expired.
    """
    await query.answer()
    _, choice, request_id = query.data.split(":", 2)
    entry = PENDING_LINKS.pop(request_id, None)
    if entry is None:
        # Bot restarted, or the button was already pressed
        await query.edit_message_text("This request has expired - send the link again.")
        return None
    return (*entry, choice)


async def handle_resolution_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Downloads at the picked resolution.

    Parameters:
    update (Update): The button press.
    context (ContextTypes.DEFAULT_TYPE): The bot context.
    """
    query = update.callback_query
    pending = await _take_pending(query)
    if pending:
        text, dtype, height = pending
        resolution = None if height == "best" else height
        await run_download_and_send(update, context, query.message, text, dtype, resolution)


async def handle_quality_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Downloads at the picked quality: Low (capped height) or HIGH (best).

    Parameters:
    update (Update): The button press.
    context (ContextTypes.DEFAULT_TYPE): The bot context.
    """
    query = update.callback_query
    pending = await _take_pending(query)
    if pending:
        text, dtype, quality = pending
        resolution = FAST_QUALITY_MAX_HEIGHT if quality == "fast" else None
        await run_download_and_send(update, context, query.message, text, dtype, resolution)


async def run_download_and_send(update, context, status_msg, text, dtype, resolution) -> None:
    """
    Downloads the video and uploads it to the chat.

    Parameters:
    update (Update): The update that triggered the download.
    context (ContextTypes.DEFAULT_TYPE): The bot context.
    status_msg (telegram.Message): The message used for progress.
    text (str): The video link.
    dtype (str): "video" or "tiktok".
    resolution (str/None): Max height; None means best.
    """
    # reply_markup=None removes the choice buttons
    await status_msg.edit_text(progress_text(DOWNLOADING, 0), reply_markup=None)
    chat_id = update.effective_chat.id

    with tempfile.TemporaryDirectory() as tmp_dir:
        try:
            await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_VIDEO)
            hook = make_progress_hook(status_msg, asyncio.get_running_loop())
            # Blocking yt-dlp/ffmpeg work runs in a thread to keep the bot responsive
            final_path = await asyncio.to_thread(
                download_media, text, dtype, tmp_dir,
                progress_hook=hook, resolution=resolution,
            )
        except Exception as e:
            logger.exception("Download failed for %s", text)
            await status_msg.edit_text(f"❌ Download failed: {e}")
            return

        size = os.path.getsize(final_path)
        if size > MAX_TELEGRAM_UPLOAD_BYTES:
            await status_msg.edit_text(
                f"❌ That file is {size / 1024 / 1024:.1f}MB - Telegram bots "
                f"can't send files over 50MB. Try a lower quality, or download it on the web page."
            )
            return

        # Telegram sizes the player from these, not from the file
        width, height, duration = probe_dimensions(final_path)

        # Upload timeouts are often transient, so retry once with a fresh upload
        for attempt in range(1, UPLOAD_ATTEMPTS + 1):
            try:
                with open(final_path, "rb") as f:
                    await context.bot.send_video(
                        chat_id=chat_id,
                        video=f,
                        caption=os.path.splitext(os.path.basename(final_path))[0][:1024],
                        supports_streaming=True,
                        width=width,
                        height=height,
                        duration=duration,
                        # Long timeouts so large files finish on slow connections
                        write_timeout=600,
                        read_timeout=600,
                    )
                break
            except (TimedOut, NetworkError) as e:
                logger.warning("send_video attempt %d failed for %s: %s", attempt, text, e)
                if attempt < UPLOAD_ATTEMPTS:
                    await status_msg.edit_text("📤 Upload timed out, retrying...")
                    continue
                logger.error("send_video failed for %s", text, exc_info=e)
                await status_msg.edit_text(
                    "❌ Upload to Telegram timed out after retrying. This is usually a "
                    "transient network issue, not the video itself - try again."
                )
                return

        # Counted only once the video reached the chat
        stats.count_download(STATS_FILE, text, dtype, size)
        await status_msg.delete()


def private(handler):
    """
    Wraps a handler so only ALLOWED_USERS can use it.

    A stranger's message gets a short reply with their user ID (so the owner
    can add themselves); a stranger's button press is refused with an alert.
    Nothing is downloaded for them.

    Parameters:
    handler (callable): An async python-telegram-bot handler.

    Returns:
    callable: The guarded handler.
    """
    @functools.wraps(handler)
    async def guarded(update, context):
        user = update.effective_user
        if user is not None and user.id in ALLOWED_USERS:
            return await handler(update, context)
        user_id = user.id if user else "unknown"
        logger.warning("Refused Telegram user %s: not in ALLOWED_USERS", user_id)
        if update.callback_query is not None:
            await update.callback_query.answer("This bot is private.", show_alert=True)
        elif update.effective_message is not None:
            await update.effective_message.reply_text(
                f"This bot is private. Your Telegram user ID is {user_id}.\n"
                "If this is your bot, add it to ALLOWED_USERS in app/.env on your Mac and restart the bot."
            )
    return guarded


def main() -> None:
    """Starts the bot with long polling."""
    if not BOT_TOKEN:
        raise SystemExit(
            "TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and "
            "paste your BotFather token in there."
        )

    # concurrent_updates: a long download must not block other chats
    application = Application.builder().token(BOT_TOKEN).concurrent_updates(True).build()
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, private(handle_message)))
    application.add_handler(CallbackQueryHandler(private(handle_quality_choice), pattern=r"^q:"))
    application.add_handler(CallbackQueryHandler(private(handle_resolution_choice), pattern=r"^r:"))

    if not ALLOWED_USERS:
        logger.warning("ALLOWED_USERS is empty, so the bot refuses everyone. Message it once to get your ID.")
    logger.info("Bot starting (polling)...")
    application.run_polling()


if __name__ == "__main__":
    main()
