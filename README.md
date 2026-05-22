# Harbor

*Self-hosted web search and RAG—run retrieval and context on your own infrastructure.*

Harbor is a fully local web search API with a Tavily-style workflow (search → extract → optional rerank → context / QA). This is an independent, community-oriented project and is **not affiliated with, endorsed by, or connected to Tavily, Inc.** *Tavily* is a trademark of its owner.

Stack overview:

- DuckDuckGo or Brave for search
- Trafilatura for extraction
- Sentence-transformers or Ollama embeddings for reranking
- Redis caching (optional if you disable the cache)
- Ollama + LangChain for `/qa`

**Usage note:** Search and scraping rely on third-party services and HTML sources. You are responsible for complying with applicable terms of service, robots policies, and laws. The DuckDuckGo path uses community packages, not an official DDG API. Brave search requires your own [Brave Search API](https://brave.com/search/api/) key.

## Prerequisites

- **Python** 3.12 (see `pyproject.toml`)
- **[uv](https://docs.astral.sh/uv/)** for environments and dependencies
- **Redis** reachable at `REDIS_URL` (default `redis://localhost:6379`) unless you set `CACHE_TTL=0` in `.env` to skip caching

**Ollama** is required for `/qa` and optional for embedding-based reranking; `/search` and `/context` can run without it depending on your settings.

## Configuration

Copy the template and edit values locally:

```bash
cp .env.example .env
```

**Do not commit `.env`** or API keys; `.env` is gitignored. See **Configuration That Affects Endpoints** below for variable descriptions. For the Sentry to Codex to GitHub workflow, see [docs/SENTRY_CODEX_GITHUB.md](docs/SENTRY_CODEX_GITHUB.md).

## Quickstart

```bash
uv venv
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

If Redis is not running yet, either start Redis locally or add `CACHE_TTL=0` to `.env` for a quick trial without the cache.

Test quickly:

```bash
curl "http://localhost:8000/health"
curl "http://localhost:8000/search?query=python+programming"
curl "http://localhost:8000/context?query=best+python+async+frameworks"
curl "http://localhost:8000/qa?query=how+does+rag+work"
```

## Run with Docker

You can run the API and Redis in containers while keeping Ollama on your host machine.

### 1) Prerequisites

- Docker + Docker Compose installed
- Ollama running on host, with models pulled:

```bash
ollama pull llama3.2
ollama pull nomic-embed-text
```

### 2) Configure environment

For Docker, point Ollama at the host (not inside the container). Example `.env` snippet for local use only—do not commit real keys:

```env
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

`docker-compose.yml` already sets this for the `api` service as well.

### 3) Start services

```bash
docker compose up --build
```

This starts:
- `api` on `http://localhost:8000`
- `redis` on `localhost:6379`

### 4) Verify

```bash
curl "http://localhost:8000/health"
curl "http://localhost:8000/search?query=python+programming"
```

### 5) Stop services

```bash
docker compose down
```

To also remove Redis data volume/network artifacts:

```bash
docker compose down -v
```

### Linux note for host Ollama access

If `host.docker.internal` does not resolve in your Linux setup, add host-gateway mapping:

- In Compose (`api` service):

```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```

- Or docker run equivalent:

```bash
docker run --add-host=host.docker.internal:host-gateway ...
```

### Common Docker troubleshooting

- **`/qa` fails but `/search` works**: Ollama host URL/model is wrong or Ollama is not running.
- **Connection refused to Redis**: ensure `redis` service is up (`docker compose ps`).
- **Old config still applied**: restart containers after `.env` changes (`docker compose up -d --build`).
- **Port conflict on 8000/6379**: free those ports or remap in `docker-compose.yml`.

## API Reference

Base URL: `http://localhost:8000`

### `GET /health`

Simple service health check.

- **Purpose**: Verify the API process is running and reachable.
- **Query parameters**: None
- **Success response** (`200`):

```json
{
  "status": "ok"
}
```

---

### `GET /search`

Searches the web, scrapes result pages, and returns structured results.

- **Purpose**: Raw retrieval endpoint for applications that need URLs, snippets, extracted page text, and optional relevance scores.
- **Caching**: Results are cached in Redis by normalized query hash (`search:<md5>`), TTL controlled by `CACHE_TTL`.
- **Query parameters**:
  - `query` (required, string): Search query text.
  - `max_results` (optional, int, default `5`, range `1..20`): Max number of items returned.
  - `rerank` (optional, bool, default `true`): Apply semantic reranking with `sentence-transformers`.

- **Success response** (`200`):

```json
{
  "query": "python programming",
  "results": [
    {
      "title": "Python (programming language)",
      "url": "https://en.wikipedia.org/wiki/Python_(programming_language)",
      "snippet": "Python is a high-level, general-purpose programming language...",
      "content": "Python is a high-level ... extracted article text ...",
      "score": 0.81
    }
  ]
}
```

- **Behavior details**:
  - `snippet` is from the search provider response.
  - `content` is scraped text extracted via `trafilatura` and truncated to `MAX_CONTENT_CHARS`.
  - If scraping fails for a URL, its `content` may be empty.
  - If `rerank=false`, `score` may be absent.

---

### `GET /context`

Builds a single RAG-ready context block from top results.

- **Purpose**: Prompt-ready context generation for LLM chains/agents.
- **Query parameters**:
  - `query` (required, string)
  - `max_results` (optional, int, default `3`, range `1..10`)

- **Success response** (`200`):

```json
{
  "query": "best python async frameworks",
  "context": "Source: https://example.com/a\nTitle: Example A\n\nExtracted content...\n\n---\n\nSource: https://example.com/b\nTitle: Example B\n\nExtracted content..."
}
```

- **Context format**:
  - Each section contains:
    - `Source: <url>`
    - `Title: <title>`
    - Extracted `content`
  - Sections are separated by `---`.
  - Entries with empty `content` are omitted.

---

### `GET /qa`

Searches, builds context, and answers with local Ollama LLM.

- **Purpose**: One-call local “search + answer” endpoint.
- **Query parameters**:
  - `query` (required, string)
  - `max_results` (optional, int, default `3`, range `1..10`)

- **Success response** (`200`):

```json
{
  "query": "how does rag work",
  "answer": "RAG combines retrieval and generation by ... Source: https://...",
  "sources": [
    "https://example.com/a",
    "https://example.com/b"
  ]
}
```

- **LLM behavior**:
  - Uses `ChatOllama` with `OLLAMA_LLM_MODEL`.
  - Prompt instructs model to answer only from provided context.
  - If context is insufficient, answer should indicate insufficient information.

---

## Endpoint Error Notes

- `422 Unprocessable Entity`: Missing required query parameter (for example no `query`).
- `500 Internal Server Error`: Upstream/backend failures (search provider, scraping edge case, Redis unavailable, or Ollama issues).
- Empty `results` from `/search` can occur if upstream provider returns no matches.

## Configuration That Affects Endpoints

In `.env`:

- `SEARCH_BACKEND`:
  - `duckduckgo` (free, unofficial wrapper via `ddgs`)
  - `brave` (requires `BRAVE_API_KEY`)
- `BRAVE_API_KEY`: Required only for Brave backend.
- `REDIS_URL`: Redis connection for caching.
- `CACHE_TTL`: Cache duration in seconds (`0` disables caching logic).
- `MAX_RESULTS`: Default result ceiling.
- `MAX_CONTENT_CHARS`: Per-page extraction truncation length.
- `OLLAMA_BASE_URL`, `OLLAMA_LLM_MODEL`, `OLLAMA_EMBED_MODEL`: Used by `/qa` and optional reranking paths.

## cURL Examples

```bash
# Basic search
curl "http://localhost:8000/search?query=rust+async+runtime"

# Disable reranking for faster response
curl "http://localhost:8000/search?query=redis+ttl&rerank=false"

# Custom result size
curl "http://localhost:8000/search?query=vector+database&max_results=10"

# Build RAG context
curl "http://localhost:8000/context?query=fastapi+dependency+injection&max_results=4"

# Local QA answer
curl "http://localhost:8000/qa?query=what+is+agentic+rag&max_results=3"
```

## LangChain Integration

Use `app/langchain_tool.py` for a Tavily-style local tool:

- `HarborSearchResults` (class-based tool)
- `harbor_search` (`@tool` convenience function)

Aliases for older snippets: `LocalSearchResults` and `local_search`.

## Example Agent

```bash
uv run python example_agent.py
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE).
