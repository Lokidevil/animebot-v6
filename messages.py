"""
Centralized message templates - otaku/anime tone 🌟
All text is stored here so it's easy to edit without touching handler logic.
"""
from datetime import datetime, timezone
from typing import Optional


# ══════════════════════════════════════════════════════════════════════════════
#  WELCOME
# ══════════════════════════════════════════════════════════════════════════════

def welcome(first_name: str, auto_mode: str, is_admin: bool) -> str:
    mode_badge = {
        "off":       "🔴 Desactivado",
        "whitelist": "🟡 Whitelist",
        "all":       "🟢 Modo TODO",
    }.get(auto_mode, "🔴 Desactivado")

    admin_block = (
        "\n\n👑 *Bienvenido, Administrador*\n"
        "Tienes acceso completo al panel de control.\n"
        "Usa ⚙️ *Administración* en el menú o `/config`."
    ) if is_admin else ""

    return (
        "```\n"
        "  ___        _            ___  _    __   __\n"
        " / _ \\ _ __ (_)_ __ ___  | __|| |   \\ \\ / /\n"
        "| (_) | '_ \\| | '_ ` _ \\ | _| | |__  \\ V / \n"
        " \\__\\_\\ .__/|_|_| |_| |_||_|  |____|  \\_/  \n"
        "       |_|          AnimeFLV Bot 🎌\n"
        "```\n"
        f"¡Konnichiwa, *{first_name}*\\-san! 👋\n\n"
        "Soy tu compañero otaku personal\\. Descargo, proceso y entrego "
        "los últimos capítulos de tus animes favoritos directo en Telegram\\. "
        "Sin anuncios\\. Sin límites\\. Solo anime\\. 🍜\n\n"
        f"🤖 *Modo automático:* {mode_badge}"
        f"{admin_block}\n\n"
        "╔══════════════════════════╗\n"
        "║  Usa el menú de abajo 👇  ║\n"
        "╚══════════════════════════╝"
    )


# ══════════════════════════════════════════════════════════════════════════════
#  HELP — USER
# ══════════════════════════════════════════════════════════════════════════════

USER_HELP = """\
🎌 *GUÍA DE COMANDOS — AnimeFLV Bot*

━━━━━━━━━━━━━━━━━━━━━━
📺 *EXPLORAR*
━━━━━━━━━━━━━━━━━━━━━━

📡 `/emision`
↳ Muestra todos los animes que están en emisión ahora mismo\\. ¡Perfecta para descubrir nuevas series\\!

🔍 `/descargar` \\[nombre\\]
↳ Descarga manualmente un episodio concreto\\. Puedes escribir el nombre directamente o elegir de la lista\\.

━━━━━━━━━━━━━━━━━━━━━━
🔔 *SEGUIMIENTOS*
━━━━━━━━━━━━━━━━━━━━━━

💖 `/seguir` \\<nombre\\>
↳ Sigue un anime y recibe cada nuevo capítulo automáticamente en tu chat\\. ¡Como una suscripción personal\\!
   _Ejemplo:_ `/seguir Demon Slayer`

💔 `/dejar_seguir` \\<nombre\\>
↳ Deja de recibir un anime\\. Puedes escribir el nombre o elegirlo de tu lista\\.
   _Ejemplo:_ `/dejar_seguir One Piece`

📋 `/mis_seguimientos`
↳ Ver todos los animes que estás siguiendo actualmente\\.

━━━━━━━━━━━━━━━━━━━━━━
ℹ️ *OTROS*
━━━━━━━━━━━━━━━━━━━━━━

🏠 `/start`
↳ Vuelve al menú principal con todos los botones\\.

❓ `/ayuda`
↳ Muestra este mensaje de ayuda\\.

━━━━━━━━━━━━━━━━━━━━━━
💡 *CONSEJOS*
━━━━━━━━━━━━━━━━━━━━━━
• Los episodios se descargan en cola \\(1 a la vez\\) para no saturar el servidor\\.
• Si el archivo supera 149 MB se comprime automáticamente manteniendo buena calidad\\.
• Los seguimientos funcionan aunque el modo automático global esté apagado\\.
"""


# ══════════════════════════════════════════════════════════════════════════════
#  HELP — ADMIN
# ══════════════════════════════════════════════════════════════════════════════

ADMIN_HELP = """\
👑 *PANEL DE ADMINISTRADOR*

━━━━━━━━━━━━━━━━━━━━━━
🤖 *MODO AUTOMÁTICO*
━━━━━━━━━━━━━━━━━━━━━━

🟡 `/auto_on`
↳ Activa el modo *WHITELIST*\\. Solo se descargan los animes de tu lista blanca\\.
   _Recomendado para uso controlado\\._ ✅

🟢 `/auto_all`
↳ Activa el modo *TODO*\\. Se descarga *cada* episodio nuevo que aparezca en AnimeFLV\\.
   ⚠️ _Puede consumir mucho ancho de banda\\. Úsalo con cuidado\\._ 

🔴 `/auto_off`
↳ Desactiva las descargas automáticas\\. Solo funcionan los seguimientos individuales\\.

━━━━━━━━━━━━━━━━━━━━━━
📋 *WHITELIST*
━━━━━━━━━━━━━━━━━━━━━━

➕ `/whitelist_add` \\<nombre\\>
↳ Añade un anime a la lista blanca de descargas automáticas\\.
   _Ejemplo:_ `/whitelist_add Jujutsu Kaisen`

➖ `/whitelist_remove`
↳ Elimina un anime de la lista blanca \\(muestra botones para elegir\\)\\.

👀 `/whitelist`
↳ Muestra todos los animes en tu lista blanca con el modo activo\\.

━━━━━━━━━━━━━━━━━━━━━━
👥 *USUARIOS*
━━━━━━━━━━━━━━━━━━━━━━

✅ `/add_user` \\<id\\> \\<tiempo\\>
↳ Concede acceso a un usuario por tiempo limitado\\.
   📅 Formatos: `7d` \\(días\\) · `12h` \\(horas\\) · `2m` \\(meses\\)
   _Ejemplo:_ `/add_user 123456789 30d`

❌ `/remove_user` \\<id\\>
↳ Revoca el acceso de un usuario inmediatamente\\.
   _Ejemplo:_ `/remove_user 123456789`

📊 `/list_users`
↳ Lista todos los usuarios autorizados con su tiempo de acceso restante\\.

━━━━━━━━━━━━━━━━━━━━━━
📡 *CANAL*
━━━━━━━━━━━━━━━━━━━━━━

📢 `/set_canal` \\<@canal\\>
↳ Vincula un canal de Telegram donde se publicarán los nuevos episodios automáticamente\\.
   _El bot debe ser administrador del canal\\._ 
   _Ejemplo:_ `/set_canal @mi_canal_anime`

━━━━━━━━━━━━━━━━━━━━━━
⚙️ *CONTROL DEL BOT*
━━━━━━━━━━━━━━━━━━━━━━

🛑 `/stop_bot`
↳ Pausa completamente el bot\\. Los usuarios no podrán usarlo hasta que lo reinicies\\.

▶️ `/start_bot`
↳ Reanuda el bot después de un `/stop_bot`\\.

🔧 `/config`
↳ Abre el panel de configuración completo con botones interactivos\\.

━━━━━━━━━━━━━━━━━━━━━━
💡 *NOTAS IMPORTANTES*
━━━━━━━━━━━━━━━━━━━━━━
• La configuración \\(modo auto, canal, whitelist\\) persiste aunque el bot se reinicie\\.
• Las descargas se procesan de *1 en 1* para proteger el almacenamiento del servidor\\.
• Los archivos se borran del servidor en cuanto se envían\\.
• Los permisos de usuarios expiran automáticamente\\.
"""


# ══════════════════════════════════════════════════════════════════════════════
#  STATUS STRINGS
# ══════════════════════════════════════════════════════════════════════════════

def auto_mode_str(mode: str) -> str:
    return {
        "off":       "🔴 OFF — Solo seguimientos personales",
        "whitelist": "🟡 WHITELIST — Solo animes de tu lista blanca",
        "all":       "🟢 TODO — Descarga cada episodio nuevo",
    }.get(mode, "🔴 OFF")


def user_expiry_str(expires_at: Optional[str]) -> str:
    if not expires_at:
        return "♾️ Ilimitado"
    exp = datetime.fromisoformat(expires_at)
    now = datetime.now(timezone.utc)
    rem = exp - now
    if rem.total_seconds() <= 0:
        return "❌ Expirado"
    days  = rem.days
    hours = rem.seconds // 3600
    mins  = (rem.seconds % 3600) // 60
    if days > 0:
        return f"✅ {days}d {hours}h restantes"
    if hours > 0:
        return f"✅ {hours}h {mins}m restantes"
    return f"⚠️ {mins}m restantes"
