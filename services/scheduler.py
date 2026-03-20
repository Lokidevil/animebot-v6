"""
Scheduler - periodically removes expired users.
"""
import asyncio
import logging

from telegram import Bot

from database import Database

logger = logging.getLogger(__name__)
CHECK_INTERVAL = 3600  # check every hour


class PermissionScheduler:
    def __init__(self, db: Database, bot: Bot):
        self.db = db
        self.bot = bot

    async def run(self):
        logger.info("⏰ Permission scheduler started")
        while True:
            try:
                await self._expire_users()
            except Exception as e:
                logger.error(f"Scheduler error: {e}")
            await asyncio.sleep(CHECK_INTERVAL)

    async def _expire_users(self):
        expired = await self.db.get_expired_users()
        for row in expired:
            uid = row["user_id"]
            await self.db.remove_user(uid)
            logger.info(f"Expired user removed: {uid}")
            try:
                await self.bot.send_message(
                    uid,
                    "⏰ Tu acceso al bot ha expirado. Contacta al administrador."
                )
            except Exception:
                pass
