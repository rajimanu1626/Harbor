import torch
from langchain_ollama import OllamaEmbeddings
from sentence_transformers import SentenceTransformer, util

from app.config import settings
from app.log import logger

log = logger(__name__)

_fast_model = SentenceTransformer("all-MiniLM-L6-v2")
_ollama_embeddings = OllamaEmbeddings(
    model=settings.ollama_embed_model,
    base_url=settings.ollama_base_url,
)


def rerank_fast(query: str, results: list[dict]) -> list[dict]:
    """Cosine similarity rerank using sentence-transformers (CPU, fast)."""
    if not results:
        log.debug("Rerank skipped (no results)", query=query, mode="fast")
        return results
    log.info("Reranking (fast)", query=query, count=len(results))
    q_emb = _fast_model.encode(query, convert_to_tensor=True)
    for r in results:
        text = f"{r['title']} {r.get('content', r.get('snippet', ''))}"[:500]
        d_emb = _fast_model.encode(text, convert_to_tensor=True)
        r["score"] = float(util.cos_sim(q_emb, d_emb))
    ranked = sorted(results, key=lambda x: x.get("score", 0), reverse=True)
    log.info(
        "Rerank (fast) complete",
        query=query,
        count=len(ranked),
        top_score=ranked[0].get("score") if ranked else None,
    )
    return ranked


async def rerank_ollama(query: str, results: list[dict]) -> list[dict]:
    """Higher-quality rerank using Ollama nomic-embed-text embeddings."""
    if not results:
        log.debug("Rerank skipped (no results)", query=query, mode="ollama")
        return results
    log.info("Reranking (ollama)", query=query, count=len(results))
    q_emb = await _ollama_embeddings.aembed_query(query)
    q_tensor = torch.tensor(q_emb)
    for r in results:
        text = f"{r['title']} {r.get('content', r.get('snippet', ''))}"[:500]
        d_emb = await _ollama_embeddings.aembed_query(text)
        r["score"] = float(util.cos_sim(q_tensor, torch.tensor(d_emb)))
    ranked = sorted(results, key=lambda x: x.get("score", 0), reverse=True)
    log.info(
        "Rerank (ollama) complete",
        query=query,
        count=len(ranked),
        top_score=ranked[0].get("score") if ranked else None,
    )
    return ranked
