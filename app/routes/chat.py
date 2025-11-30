"""
Chat Endpoint
Endpoint principal pour le chat
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import logging

from app.agent.orchestrator import process
from app.rag.search import CHROMADB_AVAILABLE
import os

logger = logging.getLogger(__name__)

router = APIRouter()


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    video_ids: Optional[List[str]] = None  # Scope: liste de video_ids pour filtrer la recherche


class ChatResponse(BaseModel):
    answer: str  # Alias pour "response" pour compatibilité
    response: str  # Compatibilité avec chat.html
    sources: List[Dict[str, Any]]
    session_id: str
    debug: Optional[Dict[str, Any]] = None


class StatusResponse(BaseModel):
    status: str  # "ready", "partial", "warning", "error"
    message: str
    openai_available: bool = False
    chromadb_available: bool = False


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Endpoint principal pour le chat avec RAG.
    
    Input:
    {
        "message": "question utilisateur",
        "session_id": "uuid-..." (optionnel)
    }
    
    Output:
    {
        "answer": "réponse de Thibaut",
        "sources": [
            {
                "index": 1,
                "video_id": "...",
                "timestamp": 123.5,
                "text_excerpt": "...",
                "metadata": {...}
            }
        ],
        "session_id": "uuid-...",
        "debug": {...}  # Si DEBUG=true
    }
    """
    try:
        if not request.message or not request.message.strip():
            raise HTTPException(status_code=400, detail="Message vide")
        
        logger.info(f"[Routes/chat] 📨 Nouvelle requête: '{request.message[:50]}...'")
        if request.video_ids:
            logger.info(f"[Routes/chat] 🎯 Scope: {len(request.video_ids)} vidéo(s)")
        
        result = process(
            user_query=request.message.strip(),
            session_id=request.session_id,
            video_ids=request.video_ids  # Passer le scope de vidéos
        )
        
        logger.info(f"[Routes/chat] ✅ Réponse générée: {len(result.get('answer', ''))} caractères, {len(result.get('sources', []))} sources")
        
        # Adapter le format pour compatibilité avec chat.html
        response_data = {
            "answer": result["answer"],
            "response": result["answer"],  # Alias pour compatibilité
            "sources": _format_sources_for_frontend(result["sources"]),
            "session_id": result["session_id"]
        }
        
        # Ajouter debug si activé (toujours pour le débogage)
        if "debug" in result:
            response_data["debug"] = result["debug"]
            logger.info(f"[Routes/chat] 🔍 Debug: {result['debug']}")
        
        return ChatResponse(**response_data)
        
    except Exception as e:
        logger.error(f"[Routes/chat] ❌ Erreur: {e}", exc_info=True)
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


def _format_sources_for_frontend(sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Formate les sources pour être compatibles avec chat.html
    
    Format attendu:
    {
        index: 1,
        url: "...",
        video_url: "...",
        title: "...",
        timestamps: [{ time: 123.5, label: "2:03", text: "..." }]
    }
    """
    formatted = []
    
    for source in sources:
        metadata = source.get("metadata", {})
        video_id = source.get("video_id", "")
        timestamp = source.get("timestamp", 0)
        
        # Construire l'URL YouTube
        url = metadata.get("url", "")
        if not url and video_id:
            url = f"https://www.youtube.com/watch?v={video_id}"
        
        # Formater le timestamp
        hours = int(timestamp // 3600)
        minutes = int((timestamp % 3600) // 60)
        seconds = int(timestamp % 60)
        
        if hours > 0:
            label = f"{hours}:{minutes:02d}:{seconds:02d}"
        else:
            label = f"{minutes}:{seconds:02d}"
        
        formatted.append({
            "index": source.get("index", 1),
            "url": url,
            "video_url": url,
            "title": metadata.get("title", "Vidéo YouTube"),
            "timestamps": [{
                "time": timestamp,
                "label": label,
                "text": source.get("text_excerpt", "")
            }]
        })
    
    return formatted


@router.get("/chat/videos")
async def get_chat_videos():
    """
    Retourne la liste des vidéos disponibles pour le scope
    """
    try:
        from shared.db import supabase, VIDEOS_TABLE_NAME
        
        # Récupérer toutes les vidéos avec transcript (indexées dans ChromaDB)
        response = supabase.table(VIDEOS_TABLE_NAME).select("id, title, transcript").not_.is_("transcript", "null").execute()
        
        videos = []
        if response.data:
            for video in response.data:
                videos.append({
                    "id": video.get("id"),
                    "title": video.get("title", "Sans titre")
                })
        
        return {"videos": videos}
    except Exception as e:
        logger.error(f"[Routes/chat] Erreur récupération vidéos: {e}")
        return {"videos": []}


@router.delete("/chat/session/{session_id}")
async def delete_session(session_id: str):
    """
    Supprime une session de conversation (historique dans Supabase)
    """
    try:
        from app.rag.memory_supabase import clear_memory
        
        # Supprimer l'historique dans Supabase
        clear_memory(session_id)
        
        logger.info(f"[Routes/chat] 🗑️ Session supprimée: {session_id}")
        
        return {"success": True, "message": "Session supprimée"}
    except Exception as e:
        logger.error(f"[Routes/chat] ❌ Erreur suppression session: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/chat/status", response_model=StatusResponse)
async def get_chat_status():
    """
    Vérifie l'état de l'API de chat (OpenAI et ChromaDB)
    """
    openai_available = bool(os.getenv("OPENAI_API_KEY"))
    chromadb_available = CHROMADB_AVAILABLE
    
    if openai_available and chromadb_available:
        status = "ready"
        message = "Prêt"
    elif openai_available:
        status = "partial"
        message = "OpenAI disponible, ChromaDB non disponible"
    else:
        status = "error"
        message = "OpenAI non configuré"
    
    return StatusResponse(
        status=status,
        message=message,
        openai_available=openai_available,
        chromadb_available=chromadb_available
    )

