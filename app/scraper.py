import asyncio

import httpx
import trafilatura

from app.config import settings
from app.log import logger

log = logger(__name__)

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; HarborBot/1.0)"}


async def scrape_urls(urls: list[str]) -> list[str]:
    """Scrape all URLs concurrently. Returns list of extracted text (same order)."""
    log.info("Scraping URLs", url_count=len(urls))
    async with httpx.AsyncClient(timeout=8, follow_redirects=True) as client:
        tasks = [_scrape_one(client, url) for url in urls]
        results = await asyncio.gather(*tasks)
    ok = sum(1 for r in results if r)
    log.info(
        "Scrape batch complete",
        url_count=len(urls),
        success_count=ok,
        empty_count=len(urls) - ok,
    )
    return results


async def _scrape_one(client: httpx.AsyncClient, url: str) -> str:
    try:
        resp = await client.get(url, headers=HEADERS)
        resp.raise_for_status()
        text = trafilatura.extract(
            resp.text,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
        )
        content = (text or "")[: settings.max_content_chars]
        if content:
            log.debug(
                "Scrape success",
                url=url,
                status_code=resp.status_code,
                content_chars=len(content),
            )
        else:
            log.warning(
                "Scrape returned empty content",
                url=url,
                status_code=resp.status_code,
            )
        return content
    except Exception as exc:
        log.warning("Scrape failed", url=url, error_type=type(exc).__name__, error=str(exc))
        return ""
