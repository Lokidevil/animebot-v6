"""
Admin handlers - includes whitelist management and three auto modes.
"""
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from config import ADMIN_ID
from database import Database
from services.scraper import AnimeFLVScraper

logger = logging.getLogger(__name__)
_scraper = AnimeFLVScraper()


def admin_only(func):
    async def wrapper(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != ADMIN_ID:
            await update.message.reply_text("⛔ Solo el administrador puede usar este comando.")
            return
        return await func(self, update, context)
    wrapper.__name__ = func.__name__
    return wrapper


class AdminHandlers:
    def __init__(self, db: Database):
        self.db = db

    # ── /add_user ────────────────────────────────────────────────────────────

    @admin_only
    async def add_user(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        if len(args) < 2:
            await update.message.reply_text(
                "📝 Uso: `/add_user <user_id> <duración>`\n"
                "Ejemplos: `7d` = 7 días · `2h` = 2 horas · `1m` = 1 mes",
                parse_mode=ParseMode.MARKDOWN)
            return
        try:
            user_id = int(args[0])
        except ValueError:
            await update.message.reply_text("❌ El user_id debe ser un número.")
            return
        expires_at = _parse_duration(args[1])
        if expires_at is None:
            await update.message.reply_text("❌ Formato inválido. Usa: `7d`, `2h`, `1m`", parse_mode=ParseMode.MARKDOWN)
            return
        await self.db.add_user(user_id, "", expires_at, ADMIN_ID)
        exp_str = expires_at.strftime("%d/%m/%Y %H:%M UTC")
        await update.message.reply_text(
            f"✅ Usuario `{user_id}` añadido.\n⏳ Acceso hasta: *{exp_str}*",
            parse_mode=ParseMode.MARKDOWN)
        try:
            await context.bot.send_message(
                user_id,
                f"✅ Se te ha concedido acceso al bot hasta el *{exp_str}*.",
                parse_mode=ParseMode.MARKDOWN)
        except Exception:
            pass

    # ── /remove_user ─────────────────────────────────────────────────────────

    @admin_only
    async def remove_user(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.args:
            await update.message.reply_text("Uso: `/remove_user <user_id>`", parse_mode=ParseMode.MARKDOWN)
            return
        try:
            uid = int(context.args[0])
        except ValueError:
            await update.message.reply_text("❌ user_id inválido.")
            return
        await self.db.remove_user(uid)
        await update.message.reply_text(f"✅ Usuario `{uid}` eliminado.", parse_mode=ParseMode.MARKDOWN)

    # ── /list_users ──────────────────────────────────────────────────────────

    @admin_only
    async def list_users(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        from messages import user_expiry_str
        users = await self.db.list_users()
        if not users:
            await update.message.reply_text(
                "📭 *Sin nakamas todavía*\n\nUsa `/add_user <id> <tiempo>` para añadir usuarios\\.",
                parse_mode=ParseMode.MARKDOWN_V2)
            return
        lines = [f"👥 *Nakamas autorizados \\({len(users)}\\):*\n"]
        for u in users:
            status = user_expiry_str(u["expires_at"])
            lines.append(f"• `{u['user_id']}` — {status}")
        lines.append("\n_/remove\\_user \\<id\\> para revocar acceso_")
        await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN_V2)

    # ── /set_canal ───────────────────────────────────────────────────────────

    @admin_only
    async def set_canal(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.args:
            await update.message.reply_text("Uso: `/set_canal @nombre_canal`", parse_mode=ParseMode.MARKDOWN)
            return
        channel = context.args[0]
        if not channel.startswith("@"):
            channel = "@" + channel
        await self.db.set_config("channel", channel)
        await update.message.reply_text(f"✅ Canal configurado: *{channel}*", parse_mode=ParseMode.MARKDOWN)

    # ── auto modes ───────────────────────────────────────────────────────────

    @admin_only
    async def auto_on(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Whitelist mode."""
        await self.db.set_config("auto_mode", "whitelist")
        wl = await self.db.whitelist_list()
        names = "\n".join(f"  • {w['anime_name']}" for w in wl) if wl else "  _(vacía — añade con /whitelist\\_add)_"
        await update.message.reply_text(
            "✅ Modo automático *WHITELIST* activado.\n\n"
            "Solo se descargarán los animes de tu lista:\n"
            f"{names}\n\n"
            "Usa `/auto_all` para descargar *todo* lo nuevo.\n"
            "Usa `/auto_off` para desactivar.",
            parse_mode=ParseMode.MARKDOWN)

    @admin_only
    async def auto_all(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Download everything mode - warn the user."""
        await self.db.set_config("auto_mode", "all")
        await update.message.reply_text(
            "⚠️ Modo automático *TODO* activado.\n\n"
            "⚡ El bot descargará *cada nuevo episodio* que aparezca en la portada de AnimeFLV, "
            "sin importar el anime.\n\n"
            "Esto puede consumir mucho almacenamiento y ancho de banda.\n"
            "Usa `/auto_on` para volver al modo whitelist, o `/auto_off` para desactivar.",
            parse_mode=ParseMode.MARKDOWN)

    @admin_only
    async def auto_off(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.db.set_config("auto_mode", "off")
        await update.message.reply_text(
            "⏸️ Modo automático *DESACTIVADO*.\n"
            "Solo los seguimientos individuales (/seguir) siguen activos.",
            parse_mode=ParseMode.MARKDOWN)

    # ── whitelist commands ────────────────────────────────────────────────────

    @admin_only
    async def whitelist_add(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.args:
            await update.message.reply_text(
                "Uso: `/whitelist_add <nombre del anime>`", parse_mode=ParseMode.MARKDOWN)
            return
        query = " ".join(context.args)
        msg = await update.message.reply_text(f"🔍 Buscando *{query}*...", parse_mode=ParseMode.MARKDOWN)
        results = await _scraper.search_anime(query)
        if not results:
            await msg.edit_text("❌ No se encontraron resultados.")
            return
        if len(results) == 1:
            a = results[0]
            await self.db.whitelist_add(a.slug, a.name)
            await msg.edit_text(
                f"✅ *{a.name}* añadido a la whitelist.\n"
                f"Se descargará automáticamente cuando el modo sea WHITELIST o TODO.",
                parse_mode=ParseMode.MARKDOWN)
            return
        buttons = [
            [InlineKeyboardButton(a.name[:40], callback_data=f"admin_wl_add_{a.slug}_{a.name[:30]}")]
            for a in results[:6]
        ]
        await msg.edit_text("Selecciona el anime:", reply_markup=InlineKeyboardMarkup(buttons))

    @admin_only
    async def whitelist_remove(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        wl = await self.db.whitelist_list()
        if not wl:
            await update.message.reply_text("📭 La whitelist está vacía.")
            return
        if context.args:
            query = " ".join(context.args).lower()
            match = next((w for w in wl if query in w["anime_name"].lower()), None)
            if match:
                await self.db.whitelist_remove(match["anime_slug"])
                await update.message.reply_text(
                    f"✅ *{match['anime_name']}* eliminado de la whitelist.",
                    parse_mode=ParseMode.MARKDOWN)
                return
        buttons = [
            [InlineKeyboardButton(f"❌ {w['anime_name'][:35]}", callback_data=f"admin_wl_rm_{w['anime_slug']}")]
            for w in wl
        ]
        await update.message.reply_text(
            "Selecciona el anime a eliminar de la whitelist:",
            reply_markup=InlineKeyboardMarkup(buttons))

    @admin_only
    async def whitelist_show(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        wl = await self.db.whitelist_list()
        mode = await self.db.get_config("auto_mode") or "off"
        mode_str = {"off": "🔴 OFF", "whitelist": "🟡 WHITELIST", "all": "🟢 TODO"}.get(mode, mode)
        if not wl:
            await update.message.reply_text(
                f"📋 Whitelist vacía.\nModo actual: *{mode_str}*\n\n"
                "Añade animes con `/whitelist_add <nombre>`",
                parse_mode=ParseMode.MARKDOWN)
            return
        lines = [f"📋 *Whitelist* — Modo: *{mode_str}*\n"]
        for w in wl:
            lines.append(f"• {w['anime_name']}")
        lines.append("\n_Usa /whitelist\\_add o /whitelist\\_remove para gestionar._")
        await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN)

    # ── /stop_bot / /start_bot ────────────────────────────────────────────────

    @admin_only
    async def stop_bot(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.db.set_config("bot_stopped", "true")
        await update.message.reply_text(
            "🛑 Bot *DETENIDO*.\nUsa `/start_bot` para reanudar.",
            parse_mode=ParseMode.MARKDOWN)

    @admin_only
    async def start_bot(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.db.set_config("bot_stopped", "false")
        await update.message.reply_text(
            "▶️ *¡El bot ha despertado!* 💪\n_Watashi wa koko ni iru~ 🎌_",
            parse_mode=ParseMode.MARKDOWN)

    # ── /config ──────────────────────────────────────────────────────────────

    @admin_only
    async def config(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        from messages import auto_mode_str, user_expiry_str
        mode    = await self.db.get_config("auto_mode") or "off"
        stopped = await self.db.get_config("bot_stopped")
        channel = await self.db.get_config("channel") or "Sin configurar"
        wl      = await self.db.whitelist_list()
        users   = await self.db.list_users()

        bot_icon = "🛑 DETENIDO" if stopped == "true" else "✅ Activo"
        wl_str   = f"{len(wl)} anime(s)" if wl else "vacía"

        text = (
            "⚙️ *Panel de Control — AnimeFLV Bot* 🎌\n\n"
            f"🤖 *Estado:* {bot_icon}\n"
            f"📡 *Modo auto:* {auto_mode_str(mode)}\n"
            f"📢 *Canal:* `{channel}`\n"
            f"📋 *Whitelist:* {wl_str}\n"
            f"👥 *Usuarios:* {len(users)} autorizado(s)\n"
        )
        keyboard = [
            [
                InlineKeyboardButton("🟡 Whitelist", callback_data="admin_mode_whitelist"),
                InlineKeyboardButton("🟢 Todo",      callback_data="admin_mode_all"),
                InlineKeyboardButton("🔴 Off",       callback_data="admin_mode_off"),
            ],
            [
                InlineKeyboardButton(
                    "▶️ Reanudar bot" if stopped == "true" else "⏸️ Detener bot",
                    callback_data="admin_bot_start" if stopped == "true" else "admin_bot_stop"
                )
            ],
            [InlineKeyboardButton("📋 Ver whitelist",   callback_data="admin_wl_show")],
            [InlineKeyboardButton("👥 Listar usuarios", callback_data="admin_list_users")],
        ]
        await update.message.reply_text(
            text, parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(keyboard))

    # ── callbacks ────────────────────────────────────────────────────────────

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        if query.from_user.id != ADMIN_ID:
            await query.answer("⛔ Solo admin.", show_alert=True)
            return
        data = query.data

        if data == "admin_mode_whitelist":
            await self.db.set_config("auto_mode", "whitelist")
            await query.edit_message_text("🟡 Modo *WHITELIST* activado.\nSolo se descargan los animes de tu lista.", parse_mode=ParseMode.MARKDOWN)
        elif data == "admin_mode_all":
            await self.db.set_config("auto_mode", "all")
            await query.edit_message_text("🟢 Modo *TODO* activado.\n⚠️ Se descargará cada nuevo episodio detectado.", parse_mode=ParseMode.MARKDOWN)
        elif data == "admin_mode_off":
            await self.db.set_config("auto_mode", "off")
            await query.edit_message_text("🔴 Modo automático *OFF*.\nSolo seguimientos individuales activos.", parse_mode=ParseMode.MARKDOWN)
        elif data == "admin_bot_stop":
            await self.db.set_config("bot_stopped", "true")
            await query.edit_message_text("🛑 Bot *DETENIDO*.", parse_mode=ParseMode.MARKDOWN)
        elif data == "admin_bot_start":
            await self.db.set_config("bot_stopped", "false")
            await query.edit_message_text("✅ Bot *REANUDADO*.", parse_mode=ParseMode.MARKDOWN)
        elif data == "admin_wl_show":
            wl = await self.db.whitelist_list()
            if not wl:
                await query.edit_message_text("📭 Whitelist vacía.\nUsa `/whitelist_add <nombre>` para añadir.", parse_mode=ParseMode.MARKDOWN)
            else:
                lines = ["📋 *Whitelist actual:*\n"] + [f"• {w['anime_name']}" for w in wl]
                await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN)
        elif data == "admin_list_users":
            users = await self.db.list_users()
            if not users:
                await query.edit_message_text("📭 No hay usuarios autorizados.")
            else:
                now = datetime.now(timezone.utc)
                lines = ["👥 *Usuarios:*\n"]
                for u in users:
                    exp = u["expires_at"]
                    if exp:
                        rem = datetime.fromisoformat(exp) - now
                        status = f"✅ {rem.days}d" if rem.total_seconds() > 0 else "❌"
                    else:
                        status = "♾️"
                    lines.append(f"• `{u['user_id']}` — {status}")
                await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN)
        elif data.startswith("admin_wl_add_"):
            # format: admin_wl_add_<slug>_<name>
            rest = data[len("admin_wl_add_"):]
            parts = rest.split("_", 1)
            slug = parts[0]
            name = parts[1] if len(parts) > 1 else slug
            await self.db.whitelist_add(slug, name)
            await query.edit_message_text(f"✅ *{name}* añadido a la whitelist.", parse_mode=ParseMode.MARKDOWN)
        elif data.startswith("admin_wl_rm_"):
            slug = data[len("admin_wl_rm_"):]
            await self.db.whitelist_remove(slug)
            await query.edit_message_text("✅ Eliminado de la whitelist.")


# ── helpers ──────────────────────────────────────────────────────────────────

def _parse_duration(s: str) -> Optional[datetime]:
    m = re.fullmatch(r"(\d+)([dhm])", s.strip().lower())
    if not m:
        return None
    amount, unit = int(m.group(1)), m.group(2)
    now = datetime.now(timezone.utc)
    if unit == "h": return now + timedelta(hours=amount)
    if unit == "d": return now + timedelta(days=amount)
    if unit == "m": return now + timedelta(days=amount * 30)
    return None
