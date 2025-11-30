"""
Diagnostics Endpoint
Endpoint pour le monitoring et diagnostics
"""
from fastapi import APIRouter
from typing import Dict, Any
import logging

from app.agent.orchestrator import get_metrics
from app.rag.memory import _memories
from app.rag.search import _search_cache

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/diagnostics")
async def diagnostics() -> Dict[str, Any]:
    """
    Retourne les métriques et diagnostics du système.
    
    Output:
    {
        "llm": {
            "calls": 100,
            "avg_time": 1.2,
            "total_tokens": 50000
        },
        "search": {
            "calls": 50,
            "avg_time": 0.3,
            "cache_hit_rate": 0.6
        },
        "memory": {
            "sessions": 10,
            "total_messages": 60
        }
    }
    """
    metrics = get_metrics()
    
    # Calculer cache hit rate (simplifié)
    cache_size = len(_search_cache)
    cache_hit_rate = 0.5  # TODO: tracker les hits réels
    
    # Statistiques mémoire
    total_messages = sum(len(mem.get("messages", [])) for mem in _memories.values())
    
    return {
        "llm": {
            "calls": metrics.get("llm_calls", 0),
            "avg_time": round(metrics.get("avg_llm_time", 0.0), 3),
            "total_tokens": metrics.get("total_tokens", 0)
        },
        "search": {
            "calls": metrics.get("search_calls", 0),
            "avg_time": round(metrics.get("avg_search_time", 0.0), 3),
            "cache_hit_rate": cache_hit_rate,
            "cache_size": cache_size
        },
        "memory": {
            "sessions": len(_memories),
            "total_messages": total_messages
        }
    }

