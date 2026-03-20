"""
AnimeFLV scraper - targets https://www4.animeflv.net/
"""
import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urljoin, quote_plus

import aiohttp
from bs4 import BeautifulSoup

from config import ANIMEFLV_BASE, REQUEST_DELAY

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": ANIMEFLV_BASE,
}


@dataclass
class AnimeInfo:
    slug: str
    name: str
    cover_url: str = ""
    synopsis: str = ""
    genres: list = field(default_factory=list)
    status: str = ""
    episodes: list = field(default_factory=list)


@dataclass
class EpisodeInfo:
    anime_slug: str
    anime_name: str
    episode_num: str
    page_url: str
    video_urls: list = field(default_factory=list)


class AnimeFLVScraper:
    """Async scraper for www4.animeflv.net."""

    def __init__(self):
        self._session: Optional[aiohttp.ClientSession] = None
        self._last_request: float = 0.0

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector(ssl=False)
            self._session = aiohttp.ClientSession(headers=HEADERS, connector=connector)
        return self._session

    async def _get(self, url: str) -> str:
        elapsed = time.monotonic() - self._last_request
        if elapsed < REQUEST_DELAY:
            await asyncio.sleep(REQUEST_DELAY - elapsed)
        session = await self._get_session()
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                self._last_request = time.monotonic()
                resp.raise_for_status()
                return await resp.text(errors="replace")
        except Exception as exc:
            logger.error(f"GET {url} -> {exc}")
            raise

    async def get_emission_list(self) -> list:
        url = f"{ANIMEFLV_BASE}/browse?status=1&order=updated"
        try:
            html = await self._get(url)
        except Exception:
            return []
        soup = BeautifulSoup(html, "html.parser")
        results = []
        for article in soup.select("ul.ListAnimes li article"):
            try:
                a_tag = article.select_one("a")
                if not a_tag:
                    continue
                href = a_tag.get("href", "")
                slug = href.rstrip("/").split("/")[-1]
                name_tag = article.select_one("h3.Title")
                name = name_tag.get_text(strip=True) if name_tag else slug
                img = article.select_one("img")
                cover = ""
                if img:
                    cover = img.get("src") or img.get("data-src") or ""
                    if cover and not cover.startswith("http"):
                        cover = urljoin(ANIMEFLV_BASE, cover)
                results.append(AnimeInfo(slug=slug, name=name, cover_url=cover))
            except Exception as exc:
                logger.debug(f"Skipping card: {exc}")
        return results

    async def get_anime_info(self, slug: str):
        url = f"{ANIMEFLV_BASE}/anime/{slug}"
        try:
            html = await self._get(url)
        except Exception:
            return None
        soup = BeautifulSoup(html, "html.parser")
        try:
            name_tag = soup.select_one("h1.Title") or soup.select_one("h2.Title")
            name = name_tag.get_text(strip=True) if name_tag else slug
            synopsis = ""
            for sel in ("div.Description > p", "p.sinopsis", "div.sinopsis"):
                tag = soup.select_one(sel)
                if tag:
                    synopsis = tag.get_text(strip=True)
                    break
            cover = ""
            for sel in ("div.AnimeCover img", "div.Image img", "figure.cover img", "img.cover"):
                tag = soup.select_one(sel)
                if tag:
                    cover = tag.get("src") or tag.get("data-src") or ""
                    if cover and not cover.startswith("http"):
                        cover = urljoin(ANIMEFLV_BASE, cover)
                    break
            episodes = []
            for script in soup.find_all("script"):
                txt = script.string or ""
                if "var episodes" in txt:
                    m = re.search(r"var\s+episodes\s*=\s*(\[\[.*?\]\]);", txt, re.DOTALL)
                    if m:
                        try:
                            raw = json.loads(m.group(1))
                            episodes = [str(ep[0]) for ep in raw if ep]
                        except Exception:
                            pass
                    break
            return AnimeInfo(
                slug=slug, name=name, cover_url=cover, synopsis=synopsis[:400],
                episodes=sorted(episodes, key=lambda x: float(x) if x.replace(".", "", 1).isdigit() else 0),
            )
        except Exception as exc:
            logger.error(f"parse anime {slug}: {exc}")
            return None

    async def get_latest_episodes(self) -> list:
        url = ANIMEFLV_BASE
        try:
            html = await self._get(url)
        except Exception:
            return []
        soup = BeautifulSoup(html, "html.parser")
        results = []
        for item in soup.select("ul.ListEpisodios li"):
            try:
                a_tag = item.select_one("a")
                if not a_tag:
                    continue
                href = a_tag.get("href", "")
                page_url = urljoin(ANIMEFLV_BASE, href)
                m = re.match(r".*/ver/(.+?)-(\d+(?:\.\d+)?)$", href)
                if not m:
                    continue
                slug, ep_num = m.group(1), m.group(2)
                name_tag = item.select_one("strong.Title") or item.select_one(".Title")
                name = name_tag.get_text(strip=True) if name_tag else slug.replace("-", " ").title()
                cap_tag = item.select_one("span.Capi") or item.select_one(".Capi")
                if cap_tag:
                    m2 = re.search(r"[\d.]+", cap_tag.get_text())
                    if m2:
                        ep_num = m2.group()
                results.append({"slug": slug, "name": name, "episode_num": ep_num, "page_url": page_url})
            except Exception as exc:
                logger.debug(f"Skipping ep card: {exc}")
        return results

    async def get_episode_streams(self, page_url: str) -> list:
        try:
            html = await self._get(page_url)
        except Exception:
            return []
        soup = BeautifulSoup(html, "html.parser")
        urls = []
        for script in soup.find_all("script"):
            content = script.string or ""
            if "var videos" not in content:
                continue
            m = re.search(r"var\s+videos\s*=\s*(\{.*?\});", content, re.DOTALL)
            if not m:
                continue
            try:
                data = json.loads(m.group(1))
                for lang_servers in data.values():
                    if not isinstance(lang_servers, list):
                        continue
                    for server in lang_servers:
                        if not isinstance(server, dict):
                            continue
                        url = server.get("url") or server.get("code") or ""
                        if url and url.startswith("http"):
                            urls.append(url)
            except Exception as exc:
                logger.debug(f"videos JSON parse: {exc}")
        # iframe fallback
        if not urls:
            for iframe in soup.select("iframe[src]"):
                src = iframe.get("src", "")
                if src and src.startswith("http"):
                    urls.append(src)
        return urls

    async def search_anime(self, query: str) -> list:
        url = f"{ANIMEFLV_BASE}/browse?q={quote_plus(query)}"
        try:
            html = await self._get(url)
        except Exception:
            return []
        soup = BeautifulSoup(html, "html.parser")
        results = []
        for article in soup.select("ul.ListAnimes li article"):
            try:
                a_tag = article.select_one("a")
                if not a_tag:
                    continue
                href = a_tag.get("href", "")
                slug = href.rstrip("/").split("/")[-1]
                name_tag = article.select_one("h3.Title")
                name = name_tag.get_text(strip=True) if name_tag else slug
                img = article.select_one("img")
                cover = ""
                if img:
                    cover = img.get("src") or img.get("data-src") or ""
                    if cover and not cover.startswith("http"):
                        cover = urljoin(ANIMEFLV_BASE, cover)
                results.append(AnimeInfo(slug=slug, name=name, cover_url=cover))
            except Exception:
                pass
        return results

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
