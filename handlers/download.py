"""
Download command handler - manual episode downloads via the queue.
"""
import logging
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from config import ADMIN_ID
from database import Database
from services.scraper import AnimeFLVScraper
from services.queue_manager import DownloadQueueManager

logger = logging.getLogger(__name__)
_scraper = AnimeFLVScraper()


class DownloadHandlers:
    def __init__(self, db: Database):
        self.db = db

    def _get_queue(self, context) -> DownloadQueueManager:
        return context.bot_data["queue"]

    async def _check_auth(self, update: Update) -> bool:
        uid = update.effective_user.id
        if await self.db.get_config("bot_stopped") == "true" and uid != ADMIN_ID:
            await update.message.reply_text("🛑 El bot está temporalmente detenido.")
            return False
        if not await self.db.is_authorized(uid):
            await update.message.reply_text("⛔ No tienes acceso.")
            return False
        return True

    # ── /descargar ───────────────────────────────────────────────────────────

    async def descargar(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._check_auth(update):
            return

        if not context.args:
            msg = await update.message.reply_text("🔄 Cargando animes en emisión…")
            animes = await _scraper.get_emission_list()
            if not animes:
                await msg.edit_text("❌ No se pudo obtener la lista.")
                return
            buttons = [
                [InlineKeyboardButton(a.name[:40], callback_data=f"dl_anime_{a.slug}")]
                for a in animes[:15]
            ]
            await msg.edit_text(
                "📥 *¿Qué anime quieres descargar?*",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=InlineKeyboardMarkup(buttons),
            )
            return

        query = " ".join(context.args)
        msg   = await update.message.reply_text(f"🔍 Buscando *{query}*…", parse_mode=ParseMode.MARKDOWN)
        results = await _scraper.search_anime(query)
        if not results:
            await msg.edit_text("❌ No se encontraron resultados.")
            return
        if len(results) == 1:
            await self._show_episodes(msg, results[0].slug)
            return
        buttons = [
            [InlineKeyboardButton(a.name[:40], callback_data=f"dl_anime_{a.slug}")]
            for a in results[:5]
        ]
        await msg.edit_text("Selecciona el anime:", reply_markup=InlineKeyboardMarkup(buttons))

    # ── callbacks ────────────────────────────────────────────────────────────

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        uid  = query.from_user.id
        data = query.data

        if not await self.db.is_authorized(uid):
            await query.answer("⛔ Sin acceso.", show_alert=True)
            return

        if data.startswith("dl_anime_"):
            slug = data[len("dl_anime_"):]
            await self._show_episodes(query.message, slug, edit=True)

        elif data.startswith("dl_ep_"):
            # dl_ep_<slug>_<epnum>
            rest  = data[len("dl_ep_"):]
            parts = rest.rsplit("_", 1)
            if len(parts) != 2:
                return
            slug, ep_num = parts
            await self._enqueue_manual(query, context, slug, ep_num, uid)

        elif data.startswith("dl_page_"):
            rest  = data[len("dl_page_"):]
            parts = rest.rsplit("_", 1)
            slug, page = parts[0], int(parts[1])
            await self._show_episodes(query.message, slug, edit=True, page=page)

    # ── helpers ──────────────────────────────────────────────────────────────

    async def _show_episodes(self, message, slug: str, edit: bool = False, page: int = 0):
        info = await _scraper.get_anime_info(slug)
        if not info:
            txt = "❌ No se pudo obtener la información."
            await (message.edit_text(txt) if edit else message.reply_text(txt))
            return

        episodes  = list(reversed(info.episodes))
        page_size = 10
        start     = page * page_size
        page_eps  = episodes[start:start + page_size]

        buttons = [
            [InlineKeyboardButton(f"📺 Ep {ep}", callback_data=f"dl_ep_{slug}_{ep}")]
            for ep in page_eps
        ]
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"dl_page_{slug}_{page-1}"))
        if start + page_size < len(episodes):
            nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"dl_page_{slug}_{page+1}"))
        if nav:
            buttons.append(nav)

        text = f"📺 *{info.name}*\n\nSelecciona el episodio:"
        if edit:
            await message.edit_text(text, parse_mode=ParseMode.MARKDOWN,
                                    reply_markup=InlineKeyboardMarkup(buttons))
        else:
            await message.reply_text(text, parse_mode=ParseMode.MARKDOWN,
                                     reply_markup=InlineKeyboardMarkup(buttons))

    async def _enqueue_manual(self, query, context, slug: str, ep_num: str, uid: int):
        """Add a manual download job to the shared queue."""
        from config import ANIMEFLV_BASE
        info     = await _scraper.get_anime_info(slug)
        name     = info.name if info else slug
        page_url = f"{ANIMEFLV_BASE}/ver/{slug}-{ep_num}"
        channel  = await self.db.get_config("channel")

        queue: DownloadQueueManager = context.bot_data["queue"]
        queue_depth = queue._queue.qsize()

        queue.enqueue({
            "slug":       slug,
            "name":       name,
            "episode":    ep_num,
            "page_url":   page_url,
            "channel":    None,       # manual downloads go only to the user
            "followers":  [uid],
            "anime_info": info,
        })

        pos_msg = f"\n_(posición en cola: #{queue_depth + 1})_" if queue_depth > 0 else ""
        await query.message.edit_text(
            f"✅ *{name}* Ep {ep_num} añadido a la cola de descarga.{pos_msg}\n\n"
            "Te lo enviaré cuando esté listo. 📬",
            parse_mode=ParseMode.MARKDOWN,
        )
