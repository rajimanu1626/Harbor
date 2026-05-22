import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request

from app.cache import get_cached, set_cached
from app.config import settings
from app.llm import answer_from_context
from app.log import flush_sentry, logger
from app.logging_config import init_sentry, setup_logging
from app.reranker import rerank_fast
from app.scraper import scrape_urls
from app.search import fetch_search_results

setup_logging()
init_sentry()

log = logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Harbor API starting")
    yield
    log.info("Harbor API shutting down")


app = FastAPI(title="Harbor", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    log.info(
        "HTTP request completed",
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        duration_ms=round(duration_ms, 2),
    )
    flush_sentry()
    return response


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
    log.info(
        "Search request",
        query=query,
        max_results=max_results,
        rerank=rerank,
    )
    cached = await get_cached(query)
    if cached:
        log.info("Search cache hit", query=query, result_count=len(cached.get("results", [])))
        return cached

    log.debug("Search cache miss", query=query)
    raw = await fetch_search_results(query, max_results=max_results)
    log.info("Search results fetched", query=query, raw_count=len(raw))

    urls = [r["url"] for r in raw]
    contents = await scrape_urls(urls)
    scraped_ok = sum(1 for c in contents if c)
    log.info(
        "URLs scraped",
        query=query,
        url_count=len(urls),
        scraped_ok=scraped_ok,
        scraped_empty=len(urls) - scraped_ok,
    )

    results = [{**r, "content": content} for r, content in zip(raw, contents)]

    if rerank:
        log.debug("Reranking results", query=query, count=len(results))
        results = rerank_fast(query, results)
        top_score = results[0].get("score") if results else None
        log.info("Rerank complete", query=query, top_score=top_score)

    payload = {"query": query, "results": results[:max_results]}
    await set_cached(query, payload)
    log.info("Search complete", query=query, result_count=len(payload["results"]))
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
    log.info("Context request", query=query, max_results=max_results)
    data = await search(query=query, max_results=max_results, rerank=True)
    context_str = "\n\n---\n\n".join(
        f"Source: {r['url']}\nTitle: {r['title']}\n\n{r['content']}"
        for r in data["results"]
        if r.get("content")
    )
    log.info(
        "Context built",
        query=query,
        context_chars=len(context_str),
        source_count=len(data["results"]),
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
    log.info("QA request", query=query, max_results=max_results)
    ctx_data = await context(query=query, max_results=max_results)
    log.debug("QA invoking LLM", query=query, context_chars=len(ctx_data["context"]))
    answer = await answer_from_context(question=query, context=ctx_data["context"])
    search_data = await search(query=query, max_results=max_results, rerank=True)
    log.info(
        "QA complete",
        query=query,
        answer_chars=len(answer),
        source_count=len(search_data["results"]),
    )
    return {
        "query": query,
        "answer": answer,
        "sources": [r["url"] for r in search_data["results"]],
    }


@app.get("/health")
async def health():
    log.debug("Health check")
    return {"status": "ok"}


@app.get("/debug/error")
async def debug_error(
    kind: str = Query("exception", description="exception | value | logged"),
):
    """Trigger test errors for Sentry (dev only)."""
    if not settings.enable_debug_routes:
        raise HTTPException(status_code=404, detail="Not found")

    log.warning("Debug error triggered", kind=kind)
    if kind == "logged":
        log.error("Simulated search failure", query="debug-test", reason="logged_only")
        return {"status": "logged_error_sent"}
    if kind == "value":
        raise ValueError("Harbor debug: intentional ValueError for Sentry")
    raise RuntimeError("Harbor debug: intentional unhandled exception for Sentry")
