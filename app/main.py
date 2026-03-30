from fastapi import FastAPI, Query

from app.cache import get_cached, set_cached
from app.llm import answer_from_context
from app.reranker import rerank_fast
from app.scraper import scrape_urls
from app.search import fetch_search_results

app = FastAPI(title="Harbor", version="1.0.0")


@app.get("/search")
async def search(
    query: str = Query(..., description="Search query string"),
    max_results: int = Query(5, ge=1, le=20),
    rerank: bool = Query(True, description="Enable relevance reranking"),
):
    """
    Returns a list of search results with scraped page content.
    Each result: { title, url, snippet, content, score }
    """
    cached = await get_cached(query)
    if cached:
        return cached

    raw = await fetch_search_results(query, max_results=max_results)
    urls = [r["url"] for r in raw]
    contents = await scrape_urls(urls)
    results = [{**r, "content": content} for r, content in zip(raw, contents)]

    if rerank:
        results = rerank_fast(query, results)

    payload = {"query": query, "results": results[:max_results]}
    await set_cached(query, payload)
    return payload


@app.get("/context")
async def context(
    query: str = Query(...),
    max_results: int = Query(3, ge=1, le=10),
):
    """
    Returns a single clean context string ready for LLM prompt injection.
    Format: Source URL + Title + extracted content, separated by ---
    """
    data = await search(query=query, max_results=max_results, rerank=True)
    context_str = "\n\n---\n\n".join(
        f"Source: {r['url']}\nTitle: {r['title']}\n\n{r['content']}"
        for r in data["results"]
        if r.get("content")
    )
    return {"query": query, "context": context_str}


@app.get("/qa")
async def qa(
    query: str = Query(...),
    max_results: int = Query(3, ge=1, le=10),
):
    """
    Search the web and answer via local Ollama LLM.
    Returns: { query, answer, sources }
    """
    ctx_data = await context(query=query, max_results=max_results)
    answer = await answer_from_context(question=query, context=ctx_data["context"])
    search_data = await search(query=query, max_results=max_results, rerank=True)
    return {
        "query": query,
        "answer": answer,
        "sources": [r["url"] for r in search_data["results"]],
    }


@app.get("/health")
async def health():
    return {"status": "ok"}
