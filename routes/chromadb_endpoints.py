from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Dict, Any
import logging
from services.vector_search import get_collection_stats, delete_transcription, search_transcriptions, list_all_indexed_videos
from services.auto_indexer import index_video_from_supabase, index_all_pending_videos

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/chromadb/stats")
async def get_chromadb_stats():
    """Retourne les statistiques de la collection ChromaDB"""
    try:
        stats = get_collection_stats()
        return stats
    except Exception as e:
        logger.error(f"Erreur récupération stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/chromadb/video/{video_id}")
async def delete_video_from_index(video_id: str):
    """Supprime une vidéo de l'index ChromaDB"""
    try:
        success = delete_transcription(video_id)
        if success:
            return {"message": f"Video {video_id} supprimée de l'index", "success": True}
        else:
            raise HTTPException(status_code=500, detail="Erreur lors de la suppression")
    except Exception as e:
        logger.error(f"Erreur suppression: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/chromadb/index-all")
async def index_all_videos_endpoint(background_tasks: BackgroundTasks):
    """Lance l'indexation de toutes les vidéos en arrière-plan"""
    try:
        from scripts.index_videos_to_chromadb import index_all_videos
        background_tasks.add_task(index_all_videos)
        return {
            "message": "Indexation lancée en arrière-plan",
            "status": "started"
        }
    except Exception as e:
        logger.error(f"Erreur lancement indexation: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/chromadb/search")
async def search_chromadb(q: str, limit: int = 5):
    """Recherche dans ChromaDB (pour tests)"""
    try:
        results = search_transcriptions(query=q, n_results=limit)
        return {
            "query": q,
            "results": results,
            "total": len(results)
        }
    except Exception as e:
        logger.error(f"Erreur recherche: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/chromadb/index/{video_id}")
async def index_video(video_id: str):
    """Réindexe une vidéo spécifique dans ChromaDB (utilise transcript depuis Supabase si disponible)"""
    try:
        # Utiliser le service auto_indexer qui récupère depuis Supabase
        success = index_video_from_supabase(video_id)
        
        if success:
            return {
                "message": f"Vidéo {video_id} indexée avec succès depuis Supabase",
                "success": True,
                "video_id": video_id
            }
        else:
            raise HTTPException(status_code=500, detail=f"Échec de l'indexation pour {video_id}. Vérifiez que le transcript existe dans Supabase.")
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur indexation: {e}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/chromadb/index-pending")
async def index_pending_videos():
    """Indexe toutes les vidéos avec transcript mais pas encore dans ChromaDB"""
    try:
        stats = index_all_pending_videos()
        
        return {
            "message": "Indexation des vidéos en attente terminée",
            "stats": stats
        }
    except Exception as e:
        logger.error(f"Erreur indexation en masse: {e}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/chromadb/videos")
async def list_chromadb_videos():
    """Liste toutes les vidéos indexées dans ChromaDB avec leurs statistiques"""
    try:
        videos = list_all_indexed_videos()
        stats = get_collection_stats()
        
        return {
            "total_videos": len(videos),
            "total_segments": stats.get("total_videos", 0),
            "videos": videos
        }
    except Exception as e:
        logger.error(f"Erreur liste vidéos: {e}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/chromadb/sync")
async def sync_chromadb_supabase(dry_run: bool = False):
    """Synchronise ChromaDB avec Supabase (vérifie et corrige les différences)"""
    try:
        from scripts.sync_chromadb_supabase import sync_chromadb_supabase as sync_func
        import io
        import sys
        
        # Capturer les logs dans une string
        log_capture = io.StringIO()
        handler = logging.StreamHandler(log_capture)
        handler.setLevel(logging.INFO)
        
        # Exécuter la synchronisation
        sync_func(dry_run=dry_run, fix_orphans=True, index_missing=True)
        
        # Récupérer les logs
        logs = log_capture.getvalue()
        
        return {
            "message": "Synchronisation terminée",
            "dry_run": dry_run,
            "logs": logs.split("\n")
        }
    except Exception as e:
        logger.error(f"Erreur synchronisation: {e}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/chromadb/search")
async def search_chromadb(q: str, limit: int = 5, video_ids: str = None):
    """
    Recherche dans ChromaDB (pour tests)
    
    Args:
        q: Requête de recherche
        limit: Nombre maximum de résultats
        video_ids: Liste de video_ids séparés par des virgules pour filtrer la recherche
    """
    try:
        video_ids_list = None
        if video_ids:
            video_ids_list = [vid.strip() for vid in video_ids.split(",") if vid.strip()]
        
        results = search_transcriptions(
            query=q, 
            n_results=limit,
            video_ids=video_ids_list
        )
        return {
            "query": q,
            "video_ids_filter": video_ids_list,
            "results": results,
            "total": len(results)
        }
    except Exception as e:
        logger.error(f"Erreur recherche: {e}")
        raise HTTPException(status_code=500, detail=str(e))

