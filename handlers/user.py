"""User command handlers — uses messages.py for all text."""
import logging

from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from config import ADMIN_ID
from database import Database
from messages import welcome, USER_HELP, ADMIN_HELP, auto_mode_str
from services.scraper import AnimeFLVScraper

logger = logging.getLogger(__name__)
_scraper = AnimeFLVScraper()


def _main_keyboard(is_admin: bool) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton("📥 Descargar ahora"), KeyboardButton("📋 Animes en emisión")],
        [KeyboardButton("🔔 Mis seguimientos"), KeyboardButton("❓ Ayuda")],
    ]
    if is_admin:
        rows.append([KeyboardButton("⚙️ Administración")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, persistent=True)


def _admin_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton("👥 Gestionar usuarios"), KeyboardButton("📡 Configurar canal")],
        [KeyboardButton("📋 Ver whitelist"),      KeyboardButton("➕ Whitelist add")],
        [KeyboardButton("🤖 Modo auto"),          KeyboardButton("⏯️ Detener/Iniciar")],
        [KeyboardButton("🔙 Menú principal")],
    ], resize_keyboard=True)


class UserHandlers:
    def __init__(self, db: Database):
        self.db = db

    async def _check_auth(self, update: Update) -> bool:
        uid = update.effective_user.id
        if await self.db.get_config("bot_stopped") == "true" and uid != ADMIN_ID:
            await update.message.reply_text(
                "🛑 *El bot está en pausa*\\.\nContacta al administrador para más info\\.",
                parse_mode=ParseMode.MARKDOWN_V2)
            return False
        if not await self.db.is_authorized(uid):
            await update.message.reply_text(
                "⛔ *Sin acceso*\n\n"
                "No estás autorizado para usar este bot\\.\n"
                "Contacta al administrador para obtener acceso\\. 🙏",
                parse_mode=ParseMode.MARKDOWN_V2)
            return False
        return True

    # ── /start ───────────────────────────────────────────────────────────────

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        uid      = update.effective_user.id
        is_admin = uid == ADMIN_ID
        name     = update.effective_user.first_name or "Senpai"
        mode     = await self.db.get_config("auto_mode") or "off"

        await update.message.reply_text(
            welcome(name, mode, is_admin),
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=_main_keyboard(is_admin),
        )

    # ── /ayuda ───────────────────────────────────────────────────────────────

    async def ayuda(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        uid      = update.effective_user.id
        is_admin = uid == ADMIN_ID

        # Always send user help
        await update.message.reply_text(USER_HELP, parse_mode=ParseMode.MARKDOWN_V2)

        # Send admin help in a second message if applicable
        if is_admin:
            await update.message.reply_text(ADMIN_HELP, parse_mode=ParseMode.MARKDOWN_V2)

    # ── /emision ─────────────────────────────────────────────────────────────

    async def emision(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._check_auth(update):
            return
        msg = await update.message.reply_text("📡 *Conectando con AnimeFLV…* 🔄", parse_mode=ParseMode.MARKDOWN)
        animes = await _scraper.get_emission_list()
        if not animes:
            await msg.edit_text("❌ No se pudo obtener la lista\\. Intenta de nuevo en un momento\\.", parse_mode=ParseMode.MARKDOWN_V2)
            return
        lines   = ["📺 *Animes en emisión ahora mismo:*\n"]
        buttons = []
        for i, a in enumerate(animes[:30], 1):
            lines.append(f"{i}\\. {_esc(a.name)}")
            if i <= 10:
                buttons.append([InlineKeyboardButton(f"🔔 Seguir: {a.name[:28]}", callback_data=f"user_follow_{a.slug}")])
        await msg.edit_text(
            "\n".join(lines),
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=InlineKeyboardMarkup(buttons) if buttons else None,
        )

    # ── /seguir ──────────────────────────────────────────────────────────────

    async def seguir(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._check_auth(update):
            return
        if not context.args:
            await update.message.reply_text(
                "💖 *¿A qué anime quieres seguir?*\n\n"
                "Uso: `/seguir <nombre del anime>`\n"
                "_Ejemplo:_ `/seguir Demon Slayer`",
                parse_mode=ParseMode.MARKDOWN)
            return
        query = " ".join(context.args)
        msg   = await update.message.reply_text(f"🔍 Buscando *{query}*\\.\\.\\.", parse_mode=ParseMode.MARKDOWN_V2)
        results = await _scraper.search_anime(query)
        if not results:
            await msg.edit_text("😢 No encontré ningún anime con ese nombre\\. ¿Está bien escrito?", parse_mode=ParseMode.MARKDOWN_V2)
            return
        if len(results) == 1:
            a = results[0]
            await self.db.add_following(update.effective_user.id, a.slug, a.name)
            await msg.edit_text(
                f"💖 *¡Ahora sigues {_esc(a.name)}\\!*\n\n"
                "Recibirás cada nuevo capítulo automáticamente en este chat\\. 📬\n"
                "_Usa /mis\\_seguimientos para ver tu lista\\._",
                parse_mode=ParseMode.MARKDOWN_V2)
            return
        buttons = [
            [InlineKeyboardButton(a.name[:40], callback_data=f"user_follow_{a.slug}")]
            for a in results[:6]
        ]
        await msg.edit_text(
            "🔍 *Encontré varios resultados\\. ¿Cuál es?*",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=InlineKeyboardMarkup(buttons))

    # ── /dejar_seguir ────────────────────────────────────────────────────────

    async def dejar_seguir(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._check_auth(update):
            return
        uid       = update.effective_user.id
        following = await self.db.get_following(uid)
        if not following:
            await update.message.reply_text(
                "📭 *No sigues ningún anime todavía*\n\n"
                "Usa `/seguir <nombre>` para empezar\\.",
                parse_mode=ParseMode.MARKDOWN_V2)
            return
        if context.args:
            query = " ".join(context.args).lower()
            match = next((f for f in following if query in f["anime_name"].lower()), None)
            if match:
                await self.db.remove_following(uid, match["anime_slug"])
                await update.message.reply_text(
                    f"💔 Ya no sigues *{_esc(match['anime_name'])}*\\.\n_Siempre puedes volver a seguirlo con /seguir_",
                    parse_mode=ParseMode.MARKDOWN_V2)
                return
        buttons = [
            [InlineKeyboardButton(f"💔 {f['anime_name'][:35]}", callback_data=f"user_unfollow_{f['anime_slug']}")]
            for f in following
        ]
        await update.message.reply_text(
            "💔 *¿Qué anime quieres dejar de seguir?*",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=InlineKeyboardMarkup(buttons))

    # ── /mis_seguimientos ────────────────────────────────────────────────────

    async def mis_seguimientos(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._check_auth(update):
            return
        following = await self.db.get_following(update.effective_user.id)
        if not following:
            await update.message.reply_text(
                "📭 *Tu lista de seguimientos está vacía*\n\n"
                "Usa `/seguir <nombre del anime>` para añadir uno\\. 💖",
                parse_mode=ParseMode.MARKDOWN_V2)
            return
        lines = [f"🔔 *Animes que sigues \\({len(following)}\\):*\n"]
        for i, f in enumerate(following, 1):
            lines.append(f"{i}\\. {_esc(f['anime_name'])}")
        lines.append("\n_Usa /dejar\\_seguir para quitar alguno\\._")
        await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN_V2)

    # ── text (menu buttons) ──────────────────────────────────────────────────

    async def handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        text     = update.message.text
        uid      = update.effective_user.id
        is_admin = uid == ADMIN_ID

        if text == "📥 Descargar ahora":
            from handlers.download import DownloadHandlers
            dh = context.bot_data.setdefault("download_handler", DownloadHandlers(self.db))
            context.args = []
            await dh.descargar(update, context)
        elif text == "📋 Animes en emisión":
            await self.emision(update, context)
        elif text == "🔔 Mis seguimientos":
            await self.mis_seguimientos(update, context)
        elif text == "❓ Ayuda":
            await self.ayuda(update, context)
        elif text == "🔙 Menú principal":
            await update.message.reply_text(
                "🏠 *Menú principal*", parse_mode=ParseMode.MARKDOWN,
                reply_markup=_main_keyboard(is_admin))
        elif text == "⚙️ Administración" and is_admin:
            mode = await self.db.get_config("auto_mode") or "off"
            await update.message.reply_text(
                f"⚙️ *Panel de Administración*\n🤖 Modo actual: *{auto_mode_str(mode)}*",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=_admin_keyboard())
        elif text == "👥 Gestionar usuarios" and is_admin:
            from handlers.admin import AdminHandlers
            await AdminHandlers(self.db).list_users(update, context)
        elif text == "📡 Configurar canal" and is_admin:
            channel = await self.db.get_config("channel") or "No configurado"
            await update.message.reply_text(
                f"📡 *Canal actual:* `{channel}`\n\nUsa: `/set_canal @nombre_canal`",
                parse_mode=ParseMode.MARKDOWN)
        elif text == "📋 Ver whitelist" and is_admin:
            from handlers.admin import AdminHandlers
            await AdminHandlers(self.db).whitelist_show(update, context)
        elif text == "➕ Whitelist add" and is_admin:
            await update.message.reply_text(
                "➕ Usa: `/whitelist_add <nombre del anime>`\n_Ejemplo: /whitelist\\_add One Piece_",
                parse_mode=ParseMode.MARKDOWN)
        elif text == "🤖 Modo auto" and is_admin:
            mode = await self.db.get_config("auto_mode") or "off"
            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("🟡 Whitelist", callback_data="admin_mode_whitelist"),
                InlineKeyboardButton("🟢 Todo",      callback_data="admin_mode_all"),
                InlineKeyboardButton("🔴 Off",       callback_data="admin_mode_off"),
            ]])
            await update.message.reply_text(
                f"🤖 *Modo automático*\nActual: *{auto_mode_str(mode)}*\n\nSelecciona el nuevo modo:",
                parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
        elif text == "⏯️ Detener/Iniciar" and is_admin:
            stopped = await self.db.get_config("bot_stopped")
            if stopped == "true":
                await self.db.set_config("bot_stopped", "false")
                await update.message.reply_text("▶️ *Bot REANUDADO*\\. ¡Watashi wa koko ni iru\\! 💪", parse_mode=ParseMode.MARKDOWN_V2)
            else:
                await self.db.set_config("bot_stopped", "true")
                await update.message.reply_text("🛑 *Bot DETENIDO*\\. Sayonara por ahora\\~ 😴", parse_mode=ParseMode.MARKDOWN_V2)

    # ── callbacks ────────────────────────────────────────────────────────────

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        uid  = query.from_user.id
        data = query.data
        if not await self.db.is_authorized(uid):
            await query.answer("⛔ Sin acceso.", show_alert=True)
            return
        if data.startswith("user_follow_"):
            slug = data[len("user_follow_"):]
            info = await _scraper.get_anime_info(slug)
            name = info.name if info else slug
            await self.db.add_following(uid, slug, name)
            await query.edit_message_text(
                f"💖 *¡Ahora sigues {_esc(name)}\\!*\nRecibirás cada nuevo episodio automáticamente\\. 📬",
                parse_mode=ParseMode.MARKDOWN_V2)
        elif data.startswith("user_unfollow_"):
            slug = data[len("user_unfollow_"):]
            await self.db.remove_following(uid, slug)
            await query.edit_message_text(
                "💔 Dejaste de seguir ese anime\\.\n_Siempre puedes volver con /seguir_",
                parse_mode=ParseMode.MARKDOWN_V2)


def _esc(text: str) -> str:
    """Escape special chars for MarkdownV2."""
    for ch in r"\_*[]()~`>#+-=|{}.!":
        text = text.replace(ch, f"\\{ch}")
    return text
