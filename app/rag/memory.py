"""
Memory Module
Gestion simple de la mémoire conversationnelle
"""
import time
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# Stockage en mémoire (peut être remplacé par Redis)
_memories: Dict[str, Dict[str, Any]] = {}  # session_id -> {messages: [], last_access: timestamp}

# Configuration
MAX_MESSAGES = 20  # Nombre max de messages avant pruning (augmenté pour garder plus d'historique)
SESSION_TTL = 3600 * 24  # 24 heures


def get_memory(session_id: str) -> List[Dict[str, Any]]:
    """
    Récupère l'historique de conversation pour une session.
    
    Args:
        session_id: ID de session
    
    Returns:
        Liste de messages (user/assistant uniquement)
    """
    if session_id not in _memories:
        return []
    
    memory = _memories[session_id]
    
    # Vérifier TTL
    if time.time() - memory.get("last_access", 0) > SESSION_TTL:
        del _memories[session_id]
        logger.info(f"[RAG/memory] Session {session_id} expirée")
        return []
    
    # Mettre à jour last_access
    memory["last_access"] = time.time()
    
    # Retourner seulement user et assistant
    messages = memory.get("messages", [])
    return [msg for msg in messages if msg.get("role") in ["user", "assistant"]]


def add_message(session_id: str, role: str, content: str):
    """
    Ajoute un message à l'historique.
    
    Args:
        session_id: ID de session
        role: "user" ou "assistant"
        content: Contenu du message
    """
    if session_id not in _memories:
        _memories[session_id] = {
            "messages": [],
            "last_access": time.time()
        }
    
    memory = _memories[session_id]
    memory["messages"].append({
        "role": role,
        "content": content,
        "timestamp": time.time()
    })
    memory["last_access"] = time.time()
    
    # Pruning si trop de messages
    if len(memory["messages"]) > MAX_MESSAGES:
        # Garder les MAX_MESSAGES plus récents
        memory["messages"] = memory["messages"][-MAX_MESSAGES:]
        logger.info(f"[RAG/memory] Pruning effectué pour session {session_id}")
    
    logger.debug(f"[RAG/memory] Message ajouté à session {session_id} ({len(memory['messages'])} messages)")


def get_context(session_id: str) -> str:
    """
    Retourne le contexte conversationnel formaté.
    
    Args:
        session_id: ID de session
    
    Returns:
        Contexte formaté en string
    """
    messages = get_memory(session_id)
    if not messages:
        return ""
    
    context_parts = []
    for msg in messages[-MAX_MESSAGES:]:  # Derniers MAX_MESSAGES
        role = msg.get("role", "")
        content = msg.get("content", "")
        context_parts.append(f"{role.upper()}: {content}")
    
    return "\n".join(context_parts)


def clear_memory(session_id: str):
    """Vide la mémoire d'une session"""
    if session_id in _memories:
        del _memories[session_id]
        logger.info(f"[RAG/memory] Mémoire vidée pour session {session_id}")


def cleanup_expired():
    """Nettoie les sessions expirées"""
    now = time.time()
    expired = [
        sid for sid, mem in _memories.items()
        if now - mem.get("last_access", 0) > SESSION_TTL
    ]
    
    for sid in expired:
        del _memories[sid]
    
    if expired:
        logger.info(f"[RAG/memory] {len(expired)} sessions expirées nettoyées")

