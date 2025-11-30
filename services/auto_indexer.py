"""
Service d'indexation automatique dans ChromaDB
S'active quand une vidéo a son transcript sauvegardé dans Supabase
"""
import logging
import os
from typing import Optional
from shared.db import supabase, VIDEOS_TABLE_NAME
from services.vector_search import index_transcription

logger = logging.getLogger(__name__)


def index_video_from_supabase(video_id: str) -> bool:
    """
    Indexe une vidéo dans ChromaDB en récupérant le transcript depuis Supabase
    
    Args:
        video_id: ID de la vidéo à indexer
    
    Returns:
        bool: True si succès
    """
    try:
        # Récupérer la vidéo avec son transcript depuis Supabase
        response = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
        
        if not response.data:
            logger.warning(f"⚠️ Vidéo {video_id} non trouvée dans Supabase")
            return False
        
        video_data = response.data
        transcript = video_data.get("transcript")
        
        if not transcript:
            logger.warning(f"⚠️ Pas de transcript pour {video_id}, indexation impossible")
            return False
        
        # Extraire le texte complet depuis le transcript JSON
        segments = transcript.get("segments", [])
        if not segments:
            logger.warning(f"⚠️ Pas de segments dans le transcript pour {video_id}")
            return False
        
        full_text = " ".join([
            word.get("w", "") 
            for segment in segments
            for word in segment.get("words", [])
        ])
        
        if not full_text or len(full_text) < 10:
            logger.warning(f"⚠️ Texte trop court pour {video_id}")
            return False
        
        # Préparer les métadonnées
        metadata = {
            "title": video_data.get("title", ""),
            "url": video_data.get("url", ""),
            "duration": video_data.get("duration", 0),
            "timestamp": video_data.get("added_at", ""),
        }
        
        # Indexer dans ChromaDB avec les segments directement depuis Supabase
        # (plus efficace que de chercher le fichier local)
        success = index_transcription(
            video_id=video_id,
            transcription_text=full_text,
            metadata=metadata,
            segments_data=segments  # Passer les segments directement depuis Supabase
        )
        
        if success:
            logger.info(f"✅ Vidéo {video_id} indexée dans ChromaDB depuis Supabase")
            return True
        else:
            logger.error(f"❌ Échec indexation ChromaDB pour {video_id}")
            return False
            
    except Exception as e:
        logger.error(f"❌ Erreur lors de l'indexation depuis Supabase pour {video_id}: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def index_all_pending_videos() -> dict:
    """
    Indexe toutes les vidéos qui ont un transcript dans Supabase mais pas encore dans ChromaDB
    
    Returns:
        dict: Statistiques de l'indexation
    """
    try:
        # Récupérer toutes les vidéos avec transcript mais pas encore indexées
        # (On vérifie en cherchant les vidéos avec merge_status = COMPLETE et transcript non null)
        response = supabase.table(VIDEOS_TABLE_NAME).select("id, title, transcript").eq("merge_status", "COMPLETE").not_.is_("transcript", "null").execute()
        
        videos = response.data if response.data else []
        
        logger.info(f"📹 {len(videos)} vidéos avec transcript trouvées")
        
        indexed = 0
        errors = 0
        skipped = 0
        
        for video in videos:
            video_id = video.get("id")
            if not video_id:
                skipped += 1
                continue
            
            # Vérifier si déjà indexée (optionnel - on peut forcer la réindexation)
            # Pour l'instant, on réindexe toujours
            
            success = index_video_from_supabase(video_id)
            if success:
                indexed += 1
            else:
                errors += 1
        
        return {
            "total": len(videos),
            "indexed": indexed,
            "errors": errors,
            "skipped": skipped
        }
        
    except Exception as e:
        logger.error(f"❌ Erreur lors de l'indexation en masse: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return {"total": 0, "indexed": 0, "errors": 1, "skipped": 0}

