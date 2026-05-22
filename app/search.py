import httpx
from ddgs import DDGS

from app.config import settings
from app.log import logger

log = logger(__name__)


async def fetch_search_results(query: str, max_results: int = 5) -> list[dict]:
    log.info(
        "Fetching search results",
        query=query,
        max_results=max_results,
        backend=settings.search_backend,
    )
    try:
        if settings.search_backend == "brave":
            results = await _brave_search(query, max_results)
        else:
            results = _ddg_search(query, max_results)
        log.info(
            "Search backend returned results",
            query=query,
            backend=settings.search_backend,
            count=len(results),
        )
        return results
    except Exception:
        log.exception(
            "Search backend failed",
            query=query,
            backend=settings.search_backend,
        )
        raise


def _ddg_search(query: str, max_results: int) -> list[dict]:
    results: list[dict] = []
    with DDGS() as ddgs:
        for r in ddgs.text(query, max_results=max_results):
            results.append(
                {
                    "title": r["title"],
                    "url": r["href"],
                    "snippet": r["body"],
                }
            )
    log.debug("DuckDuckGo search done", query=query, count=len(results))
    return results


async def _brave_search(query: str, max_results: int) -> list[dict]:
    headers = {
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "X-Subscription-Token": settings.brave_api_key,
    }
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": query, "count": max_results},
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
    results = [
        {
            "title": r["title"],
            "url": r["url"],
            "snippet": r.get("description", ""),
        }
        for r in data.get("web", {}).get("results", [])
    ]
    log.debug("Brave search done", query=query, count=len(results))
    return results
