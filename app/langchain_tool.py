import httpx
from langchain.tools import BaseTool
from langchain_core.tools import tool
from pydantic import BaseModel, Field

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
        resp = httpx.get(
            f"{BASE_URL}/context",
            params={"query": query, "max_results": self.max_results},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("context", "No results found.")

    async def _arun(self, query: str) -> str:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{BASE_URL}/context",
                params={"query": query, "max_results": self.max_results},
            )
        resp.raise_for_status()
        return resp.json().get("context", "No results found.")


@tool
def harbor_search(query: str) -> str:
    """Search the web via Harbor and return a context block for a query."""
    resp = httpx.get(
        f"{BASE_URL}/context",
        params={"query": query},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("context", "No results found.")


# Backward compatibility
LocalSearchInput = HarborSearchInput
LocalSearchResults = HarborSearchResults
local_search = harbor_search
