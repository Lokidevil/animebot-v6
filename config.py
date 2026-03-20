"""
Configuration - loads from environment variables
"""
import os

# ── Bot credentials ──
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")
ADMIN_ID: int = int(os.getenv("ADMIN_ID", "0"))

# ── Database ──
DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///animebot.db")

# ── Paths ──
DOWNLOAD_DIR: str = os.getenv("DOWNLOAD_DIR", "/tmp/animebot")
FFMPEG_PATH: str = os.getenv("FFMPEG_PATH", "ffmpeg")

# ── Limits ──
MAX_FILE_SIZE_MB: int = int(os.getenv("MAX_FILE_SIZE_MB", "149"))  # 150 MB target
MAX_FILE_SIZE_BYTES: int = MAX_FILE_SIZE_MB * 1024 * 1024

# ── Scraper ──
ANIMEFLV_BASE: str = "https://www4.animeflv.net"
ANIMEFLV_MOBILE: str = "https://www4.animeflv.net"
SCRAPE_INTERVAL: int = int(os.getenv("SCRAPE_INTERVAL", "300"))   # seconds between checks
REQUEST_DELAY: float = float(os.getenv("REQUEST_DELAY", "2.0"))   # seconds between requests

# ── Download ──
# Prefer 1080p H.264; fall back to best ≤1080p, then absolute best
YTDLP_FORMAT: str = os.getenv(
    "YTDLP_FORMAT",
    "bestvideo[height<=1080][vcodec^=avc]+bestaudio/bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
)

# ── Ensure download dir exists ──
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
