"""Tests for the small helpers in telegram_bot.py, and its download counting."""

import asyncio
import os
from types import SimpleNamespace

import pytest
from telegram.error import TimedOut

import stats
import telegram_bot as bot


@pytest.mark.parametrize("url, expected", [
    ("https://www.tiktok.com/@u/video/1", "tiktok"),
    ("https://youtu.be/abc", "video"),
    ("https://www.instagram.com/reel/abc", "video"),
])
def test_pick_dtype(url, expected):
    """
    Checks TikTok links get the no-watermark type and others get video.

    Parameters:
    url (str): The link.
    expected (str): The expected download type.
    """
    assert bot.pick_dtype(url) == expected


@pytest.mark.parametrize("url, expected", [
    ("https://www.YouTube.com/watch?v=abc", True),
    ("https://youtu.be/abc", True),
    ("https://www.tiktok.com/@u/video/1", False),
])
def test_is_youtube(url, expected):
    """
    Checks YouTube links are recognized, including short links.

    Parameters:
    url (str): The link.
    expected (bool): The expected result.
    """
    assert bot.is_youtube(url) is expected


def test_with_size():
    """Checks the size is appended only when known."""
    assert bot.with_size("720p", "12.3MB") == "720p (12.3MB)"
    assert bot.with_size("720p", None) == "720p"


@pytest.mark.parametrize("percent, filled", [(0, 0), (50, 6), (100, 12)])
def test_render_bar(percent, filled):
    """
    Checks the progress bar is always full length and fills proportionally.

    Parameters:
    percent (int): 0-100.
    filled (int): Expected number of filled cells.
    """
    bar = bot.render_bar(percent)
    assert len(bar) == bot.PROGRESS_BAR_LEN
    assert bar.count("▓") == filled


def test_progress_text():
    """Checks the progress message includes label, bar and percent."""
    assert bot.progress_text(bot.DOWNLOADING, 50) == f"{bot.DOWNLOADING}  {bot.render_bar(50)}  50%"


# ---------- Download counts ----------

class FakeMessage:
    """Stands in for the bot's progress message."""

    async def edit_text(self, *args, **kwargs):
        """Ignores progress text."""

    async def delete(self):
        """Ignores the delete."""


class FakeBot:
    """Stands in for context.bot; send_video fails when told to."""

    def __init__(self, send_error=None):
        """
        Stores the error send_video should raise.

        Parameters:
        send_error (Exception/None): Raised by every send_video call.
        """
        self.send_error = send_error

    async def send_chat_action(self, **kwargs):
        """Ignores the typing indicator."""

    async def send_video(self, **kwargs):
        """Fails if told to, else accepts the video."""
        if self.send_error:
            raise self.send_error


def run_bot_download(monkeypatch, tmp_path, send_error=None, download_error=None):
    """
    Runs run_download_and_send with fake Telegram objects and a fake download.

    Parameters:
    monkeypatch (pytest.MonkeyPatch): pytest's patcher.
    tmp_path (pathlib.Path): Holds the stats file.
    send_error (Exception/None): Makes the upload fail.
    download_error (Exception/None): Makes the download fail.

    Returns:
    dict: stats.summary() of the temp stats file afterwards.
    """
    stats_file = str(tmp_path / "stats.jsonl")
    monkeypatch.setattr(bot, "STATS_FILE", stats_file)
    monkeypatch.setattr(bot, "probe_dimensions", lambda path: (1280, 720, 10))

    def fake_download(url, dtype, out_dir, **kwargs):
        if download_error:
            raise download_error
        path = os.path.join(out_dir, "clip.mp4")
        with open(path, "wb") as f:
            f.write(b"12345")
        return path

    monkeypatch.setattr(bot, "download_media", fake_download)
    update = SimpleNamespace(effective_chat=SimpleNamespace(id=1))
    context = SimpleNamespace(bot=FakeBot(send_error))
    asyncio.run(bot.run_download_and_send(
        update, context, FakeMessage(), "https://youtu.be/dQw4w9WgXcQ", "video", None,
    ))
    return stats.summary(stats_file)


def test_bot_download_is_counted(monkeypatch, tmp_path):
    """Checks a video the bot sent is counted with its site and size."""
    summary = run_bot_download(monkeypatch, tmp_path)
    assert summary["total"] == 1
    assert summary["top_site"] == "YouTube"
    assert summary["total_bytes"] == 5


def test_bot_failed_download_not_counted(monkeypatch, tmp_path):
    """Checks a failed bot download is not counted."""
    summary = run_bot_download(monkeypatch, tmp_path, download_error=Exception("Video unavailable"))
    assert summary["total"] == 0


def test_bot_failed_upload_not_counted(monkeypatch, tmp_path):
    """Checks a video that never reached the chat is not counted."""
    summary = run_bot_download(monkeypatch, tmp_path, send_error=TimedOut())
    assert summary["total"] == 0


@pytest.mark.parametrize("text, expected", [
    ("", set()),
    (None, set()),
    ("123", {123}),
    (" 123, 456 ,789 ", {123, 456, 789}),
    ("123,abc,,-5", {123}),
])
def test_parse_allowed_users(text, expected):
    """
    Checks ALLOWED_USERS becomes a set of numeric Telegram user IDs, ignoring junk.

    Parameters:
    text (str/None): The setting.
    expected (set): The IDs.
    """
    assert bot.parse_allowed_users(text) == expected


class ReplyRecorder:
    """Records replies sent to a message."""

    def __init__(self):
        """Starts with no replies."""
        self.replies = []

    async def reply_text(self, text, **kwargs):
        """
        Records a reply.

        Parameters:
        text (str): The reply.
        """
        self.replies.append(text)


class AnswerRecorder:
    """Records answers to a button press."""

    def __init__(self):
        """Starts with no answers."""
        self.answers = []

    async def answer(self, text=None, **kwargs):
        """
        Records an answer.

        Parameters:
        text (str/None): The answer text.
        """
        self.answers.append((text, kwargs))


def fake_update(user_id, query=False):
    """
    Builds an update from a user, as a message or a button press.

    Parameters:
    user_id (int): The sender's Telegram ID.
    query (bool): Build a button press instead of a message.

    Returns:
    SimpleNamespace: The update.
    """
    return SimpleNamespace(effective_user=SimpleNamespace(id=user_id),
                           effective_message=ReplyRecorder(),
                           callback_query=AnswerRecorder() if query else None)


def test_only_allowed_users_reach_the_handler(monkeypatch):
    """Checks a listed user gets through and a stranger is refused and told their ID."""
    monkeypatch.setattr(bot, "ALLOWED_USERS", {111})
    calls = []

    async def handler(update, context):
        calls.append(update.effective_user.id)

    guarded = bot.private(handler)
    asyncio.run(guarded(fake_update(111), None))
    stranger = fake_update(999)
    asyncio.run(guarded(stranger, None))
    assert calls == [111]
    assert "999" in stranger.effective_message.replies[0]
    assert "ALLOWED_USERS" in stranger.effective_message.replies[0]


def test_strangers_cannot_press_buttons(monkeypatch):
    """Checks a button press from a stranger is refused without running the download."""
    monkeypatch.setattr(bot, "ALLOWED_USERS", {111})
    calls = []

    async def handler(update, context):
        calls.append("ran")

    update = fake_update(999, query=True)
    asyncio.run(bot.private(handler)(update, None))
    assert calls == []
    assert update.callback_query.answers[0][1].get("show_alert") is True


def test_no_list_means_nobody(monkeypatch):
    """Checks the bot is private by default: with ALLOWED_USERS empty, everyone is refused."""
    monkeypatch.setattr(bot, "ALLOWED_USERS", set())
    calls = []

    async def handler(update, context):
        calls.append("ran")

    update = fake_update(111)
    asyncio.run(bot.private(handler)(update, None))
    assert calls == []
    assert "111" in update.effective_message.replies[0]


# ---------- Telegram's size limit ----------

MB = 1024 * 1024


def fake_info(heights):
    """
    Builds a video's info that fake_sizes can read.

    Parameters:
    heights (dict): Height -> (bytes or None, whether exact).

    Returns:
    dict: The info.
    """
    return {"formats": [{"height": h, "vcodec": "avc1"} for h in heights], "sizes": heights}


@pytest.fixture
def sizes(monkeypatch):
    """Replaces the size check: each limit gets the size of the tallest video within it."""
    def fake_size(info, dtype, resolution=None):
        if not info:
            return None, False
        heights = sorted(info["sizes"])
        within = [h for h in heights if resolution is None or h <= int(resolution)]
        return info["sizes"][(within or heights)[-1]]
    monkeypatch.setattr(bot, "download_size", fake_size)


class PickerMessage:
    """Records the bot's replies, their edits and their buttons."""

    def __init__(self, text=""):
        """
        Parameters:
        text (str): The user's message.
        """
        self.text = text
        self.shown = ""
        self.buttons = {}

    async def reply_text(self, text, **kwargs):
        """Replies with this same message, so later edits are seen."""
        self.shown = text
        return self

    async def edit_text(self, text, reply_markup=None):
        """Records the text, and the buttons as label -> choice (without the request ID)."""
        self.shown = text
        rows = reply_markup.inline_keyboard if reply_markup else []
        self.buttons = {b.text: b.callback_data.rsplit(":", 1)[0] for row in rows for b in row}


def send_link(monkeypatch, url, info):
    """
    Sends the bot a link whose video has the given info.

    Parameters:
    monkeypatch (pytest.MonkeyPatch): pytest's patcher.
    url (str): The link.
    info (dict/Exception): What looking the video up returns or raises.

    Returns:
    PickerMessage: The bot's reply.
    """
    def fake_lookup(link):
        if isinstance(info, Exception):
            raise info
        return info

    monkeypatch.setattr(bot, "get_video_info", fake_lookup)
    monkeypatch.setattr(bot, "check_public_link", lambda link: None)
    monkeypatch.setattr(bot, "PENDING_LINKS", {})
    message = PickerMessage(url)
    asyncio.run(bot.handle_message(SimpleNamespace(message=message), None))
    return message


YOUTUBE = "https://youtu.be/dQw4w9WgXcQ"
INSTAGRAM = "https://www.instagram.com/reel/abc"
TIKTOK = "https://www.tiktok.com/@u/video/1"


@pytest.mark.parametrize("size, exact, expected", [
    (None, False, True),
    (50 * MB, True, True),
    (50 * MB + 1, True, False),
    (55 * MB, False, True),
    (80 * MB, False, False),
])
def test_fits_telegram(size, exact, expected):
    """
    Checks the limit is strict for exact sizes and lenient for unknown or estimated ones.

    Parameters:
    size (int/None): Bytes.
    exact (bool): Whether the site reported the size.
    expected (bool): The expected result.
    """
    assert bot.fits_telegram(size, exact) is expected


def test_youtube_offers_only_what_fits(monkeypatch, sizes):
    """Checks too-big resolutions, and Best with them, are left out and named in the message."""
    reply = send_link(monkeypatch, YOUTUBE, fake_info({1080: (313 * MB, True), 720: (45 * MB, True), 360: (9 * MB, True)}))
    assert reply.buttons == {"720p (45.0MB)": "r:720", "360p (9.0MB)": "r:360"}
    assert "50MB" in reply.shown and "1080p" in reply.shown and "720p" not in reply.shown


def test_youtube_small_video_is_unchanged(monkeypatch, sizes):
    """Checks a video that fits everywhere shows every button and no size warning."""
    reply = send_link(monkeypatch, YOUTUBE, fake_info({1080: (30 * MB, True), 720: (None, False)}))
    assert reply.buttons == {"1080p (30.0MB)": "r:1080", "720p": "r:720", "⭐ Best available": "r:best"}
    assert reply.shown == "Choose the option"


@pytest.mark.parametrize("url, dtype_sizes", [
    (YOUTUBE, {1080: (900 * MB, True), 360: (80 * MB, True)}),
    (INSTAGRAM, {1080: (900 * MB, True), 360: (80 * MB, True)}),
    (TIKTOK, {720: (80 * MB, True)}),
])
def test_nothing_fits(monkeypatch, sizes, url, dtype_sizes):
    """
    Checks the bot says so at once, with the smallest size, and forgets the link.

    Parameters:
    url (str): The link.
    dtype_sizes (dict): Height -> size.
    """
    reply = send_link(monkeypatch, url, fake_info(dtype_sizes))
    assert reply.buttons == {}
    assert "80.0MB" in reply.shown and "50MB" in reply.shown
    assert bot.PENDING_LINKS == {}


def test_low_and_high_when_both_fit(monkeypatch, sizes):
    """Checks other sites keep the Low and HIGH buttons."""
    reply = send_link(monkeypatch, INSTAGRAM, fake_info({1080: (20 * MB, True), 480: (5 * MB, True)}))
    assert reply.buttons == {"🔽 Low (5.0MB)": "q:fast", "🔼 HIGH (20.0MB)": "q:full"}


def test_high_too_big_becomes_the_best_that_fits(monkeypatch, sizes):
    """Checks HIGH is replaced by the tallest resolution that can be sent."""
    reply = send_link(monkeypatch, INSTAGRAM, fake_info(
        {1080: (99 * MB, True), 720: (40 * MB, True), 480: (5 * MB, True)}))
    assert reply.buttons == {"🔽 Low (5.0MB)": "q:fast", "🔼 720p (40.0MB)": "r:720"}
    assert "50MB" in reply.shown


def test_low_too_big_offers_a_smaller_one(monkeypatch, sizes):
    """Checks a long video still gets a button when only a height below Low fits."""
    reply = send_link(monkeypatch, INSTAGRAM, fake_info({480: (70 * MB, True), 240: (30 * MB, True)}))
    assert reply.buttons == {"🔼 240p (30.0MB)": "r:240"}


def test_high_too_big_and_only_low_fits(monkeypatch, sizes):
    """Checks the same file isn't offered twice."""
    reply = send_link(monkeypatch, INSTAGRAM, fake_info({1080: (99 * MB, True), 480: (5 * MB, True)}))
    assert reply.buttons == {"🔽 Low (5.0MB)": "q:fast"}


def test_other_sites_still_work_when_the_lookup_fails(monkeypatch, sizes):
    """Checks Low and HIGH are offered without sizes when the video can't be looked up."""
    reply = send_link(monkeypatch, INSTAGRAM, Exception("login needed"))
    assert reply.buttons == {"🔽 Low": "q:fast", "🔼 HIGH": "q:full"}


def test_too_big_after_downloading_suggests_lower_quality(monkeypatch, tmp_path):
    """Checks the last check still stops a file whose size wasn't known, and it isn't counted."""
    monkeypatch.setattr(bot, "MAX_TELEGRAM_UPLOAD_BYTES", 4)
    shown = []

    async def record(self, text, **kwargs):
        shown.append(text)

    monkeypatch.setattr(FakeMessage, "edit_text", record)
    assert run_bot_download(monkeypatch, tmp_path)["total"] == 0
    assert "lower quality" in shown[-1]
