import httpx
from ddgs import DDGS

from app.config import settings


async def fetch_search_results(query: str, max_results: int = 5) -> list[dict]:
    if settings.search_backend == "brave":
        return await _brave_search(query, max_results)
    return _ddg_search(query, max_results)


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
    return [
        {
            "title": r["title"],
            "url": r["url"],
            "snippet": r.get("description", ""),
        }
        for r in data.get("web", {}).get("results", [])
    ]
