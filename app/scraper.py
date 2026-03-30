import asyncio

import httpx
import trafilatura

from app.config import settings

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; HarborBot/1.0)"}


async def scrape_urls(urls: list[str]) -> list[str]:
    """Scrape all URLs concurrently. Returns list of extracted text (same order)."""
    async with httpx.AsyncClient(timeout=8, follow_redirects=True) as client:
        tasks = [_scrape_one(client, url) for url in urls]
        return await asyncio.gather(*tasks)


async def _scrape_one(client: httpx.AsyncClient, url: str) -> str:
    try:
        resp = await client.get(url, headers=HEADERS)
        text = trafilatura.extract(
            resp.text,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
        )
        return (text or "")[: settings.max_content_chars]
    except Exception:
        return ""
