"""
Test Endpoints
Endpoints pour tester chaque étape du pipeline RAG indépendamment
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import logging
import time

from app.rag.query_rewrite import rewrite_query
from app.rag.search import search
from app.rag.rerank import rerank
from app.rag.validate import validate
from app.rag.memory import get_memory, get_context, add_message
from app.agent.orchestrator import needs_rag, process

logger = logging.getLogger(__name__)

router = APIRouter()


# ========== Tests individuels ==========

@router.get("/test/query_rewrite")
async def test_query_rewrite(
    q: str = Query(..., description="Question à reformuler"),
    context: Optional[str] = Query(None, description="Contexte conversationnel")
):
    """Teste la reformulation de requête"""
    t0 = time.time()
    try:
        rewritten = rewrite_query(q, context)
        duration = time.time() - t0
        
        return {
            "original": q,
            "rewritten": rewritten,
            "context": context,
            "duration_ms": round(duration * 1000, 2)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/test/search")
async def test_search(
    q: str = Query(..., description="Requête de recherche"),
    top_k: int = Query(50, description="Nombre de résultats"),
    use_cache: bool = Query(True, description="Utiliser le cache")
):
    """Teste la recherche vectorielle"""
    t0 = time.time()
    try:
        results = search(q, top_k=top_k, use_cache=use_cache)
        duration = time.time() - t0
        
        # Statistiques
        if results:
            scores = [r.get("score", 0) for r in results]
            avg_score = sum(scores) / len(scores)
            max_score = max(scores)
            min_score = min(scores)
        else:
            avg_score = max_score = min_score = 0
        
        return {
            "query": q,
            "count": len(results),
            "duration_ms": round(duration * 1000, 2),
            "stats": {
                "avg_score": round(avg_score, 3),
                "max_score": round(max_score, 3),
                "min_score": round(min_score, 3)
            },
            "results": results[:20]  # Limiter à 20 pour la réponse
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class RerankRequest(BaseModel):
    passages: List[Dict[str, Any]]
    query: str


@router.post("/test/rerank")
async def test_rerank(request: RerankRequest):
    """Teste le reranking"""
    t0 = time.time()
    try:
        reranked = rerank(request.passages, request.query)
        duration = time.time() - t0
        
        return {
            "original_count": len(request.passages),
            "reranked_count": len(reranked),
            "duration_ms": round(duration * 1000, 2),
            "original_order": [p.get("score", 0) for p in request.passages[:10]],
            "reranked_order": [p.get("score", 0) for p in reranked[:10]],
            "reranked": reranked
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class ValidateRequest(BaseModel):
    passages: List[Dict[str, Any]]
    query: str


@router.post("/test/validate")
async def test_validate(request: ValidateRequest):
    """Teste la validation de pertinence"""
    t0 = time.time()
    try:
        validated = validate(request.passages, request.query)
        duration = time.time() - t0
        
        kept = [v for v in validated if v.get("keep", True)]
        rejected = [v for v in validated if not v.get("keep", True)]
        
        return {
            "total": len(validated),
            "kept": len(kept),
            "rejected": len(rejected),
            "rejection_rate": round(len(rejected) / len(validated) * 100, 1) if validated else 0,
            "duration_ms": round(duration * 1000, 2),
            "kept_passages": [
                {
                    "text": v["passage"].get("text", "")[:100],
                    "score": v["passage"].get("score", 0),
                    "reason": v.get("reason", "")
                }
                for v in kept
            ],
            "rejected_passages": [
                {
                    "text": v["passage"].get("text", "")[:100],
                    "score": v["passage"].get("score", 0),
                    "reason": v.get("reason", "")
                }
                for v in rejected
            ],
            "all_results": validated
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ========== Test pipeline complet ==========

class PipelineTestRequest(BaseModel):
    query: str
    session_id: Optional[str] = None
    show_intermediate: bool = True  # Afficher les résultats intermédiaires


@router.post("/test/pipeline")
async def test_pipeline(request: PipelineTestRequest):
    """
    Teste le pipeline RAG complet avec visibilité sur chaque étape
    """
    t0_total = time.time()
    
    try:
        steps = {}
        
        # Étape 1: Décision RAG
        t1 = time.time()
        needs_search = needs_rag(request.query)
        steps["decision_rag"] = {
            "needs_search": needs_search,
            "duration_ms": round((time.time() - t1) * 1000, 2)
        }
        
        if not needs_search:
            return {
                "query": request.query,
                "needs_rag": False,
                "steps": steps,
                "total_duration_ms": round((time.time() - t0_total) * 1000, 2)
            }
        
        # Étape 2: Query Rewrite
        t2 = time.time()
        from app.rag.memory import get_context
        context = get_context(request.session_id) if request.session_id else None
        rewritten = rewrite_query(request.query, context)
        steps["query_rewrite"] = {
            "original": request.query,
            "rewritten": rewritten,
            "duration_ms": round((time.time() - t2) * 1000, 2)
        }
        
        # Étape 3: Search
        t3 = time.time()
        passages = search(rewritten, top_k=50)
        steps["search"] = {
            "count": len(passages),
            "duration_ms": round((time.time() - t3) * 1000, 2),
            "top_5_scores": [round(p.get("score", 0), 3) for p in passages[:5]] if passages else []
        }
        
        if request.show_intermediate:
            steps["search"]["passages"] = passages[:10]  # Top 10
        
        if not passages:
            return {
                "query": request.query,
                "needs_rag": True,
                "steps": steps,
                "total_duration_ms": round((time.time() - t0_total) * 1000, 2),
                "message": "Aucun passage trouvé"
            }
        
        # Étape 4: Rerank
        t4 = time.time()
        reranked = rerank(passages[:20], request.query, top_k=10)
        steps["rerank"] = {
            "input_count": min(20, len(passages)),
            "output_count": len(reranked),
            "duration_ms": round((time.time() - t4) * 1000, 2),
            "top_5_scores": [round(p.get("score", 0), 3) for p in reranked[:5]] if reranked else []
        }
        
        if request.show_intermediate:
            steps["rerank"]["reranked"] = reranked
        
        # Étape 5: Validate
        t5 = time.time()
        validated = validate(reranked, request.query)
        kept = [v for v in validated if v.get("keep", True)]
        steps["validate"] = {
            "input_count": len(validated),
            "kept": len(kept),
            "rejected": len(validated) - len(kept),
            "duration_ms": round((time.time() - t5) * 1000, 2)
        }
        
        if request.show_intermediate:
            steps["validate"]["kept_passages"] = [
                {
                    "text": v["passage"].get("text", "")[:150],
                    "score": round(v["passage"].get("score", 0), 3),
                    "reason": v.get("reason", "")
                }
                for v in kept
            ]
            steps["validate"]["rejected_passages"] = [
                {
                    "text": v["passage"].get("text", "")[:150],
                    "score": round(v["passage"].get("score", 0), 3),
                    "reason": v.get("reason", "")
                }
                for v in validated if not v.get("keep", True)
            ]
        
        # Étape 6: Format sources
        sources = []
        for i, item in enumerate(kept[:5], 1):
            p = item["passage"]
            sources.append({
                "index": i,
                "video_id": p.get("video_id", ""),
                "timestamp": p.get("timestamp", 0),
                "text_excerpt": p.get("text", "")[:150],
                "score": round(p.get("score", 0), 3),
                "metadata": p.get("metadata", {})
            })
        
        steps["format_sources"] = {
            "count": len(sources),
            "sources": sources
        }
        
        total_duration = time.time() - t0_total
        
        return {
            "query": request.query,
            "needs_rag": True,
            "steps": steps,
            "final_sources": sources,
            "total_duration_ms": round(total_duration * 1000, 2),
            "summary": {
                "passages_found": len(passages),
                "after_rerank": len(reranked),
                "after_validate": len(kept),
                "final_sources": len(sources)
            }
        }
        
    except Exception as e:
        logger.error(f"[Test/pipeline] Erreur: {e}")
        import traceback
        return {
            "error": str(e),
            "traceback": traceback.format_exc(),
            "steps": steps if 'steps' in locals() else {}
        }


# ========== Test mémoire ==========

@router.get("/test/memory")
async def test_memory(session_id: str = Query(..., description="ID de session")):
    """Teste la mémoire conversationnelle"""
    try:
        memory = get_memory(session_id)
        context = get_context(session_id)
        
        return {
            "session_id": session_id,
            "message_count": len(memory),
            "messages": memory,
            "context": context
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/test/memory/add")
async def test_memory_add(
    session_id: str = Query(..., description="ID de session"),
    role: str = Query(..., description="'user' ou 'assistant'"),
    content: str = Query(..., description="Contenu du message")
):
    """Ajoute un message à la mémoire (pour test)"""
    try:
        add_message(session_id, role, content)
        return {
            "status": "ok",
            "session_id": session_id,
            "message_added": {"role": role, "content": content}
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

