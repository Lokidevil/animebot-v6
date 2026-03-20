"""
Anime monitor - enqueues new episodes instead of downloading directly.
The DownloadQueueManager serialises downloads 1-at-a-time.
"""
import asyncio
import logging

from telegram import Bot

from config import SCRAPE_INTERVAL
from database import Database
from services.scraper import AnimeFLVScraper
from services.queue_manager import DownloadQueueManager

logger = logging.getLogger(__name__)


class AnimeMonitor:

    def __init__(self, db: Database, bot: Bot, queue: DownloadQueueManager):
        self.db      = db
        self.bot     = bot
        self.queue   = queue
        self.scraper = AnimeFLVScraper()
        self._running = True

    async def run(self):
        logger.info("📡 Anime monitor started")
        while self._running:
            try:
                await self._check_cycle()
            except Exception as exc:
                logger.error(f"Monitor cycle error: {exc}")
            await asyncio.sleep(SCRAPE_INTERVAL)

    async def _check_cycle(self):
        if await self.db.get_config("bot_stopped") == "true":
            return

        auto_mode    = await self.db.get_config("auto_mode") or "off"
        channel      = await self.db.get_config("channel")
        whitelist    = await self.db.whitelist_slugs()
        all_followed = await self.db.get_all_followed_slugs()

        latest = await self.scraper.get_latest_episodes()
        if not latest:
            logger.warning("No episodes from scraper")
            return

        for ep in latest:
            slug     = ep["slug"]
            ep_num   = ep["episode_num"]
            name     = ep["name"]
            page_url = ep["page_url"]

            if await self.db.is_seen(slug, ep_num):
                continue

            has_followers = slug in all_followed
            in_whitelist  = slug in whitelist

            if auto_mode == "off":
                if not has_followers:
                    continue
            elif auto_mode == "whitelist":
                if not in_whitelist and not has_followers:
                    continue
            elif auto_mode == "all":
                pass
            else:
                continue

            await self.db.mark_seen(slug, ep_num)
            logger.info(f"🆕 Queuing {name} ep{ep_num} (mode={auto_mode})")

            # Fetch anime metadata once per episode (lightweight)
            anime_info = await self.scraper.get_anime_info(slug)

            # Determine who gets this episode
            send_channel = channel and (
                auto_mode == "all" or
                (auto_mode == "whitelist" and in_whitelist)
            )

            follower_ids: list[int] = []
            for row in await self.db.get_followers(slug):
                uid = row["user_id"]
                if await self.db.is_authorized(uid):
                    follower_ids.append(uid)

            self.queue.enqueue({
                "slug":       slug,
                "name":       name,
                "episode":    ep_num,
                "page_url":   page_url,
                "channel":    channel if send_channel else None,
                "followers":  follower_ids,
                "anime_info": anime_info,
            })

    def stop(self):
        self._running = False
