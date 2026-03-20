"""
Download service - yt-dlp + ffmpeg with aggressive cleanup.

Every intermediate file is deleted as soon as it is no longer needed,
so Railway's ephemeral /tmp never holds more than one episode at a time.
"""
import asyncio
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Optional

from config import DOWNLOAD_DIR, FFMPEG_PATH, MAX_FILE_SIZE_BYTES, YTDLP_FORMAT

logger = logging.getLogger(__name__)

CRF           = int(os.getenv("FFMPEG_CRF", "23"))
AUDIO_BITRATE = os.getenv("FFMPEG_AUDIO_BITRATE", "128k")
PRESET        = os.getenv("FFMPEG_PRESET", "fast")


class DownloadService:

    async def download_episode(
        self,
        stream_urls: list[str],
        anime_name: str,
        episode_num: str,
        progress_callback=None,
    ) -> list[Path]:
        work_dir = Path(DOWNLOAD_DIR) / _sanitize(anime_name) / f"ep{episode_num}"
        work_dir.mkdir(parents=True, exist_ok=True)

        for url in stream_urls:
            raw: Optional[Path] = None
            try:
                if progress_callback:
                    await progress_callback(f"⬇️ Descargando desde: {_short(url)}")

                raw = await self._ytdlp_download(url, work_dir, anime_name, episode_num)
                if raw:
                    parts = await self._enforce_limit(raw, work_dir, progress_callback)
                    return parts
            except Exception as exc:
                logger.warning(f"URL {_short(url)} failed: {exc}")
                # Clean up any partial file before trying the next URL
                if raw:
                    _safe_unlink(raw)
                _nuke_dir(work_dir)

        logger.error(f"All URLs failed for {anime_name} ep{episode_num}")
        return []

    # ── yt-dlp ───────────────────────────────────────────────────────────────

    async def _ytdlp_download(
        self, url: str, work_dir: Path, name: str, ep: str
    ) -> Optional[Path]:
        stem     = _sanitize(name)
        out_tmpl = str(work_dir / f"{stem}_ep{ep}.%(ext)s")
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "--format", YTDLP_FORMAT,
            "--merge-output-format", "mp4",
            "--output", out_tmpl,
            "--retries", "3",
            "--no-warnings",
            # Remove partial files on error so they don't linger
            "--no-part",
            url,
        ]
        logger.info(f"yt-dlp: {' '.join(cmd[:6])} …")
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0:
            logger.warning(f"yt-dlp exit {proc.returncode}: {stderr.decode()[:300]}")
            return None

        for f in work_dir.glob(f"{stem}_ep{ep}.*"):
            if f.suffix in (".mp4", ".mkv", ".webm"):
                logger.info(f"Downloaded: {f.name}  {f.stat().st_size/1_048_576:.1f} MB")
                return f
        return None

    # ── size enforcement ─────────────────────────────────────────────────────

    async def _enforce_limit(
        self, filepath: Path, work_dir: Path, progress_callback=None
    ) -> list[Path]:
        size = filepath.stat().st_size

        if size <= MAX_FILE_SIZE_BYTES:
            logger.info(f"Fits ({size/1_048_576:.1f} MB) → no processing needed")
            return [filepath]

        logger.info(f"Too large ({size/1_048_576:.1f} MB) → re-encoding CRF {CRF}")
        if progress_callback:
            await progress_callback(
                f"⚙️ Archivo de {size/1_048_576:.0f} MB → recomprimiendo en alta calidad…"
            )

        reenc = await asyncio.get_event_loop().run_in_executor(
            None, self._reencode, filepath, work_dir
        )

        if reenc is None:
            logger.warning("Re-encode failed → fallback to stream-copy split")
            return await asyncio.get_event_loop().run_in_executor(
                None, self._split_copy, filepath, work_dir
            )

        new_size = reenc.stat().st_size
        logger.info(f"Re-encoded: {new_size/1_048_576:.1f} MB")

        if new_size <= MAX_FILE_SIZE_BYTES:
            return [reenc]

        # Still too big → split and immediately delete the reenc source
        logger.info("Re-encoded still too large → splitting")
        if progress_callback:
            await progress_callback("✂️ Dividiendo en partes…")
        parts = await asyncio.get_event_loop().run_in_executor(
            None, self._split_copy, reenc, work_dir
        )
        _safe_unlink(reenc)   # ← delete reenc as soon as split is done
        return parts

    # ── ffmpeg re-encode ─────────────────────────────────────────────────────

    def _reencode(self, filepath: Path, work_dir: Path) -> Optional[Path]:
        out = work_dir / f"{filepath.stem}_reenc.mp4"
        cmd = [
            FFMPEG_PATH, "-y",
            "-i", str(filepath),
            "-c:v", "libx264", "-crf", str(CRF), "-preset", PRESET,
            "-profile:v", "high", "-level", "4.1",
            "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ac", "2",
            "-movflags", "+faststart",
            str(out),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            logger.error(f"ffmpeg re-encode failed: {result.stderr[-400:]}")
            _safe_unlink(out)   # remove broken output
            return None
        _safe_unlink(filepath)  # ← delete raw download immediately after reenc
        return out

    # ── ffmpeg stream-copy split ──────────────────────────────────────────────

    def _split_copy(self, filepath: Path, work_dir: Path) -> list[Path]:
        duration = _probe_duration(filepath)
        if duration is None:
            return [filepath]

        bytes_per_sec = filepath.stat().st_size / duration
        segment_secs  = max(30, int(MAX_FILE_SIZE_BYTES * 0.92 / bytes_per_sec))

        stem        = filepath.stem
        out_pattern = str(work_dir / f"{stem}_part%03d.mp4")
        cmd = [
            FFMPEG_PATH, "-y",
            "-i", str(filepath),
            "-c", "copy", "-map", "0",
            "-f", "segment",
            "-segment_time", str(segment_secs),
            "-reset_timestamps", "1",
            out_pattern,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            logger.error(f"ffmpeg split failed: {result.stderr[-400:]}")
            return [filepath]

        parts = sorted(work_dir.glob(f"{stem}_part*.mp4"))
        if not parts:
            return [filepath]

        _safe_unlink(filepath)  # ← delete source as soon as parts are ready
        logger.info(f"Split into {len(parts)} parts")
        return parts

    # ── cleanup ──────────────────────────────────────────────────────────────

    def cleanup(self, files: list[Path]):
        """Called by callers after sending; belt-and-suspenders."""
        for f in files:
            _safe_unlink(f)
        for d in {f.parent for f in files}:
            _nuke_dir(d)


# ── module helpers ───────────────────────────────────────────────────────────

def _sanitize(name: str) -> str:
    return re.sub(r"[^\w\-]", "_", name)[:50]

def _short(url: str) -> str:
    return url[:60] + "…" if len(url) > 60 else url

def _safe_unlink(path: Path):
    try:
        if path and path.exists():
            path.unlink()
            logger.debug(f"🗑 {path.name}")
    except Exception as exc:
        logger.warning(f"Could not delete {path}: {exc}")

def _nuke_dir(directory: Path):
    """Delete all files in a directory, then remove it if empty."""
    if not directory or not directory.exists():
        return
    for f in directory.rglob("*"):
        if f.is_file():
            _safe_unlink(f)
    for d in sorted(directory.rglob("*"), reverse=True):
        if d.is_dir():
            try: d.rmdir()
            except Exception: pass
    try: directory.rmdir()
    except Exception: pass

def _probe_duration(filepath: Path) -> Optional[float]:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(filepath),
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip())
    except Exception:
        return None
