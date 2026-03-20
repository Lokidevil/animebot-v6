#!/usr/bin/env python3
"""AnimeFLV Telegram Bot - Main Entry Point"""
import asyncio
import logging
import os
import shutil
import sys

from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
)

from config import BOT_TOKEN, ADMIN_ID, DOWNLOAD_DIR
from database import Database
from handlers.admin import AdminHandlers
from handlers.user import UserHandlers
from handlers.download import DownloadHandlers
from services.monitor import AnimeMonitor
from services.queue_manager import DownloadQueueManager
from services.scheduler import PermissionScheduler

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


def _clean_download_dir():
    """
    Nuke the entire download directory on startup.
    Removes any leftover files from a previous crashed run so we start
    with an empty /tmp/animebot and don't waste Railway's disk space.
    """
    if os.path.exists(DOWNLOAD_DIR):
        try:
            shutil.rmtree(DOWNLOAD_DIR)
            logger.info(f"🧹 Cleaned {DOWNLOAD_DIR} on startup")
        except Exception as exc:
            logger.warning(f"Could not clean {DOWNLOAD_DIR}: {exc}")
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)


async def post_init(application: Application) -> None:
    db    = application.bot_data["db"]
    queue = application.bot_data["queue"]

    scheduler = PermissionScheduler(db, application.bot)
    monitor   = AnimeMonitor(db, application.bot, queue)

    application.bot_data["scheduler"] = scheduler
    application.bot_data["monitor"]   = monitor

    asyncio.create_task(scheduler.run())
    asyncio.create_task(queue.run())
    asyncio.create_task(monitor.run())

    # ── Register bot commands (visible when user types "/") ──────────────────
    from telegram import BotCommand, BotCommandScopeDefault, BotCommandScopeChat

    # Commands visible to ALL users
    user_commands = [
        BotCommand("start",            "🏠 Menú principal"),
        BotCommand("ayuda",            "❓ Guía de comandos"),
        BotCommand("emision",          "📺 Animes en emisión ahora"),
        BotCommand("descargar",        "📥 Descargar un episodio"),
        BotCommand("seguir",           "💖 Seguir un anime"),
        BotCommand("dejar_seguir",     "💔 Dejar de seguir un anime"),
        BotCommand("mis_seguimientos", "📋 Ver mis animes seguidos"),
    ]

    # Extra commands visible ONLY to the admin
    admin_commands = user_commands + [
        BotCommand("auto_on",          "🟡 Modo auto: solo whitelist"),
        BotCommand("auto_all",         "🟢 Modo auto: descargar todo"),
        BotCommand("auto_off",         "🔴 Desactivar modo automático"),
        BotCommand("whitelist",        "📋 Ver lista blanca"),
        BotCommand("whitelist_add",    "➕ Añadir anime a whitelist"),
        BotCommand("whitelist_remove", "➖ Quitar anime de whitelist"),
        BotCommand("add_user",         "✅ Conceder acceso a usuario"),
        BotCommand("remove_user",      "❌ Revocar acceso de usuario"),
        BotCommand("list_users",       "👥 Listar usuarios autorizados"),
        BotCommand("set_canal",        "📢 Configurar canal de publicación"),
        BotCommand("config",           "⚙️ Panel de configuración"),
        BotCommand("stop_bot",         "🛑 Pausar el bot"),
        BotCommand("start_bot",        "▶️ Reanudar el bot"),
    ]

    try:
        # Set default scope (all users see user_commands)
        await application.bot.set_my_commands(
            user_commands,
            scope=BotCommandScopeDefault(),
        )
        # Admin sees the full list in their private chat
        await application.bot.set_my_commands(
            admin_commands,
            scope=BotCommandScopeChat(chat_id=ADMIN_ID),
        )
        logger.info("✅ Bot commands registered in Telegram menu")
    except Exception as exc:
        logger.warning(f"Could not register commands: {exc}")

    logger.info("✅ All services started")

    try:
        stopped = await db.get_config("bot_stopped")
        mode    = await db.get_config("auto_mode") or "off"
        await application.bot.send_message(
            ADMIN_ID,
            f"🤖 *Bot iniciado*\n"
            f"• Estado: {'🛑 DETENIDO' if stopped == 'true' else '✅ Activo'}\n"
            f"• Modo auto: `{mode.upper()}`\n"
            f"• Cola de descargas: 1 simultánea (disco protegido)",
            parse_mode="Markdown",
        )
    except Exception as exc:
        logger.warning(f"Admin notify: {exc}")


def main():
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN not set!"); sys.exit(1)
    if not ADMIN_ID:
        logger.error("ADMIN_ID not set!");  sys.exit(1)

    # ── Clean leftover temp files before starting ──
    _clean_download_dir()

    # ── Database ──
    db = Database()
    db.initialize()

    # ── Application ──
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.bot_data["db"]    = db
    app.bot_data["queue"] = DownloadQueueManager(app.bot)

    # ── Handlers ──
    admin_h    = AdminHandlers(db)
    user_h     = UserHandlers(db)
    download_h = DownloadHandlers(db)

    # Admin commands
    app.add_handler(CommandHandler("add_user",         admin_h.add_user))
    app.add_handler(CommandHandler("remove_user",      admin_h.remove_user))
    app.add_handler(CommandHandler("list_users",       admin_h.list_users))
    app.add_handler(CommandHandler("set_canal",        admin_h.set_canal))
    app.add_handler(CommandHandler("auto_on",          admin_h.auto_on))
    app.add_handler(CommandHandler("auto_all",         admin_h.auto_all))
    app.add_handler(CommandHandler("auto_off",         admin_h.auto_off))
    app.add_handler(CommandHandler("stop_bot",         admin_h.stop_bot))
    app.add_handler(CommandHandler("start_bot",        admin_h.start_bot))
    app.add_handler(CommandHandler("config",           admin_h.config))
    app.add_handler(CommandHandler("whitelist_add",    admin_h.whitelist_add))
    app.add_handler(CommandHandler("whitelist_remove", admin_h.whitelist_remove))
    app.add_handler(CommandHandler("whitelist",        admin_h.whitelist_show))

    # User commands
    app.add_handler(CommandHandler("start",            user_h.start))
    app.add_handler(CommandHandler("ayuda",            user_h.ayuda))
    app.add_handler(CommandHandler("emision",          user_h.emision))
    app.add_handler(CommandHandler("seguir",           user_h.seguir))
    app.add_handler(CommandHandler("dejar_seguir",     user_h.dejar_seguir))
    app.add_handler(CommandHandler("mis_seguimientos", user_h.mis_seguimientos))

    # Download commands
    app.add_handler(CommandHandler("descargar",        download_h.descargar))
    app.add_handler(CommandHandler("download",         download_h.descargar))

    # Callbacks
    app.add_handler(CallbackQueryHandler(admin_h.handle_callback,    pattern="^admin_"))
    app.add_handler(CallbackQueryHandler(download_h.handle_callback, pattern="^dl_"))
    app.add_handler(CallbackQueryHandler(user_h.handle_callback,     pattern="^user_"))

    # Text (menu buttons)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, user_h.handle_text))

    logger.info("🚀 AnimeFLV Bot starting…")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
