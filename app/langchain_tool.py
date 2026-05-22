import httpx
from langchain.tools import BaseTool
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.log import logger

log = logger(__name__)

BASE_URL = "http://localhost:8000"


class HarborSearchInput(BaseModel):
    query: str = Field(description="The search query string.")


class HarborSearchResults(BaseTool):
    """
    Drop-in style tool similar to TavilySearchResults.
    Returns a clean context string from locally scraped + reranked web results.
    """

    name: str = "harbor_search"
    description: str = (
        "Search the web and return relevant, scraped page content. "
        "Use for current events, factual lookups, or any information retrieval task."
    )
    args_schema: type[BaseModel] = HarborSearchInput
    max_results: int = 5

    def _run(self, query: str) -> str:
        log.info("Harbor tool sync call", query=query, max_results=self.max_results)
        try:
            resp = httpx.get(
                f"{BASE_URL}/context",
                params={"query": query, "max_results": self.max_results},
                timeout=30,
            )
            resp.raise_for_status()
            context = resp.json().get("context", "No results found.")
            log.info(
                "Harbor tool sync complete",
                query=query,
                context_chars=len(context),
            )
            return context
        except Exception:
            log.exception("Harbor tool sync failed", query=query)
            raise

    async def _arun(self, query: str) -> str:
        log.info("Harbor tool async call", query=query, max_results=self.max_results)
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    f"{BASE_URL}/context",
                    params={"query": query, "max_results": self.max_results},
                )
            resp.raise_for_status()
            context = resp.json().get("context", "No results found.")
            log.info(
                "Harbor tool async complete",
                query=query,
                context_chars=len(context),
            )
            return context
        except Exception:
            log.exception("Harbor tool async failed", query=query)
            raise


@tool
def harbor_search(query: str) -> str:
    """Search the web via Harbor and return a context block for a query."""
    log.info("harbor_search tool call", query=query)
    try:
        resp = httpx.get(
            f"{BASE_URL}/context",
            params={"query": query},
            timeout=30,
        )
        resp.raise_for_status()
        context = resp.json().get("context", "No results found.")
        log.info("harbor_search tool complete", query=query, context_chars=len(context))
        return context
    except Exception:
        log.exception("harbor_search tool failed", query=query)
        raise


# Backward compatibility
LocalSearchInput = HarborSearchInput
LocalSearchResults = HarborSearchResults
local_search = harbor_search
