# 🎌 AnimeFLV Telegram Bot

Bot de Telegram para descargar automáticamente capítulos de anime desde **animeflv.net**, con sistema de permisos, seguimientos individuales y publicación en canal.

---

## 📦 Estructura del proyecto

```
animebot/
├── main.py              # Entry point
├── config.py            # Variables de entorno
├── database.py          # Capa de datos (SQLite)
├── requirements.txt
├── Dockerfile
├── railway.toml
├── .env.example
├── handlers/
│   ├── admin.py         # Comandos de administrador
│   ├── user.py          # Comandos de usuario + menú
│   └── download.py      # Flujo de descarga manual
└── services/
    ├── scraper.py        # Scraper de animeflv.net
    ├── downloader.py     # yt-dlp + ffmpeg splitting
    ├── monitor.py        # Monitor automático de episodios
    └── scheduler.py      # Expiración de permisos
```

---

## 🚀 Despliegue en Railway

### 1. Crear proyecto en Railway

```bash
# Instala Railway CLI
npm i -g @railway/cli

# Login
railway login

# Crear proyecto
railway new
```

### 2. Configurar variables de entorno

En el dashboard de Railway, ve a **Variables** y añade:

| Variable | Descripción | Requerida |
|---|---|---|
| `BOT_TOKEN` | Token de @BotFather | ✅ |
| `ADMIN_ID` | Tu ID de Telegram numérico | ✅ |
| `SCRAPE_INTERVAL` | Segundos entre chequeos (default: 300) | ❌ |
| `REQUEST_DELAY` | Delay entre requests HTTP (default: 2.0) | ❌ |
| `YTDLP_FORMAT` | Calidad de video yt-dlp | ❌ |
| `MAX_FILE_SIZE_MB` | Tamaño máximo por parte (default: 49) | ❌ |

### 3. Añadir volumen persistente (SQLite)

En Railway, ve a **Volumes** → **Add Volume** → monta en `/app`.  
Esto permite que `animebot.db` persista entre reinicios.

O bien activa el **PostgreSQL plugin** de Railway (modifica `database.py` para usar psycopg2).

### 4. Deploy

```bash
railway up
```

---

## ⚙️ Configuración inicial

1. Habla con tu bot en Telegram: `/start`
2. Configura el canal: `/set_canal @tu_canal`
3. Asegúrate de que el bot sea **administrador** del canal
4. Activa el modo automático: `/auto_on`

---

## 📋 Comandos completos

### Usuarios autorizados

| Comando | Descripción |
|---|---|
| `/start` | Menú principal con botones |
| `/ayuda` | Lista de comandos |
| `/emision` | Animes actualmente en emisión |
| `/descargar [nombre]` | Descarga manual de un capítulo |
| `/seguir <nombre>` | Seguir un anime (auto descarga personal) |
| `/dejar_seguir <nombre>` | Dejar de seguir |
| `/mis_seguimientos` | Ver tu lista de seguidos |

### Solo administrador

| Comando | Descripción |
|---|---|
| `/add_user <id> <tiempo>` | Añadir usuario (`7d`, `2h`, `1m`) |
| `/remove_user <id>` | Eliminar usuario |
| `/list_users` | Listar usuarios con tiempo restante |
| `/set_canal @canal` | Configurar canal de publicación |
| `/auto_on` | Activar modo automático global |
| `/auto_off` | Desactivar modo automático global |
| `/stop_bot` | Pausar el bot |
| `/start_bot` | Reanudar el bot |
| `/config` | Panel de configuración con botones |

---

## 🔄 Flujo de descarga automática

```
Monitor (cada 5 min)
    │
    ▼
¿Nuevo episodio?
    │
    ├─ ¿auto_global = ON? ──► Descargar + Enviar al canal
    │
    └─ ¿Tiene seguidores? ──► Descargar + Enviar a cada usuario
```

### Prioridades

- **Seguimiento individual**: siempre activo, independiente del modo global
- **Modo global**: controla si se publica en el canal automáticamente

---

## 📁 Manejo de archivos grandes

El bot usa **ffmpeg** para dividir vídeos que superen los 49 MB:

1. `yt-dlp` descarga el episodio en MP4 (máx. 720p)
2. Se calcula la duración y el tamaño promedio por segundo
3. `ffmpeg -f segment` divide en partes ≤ 49 MB con `-c copy` (sin recodificar)
4. Cada parte se envía como mensaje separado
5. Los archivos se eliminan tras el envío

---

## 🛡️ Seguridad

- Solo el `ADMIN_ID` puede usar comandos administrativos
- Los usuarios expirados son eliminados automáticamente (chequeo cada hora)
- El bot ignora comandos si está en modo detenido (`/stop_bot`)
- Rate limiting: delay configurable entre requests al sitio

---

## 🐛 Troubleshooting

**El bot no descarga nada:**
- Verifica que `auto_global` esté ON con `/config`
- Comprueba los logs en Railway para errores de scraping
- Asegúrate de que `yt-dlp` esté actualizado (incluido en Dockerfile)

**Error 413 al enviar a Telegram:**
- Reduce `MAX_FILE_SIZE_MB` a 45

**El canal no recibe mensajes:**
- El bot debe ser admin del canal con permisos de publicación
- Verifica que el canal esté bien configurado con `/set_canal`

---

## 📝 Notas legales

Este bot es para uso personal. Respeta los términos de servicio de AnimeFLV y las leyes de derechos de autor de tu país. No lo uses para distribuir contenido protegido sin autorización.
