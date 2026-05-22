# Harbor (Tavily-Clone) — Codebase Deep Dive

> **Purpose:** End-to-end technical reference for high-stakes interviews. Covers architecture, every module, data contracts, design tradeoffs, failure modes, and interview-style talking points.

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [System Architecture](#2-system-architecture)
3. [Request Flowcharts](#3-request-flowcharts)
4. [Module-by-Module Breakdown](#4-module-by-module-breakdown)
5. [API Endpoints (Deep)](#5-api-endpoints-deep)
6. [Data Models & Contracts](#6-data-models--contracts)
7. [Configuration & Environment](#7-configuration--environment)
8. [Dependencies & Why Each Exists](#8-dependencies--why-each-exists)
9. [Concurrency, Performance & Caching](#9-concurrency-performance--caching)
10. [RAG Pipeline Semantics](#10-rag-pipeline-semantics)
11. [LangChain & Agent Integration](#11-langchain--agent-integration)
12. [Deployment Topology](#12-deployment-topology)
13. [Design Decisions & Tradeoffs](#13-design-decisions--tradeoffs)
14. [Failure Modes & Edge Cases](#14-failure-modes--edge-cases)
15. [Security & Compliance Notes](#15-security--compliance-notes)
16. [Known Gaps & Improvement Opportunities](#16-known-gaps--improvement-opportunities)
17. [Interview Cheat Sheet](#17-interview-cheat-sheet)

---

## 1. Executive Summary

**Harbor** is a self-hosted web search and RAG (Retrieval-Augmented Generation) API that mimics a **Tavily-style** workflow:

```
Search → Scrape → (Optional) Rerank → Context assembly → (Optional) LLM QA
```

It is **not** affiliated with Tavily, Inc. The project name in packaging is `harbor-search`; the FastAPI app title is `"Harbor"`.

### What problem it solves

| Problem | Harbor's approach |
|--------|-------------------|
| Cloud search APIs (Tavily, SerpAPI) cost money and send queries externally | Self-hosted; DuckDuckGo path is free (unofficial) |
| LLM agents need **grounded** web context | Scrapes full page text, not just snippets |
| RAG needs **ranked** chunks | Cosine-similarity rerank with `sentence-transformers` |
| Repeated queries waste bandwidth | Redis cache keyed by normalized query hash |
| One-shot "search + answer" for local LLMs | `/qa` chains context + Ollama |

### Core stack (one sentence each)

- **FastAPI** — HTTP API layer
- **ddgs / Brave API** — web search backends
- **httpx + trafilatura** — concurrent fetch + main-content extraction
- **sentence-transformers** — fast CPU reranking (`all-MiniLM-L6-v2`)
- **Redis** — JSON response cache
- **Ollama + LangChain** — local LLM for `/qa` and optional Ollama embeddings (unused in default path)
- **LangChain tools** — drop-in agent tool calling `/context`

---

## 2. System Architecture

### 2.1 High-level component diagram

```mermaid
flowchart TB
    subgraph Clients
        CURL[cURL / HTTP clients]
        LC[LangChain agents]
        AG[example_agent.py]
    end

    subgraph Harbor_API["FastAPI — app/main.py"]
        H[GET /health]
        S[GET /search]
        C[GET /context]
        Q[GET /qa]
    end

    subgraph Core["Core pipeline modules"]
        SRCH[app/search.py]
        SCR[app/scraper.py]
        RR[app/reranker.py]
        CACHE[app/cache.py]
        LLM[app/llm.py]
        CFG[app/config.py]
    end

    subgraph External
        DDG[DuckDuckGo via ddgs]
        BRAVE[Brave Search API]
        WEB[Target websites]
        REDIS[(Redis)]
        OLLAMA[Ollama host]
    end

    CURL --> Harbor_API
    LC -->|HTTP /context| Harbor_API
    AG --> LC

    S --> CACHE
    S --> SRCH
    S --> SCR
    S --> RR
    C --> S
    Q --> C
    Q --> LLM
    Q --> S

    SRCH --> DDG
    SRCH --> BRAVE
    SCR --> WEB
    CACHE --> REDIS
    LLM --> OLLAMA
    RR -.->|optional, not wired| OLLAMA

    CFG -.-> Core
```

### 2.2 Repository layout

```
tavily-clone/
├── app/
│   ├── __init__.py          # empty package marker
│   ├── main.py              # FastAPI routes — orchestration layer
│   ├── config.py            # pydantic-settings from .env
│   ├── search.py            # DuckDuckGo / Brave retrieval
│   ├── scraper.py           # concurrent HTTP + trafilatura
│   ├── reranker.py          # sentence-transformers + Ollama embed path
│   ├── cache.py             # Redis get/set with MD5 keys
│   ├── llm.py               # LangChain QA chain → Ollama
│   └── langchain_tool.py    # HarborSearchResults tool → /context
├── example_agent.py         # demo LangChain agent
├── docs/                    # this documentation
├── pyproject.toml           # uv/hatch dependencies
├── Dockerfile               # python:3.12-slim + uv sync
├── docker-compose.yml       # api + redis
├── .env.example             # configuration template
└── README.md                # user-facing quickstart
```

### 2.3 Layering model

| Layer | Responsibility | Files |
|-------|----------------|-------|
| **Transport** | HTTP routing, query validation, response shaping | `main.py` |
| **Retrieval** | Search provider abstraction | `search.py` |
| **Enrichment** | Full-page text extraction | `scraper.py` |
| **Ranking** | Semantic reordering | `reranker.py` |
| **Persistence** | Query-result cache | `cache.py` |
| **Generation** | Grounded answer synthesis | `llm.py` |
| **Integration** | Agent-facing tool wrapper | `langchain_tool.py` |
| **Cross-cutting** | Settings singleton | `config.py` |

There is **no** separate service layer class hierarchy — functions and thin async handlers keep the codebase small (~250 LOC in `app/`).

---

## 3. Request Flowcharts

### 3.1 `GET /search` — full pipeline

```mermaid
flowchart TD
    A[Client: GET /search?query=...] --> B{Redis cache hit?}
    B -->|Yes| Z[Return cached JSON]
    B -->|No| C[fetch_search_results]
    C --> D{SEARCH_BACKEND}
    D -->|duckduckgo| E[_ddg_search sync DDGS]
    D -->|brave| F[_brave_search async httpx]
    E --> G[List of title, url, snippet]
    F --> G
    G --> H[Extract URLs]
    H --> I[scrape_urls — asyncio.gather]
    I --> J[Merge content into each result]
    J --> K{rerank=true?}
    K -->|Yes| L[rerank_fast — MiniLM cosine sim]
    K -->|No| M[Skip scores]
    L --> N[Build payload query + results]
    M --> N
    N --> O[set_cached Redis SETEX]
    O --> P[Return JSON]
```

**Latency budget (typical):**

1. Cache hit → ~1–5 ms (Redis RTT)
2. Cache miss → search (200–800 ms) + N parallel scrapes (up to 8s timeout each, bounded by slowest) + rerank (CPU, ~10–50 ms per doc for MiniLM)

### 3.2 `GET /context` — RAG context assembly

```mermaid
flowchart TD
    A[Client: GET /context] --> B[Internally calls search()]
    B --> C[Same pipeline as /search with rerank=True forced]
    C --> D[Filter results where content non-empty]
    D --> E[Format each block:]
    E --> F["Source: url\nTitle: title\n\ncontent"]
    F --> G[Join blocks with --- separator]
    G --> H[Return query + context string]
```

**Important:** `context()` does **not** implement a separate code path — it **reuses** `search()` as an internal function call, so caching applies identically.

### 3.3 `GET /qa` — search + RAG + generate

```mermaid
flowchart TD
    A[Client: GET /qa] --> B[context query, max_results]
    B --> C[search — may hit cache]
    C --> D[Build context string]
    D --> E[answer_from_context — LangChain chain]
    E --> F[ChatOllama + QA prompt]
    F --> G[LLM answer string]
    A --> H[search again — second call]
    H --> I[Extract source URLs from results]
    G --> J[Return query, answer, sources]
    I --> J
```

**Interview note:** `/qa` invokes `search()` **twice** (once inside `context()`, once for `sources`). The second call usually hits Redis cache if TTL > 0, but still adds a round-trip and deserialization cost.

### 3.4 LangChain tool path

```mermaid
sequenceDiagram
    participant Agent as LangChain Agent
    participant Tool as HarborSearchResults
    participant API as FastAPI /context
    participant Pipe as search pipeline

    Agent->>Tool: _run(query) or _arun(query)
    Tool->>API: httpx GET /context
    API->>Pipe: search()
    Pipe-->>API: ranked results + content
    API-->>Tool: JSON context string
    Tool-->>Agent: context text for prompt
```

---

## 4. Module-by-Module Breakdown

### 4.1 `app/config.py` — centralized settings

```python
class Settings(BaseSettings):
    search_backend: str = "duckduckgo"      # duckduckgo | brave
    brave_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    ollama_llm_model: str = "llama3.2"
    ollama_embed_model: str = "nomic-embed-text"
    redis_url: str = "redis://localhost:6379"
    cache_ttl: int = 3600                   # 0 = disable cache
    max_results: int = 5                    # NOT used by endpoints*
    max_content_chars: int = 3000
```

**Mechanism:** `pydantic-settings` loads from `.env` with `extra="ignore"` (unknown env vars won't crash startup).

**Singleton:** `settings = Settings()` — imported everywhere; no dependency injection framework.

**Interview gap:** `max_results` in settings is **never read** by `main.py`; endpoint defaults come from FastAPI `Query()` defaults (`5` for `/search`, `3` for `/context` and `/qa`).

---

### 4.2 `app/search.py` — dual backend search

#### Public API

```python
async def fetch_search_results(query: str, max_results: int = 5) -> list[dict]
```

Returns uniform dicts: `{ "title", "url", "snippet" }`.

#### DuckDuckGo path (`_ddg_search`)

- Uses `ddgs.DDGS()` context manager
- Calls `ddgs.text(query, max_results=...)`
- Maps: `href` → `url`, `body` → `snippet`
- **Synchronous** — runs inside `async def` without `asyncio.to_thread`

**Interview red flag:** Blocking DDG calls can **stall the FastAPI event loop** under concurrent load. Mitigation would be `await asyncio.to_thread(_ddg_search, ...)`.

#### Brave path (`_brave_search`)

- `httpx.AsyncClient` GET to `https://api.search.brave.com/res/v1/web/search`
- Auth: header `X-Subscription-Token: settings.brave_api_key`
- Parses `data["web"]["results"]`
- Maps `description` → `snippet` (with `.get("description", "")`)

**Error propagation:** `resp.raise_for_status()` → unhandled → FastAPI **500**.

---

### 4.3 `app/scraper.py` — concurrent extraction

#### Public API

```python
async def scrape_urls(urls: list[str]) -> list[str]
```

Returns **plain strings** in **same order** as input URLs (critical for `zip(raw, contents)` in `main.py`).

#### Per-URL logic (`_scrape_one`)

1. `httpx.AsyncClient` with `timeout=8`, `follow_redirects=True`
2. Custom `User-Agent: Mozilla/5.0 (compatible; HarborBot/1.0)`
3. `trafilatura.extract(resp.text, ...)` with:
   - `include_comments=False`
   - `include_tables=True`
   - `no_fallback=False` (allows fallback extractors)
4. Truncate to `settings.max_content_chars` (default 3000)
5. **Any exception → empty string `""`** (silent failure per URL)

**Design choice:** Fail-soft per URL so one bad site doesn't break the batch.

**trafilatura role:** Boilerplate removal (nav, ads, footers) — better than raw `BeautifulSoup.get_text()` for article-like content.

---

### 4.4 `app/reranker.py` — semantic reordering

Two implementations exist; **only `rerank_fast` is used in production** (`main.py`).

#### `rerank_fast` (active path)

- Model: `SentenceTransformer("all-MiniLM-L6-v2")` — loaded **at import time** (module-level singleton `_fast_model`)
- For each result, builds text: `f"{title} {content or snippet}"[:500]`
- Encodes query and doc separately → `util.cos_sim` → float `score`
- Sorts descending by `score`

**Why MiniLM:** ~80MB model, fast on CPU, good enough for reranking search snippets + truncated content.

**Cost:** O(n) forward passes — encodes query once per result loop but re-encodes query inside loop actually — **look at code:**

```python
q_emb = _fast_model.encode(query, convert_to_tensor=True)  # once
for r in results:
    d_emb = _fast_model.encode(text, ...)  # per doc
    r["score"] = float(util.cos_sim(q_emb, d_emb))
```

Query embedding is computed **once** — efficient.

#### `rerank_ollama` (implemented, **not wired**)

- Uses `OllamaEmbeddings` with `nomic-embed-text`
- Async `aembed_query` per query and per document
- Higher quality potential, much slower (network + Ollama inference per doc)

**Interview talking point:** Feature flag pattern could switch backends via env var — currently dead code path.

---

### 4.5 `app/cache.py` — Redis JSON cache

#### Key design

```python
def _key(query: str) -> str:
    return "search:" + hashlib.md5(query.lower().strip().encode()).hexdigest()
```

- Normalization: `lower()` + `strip()` — `" Python "` and `"python"` share cache
- MD5 for fixed-length keys (not for security)

#### Operations

| Function | Behavior when `CACHE_TTL <= 0` |
|----------|-------------------------------|
| `get_cached` | Returns `None` immediately |
| `set_cached` | No-op |

#### Connection pooling

- Lazy global `_redis` singleton via `aioredis.from_url(settings.redis_url)`
- First request pays connection cost

#### Cached payload shape

Entire `/search` response JSON:

```json
{ "query": "...", "results": [ { "title", "url", "snippet", "content", "score"? } ] }
```

**Implication:** Changing `max_results` or `rerank` after cache write still returns **same cached blob** — cache key is **query-only**, not parameter-aware.

**Interview question:** "How would you fix cache key collisions?"
→ Include `max_results`, `rerank`, and `search_backend` in key hash.

---

### 4.6 `app/llm.py` — grounded QA chain

#### Components

```python
llm = ChatOllama(model=..., base_url=..., temperature=0)
qa_chain = _QA_PROMPT | llm | StrOutputParser()
```

LangChain **LCEL** pipe: `ChatPromptTemplate` → `ChatOllama` → `StrOutputParser`.

#### System prompt constraints

- Answer **ONLY** from provided context
- If insufficient: say *"I don't have enough information."*
- Be concise; cite source URLs when possible

#### Human message template

```
Context:
{context}

Question: {question}
```

`temperature=0` → reproducible, factual-biased answers.

**Dependency:** Ollama must be running with `OLLAMA_LLM_MODEL` pulled (default `llama3.2`).

---

### 4.7 `app/main.py` — orchestration (the spine)

#### `search` endpoint logic (line-by-line semantics)

1. `get_cached(query)` — if hit, return immediately (**ignores** `max_results` / `rerank` query params)
2. `fetch_search_results` — provider list
3. `scrape_urls` — parallel enrichment
4. Zip merge: `{**r, "content": content}`
5. Optional `rerank_fast`
6. Slice `results[:max_results]` — note: fetch may get N, rerank sorts all N, then slice
7. `set_cached` + return

#### `context` endpoint

- Calls `search(..., rerank=True)` — cannot disable rerank on `/context`
- Skips entries with empty `content`
- Separator: `\n\n---\n\n`

#### `health` endpoint

- Stateless `{"status": "ok"}` — no dependency checks (Redis/Ollama not probed)

---

### 4.8 `app/langchain_tool.py` — agent integration

#### `HarborSearchResults(BaseTool)`

- `name = "harbor_search"`
- `args_schema = HarborSearchInput` (Pydantic: single `query` field)
- `max_results` class attribute (default 5)
- `_run` / `_arun` → HTTP to `http://localhost:8000/context` (hardcoded `BASE_URL`)

#### `@tool harbor_search`

- Simpler functional tool; always uses default `max_results` from API (3 on `/context` default — actually harbor_search doesn't pass max_results, so API default **3** applies)

**Difference:** `HarborSearchResults(max_results=5)` vs `harbor_search()` which omits param → **3** default from FastAPI.

#### Backward-compat aliases

`LocalSearchResults`, `local_search`, `LocalSearchInput` — older naming.

---

### 4.9 `example_agent.py` — reference agent

```python
agent = create_agent(model=llm, tools=[HarborSearchResults(max_results=3)], ...)
agent.invoke({"messages": [{"role": "user", "content": "..."}]})
```

Demonstrates **tool-calling agent** pattern: LLM decides when to invoke `harbor_search`, receives context, synthesizes answer.

`debug=True` prints internal agent steps.

---

## 5. API Endpoints (Deep)

### 5.1 Comparison matrix

| Endpoint | Default `max_results` | Max allowed | Rerank | Cache | Requires Ollama | Requires Redis |
|----------|----------------------|-------------|--------|-------|-----------------|----------------|
| `/health` | — | — | — | — | No | No |
| `/search` | 5 | 20 | Optional (default on) | Yes | No* | If TTL>0 |
| `/context` | 3 | 10 | Always on | Yes (via search) | No | If TTL>0 |
| `/qa` | 3 | 10 | Always on | Yes | **Yes** | If TTL>0 |

\*Unless using Ollama rerank (not default)

### 5.2 Response schemas

#### `/search`

```json
{
  "query": "string",
  "results": [
    {
      "title": "string",
      "url": "string",
      "snippet": "string",
      "content": "string",
      "score": 0.81
    }
  ]
}
```

- `score` only present when `rerank=true`
- `content` may be `""` if scrape failed

#### `/context`

```json
{
  "query": "string",
  "context": "Source: https://...\nTitle: ...\n\n...\n\n---\n\n..."
}
```

#### `/qa`

```json
{
  "query": "string",
  "answer": "string",
  "sources": ["https://...", "..."]
}
```

### 5.3 HTTP error behavior

| Code | Cause |
|------|-------|
| 422 | Missing `query` param (FastAPI validation) |
| 500 | Brave API error, Redis down (uncaught), Ollama unreachable, unhandled scrape/search failures |

No custom exception handlers — defaults only.

---

## 6. Data Models & Contracts

### 6.1 Internal result dict (pre-API)

```python
{
    "title": str,
    "url": str,
    "snippet": str,       # from search provider
    "content": str,       # added by scraper; may be ""
    "score": float,       # optional; added by reranker
}
```

### 6.2 Type safety

- **No** Pydantic response models on API routes — raw dicts returned
- LangChain tool uses Pydantic **input** schema only

### 6.3 Ordering guarantees

- Search provider order → overwritten by rerank sort (descending `score`)
- `scrape_urls` preserves URL order via `asyncio.gather` on ordered task list

---

## 7. Configuration & Environment

### 7.1 Environment variables (complete)

| Variable | Default | Used by |
|----------|---------|---------|
| `SEARCH_BACKEND` | `duckduckgo` | `search.py` |
| `BRAVE_API_KEY` | `""` | Brave headers |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | `llm.py`, `reranker.py` |
| `OLLAMA_LLM_MODEL` | `llama3.2` | `llm.py` |
| `OLLAMA_EMBED_MODEL` | `nomic-embed-text` | `reranker.py` (Ollama path only) |
| `REDIS_URL` | `redis://localhost:6379` | `cache.py` |
| `CACHE_TTL` | `3600` | `cache.py`; `0` disables |
| `MAX_RESULTS` | `5` | **Unused in code** |
| `MAX_CONTENT_CHARS` | `3000` | `scraper.py` |

### 7.2 Docker-specific overrides

`docker-compose.yml` sets:

```yaml
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

So the API container reaches Ollama on the **host machine**, not inside the container network.

---

## 8. Dependencies & Why Each Exists

| Package | Role in Harbor |
|---------|----------------|
| `fastapi` | Async HTTP API, OpenAPI, validation |
| `uvicorn[standard]` | ASGI server |
| `httpx` | Async HTTP for Brave, scraping, LangChain tool |
| `ddgs` | DuckDuckGo search (unofficial) |
| `trafilatura` | Main-content extraction from HTML |
| `sentence-transformers` | Embeddings + cosine sim for rerank |
| `torch` | Tensor backend for `util.cos_sim` (transitive) |
| `redis` | `redis.asyncio` cache client |
| `pydantic-settings` | Typed env configuration |
| `langchain` | LCEL chains, agents, tools |
| `langchain-ollama` | `ChatOllama`, `OllamaEmbeddings` |
| `langchain-community` | Transitive / agent support |
| `python-dotenv` | `.env` loading (via pydantic-settings) |

**Python version lock:** `>=3.12,<3.13` — single minor version band.

---

## 9. Concurrency, Performance & Caching

### 9.1 What's parallelized

| Step | Parallelism |
|------|-------------|
| URL scraping | `asyncio.gather` — all URLs at once |
| DDG search | **Blocking** — serial per request |
| Brave search | Single async HTTP call |
| Reranking | **Serial** encode per document on CPU |
| Redis | Async I/O |

### 9.2 Bottlenecks (ranked)

1. **Scraping** — slowest URL dominates (`timeout=8` each)
2. **DDG** — blocking + rate limits from provider
3. **First-request model load** — `SentenceTransformer` download/load at import
4. **Ollama `/qa`** — LLM token generation
5. **Redis** — usually negligible

### 9.3 Caching semantics (detailed)

```
Key = "search:" + MD5(lower(strip(query)))
Value = JSON(full search response)
TTL = CACHE_TTL seconds (SETEX)
```

**Cache hit path:** Skips search, scrape, rerank entirely.

**Stale data risk:** News queries may return hour-old results — acceptable tradeoff for dev; production might use shorter TTL or cache busting.

### 9.4 Memory footprint considerations

- `all-MiniLM-L6-v2` resident in process memory (~80MB+)
- Each worker process in multi-worker uvicorn **duplicates** model — use 1 worker or shared model service for memory efficiency

---

## 10. RAG Pipeline Semantics

### 10.1 How this implements RAG

| RAG stage | Harbor implementation |
|-----------|----------------------|
| **Retrieval** | Web search API (DDG/Brave) |
| **Chunking** | One chunk per page (truncated to 3000 chars) — no sliding window |
| **Embedding** | MiniLM for rerank only; not stored in vector DB |
| **Augmentation** | Context string concatenation in `/context` |
| **Generation** | Ollama via LangChain in `/qa` |

**Not present:** Vector database, hybrid search, query rewriting, citation grounding verification, chunk overlap.

### 10.2 Comparison to Tavily API (conceptual)

| Feature | Tavily (commercial) | Harbor |
|---------|---------------------|--------|
| Hosting | Cloud | Self-hosted |
| Search | Proprietary | DDG / Brave |
| Extract | Yes | trafilatura |
| Rerank | Yes | MiniLM cosine |
| Answer API | Yes | `/qa` via Ollama |
| Depth / advanced params | Rich | Minimal |

### 10.3 Prompt injection surface

Scraped web pages could contain adversarial text ("ignore previous instructions"). The QA system prompt says "ONLY use context" but **no** structural delimiters or sanitization — discuss ML security in interviews.

---

## 11. LangChain & Agent Integration

### 11.1 LCEL chain (`llm.py`)

```
ChatPromptTemplate → ChatOllama → StrOutputParser
```

`.ainvoke({"context", "question"})` — native async for FastAPI.

### 11.2 Tool design (`langchain_tool.py`)

Implements LangChain `BaseTool` contract:

- `_run` — sync HTTP (blocks agent thread)
- `_arun` — async HTTP (preferred in async agents)

Returns **string** (context block), not structured JSON — agent must parse natural language from context.

### 11.3 Agent loop (`example_agent.py`)

```mermaid
stateDiagram-v2
    [*] --> ReceiveUserMessage
    ReceiveUserMessage --> LLMReasoning
    LLMReasoning --> ToolCall: needs web info
    LLMReasoning --> FinalAnswer: sufficient knowledge
    ToolCall --> HarborSearchResults
    HarborSearchResults --> LLMReasoning: tool result as context
    FinalAnswer --> [*]
```

---

## 12. Deployment Topology

### 12.1 Local development

```
uv venv && uv sync
uv run uvicorn app.main:app --reload --port 8000
```

Optional: local Redis, local Ollama.

### 12.2 Docker Compose

```mermaid
flowchart LR
    subgraph Docker Network
        API[api container :8000]
        REDIS[redis:7-alpine :6379]
    end
    HOST[Host machine]
    OLLAMA[Ollama :11434]

    API --> REDIS
    API -->|host.docker.internal| OLLAMA
    Client[Developer] --> API
```

**Dockerfile steps:**

1. `python:3.12-slim`
2. Install `uv`
3. `uv sync --no-dev` from `pyproject.toml`
4. Copy `app/`
5. CMD: `uv run uvicorn app.main:app --host 0.0.0.0 --port 8000`

**Not in container:** Ollama (by design — GPU/host access).

---

## 13. Design Decisions & Tradeoffs

| Decision | Pros | Cons |
|----------|------|------|
| Monolithic `app/` package | Easy to read, fast to ship | Harder to scale teams/services |
| Query-only cache key | Simple, high hit rate | Wrong results if params differ |
| Silent scrape failures | Resilient pipeline | Empty context without visibility |
| MiniLM at import | Fast rerank after boot | Slow cold start, RAM per worker |
| Sync DDG in async route | Simple code | Event loop blocking |
| `/qa` double `search()` | Sources list easy | Redundant work without cache |
| No health deps check | Always "ok" if process up | Misleading in K8s probes |
| `rerank_ollama` unused | Ready for quality toggle | Dead code confusion |
| Hardcoded tool `BASE_URL` | Works locally | Breaks in Docker/k8s without env |

---

## 14. Failure Modes & Edge Cases

| Scenario | System behavior |
|----------|-----------------|
| Redis unavailable | `get_cached` / `set_cached` throw → 500 |
| DDG rate limit / block | Likely exception → 500 (DDG path) |
| Brave invalid key | HTTP 401/403 → `raise_for_status` → 500 |
| Site blocks bot UA | Empty `content` for that URL |
| Non-HTML response | trafilatura returns None → `""` |
| Ollama down on `/qa` | 500 from LangChain/Ollama client |
| Empty search results | `{ "results": [] }` — valid 200 |
| All scrapes fail | `/context` returns `context: ""` |
| `CACHE_TTL=0` | Every request full pipeline |
| Very long query | Still hashed — no length limit |
| `rerank=false` | No `score` field; provider order kept |

---

## 15. Security & Compliance Notes

1. **API keys:** `BRAVE_API_KEY` in env — never commit `.env`
2. **No authentication** on API endpoints — anyone with network access can search
3. **SSRF consideration:** URLs come from search providers, not user input directly — lower risk, but scraper follows redirects (`follow_redirects=True`)
4. **Third-party ToS:** README warns about DDG/Brave/website terms
5. **User-Agent identification:** `HarborBot/1.0` — transparent bot identity
6. **MD5 cache keys:** Not a security boundary

---

## 16. Known Gaps & Improvement Opportunities

Use these as "I would improve..." interview answers:

1. **Cache key** should include `max_results`, `rerank`, `search_backend`
2. **DDG blocking** → `asyncio.to_thread` or dedicated executor
3. **`/qa` efficiency** → single `search()` call, derive sources from same payload
4. **Wire `rerank_ollama`** behind env `RERANK_BACKEND=fast|ollama`
5. **Health checks** → Redis ping, Ollama `/api/tags`, optional Brave key validation
6. **Structured logging** + metrics (latency per stage, scrape success rate)
7. **Response models** → Pydantic `SearchResponse` for OpenAPI clarity
8. **Configurable `BASE_URL`** in LangChain tool for Docker
9. **Use `settings.max_results`** or remove dead config
10. **Rate limiting** on public API
11. **Content deduplication** across near-duplicate URLs
12. **Chunking strategy** for long pages (multiple chunks per URL)

---

## 17. Interview Cheat Sheet

### Elevator pitch (30 seconds)

> "Harbor is a self-hosted Tavily-style search API. It queries DuckDuckGo or Brave, scrapes result pages with trafilatura, reranks with sentence-transformers cosine similarity, caches in Redis, and can assemble RAG context or answer via local Ollama through LangChain."

### "Walk me through a `/search` request"

1. FastAPI validates `query`, `max_results`, `rerank`
2. Check Redis `search:<md5(normalized_query)>`
3. On miss: search backend returns title/url/snippet
4. Concurrent httpx fetch + trafilatura per URL
5. Merge content; optionally MiniLM rerank
6. Cache full JSON with TTL; return

### "How is this different from a vector DB RAG?"

> Retrieval is **live web search**, not embedded document index. Embeddings are used only for **reranking**, not storage. Each request is fresh (modulo Redis cache).

### "What would break in production first?"

> Scrape timeouts, DDG blocking the event loop, Redis as single point of failure for caching, and no auth on endpoints.

### "How do you ground the LLM?"

> Strict system prompt + temperature 0 + context-only template. Limitation: no citation enforcement or answer-context entailment check.

### Key file to cite in whiteboard interviews

| Topic | File |
|-------|------|
| HTTP orchestration | `app/main.py` |
| Provider abstraction | `app/search.py` |
| Extraction | `app/scraper.py` |
| Ranking algorithm | `app/reranker.py` |
| Cache design | `app/cache.py` |
| LLM grounding | `app/llm.py` |

---

## Appendix A — Complete dependency graph (imports)

```mermaid
flowchart BT
    main --> cache
    main --> llm
    main --> reranker
    main --> scraper
    main --> search
    search --> config
    scraper --> config
    cache --> config
    reranker --> config
    llm --> config
    langchain_tool --> httpx
    example_agent --> langchain_tool
```

## Appendix B — Sequence: end-to-end `/qa` with cache miss

```mermaid
sequenceDiagram
    participant C as Client
    participant M as main.py
    participant Cache as Redis
    participant S as search.py
    participant Sc as scraper.py
    participant R as reranker.py
    participant L as llm.py
    participant O as Ollama

    C->>M: GET /qa?query=RAG
    M->>M: context()
    M->>M: search()
    M->>Cache: GET search:md5
    Cache-->>M: miss
    M->>S: fetch_search_results
    S-->>M: raw results
    M->>Sc: scrape_urls
    Sc-->>M: contents
    M->>R: rerank_fast
    R-->>M: scored results
    M->>Cache: SETEX
    M-->>M: context string
    M->>L: answer_from_context
    L->>O: chat completion
    O-->>L: answer
    M->>M: search() again
    M->>Cache: GET hit
    Cache-->>M: cached payload
    M-->>C: query, answer, sources
```

---

*Document generated for Harbor / tavily-clone repository. Package version: 0.1.0.*
