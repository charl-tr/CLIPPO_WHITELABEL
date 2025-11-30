"""
Debug Chat Endpoint
Version du chat avec visibilité complète sur le pipeline RAG
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import logging
import time

from app.agent.orchestrator import process

logger = logging.getLogger(__name__)

router = APIRouter()


class DebugChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    show_pipeline: bool = True  # Afficher les détails du pipeline


@router.post("/debug/chat")
async def debug_chat(request: DebugChatRequest):
    """
    Version debug du chat qui montre TOUT ce qui se passe.
    
    Retourne la réponse + tous les détails du pipeline RAG.
    """
    t0 = time.time()
    
    try:
        if not request.message or not request.message.strip():
            raise HTTPException(status_code=400, detail="Message vide")
        
        # Appeler le pipeline avec DEBUG forcé
        import os
        original_debug = os.getenv("DEBUG", "false")
        os.environ["DEBUG"] = "true"  # Forcer debug
        
        try:
            result = process(
                user_query=request.message.strip(),
                session_id=request.session_id
            )
        finally:
            os.environ["DEBUG"] = original_debug
        
        # Formater la réponse avec tous les détails
        response_data = {
            "answer": result["answer"],
            "response": result["answer"],  # Compatibilité
            "sources": result["sources"],
            "session_id": result["session_id"],
            "pipeline": result.get("debug", {}),
            "timing": {
                "total_ms": round((time.time() - t0) * 1000, 2)
            }
        }
        
        return response_data
        
    except Exception as e:
        logger.error(f"[Debug/chat] Erreur: {e}")
        import traceback
        raise HTTPException(
            status_code=500,
            detail={
                "error": str(e),
                "traceback": traceback.format_exc()
            }
        )

