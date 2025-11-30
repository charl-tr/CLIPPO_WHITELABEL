"""
Memory Module avec Supabase
Gestion de la mémoire conversationnelle avec persistance Supabase
"""
import time
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# Import Supabase
try:
    from shared.db import supabase, SUPABASE_AVAILABLE
except ImportError:
    supabase = None
    SUPABASE_AVAILABLE = False

# Fallback: Stockage en mémoire si Supabase non disponible
_memories: Dict[str, Dict[str, Any]] = {}

# Configuration
MAX_MESSAGES = 20  # Nombre max de messages avant pruning
SESSION_TTL = 3600 * 24  # 24 heures


def get_memory(session_id: str, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Récupère l'historique de conversation pour une session.
    Utilise Supabase si disponible, sinon mémoire.
    
    Args:
        session_id: ID de session
        user_id: ID utilisateur (pour multi-tenant, optionnel)
    
    Returns:
        Liste de messages (user/assistant uniquement)
    """
    if SUPABASE_AVAILABLE and supabase:
        try:
            # Récupérer depuis Supabase
            query = supabase.table("chat_history") \
                .select("*") \
                .eq("session_id", session_id)
            
            # Filtrer par user_id si fourni (multi-tenant)
            if user_id:
                query = query.eq("user_id", user_id)
            else:
                # Mode anonyme : seulement les sessions sans user_id
                query = query.is_("user_id", "null")
            
            response = query.order("created_at", desc=False) \
                .limit(MAX_MESSAGES) \
                .execute()
            
            messages = []
            for row in response.data:
                timestamp = time.time()
                if row.get("created_at"):
                    try:
                        # Normaliser le format de date Supabase (peut avoir des microsecondes variables)
                        date_str = row.get("created_at")
                        # Remplacer Z par +00:00 si présent
                        if date_str.endswith("Z"):
                            date_str = date_str[:-1] + "+00:00"
                        # Normaliser les microsecondes (Supabase peut retourner .98228 au lieu de .982280)
                        if "." in date_str and "+" in date_str:
                            parts = date_str.split(".")
                            if len(parts) == 2:
                                microseconds_part = parts[1].split("+")[0]
                                timezone_part = parts[1].split("+")[1] if "+" in parts[1] else ""
                                # Normaliser à 6 chiffres pour les microsecondes
                                if len(microseconds_part) < 6:
                                    microseconds_part = microseconds_part.ljust(6, "0")
                                elif len(microseconds_part) > 6:
                                    microseconds_part = microseconds_part[:6]
                                date_str = f"{parts[0]}.{microseconds_part}+{timezone_part}" if timezone_part else f"{parts[0]}.{microseconds_part}"
                        dt = datetime.fromisoformat(date_str)
                        timestamp = time.mktime(dt.timetuple())
                    except Exception as e:
                        logger.warning(f"[RAG/memory] Erreur parsing date {row.get('created_at')}: {e}, utilisation timestamp actuel")
                        timestamp = time.time()
                
                messages.append({
                    "role": row.get("role"),
                    "content": row.get("content"),
                    "timestamp": timestamp
                })
            
            logger.debug(f"[RAG/memory] {len(messages)} messages récupérés depuis Supabase pour session {session_id}")
            return messages
            
        except Exception as e:
            logger.warning(f"[RAG/memory] Erreur Supabase, fallback mémoire: {e}")
            # Fallback sur mémoire
            return _get_memory_fallback(session_id)
    else:
        # Fallback sur mémoire
        return _get_memory_fallback(session_id)


def _get_memory_fallback(session_id: str) -> List[Dict[str, Any]]:
    """Fallback: récupération depuis la mémoire"""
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


def add_message(session_id: str, role: str, content: str, user_id: Optional[str] = None):
    """
    Ajoute un message à l'historique.
    Utilise Supabase si disponible, sinon mémoire.
    
    Args:
        session_id: ID de session
        role: "user" ou "assistant"
        content: Contenu du message
        user_id: ID utilisateur (pour multi-tenant, optionnel)
    """
    if SUPABASE_AVAILABLE and supabase:
        try:
            # Insérer dans Supabase
            data = {
                "session_id": session_id,
                "role": role,
                "content": content
            }
            if user_id:
                data["user_id"] = user_id
            
            supabase.table("chat_history").insert(data).execute()
            
            # Nettoyer les anciens messages (garder seulement MAX_MESSAGES)
            _cleanup_old_messages(session_id, user_id)
            
            logger.debug(f"[RAG/memory] Message ajouté à Supabase pour session {session_id} (user_id: {user_id})")
            
        except Exception as e:
            logger.warning(f"[RAG/memory] Erreur Supabase, fallback mémoire: {e}")
            # Fallback sur mémoire
            _add_message_fallback(session_id, role, content)
    else:
        # Fallback sur mémoire
        _add_message_fallback(session_id, role, content)


def _add_message_fallback(session_id: str, role: str, content: str):
    """Fallback: ajout dans la mémoire"""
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
        memory["messages"] = memory["messages"][-MAX_MESSAGES:]
        logger.info(f"[RAG/memory] Pruning effectué pour session {session_id}")
    
    logger.debug(f"[RAG/memory] Message ajouté à mémoire pour session {session_id} ({len(memory['messages'])} messages)")


def _cleanup_old_messages(session_id: str, user_id: Optional[str] = None):
    """Nettoie les anciens messages dans Supabase (garde seulement MAX_MESSAGES)"""
    try:
        # Récupérer tous les messages de la session
        query = supabase.table("chat_history") \
            .select("id") \
            .eq("session_id", session_id)
        
        # Filtrer par user_id si fourni
        if user_id:
            query = query.eq("user_id", user_id)
        else:
            query = query.is_("user_id", "null")
        
        response = query.order("created_at", desc=False) \
            .execute()
        
        if len(response.data) > MAX_MESSAGES:
            # Supprimer les plus anciens
            ids_to_delete = [row["id"] for row in response.data[:-MAX_MESSAGES]]
            for msg_id in ids_to_delete:
                supabase.table("chat_history").delete().eq("id", msg_id).execute()
            
            logger.debug(f"[RAG/memory] {len(ids_to_delete)} anciens messages supprimés pour session {session_id}")
            
    except Exception as e:
        logger.warning(f"[RAG/memory] Erreur nettoyage Supabase: {e}")


def get_context(session_id: str, user_id: Optional[str] = None) -> str:
    """
    Retourne le contexte conversationnel formaté.
    
    Args:
        session_id: ID de session
        user_id: ID utilisateur (pour multi-tenant, optionnel)
    
    Returns:
        Contexte formaté en string
    """
    messages = get_memory(session_id, user_id=user_id)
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
    if SUPABASE_AVAILABLE and supabase:
        try:
            supabase.table("chat_history").delete().eq("session_id", session_id).execute()
            logger.info(f"[RAG/memory] Mémoire vidée dans Supabase pour session {session_id}")
        except Exception as e:
            logger.warning(f"[RAG/memory] Erreur suppression Supabase: {e}")
    
    # Nettoyer aussi la mémoire fallback
    if session_id in _memories:
        del _memories[session_id]
        logger.info(f"[RAG/memory] Mémoire vidée pour session {session_id}")


def cleanup_expired():
    """Nettoie les sessions expirées"""
    if SUPABASE_AVAILABLE and supabase:
        try:
            # Supprimer les messages de plus de SESSION_TTL
            cutoff_time = datetime.now() - timedelta(seconds=SESSION_TTL)
            supabase.table("chat_history") \
                .delete() \
                .lt("created_at", cutoff_time.isoformat()) \
                .execute()
            logger.info(f"[RAG/memory] Sessions expirées nettoyées dans Supabase")
        except Exception as e:
            logger.warning(f"[RAG/memory] Erreur nettoyage Supabase: {e}")
    
    # Nettoyer aussi la mémoire fallback
    now = time.time()
    expired = [
        sid for sid, mem in _memories.items()
        if now - mem.get("last_access", 0) > SESSION_TTL
    ]
    
    for sid in expired:
        del _memories[sid]
    
    if expired:
        logger.info(f"[RAG/memory] {len(expired)} sessions expirées nettoyées en mémoire")

