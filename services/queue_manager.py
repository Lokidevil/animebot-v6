"""
Download Queue Manager
======================
Serialises all downloads behind a single asyncio.Semaphore(1) so that
only ONE episode is ever on disk at a time.

Each job is a dict:
  {
    "slug":      str,
    "name":      str,
    "episode":   str,
    "page_url":  str,
    "channel":   str | None,
    "followers": list[int],
    "anime_info": AnimeInfo | None,
  }

The manager:
  1. Puts jobs in an asyncio.Queue (FIFO).
  2. A single worker coroutine drains the queue one job at a time.
  3. After sending every part it immediately deletes those files.
  4. If anything raises, files are cleaned up in a finally block.
"""
import asyncio
import logging
from pathlib import Path
from typing import Optional

from telegram import Bot
from telegram.error import TelegramError

from config import DOWNLOAD_DIR
from services.downloader import DownloadService
from services.scraper import AnimeFLVScraper

logger = logging.getLogger(__name__)


class DownloadQueueManager:

    def __init__(self, bot: Bot):
        self.bot        = bot
        self._queue: asyncio.Queue = asyncio.Queue()
        self._semaphore = asyncio.Semaphore(1)   # ← only 1 download at a time
        self._running   = True
        self._downloader = DownloadService()
        self._scraper    = AnimeFLVScraper()

    # ── public ───────────────────────────────────────────────────────────────

    def enqueue(self, job: dict):
        """Add a download job. Non-blocking."""
        self._queue.put_nowait(job)
        logger.info(f"Queued: {job['name']} ep{job['episode']}  "
                    f"(queue depth now {self._queue.qsize()})")

    async def run(self):
        """Drain the queue forever. Run as an asyncio task."""
        logger.info("📥 Download queue worker started")
        while self._running:
            try:
                job = await asyncio.wait_for(self._queue.get(), timeout=5.0)
            except asyncio.TimeoutError:
                continue
            try:
                await self._process(job)
            except Exception as exc:
                logger.error(f"Job failed ({job['name']} ep{job['episode']}): {exc}")
            finally:
                self._queue.task_done()
                # Always sweep the work dir after each job
                _nuke_work_dir(job["name"])

    def stop(self):
        self._running = False

    # ── private ──────────────────────────────────────────────────────────────

    async def _process(self, job: dict):
        name       = job["name"]
        episode    = job["episode"]
        slug       = job["slug"]
        page_url   = job["page_url"]
        channel    = job.get("channel")
        followers  = job.get("followers", [])
        anime_info = job.get("anime_info")

        async with self._semaphore:          # ← serialise here
            logger.info(f"▶ Starting download: {name} ep{episode}")

            streams = await self._scraper.get_episode_streams(page_url)
            if not streams:
                logger.warning(f"No streams for {name} ep{episode}")
                return

            parts: list[Path] = []
            try:
                parts = await self._downloader.download_episode(
                    streams, name, episode
                )
                if not parts:
                    logger.error(f"Download returned no files: {name} ep{episode}")
                    return

                caption = _build_caption(name, episode, anime_info, channel)

                # Send to channel
                if channel:
                    await _send_media(self.bot, channel, parts, caption, anime_info)

                # Send to individual followers
                for uid in followers:
                    await _send_media(self.bot, uid, parts, caption, anime_info)

            finally:
                # Aggressive cleanup: delete every part immediately after sending
                for p in parts:
                    _safe_unlink(p)
                # Also nuke any leftover in the work dir
                _nuke_work_dir(name)

        logger.info(f"✅ Done: {name} ep{episode}")


# ── helpers ──────────────────────────────────────────────────────────────────

def _build_caption(name: str, episode: str, anime_info, channel: Optional[str]) -> str:
    channel_name = channel.lstrip("@") if channel else "AnimeBot"
    synopsis = ""
    if anime_info and getattr(anime_info, "synopsis", ""):
        synopsis = f"\n\n📖 *Sinopsis:* {anime_info.synopsis[:300]}..."
    hashtag = name.replace(" ", "").replace("-", "")
    return (
        f"🎌 *{name}*\n"
        f"📺 Episodio *{episode}*"
        f"{synopsis}"
        f"\n\n#{hashtag} #{channel_name}"
    )


async def _send_media(bot: Bot, target, parts: list[Path], caption: str, anime_info):
    """Send cover photo + video parts to a chat_id or channel username."""
    try:
        if anime_info and getattr(anime_info, "cover_url", ""):
            try:
                await bot.send_photo(
                    chat_id=target,
                    photo=anime_info.cover_url,
                    caption=caption,
                    parse_mode="Markdown",
                )
            except TelegramError:
                pass  # cover is optional

        total = len(parts)
        for i, part in enumerate(parts):
            part_caption = caption if total == 1 else f"*Parte {i+1}/{total}*"
            with open(part, "rb") as fh:
                await bot.send_video(
                    chat_id=target,
                    video=fh,
                    caption=part_caption,
                    parse_mode="Markdown",
                    supports_streaming=True,
                )
    except TelegramError as exc:
        logger.error(f"send_media → {target}: {exc}")


def _safe_unlink(path: Path):
    try:
        if path.exists():
            path.unlink()
            logger.debug(f"Deleted {path.name}")
    except Exception as exc:
        logger.warning(f"Could not delete {path}: {exc}")


def _nuke_work_dir(anime_name: str):
    """Remove every file (and empty dirs) left in the anime's work directory."""
    import re
    from config import DOWNLOAD_DIR as DL_DIR
    safe_name = re.sub(r"[^\w\-]", "_", anime_name)[:50]
    work_root = Path(DL_DIR) / safe_name
    if not work_root.exists():
        return
    for f in work_root.rglob("*"):
        if f.is_file():
            _safe_unlink(f)
    # Remove empty subdirectories bottom-up
    for d in sorted(work_root.rglob("*"), reverse=True):
        if d.is_dir():
            try:
                d.rmdir()
            except Exception:
                pass
    try:
        work_root.rmdir()
    except Exception:
        pass
