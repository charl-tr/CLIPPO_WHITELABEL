import asyncio
import sys
from pathlib import Path

# Ajouter le chemin racine du projet au sys.path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from fastapi import APIRouter, HTTPException, BackgroundTasks, Response, Request
from pydantic import BaseModel

from services.video_service import process_video_request, fetch_video_metadata, fetch_video_metadata_youtube
from services.file_manager import list_local_files
from shared.db import supabase, DATA_DIR
from shared.process_lock import ProcessLock, is_step_locked, cleanup_stale_locks
from shared.auto_cleanup import detect_and_fix_blocked_jobs, ensure_no_duplicate_jobs
from steps.download import run
from steps.asr_align2 import run as asr_run
# Lazy import pour diar (peut échouer à l'import à cause de problèmes d'environnement)
def _get_diar_run():
    from steps.diar import run_diarization
    return run_diarization
from steps.merge import run as merge_run
import logging



router = APIRouter()

# Configure a logger for the module
logger = logging.getLogger("video_endpoints")
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler()
formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
handler.setFormatter(formatter)
logger.addHandler(handler)

class VideoRequest(BaseModel):
    url: str

@router.post("/{video_id}/jobs")
def launch_job(video_id: str, background_tasks: BackgroundTasks):
    try:
        # Lancer le téléchargement en tâche de fond
        url = f"https://www.youtube.com/watch?v={video_id}"
        tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
        background_tasks.add_task(run, video_id, url, tmp_dir)
        return {"message": f"Download job launched for video {video_id}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/simple")
def get_videos_simple():
    """Endpoint simple qui fonctionne toujours"""
    try:
        from shared.db import VIDEOS_TABLE_NAME
        # Requête simple qui fonctionne
        response = supabase.table(VIDEOS_TABLE_NAME).select(
            "id, title, global_status, global_progress, asr_status, asr_progress, "
            "diar_status, diar_progress, merge_status, merge_progress, "
            "audio_status, audio_progress, thumbnail_url, url, upload_date, added_at, "
            "duration"
        ).execute()
        
        videos = response.data if response.data else []
        # Trier par date de publication
        videos.sort(key=lambda v: (
            v.get("published_at") or v.get("upload_date") or v.get("added_at") or "1970-01-01"
        ), reverse=True)
        return {
            "total_videos": len(videos),
            "videos": videos
        }
    except Exception as e:
        logger.error(f"Error in get_videos_simple: {e}")
        return {
            "total_videos": 0,
            "videos": [],
            "error": str(e),
            "type": "database_error"
        }

@router.get("/status")
def get_all_videos_status():
    """Récupère l'état de toutes les vidéos de la base de données"""
    try:
        from shared.db import VIDEOS_TABLE_NAME
        response = supabase.table(VIDEOS_TABLE_NAME).select("*").execute()
        
        # Trier par date de publication (upload_date) puis par date d'ajout (added_at) en ordre décroissant
        videos = response.data if response.data else []
        videos.sort(key=lambda v: (
            v.get("upload_date") or v.get("added_at") or "1970-01-01"
        ), reverse=True)
        
        return {
            "total_videos": len(videos),
            "videos": videos
        }
    except Exception as e:
        logger.error(f"Error in get_all_videos_status: {e}")
        # Fallback: utiliser une requête plus simple
        try:
            from shared.db import VIDEOS_TABLE_NAME
            simple_response = supabase.table(VIDEOS_TABLE_NAME).select(
                "id, title, global_status, global_progress, asr_status, asr_progress, "
                "diar_status, diar_progress, merge_status, merge_progress, "
                "audio_status, audio_progress, upload_date, added_at"
            ).execute()
            videos = simple_response.data if simple_response.data else []
            videos.sort(key=lambda v: (
                v.get("upload_date") or v.get("added_at") or "1970-01-01"
            ), reverse=True)
            return {
                "total_videos": len(videos),
                "videos": videos
            }
        except Exception as e2:
            logger.error(f"Error in fallback get_all_videos_status: {e2}")
            raise HTTPException(status_code=500, detail=f"Error: {str(e2)}")

@router.get("")
def get_all_videos():
    try:
        from shared.db import VIDEOS_TABLE_NAME
        # Sélectionner toutes les colonnes (ne pas utiliser * avec d'autres colonnes spécifiques)
        videos = supabase.table(VIDEOS_TABLE_NAME).select("*").execute()
        
        # Trier par date de publication (published_at) puis upload_date puis added_at en ordre décroissant
        videos_list = videos.data if videos.data else []
        videos_list.sort(key=lambda v: (
            v.get("published_at") or v.get("upload_date") or v.get("added_at") or "1970-01-01"
        ), reverse=True)
        
        return {
            "total_videos": len(videos_list),
            "videos": videos_list
        }
    except Exception as e:
        # Fallback: essayer avec des colonnes de base seulement
        try:
            from shared.db import VIDEOS_TABLE_NAME
            videos = supabase.table(VIDEOS_TABLE_NAME).select(
                "id, title, url, thumbnail_url, global_status, global_progress, "
                "duration, upload_date, added_at"
            ).execute()
            # Trier en Python car Supabase peut avoir des problèmes avec plusieurs .order()
            videos_list = videos.data if videos.data else []
            videos_list.sort(key=lambda v: (
                v.get("published_at") or v.get("upload_date") or v.get("added_at") or "1970-01-01"
            ), reverse=True)
            return {
                "total_videos": len(videos_list),
                "videos": videos_list
            }
        except Exception as e2:
            logger.error(f"Error fetching videos: {e2}")
            raise HTTPException(status_code=500, detail=f"Error: {str(e2)}")

@router.get("/{video_id}")
def get_video(video_id: str):
    try:
        # Dynamically fetch video using the provided video_id
        from shared.db import VIDEOS_TABLE_NAME
        video = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
        if not video.data:
            raise HTTPException(status_code=404, detail="Vidéo non trouvée.")
        return {"video": video.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur interne : {str(e)}")

@router.post("/{video_id}/refresh")
def refresh_video_metadata(video_id: str):
    """
    Rafraîchit les métadonnées d'une vidéo depuis YouTube
    Vérifie si la vidéo existe toujours et met à jour les champs si nécessaire
    """
    try:
        from services.video_refresh_service import refresh_video_metadata as refresh_service
        
        result = refresh_service(video_id)
        
        if not result.get("success"):
            raise HTTPException(
                status_code=404 if "non trouvée" in result.get("error", "") else 500,
                detail=result.get("error", "Erreur lors du refresh")
            )
        
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur lors du refresh de {video_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Erreur interne : {str(e)}")

@router.get("/{video_id}/files")
def get_local_files(video_id: str):
    try:
        files = list_local_files(video_id)
        return {"files": files}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/steps/download/{video_id}")
def launch_download(video_id: str, background_tasks: BackgroundTasks, force: bool = False):
    try:
        from shared.db import VIDEOS_TABLE_NAME
        
        # Nettoyer les jobs bloqués AVANT toute vérification
        detect_and_fix_blocked_jobs()
        
        # Vérifier qu'aucun job dupliqué n'est en cours
        is_safe, reason = ensure_no_duplicate_jobs(video_id, "download")
        if not is_safe and not force:
            if reason == "lock_active":
                return {
                    "status": "already_running",
                    "message": f"Download already in progress for video {video_id}",
                    "video_id": video_id,
                    "audio_status": "RUNNING"
                }
            elif reason == "recent_activity_detected" or reason == "recent_file_activity":
                return {
                    "status": "already_running",
                    "message": f"Download in progress (recent activity detected)",
                    "video_id": video_id,
                    "audio_status": "RUNNING"
                }
        
        # Nettoyer les locks stale avant de vérifier
        cleanup_stale_locks()
        
        # Vérifier le lock
        lock = ProcessLock(video_id, "download")
        if lock.is_locked() and not force:
            # Vérifier si c'est stale
            if lock._is_stale():
                logger.warning(f"Stale lock detected for download {video_id}, forcing")
                force = True
            else:
                return {
                    "status": "already_running",
                    "message": f"Download already in progress for video {video_id}",
                    "video_id": video_id,
                    "audio_status": "RUNNING"
                }
        
        # Vérifier si la vidéo existe
        response = supabase.table(VIDEOS_TABLE_NAME).select("audio_status, title").eq("id", video_id).single().execute()
        if not response.data:
            raise HTTPException(status_code=404, detail=f"Video {video_id} not found")
        
        current_status = response.data.get("audio_status", "NEW")
        video_title = response.data.get("title", video_id)
        
        # Vérifier si le fichier existe réellement
        tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
        audio_file = tmp_dir / "audio.wav"
        
        if current_status == "COMPLETE" and audio_file.exists():
            return {
                "status": "already_complete",
                "message": f"Download already completed for '{video_title}'",
                "video_id": video_id,
                "audio_status": "COMPLETE"
            }
        
        # Acquérir le lock AVANT de mettre à jour la DB
        if not lock.acquire():
            return {
                "status": "already_running",
                "message": f"Download already in progress for '{video_title}'",
                "video_id": video_id,
                "audio_status": "RUNNING"
            }
        
        try:
            # Mettre à jour immédiatement le statut à RUNNING dans la base de données
            supabase.table(VIDEOS_TABLE_NAME).update({
                "audio_status": "RUNNING",
                "global_status": "RUNNING"
            }).eq("id", video_id).execute()
            logger.info(f"Download status set to RUNNING for video {video_id}")
            
            url = f"https://www.youtube.com/watch?v={video_id}"
            tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
            
            # Lancer la tâche avec le lock (le lock sera libéré dans la fonction run)
            def run_with_lock():
                try:
                    run(video_id, url, tmp_dir)
                finally:
                    lock.release()
            
            background_tasks.add_task(run_with_lock)
            
            return {
                "status": "launched",
                "message": f"Download step launched for '{video_title}'",
                "video_id": video_id,
                "audio_status": "RUNNING"
            }
        except Exception as e:
            # En cas d'erreur, libérer le lock
            lock.release()
            raise
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to launch download step: {e}")
        raise HTTPException(status_code=500, detail=f"Error launching download: {str(e)}")

@router.post("/steps/asr/{video_id}")
def launch_asr(video_id: str, background_tasks: BackgroundTasks, model_name: str = "medium", force: bool = False):
    try:
        # Configurer le logger global
        logger = logging.getLogger("launch_asr")
        logger.info(f"Launching ASR step for video ID: {video_id} with model: {model_name}")

        # Nettoyer les jobs bloqués AVANT toute vérification
        detect_and_fix_blocked_jobs()
        
        # Vérifier qu'aucun job dupliqué n'est en cours
        is_safe, reason = ensure_no_duplicate_jobs(video_id, "asr")
        if not is_safe and not force:
            if reason == "lock_active":
                return {
                    "status": "already_running",
                    "message": f"ASR already in progress for video {video_id}",
                    "video_id": video_id,
                    "asr_status": "RUNNING"
                }
            elif reason == "recent_activity_detected" or reason == "recent_file_activity":
                return {
                    "status": "already_running",
                    "message": f"ASR in progress (recent activity detected)",
                    "video_id": video_id,
                    "asr_status": "RUNNING"
                }

        # Nettoyer les locks stale avant de vérifier
        cleanup_stale_locks()

        # Vérifier le lock
        asr_lock = ProcessLock(video_id, "asr")
        if asr_lock.is_locked() and not force:
            # Vérifier si c'est stale
            if asr_lock._is_stale():
                logger.warning(f"Stale lock detected for ASR {video_id}, forcing")
                force = True
            else:
                return {
                    "status": "already_running",
                    "message": f"ASR already in progress for video {video_id}",
                    "video_id": video_id,
                    "asr_status": "RUNNING"
                }

        # Vérifier si l'ASR est déjà en cours
        from shared.db import VIDEOS_TABLE_NAME
        response = supabase.table(VIDEOS_TABLE_NAME).select("asr_status, asr_progress, title").eq("id", video_id).single().execute()
        if not response.data:
            raise HTTPException(status_code=404, detail=f"Video {video_id} not found")
        
        current_status = response.data.get("asr_status", "NEW")
        current_progress = response.data.get("asr_progress", 0)
        video_title = response.data.get("title", video_id)
        
        # Si RUNNING mais lock stale ou absent → processus bloqué, permettre le relancement
        if current_status == "RUNNING" and not asr_lock.is_locked():
            logger.warning(f"ASR marked RUNNING but no active lock for {video_id}, allowing restart")
            force = True
        
        if current_status == "RUNNING" and not force:
            # Vérifier le lock pour confirmer
            if asr_lock.is_locked() and not asr_lock._is_stale():
                return {
                    "status": "already_running",
                    "message": f"ASR already in progress for '{video_title}' ({current_progress}%)",
                    "video_id": video_id,
                    "asr_status": "RUNNING",
                    "asr_progress": current_progress
                }
        
        if current_status == "COMPLETE":
            return {
                "status": "already_complete",
                "message": f"ASR already completed for '{video_title}'",
                "video_id": video_id,
                "asr_status": "COMPLETE"
            }

        # Vérifier que le fichier audio existe avant de lancer l'ASR
        tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
        audio_path = tmp_dir / "audio.wav"
        
        if not audio_path.exists():
            # Vérifier aussi dans le répertoire parent (cas où tmp_dir est déjà le bon chemin)
            alt_audio_path = Path(f"dataOvirank/tmp/{video_id}/audio.wav")
            if not alt_audio_path.exists():
                logger.error(f"Audio file not found for video {video_id} at {audio_path} or {alt_audio_path}")
                raise HTTPException(
                    status_code=400,
                    detail=f"Audio file not found. Please run download step first. Expected at: {audio_path}"
                )

        # Acquérir le lock AVANT de mettre à jour la DB
        if not asr_lock.acquire():
            return {
                "status": "already_running",
                "message": f"ASR already in progress for '{video_title}'",
                "video_id": video_id,
                "asr_status": "RUNNING"
            }
        
        try:
            # Mettre à jour immédiatement le statut à RUNNING dans la base de données
            supabase.table(VIDEOS_TABLE_NAME).update({
                "asr_status": "RUNNING",
                "asr_progress": 0,
                "global_status": "RUNNING"
            }).eq("id", video_id).execute()
            logger.info(f"ASR status set to RUNNING for video {video_id}")

            # Lancer l'étape ASR en tâche de fond avec le model_name
            def run_asr_with_lock():
                try:
                    asr_run(video_id, str(tmp_dir), model_name=model_name)
                finally:
                    asr_lock.release()
            
            background_tasks.add_task(run_asr_with_lock)
            
            return {
                "status": "launched",
                "message": f"ASR step launched for '{video_title}' with model {model_name}",
                "video_id": video_id,
                "asr_status": "RUNNING",
                "asr_progress": 0,
                "model_name": model_name
            }
        except Exception as e:
            # En cas d'erreur, libérer le lock
            asr_lock.release()
            raise

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to launch ASR step: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/steps/diar/{video_id}")
def launch_diarization(video_id: str, background_tasks: BackgroundTasks, force: bool = False):
    try:
        logger.info(f"Received diarization request for video_id: {video_id}")
        
        # Nettoyer les jobs bloqués AVANT toute vérification
        detect_and_fix_blocked_jobs()
        
        # Vérifier qu'aucun job dupliqué n'est en cours
        is_safe, reason = ensure_no_duplicate_jobs(video_id, "diarization")
        if not is_safe and not force:
            if reason == "lock_active":
                return {
                    "status": "already_running",
                    "message": f"Diarization already in progress for video {video_id}",
                    "video_id": video_id,
                    "diar_status": "RUNNING"
                }
            elif reason == "recent_activity_detected" or reason == "recent_file_activity":
                return {
                    "status": "already_running",
                    "message": f"Diarization in progress (recent activity detected)",
                    "video_id": video_id,
                    "diar_status": "RUNNING"
                }
        
        # Nettoyer les locks stale avant de vérifier
        cleanup_stale_locks()
        
        # Vérifier le lock
        diar_lock = ProcessLock(video_id, "diarization")
        if diar_lock.is_locked() and not force:
            if diar_lock._is_stale():
                logger.warning(f"Stale lock detected for diarization {video_id}, forcing")
                force = True
            else:
                return {
                    "status": "already_running",
                    "message": f"Diarization already in progress for video {video_id}",
                    "video_id": video_id,
                    "diar_status": "RUNNING"
                }
        
        # Vérifier si la diarisation est déjà en cours
        from shared.db import VIDEOS_TABLE_NAME
        response = supabase.table(VIDEOS_TABLE_NAME).select("diar_status, diar_progress, title").eq("id", video_id).single().execute()
        if not response.data:
            raise HTTPException(status_code=404, detail=f"Video {video_id} not found")
        
        current_status = response.data.get("diar_status", "NEW")
        current_progress = response.data.get("diar_progress", 0)
        video_title = response.data.get("title", video_id)
        
        # Si RUNNING mais lock stale ou absent → processus bloqué, permettre le relancement
        if current_status == "RUNNING" and not diar_lock.is_locked():
            logger.warning(f"Diarization marked RUNNING but no active lock for {video_id}, allowing restart")
            force = True
        
        if current_status == "RUNNING" and not force:
            if diar_lock.is_locked() and not diar_lock._is_stale():
                return {
                    "status": "already_running",
                    "message": f"Diarization already in progress for '{video_title}' ({current_progress}%)",
                    "video_id": video_id,
                    "diar_status": "RUNNING",
                    "diar_progress": current_progress
                }
        
        if current_status == "COMPLETE":
            return {
                "status": "already_complete",
                "message": f"Diarization already completed for '{video_title}'",
                "video_id": video_id,
                "diar_status": "COMPLETE"
            }
        
        # Acquérir le lock AVANT de mettre à jour la DB
        if not diar_lock.acquire():
            return {
                "status": "already_running",
                "message": f"Diarization already in progress for '{video_title}'",
                "video_id": video_id,
                "diar_status": "RUNNING"
            }
        
        try:
            # Mettre à jour immédiatement le statut à RUNNING dans la base de données
            supabase.table(VIDEOS_TABLE_NAME).update({
                "diar_status": "RUNNING",
                "diar_progress": 0,
                "global_status": "RUNNING"
            }).eq("id", video_id).execute()
            logger.info(f"Diarization status set to RUNNING for video {video_id}")
        
            # Chemin vers l'audio et le fichier de sortie
            audio_path = f"dataOvirank/tmp/{video_id}/audio.wav"
            output_path = f"dataOvirank/tmp/{video_id}/diar.rttm"

            # Lancer la diarisation en tâche de fond
            def run_diar_with_lock():
                try:
                    diar_run = _get_diar_run()
                    diar_run(video_id, audio_path, output_path)
                finally:
                    diar_lock.release()
            
            background_tasks.add_task(run_diar_with_lock)
            
            logger.info(f"Diarization job launched for video_id: {video_id}")
            
            return {
                "status": "launched",
                "message": f"Diarization job launched for '{video_title}'",
                "video_id": video_id,
                "diar_status": "RUNNING",
                "diar_progress": 0
            }
        except Exception as e:
            # En cas d'erreur, libérer le lock
            diar_lock.release()
            raise

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error launching diarization for video_id {video_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/steps/merge/{video_id}")
def launch_merge(video_id: str, background_tasks: BackgroundTasks, force: bool = False):
    try:
        # Nettoyer les jobs bloqués AVANT toute vérification
        detect_and_fix_blocked_jobs()
        
        # Vérifier qu'aucun job dupliqué n'est en cours
        is_safe, reason = ensure_no_duplicate_jobs(video_id, "merge")
        if not is_safe and not force:
            if reason == "lock_active":
                return {
                    "status": "already_running",
                    "message": f"Merge already in progress for video {video_id}",
                    "video_id": video_id,
                    "merge_status": "RUNNING"
                }
            elif reason == "recent_activity_detected" or reason == "recent_file_activity":
                return {
                    "status": "already_running",
                    "message": f"Merge in progress (recent activity detected)",
                    "video_id": video_id,
                    "merge_status": "RUNNING"
                }
        
        # Nettoyer les locks stale avant de vérifier
        cleanup_stale_locks()
        
        # Vérifier le lock
        merge_lock = ProcessLock(video_id, "merge")
        if merge_lock.is_locked() and not force:
            if merge_lock._is_stale():
                logger.warning(f"Stale lock detected for merge {video_id}, forcing")
                force = True
            else:
                return {
                    "status": "already_running",
                    "message": f"Merge already in progress for video {video_id}",
                    "video_id": video_id,
                    "merge_status": "RUNNING"
                }
        
        # Vérifier si le merge est déjà en cours
        from shared.db import VIDEOS_TABLE_NAME
        response = supabase.table(VIDEOS_TABLE_NAME).select("merge_status, title, transcript").eq("id", video_id).single().execute()
        if not response.data:
            raise HTTPException(status_code=404, detail=f"Video {video_id} not found")
        
        current_status = response.data.get("merge_status", "NEW")
        video_title = response.data.get("title", video_id)
        transcript = response.data.get("transcript")
        
        # Si RUNNING mais lock stale ou absent → processus bloqué, permettre le relancement
        if current_status == "RUNNING" and not merge_lock.is_locked():
            logger.warning(f"Merge marked RUNNING but no active lock for {video_id}, allowing restart")
            force = True
        
        if current_status == "RUNNING" and not force:
            if merge_lock.is_locked() and not merge_lock._is_stale():
                return {
                    "status": "already_running",
                    "message": f"Merge already in progress for '{video_title}'",
                    "video_id": video_id,
                    "merge_status": "RUNNING"
                }
        
        # Vérifier si final.json existe déjà (merge déjà fait)
        tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
        final_file_tmp = tmp_dir / "final.json"
        final_file_final = Path(f"dataOvirank/transcripts/json/final") / f"{video_id}.json"
        
        if final_file_tmp.exists() or final_file_final.exists():
            final_file = final_file_tmp if final_file_tmp.exists() else final_file_final
            try:
                import json
                with open(final_file, 'r') as f:
                    final_data = json.load(f)
                    if final_data.get("segments") and len(final_data.get("segments", [])) > 0:
                        # VÉRIFICATION CRITIQUE : Pour que merge soit vraiment COMPLETE, il faut que le transcript soit dans Supabase
                        if transcript and isinstance(transcript, dict) and transcript.get("segments"):
                            # Transcript présent dans Supabase, vraiment complet
                            if current_status != "COMPLETE":
                                supabase.table(VIDEOS_TABLE_NAME).update({
                                    "merge_status": "COMPLETE",
                                    "merge_progress": 100,
                                    "global_status": "COMPLETE",
                                    "global_progress": 100
                                }).eq("id", video_id).execute()
                                logger.info(f"Merge status updated to COMPLETE for {video_id} (final.json exists + transcript in DB)")
                            
                            return {
                                "status": "already_complete",
                                "message": f"Merge already completed for '{video_title}' (final.json exists + transcript in DB)",
                                "video_id": video_id,
                                "merge_status": "COMPLETE"
                            }
                        else:
                            # final.json existe mais transcript pas dans Supabase → sauvegarder le transcript
                            logger.info(f"final.json trouvé pour {video_id} mais transcript manquant dans DB, sauvegarde...")
                            try:
                                supabase.table(VIDEOS_TABLE_NAME).update({
                                    "transcript": final_data
                                }).eq("id", video_id).execute()
                                # Maintenant marquer comme COMPLETE
                                supabase.table(VIDEOS_TABLE_NAME).update({
                                    "merge_status": "COMPLETE",
                                    "merge_progress": 100,
                                    "global_status": "COMPLETE",
                                    "global_progress": 100
                                }).eq("id", video_id).execute()
                                logger.info(f"Transcript sauvegardé et merge marqué COMPLETE pour {video_id}")
                                return {
                                    "status": "already_complete",
                                    "message": f"Merge completed for '{video_title}' (transcript saved from final.json)",
                                    "video_id": video_id,
                                    "merge_status": "COMPLETE"
                                }
                            except Exception as save_error:
                                logger.error(f"Erreur lors de la sauvegarde du transcript pour {video_id}: {save_error}")
                                # Continuer pour relancer le merge
            except Exception as e:
                logger.warning(f"Error reading final.json for {video_id}: {e}")
        
        # VÉRIFICATION CRITIQUE : Si merge_status = COMPLETE mais pas de transcript, on considère que ce n'est pas vraiment complet
        if current_status == "COMPLETE":
            if not transcript or transcript is None:
                logger.warning(f"⚠️ Merge marqué COMPLETE mais transcript manquant pour {video_id}, relancement nécessaire")
                # Marquer comme NEW pour permettre le relancement
                supabase.table(VIDEOS_TABLE_NAME).update({
                    "merge_status": "NEW",
                    "merge_progress": 0,
                    "last_error": "Transcript manquant - merge à relancer"
                }).eq("id", video_id).execute()
                current_status = "NEW"  # Mettre à jour pour continuer le traitement
            else:
                # Vérifier que le transcript a bien des segments
                if isinstance(transcript, dict) and transcript.get("segments") and len(transcript.get("segments", [])) > 0:
                    return {
                        "status": "already_complete",
                        "message": f"Merge already completed for '{video_title}'",
                        "video_id": video_id,
                        "merge_status": "COMPLETE"
                    }
                else:
                    logger.warning(f"⚠️ Merge marqué COMPLETE mais transcript invalide pour {video_id}, relancement nécessaire")
                    # Marquer comme NEW pour permettre le relancement
                    supabase.table(VIDEOS_TABLE_NAME).update({
                        "merge_status": "NEW",
                        "merge_progress": 0,
                        "last_error": "Transcript invalide - merge à relancer"
                    }).eq("id", video_id).execute()
                    current_status = "NEW"  # Mettre à jour pour continuer le traitement
        
        # Acquérir le lock AVANT de mettre à jour la DB
        if not merge_lock.acquire():
            return {
                "status": "already_running",
                "message": f"Merge already in progress for '{video_title}'",
                "video_id": video_id,
                "merge_status": "RUNNING"
            }
        
        try:
            # Mettre à jour immédiatement le statut à RUNNING dans la base de données
            supabase.table(VIDEOS_TABLE_NAME).update({
                "merge_status": "RUNNING",
                "global_status": "RUNNING"
            }).eq("id", video_id).execute()
            logger.info(f"Merge status set to RUNNING for video {video_id}")
        
            tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
            
            # Lancer le merge en tâche de fond
            def run_merge_with_lock():
                try:
                    merge_run(video_id, str(tmp_dir))
                finally:
                    merge_lock.release()
            
            background_tasks.add_task(run_merge_with_lock)
            
            return {
                "status": "launched",
                "message": f"Merge step launched for '{video_title}'",
                "video_id": video_id,
                "merge_status": "RUNNING"
            }
        except Exception as e:
            # En cas d'erreur, libérer le lock
            merge_lock.release()
            raise
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to launch merge step: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/cleanup-locks")
def cleanup_locks_endpoint():
    """Nettoie tous les locks stale"""
    try:
        cleanup_stale_locks()
        return {"status": "success", "message": "Stale locks cleaned up"}
    except Exception as e:
        logger.error(f"Error cleaning up locks: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/refresh-status")
def refresh_status():
    """
    Compare les fichiers présents sur le disque avec les statuts en DB
    et met à jour les statuts en conséquence.
    
    Utilise maintenant le système de lock pour détecter les processus bloqués.
    
    Logique :
    1. Nettoie les locks stale
    2. Si final.json existe (dans transcripts/json/final/) → tout est COMPLETE
    3. Sinon, vérifier chaque fichier étape par étape
    4. Vérifie les locks pour détecter les processus bloqués
    5. global_status = COMPLETE seulement si merge_status = COMPLETE
    6. global_progress basé uniquement sur ASR (70%) et Diar (30%)
    """
    try:
        print("[DEBUG] Starting refresh-status endpoint")
        
        # Nettoyer les locks stale en premier
        cleanup_stale_locks()
        
        # Récupérer toutes les vidéos avec diar_needed et les statuts actuels (inclure transcript pour vérification)
        from shared.db import VIDEOS_TABLE_NAME
        videos = supabase.table(VIDEOS_TABLE_NAME).select("id, diar_needed, audio_status, asr_status, asr_progress, diar_status, diar_progress, merge_status, transcript").execute()
        print(f"[DEBUG] Retrieved {len(videos.data) if videos.data else 0} videos")
        if not videos.data:
            return {"message": "No videos found in the database."}

        updates = []

        for video in videos.data:
            video_id = video["id"]
            tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
            final_dir = Path(f"dataOvirank/transcripts/json/final")
            final_file_final_dir = final_dir / f"{video_id}.json"
            final_file_tmp_dir = tmp_dir / "final.json"
            
            # Vérifier les deux emplacements possibles pour final.json
            final_file = final_file_final_dir if final_file_final_dir.exists() else (final_file_tmp_dir if final_file_tmp_dir.exists() else None)
            
            # Fichiers temporaires
            audio_file = tmp_dir / "audio.wav"
            raw_file = tmp_dir / "raw.json"
            diar_file = tmp_dir / "diar.rttm"
            progress_file = tmp_dir / "progress.json"

            # Récupérer les statuts actuels depuis la DB
            current_audio_status = video.get("audio_status", "NEW")
            current_asr_status = video.get("asr_status", "NEW")
            current_asr_progress = video.get("asr_progress", 0)
            current_diar_status = video.get("diar_status", "NEW")
            current_diar_progress = video.get("diar_progress", 0)
            current_merge_status = video.get("merge_status", "NEW")

            # Initialiser les statuts
            audio_status, asr_status, diar_status, merge_status = "NEW", "NEW", "NEW", "NEW"
            audio_progress, asr_progress, diar_progress, merge_progress = 0, 0, 0, 0
            global_status = "NEW"  # Initialiser global_status
            global_progress = 0  # Initialiser global_progress

            # RÈGLE 1 : Si final.json existe (dans n'importe quel emplacement) → tout est COMPLETE
            final_file_valid = False
            if final_file and final_file.exists():
                # Vérifier que le fichier est valide (contient des segments)
                try:
                    import json
                    with open(final_file, 'r') as f:
                        final_data = json.load(f)
                        if final_data.get("segments") and len(final_data.get("segments", [])) > 0:
                            # Vérifier aussi que le transcript est dans Supabase avant de marquer COMPLETE
                            video_transcript = video.get("transcript")
                            has_valid_transcript = video_transcript and isinstance(video_transcript, dict) and video_transcript.get("segments") and len(video_transcript.get("segments", [])) > 0
                            
                            if has_valid_transcript:
                                # Transcript présent dans Supabase, vraiment complet
                                audio_status = "COMPLETE"
                                audio_progress = 100
                                asr_status = "COMPLETE"
                                asr_progress = 100
                                diar_status = "SKIPPED" if not video.get("diar_needed", False) else "COMPLETE"
                                diar_progress = 100 if diar_status == "COMPLETE" else 0
                                merge_status = "COMPLETE"
                                merge_progress = 100
                                global_status = "COMPLETE"
                                global_progress = 100
                                final_file_valid = True
                                print(f"[DEBUG] ✅ {video_id}: final.json trouvé et valide + transcript en DB, tout mis à COMPLETE")
                            else:
                                # final.json existe mais transcript pas dans DB → sauvegarder le transcript
                                print(f"[DEBUG] ⚠️ {video_id}: final.json trouvé mais transcript manquant en DB, sauvegarde...")
                                try:
                                    from shared.db import VIDEOS_TABLE_NAME
                                    supabase.table(VIDEOS_TABLE_NAME).update({
                                        "transcript": final_data
                                    }).eq("id", video_id).execute()
                                    audio_status = "COMPLETE"
                                    audio_progress = 100
                                    asr_status = "COMPLETE"
                                    asr_progress = 100
                                    diar_status = "SKIPPED" if not video.get("diar_needed", False) else "COMPLETE"
                                    diar_progress = 100 if diar_status == "COMPLETE" else 0
                                    merge_status = "COMPLETE"
                                    merge_progress = 100
                                    global_status = "COMPLETE"
                                    global_progress = 100
                                    final_file_valid = True
                                    print(f"[DEBUG] ✅ {video_id}: Transcript sauvegardé et merge marqué COMPLETE")
                                except Exception as save_error:
                                    print(f"[DEBUG] ❌ Erreur sauvegarde transcript pour {video_id}: {save_error}")
                                    final_file_valid = False
                        else:
                            # Fichier existe mais invalide, traiter comme si n'existait pas
                            print(f"[DEBUG] ⚠️ {video_id}: final.json existe mais invalide (pas de segments)")
                            final_file = None
                except Exception as e:
                    print(f"[DEBUG] Error reading final.json for {video_id}: {e}, treating as if it doesn't exist")
                    final_file = None
            
            # Si final.json n'existe pas ou est invalide, continuer avec la vérification étape par étape
            if not final_file_valid and (not final_file or not final_file.exists()):
                # RÈGLE 2 : Vérifier chaque étape fichier par fichier
                # Réinitialiser les statuts pour la vérification étape par étape
                audio_status, asr_status, diar_status, merge_status = "NEW", "NEW", "NEW", "NEW"
                asr_progress, diar_progress, merge_progress = 0, 0, 0
                
                # Download (audio.wav)
                # RÈGLE : Si déjà COMPLETE dans DB, NE JAMAIS le remettre à NEW
                if current_audio_status == "COMPLETE":
                    # Déjà COMPLETE, vérifier que le fichier existe toujours
                    if audio_file.exists():
                        audio_status = "COMPLETE"
                        audio_progress = 100
                    else:
                        # COMPLETE dans DB mais fichier manquant → garder COMPLETE quand même
                        audio_status = "COMPLETE"
                        audio_progress = 100
                        print(f"[DEBUG] Audio COMPLETE pour {video_id} mais audio.wav manquant (peut être archivé)")
                elif audio_file.exists():
                    # Fichier existe mais pas encore COMPLETE dans DB → mettre à COMPLETE
                    audio_status = "COMPLETE"
                    audio_progress = 100
                    print(f"[DEBUG] ✅ audio.wav exists for {video_id}, correcting audio_status from {current_audio_status} to COMPLETE")
                elif current_audio_status == "RUNNING":
                    # Vérifier le lock pour savoir si le processus est vraiment actif
                    download_lock = ProcessLock(video_id, "download")
                    if download_lock.is_locked():
                        # Lock existe, vérifier s'il est stale
                        if download_lock._is_stale():
                            print(f"[DEBUG] Download bloqué pour {video_id} (lock stale), remise à NEW")
                            audio_status = "NEW"
                            # Nettoyer le lock stale
                            download_lock.release()
                        else:
                            # Lock actif, processus vraiment en cours
                            audio_status = "RUNNING"
                    else:
                        # RUNNING dans DB mais pas de lock → processus bloqué
                        print(f"[DEBUG] Download bloqué pour {video_id} (RUNNING mais pas de lock), remise à NEW")
                        audio_status = "NEW"
                else:
                    audio_status = "NEW"

                # ASR (raw.json)
                # RÈGLE NON NÉGOCIABLE : Si raw.json existe → ASR = COMPLETE (peu importe l'état actuel)
                if raw_file.exists():
                    # Fichier existe → ASR est COMPLETE, point final
                    asr_status = "COMPLETE"
                    asr_progress = 100
                    print(f"[DEBUG] ✅ {video_id}: raw.json existe → ASR mis à COMPLETE (état précédent: {current_asr_status})")
                elif current_asr_status == "COMPLETE":
                    # COMPLETE dans DB mais fichier manquant → garder COMPLETE quand même
                    # (le fichier peut avoir été déplacé ou archivé)
                    asr_status = "COMPLETE"
                    asr_progress = 100
                    print(f"[DEBUG] ASR COMPLETE pour {video_id} mais raw.json manquant (peut être archivé)")
                else:
                    # Pas de fichier, vérifier progress.json pour ASR en cours
                    asr_running_detected = False
                    if progress_file.exists():
                        try:
                            import json
                            import time
                            with open(progress_file, 'r') as f:
                                progress_data = json.load(f)
                                phase = progress_data.get("phase", "")
                                progress_value = progress_data.get("asr_progress") or progress_data.get("progress", 0)
                                
                                # Vérifier si le progress.json est récent (moins de 5 minutes)
                                file_mtime = progress_file.stat().st_mtime
                                time_since_update = time.time() - file_mtime
                                
                                if phase in ["transcription", "duration_extraction"] or (progress_value > 0 and progress_value < 100):
                                    # Si le fichier a été modifié récemment (< 5 min), c'est vraiment en cours
                                    if time_since_update < 300:  # 5 minutes
                                        asr_status = "RUNNING"
                                        asr_progress = int(progress_value)
                                        asr_running_detected = True
                        except Exception as e:
                            print(f"[DEBUG] Error reading progress.json for {video_id}: {e}")
                            pass
                    
                    # Si RUNNING dans DB mais pas de fichier et pas de progress actif → vérifier le lock
                    if current_asr_status == "RUNNING" and not asr_running_detected and not raw_file.exists():
                        asr_lock = ProcessLock(video_id, "asr")
                        if asr_lock.is_locked():
                            if asr_lock._is_stale():
                                print(f"[DEBUG] ASR bloqué pour {video_id} (lock stale), remise à NEW")
                                asr_status = "NEW"
                                asr_progress = 0
                                asr_lock.release()
                            else:
                                # Lock actif, garder RUNNING
                                asr_status = "RUNNING"
                        else:
                            # RUNNING mais pas de lock → bloqué
                            print(f"[DEBUG] ASR bloqué pour {video_id} (RUNNING mais pas de lock), remise à NEW")
                            asr_status = "NEW"
                            asr_progress = 0
                    elif asr_status == "NEW" and current_asr_status == "RUNNING" and asr_running_detected:
                        # Si progress.json indique RUNNING, utiliser les valeurs du fichier
                        asr_status = "RUNNING"
                        asr_progress = max(asr_progress, current_asr_progress)
                    elif current_asr_status not in ["RUNNING", "COMPLETE"]:
                        # Si pas RUNNING ni COMPLETE, rester à NEW
                        asr_status = "NEW"
                        asr_progress = 0

                # Diarization (diar.rttm)
                diar_needed_raw = video.get("diar_needed", False)
                diar_needed = diar_needed_raw if isinstance(diar_needed_raw, bool) else str(diar_needed_raw).strip().lower() in ("1", "true", "t", "yes", "y")
                    
                if not diar_needed:
                    diar_status = "SKIPPED"
                    diar_progress = 0
                # RÈGLE : Si déjà COMPLETE dans DB, NE JAMAIS le remettre à NEW
                elif current_diar_status == "COMPLETE":
                    # Déjà COMPLETE, vérifier que le fichier existe toujours
                    if diar_file.exists():
                        diar_status = "COMPLETE"
                        diar_progress = 100
                    else:
                        # COMPLETE dans DB mais fichier manquant → garder COMPLETE quand même
                        diar_status = "COMPLETE"
                        diar_progress = 100
                        print(f"[DEBUG] Diarization COMPLETE pour {video_id} mais diar.rttm manquant (peut être archivé)")
                elif diar_file.exists():
                    # Fichier existe mais pas encore COMPLETE dans DB → mettre à COMPLETE
                    diar_status = "COMPLETE"
                    diar_progress = 100
                else:
                    # Vérifier progress.json pour diar en cours
                    diar_running_detected = False
                    if progress_file.exists():
                        try:
                            import json
                            import time
                            with open(progress_file, 'r') as f:
                                progress_data = json.load(f)
                                diar_prog = progress_data.get("diar_progress", 0)
                                
                                # Vérifier si le progress.json est récent
                                file_mtime = progress_file.stat().st_mtime
                                time_since_update = time.time() - file_mtime
                                
                                if diar_prog > 0 and diar_prog < 100:
                                    # Si le fichier a été modifié récemment (< 5 min), c'est vraiment en cours
                                    if time_since_update < 300:  # 5 minutes
                                        diar_status = "RUNNING"
                                        diar_progress = int(diar_prog)
                                        diar_running_detected = True
                        except:
                            pass
                        
                        # Si RUNNING dans DB mais pas de fichier et pas de progress actif → vérifier le lock
                        if current_diar_status == "RUNNING" and not diar_running_detected and not diar_file.exists():
                            diar_lock = ProcessLock(video_id, "diarization")
                            if diar_lock.is_locked():
                                if diar_lock._is_stale():
                                    print(f"[DEBUG] Diarization bloquée pour {video_id} (lock stale), remise à NEW")
                                    diar_status = "NEW"
                                    diar_progress = 0
                                    diar_lock.release()
                                else:
                                    # Lock actif, garder RUNNING
                                    diar_status = "RUNNING"
                            else:
                                # RUNNING mais pas de lock → bloqué
                                print(f"[DEBUG] Diarization bloquée pour {video_id} (RUNNING mais pas de lock), remise à NEW")
                                diar_status = "NEW"
                                diar_progress = 0
                        elif diar_status == "NEW" and current_diar_status == "RUNNING" and diar_running_detected:
                            diar_status = "RUNNING"
                            diar_progress = max(diar_progress, current_diar_progress)
                        elif current_diar_status not in ["RUNNING", "COMPLETE", "SKIPPED"]:
                            # Si pas RUNNING ni COMPLETE ni SKIPPED, rester à NEW
                            diar_status = "NEW"
                            diar_progress = 0
                    else:
                        # Pas de progress.json et pas de fichier
                        if current_diar_status not in ["RUNNING", "COMPLETE"]:
                            diar_status = "NEW"
                            diar_progress = 0

                # Merge : vérifier si final.json existe (dans tmp_dir ou final_dir)
                if final_file_tmp_dir.exists():
                    # Vérifier que le fichier est valide
                    try:
                        import json
                        with open(final_file_tmp_dir, 'r') as f:
                            final_data = json.load(f)
                            if final_data.get("segments") and len(final_data.get("segments", [])) > 0:
                                # Fichier valide, mais vérifier aussi que le transcript est dans Supabase
                                video_transcript = video.get("transcript")
                                has_valid_transcript = video_transcript and isinstance(video_transcript, dict) and video_transcript.get("segments") and len(video_transcript.get("segments", [])) > 0
                                
                                if has_valid_transcript:
                                    merge_status = "COMPLETE"
                                    merge_progress = 100
                                else:
                                    # final.json existe mais transcript pas dans DB → sauvegarder le transcript
                                    print(f"[DEBUG] ⚠️ {video_id}: final.json trouvé dans tmp_dir mais transcript manquant en DB, sauvegarde...")
                                    try:
                                        from shared.db import VIDEOS_TABLE_NAME
                                        supabase.table(VIDEOS_TABLE_NAME).update({
                                            "transcript": final_data
                                        }).eq("id", video_id).execute()
                                        merge_status = "COMPLETE"
                                        merge_progress = 100
                                        print(f"[DEBUG] ✅ {video_id}: Transcript sauvegardé depuis tmp_dir et merge marqué COMPLETE")
                                    except Exception as save_error:
                                        print(f"[DEBUG] ❌ Erreur sauvegarde transcript pour {video_id}: {save_error}")
                                        merge_status = "NEW"
                                        merge_progress = 0
                            else:
                                # Fichier invalide, traiter comme si n'existait pas
                                merge_status = "NEW"
                    except Exception as e:
                        print(f"[DEBUG] Error reading final.json in tmp_dir for {video_id}: {e}")
                        merge_status = "NEW"
                elif current_merge_status == "RUNNING":
                    # Vérifier le lock pour savoir si le processus est vraiment actif
                    merge_lock = ProcessLock(video_id, "merge")
                    if merge_lock.is_locked():
                        # Lock existe, vérifier s'il est stale
                        if merge_lock._is_stale():
                            print(f"[DEBUG] Merge bloqué pour {video_id} (lock stale), remise à NEW")
                            merge_status = "NEW"
                            merge_lock.release()
                        else:
                            # Lock actif, processus vraiment en cours
                            merge_status = "RUNNING"
                    else:
                        # RUNNING dans DB mais pas de lock → processus bloqué
                        print(f"[DEBUG] Merge bloqué pour {video_id} (RUNNING mais pas de lock), remise à NEW")
                        merge_status = "NEW"
                elif current_merge_status == "COMPLETE":
                    # VÉRIFICATION CRITIQUE : Pour que merge soit vraiment COMPLETE, il faut que le transcript soit dans Supabase
                    video_transcript = video.get("transcript")
                    has_valid_transcript = video_transcript and isinstance(video_transcript, dict) and video_transcript.get("segments") and len(video_transcript.get("segments", [])) > 0
                    
                    if has_valid_transcript:
                        # Transcript présent dans Supabase, vraiment complet
                        if final_file_tmp_dir.exists() or final_file_final_dir.exists():
                            merge_status = "COMPLETE"
                            merge_progress = 100
                        else:
                            # COMPLETE dans DB mais fichier manquant → garder COMPLETE quand même
                            # (le fichier peut avoir été déplacé ou archivé, mais le traitement est fait)
                            merge_status = "COMPLETE"
                            merge_progress = 100
                            print(f"[DEBUG] Merge COMPLETE pour {video_id} mais final.json manquant (peut être archivé)")
                    else:
                        # COMPLETE dans DB mais transcript manquant → marquer comme NEW pour permettre le relancement
                        print(f"[DEBUG] ⚠️ Merge marqué COMPLETE mais transcript manquant pour {video_id}, remise à NEW")
                        merge_status = "NEW"
                        merge_progress = 0
                else:
                    merge_status = "NEW"

                # Calculer global_progress (seulement ASR 70% + Diar 30%)
                total_progress = 0
                total_weight = 0
                
                # ASR = 70%
                if asr_status == "COMPLETE":
                    total_progress += 70
                    total_weight += 70
                elif asr_status == "RUNNING":
                    total_progress += (asr_progress * 70) / 100
                    total_weight += 70
                else:
                    total_weight += 70
                
                # Diar = 30% (seulement si pas SKIPPED)
                if diar_status != "SKIPPED":
                    if diar_status == "COMPLETE":
                        total_progress += 30
                        total_weight += 30
                    elif diar_status == "RUNNING":
                        total_progress += (diar_progress * 30) / 100
                        total_weight += 30
                    else:
                        total_weight += 30
                
                # Calculer le pourcentage
                if total_weight > 0:
                    global_progress = int(total_progress * 100 / total_weight)
                else:
                    global_progress = 0
                
                # Calculer global_status
                # COMPLETE seulement si merge_status = COMPLETE (donc final.json existe)
                # Sinon, RUNNING si une étape est en cours
                # IMPORTANT : global_progress ne peut être à 100% QUE si merge_status = COMPLETE
                if merge_status == "COMPLETE":
                    global_status = "COMPLETE"
                    global_progress = 100  # Seulement ici on met à 100%
                elif audio_status == "RUNNING" or asr_status == "RUNNING" or (diar_needed and diar_status == "RUNNING") or merge_status == "RUNNING":
                    global_status = "RUNNING"
                    # global_progress reste basé sur ASR + Diar (max 100% si les deux sont COMPLETE, mais merge pas fait)
                    # Si merge n'est pas COMPLETE, on limite à 99% maximum
                    if global_progress >= 100 and merge_status != "COMPLETE":
                        global_progress = 99
                elif audio_status == "COMPLETE" and asr_status == "COMPLETE" and (diar_status in ["COMPLETE", "SKIPPED"] or not diar_needed):
                    # Tous les steps nécessaires sont COMPLETE, mais merge pas encore fait
                    # On garde RUNNING pour permettre le lancement du merge
                    global_status = "RUNNING"
                    # global_progress reste basé sur ASR + Diar, mais limité à 99% si merge pas fait
                    if global_progress >= 100:
                        global_progress = 99
                else:
                    # Sinon, NEW
                    global_status = "NEW"

            # Préparer les mises à jour
            updates.append({
                "id": video_id,
                "audio_status": audio_status,
                "audio_progress": audio_progress,
                "asr_status": asr_status,
                "asr_progress": asr_progress,
                "diar_status": diar_status,
                "diar_progress": diar_progress,
                "merge_status": merge_status,
                "merge_progress": merge_progress if merge_status == "COMPLETE" else 0,
                "global_status": global_status,
                "global_progress": global_progress
            })

        print(f"[DEBUG] Updates to apply: {len(updates)} updates")
        # Afficher les updates pour Mq8G8WJd5Ak
        for update in updates:
            if update.get("id") == "Mq8G8WJd5Ak":
                print(f"[DEBUG] Update for Mq8G8WJd5Ak: asr_status={update.get('asr_status')}, asr_progress={update.get('asr_progress')}")

        # Mettre à jour les statuts dans la base de données
        for update in updates:
            try:
                from shared.db import VIDEOS_TABLE_NAME
                result = supabase.table(VIDEOS_TABLE_NAME).update(update).eq("id", update["id"]).execute()
                if update.get("id") == "Mq8G8WJd5Ak":
                    print(f"[DEBUG] Update result for Mq8G8WJd5Ak: {result.data if hasattr(result, 'data') else 'no data'}")
            except Exception as e:
                print(f"[ERROR] Failed to update {update.get('id')}: {e}")

        # Check for folders in tmp/ that do not correspond to any video in the database
        tmp_dir = Path(f"dataOvirank/tmp/")
        existing_video_ids = {video["id"] for video in videos.data}

        for folder in tmp_dir.iterdir():
            if folder.is_dir() and folder.name not in existing_video_ids:
                # Delete the folder if it does not correspond to any video in the database
                for item in folder.iterdir():
                    if item.is_file():
                        item.unlink()
                    elif item.is_dir():
                        item.rmdir()
                folder.rmdir()

        # Add missing folders for videos in the database
        for video_id in existing_video_ids:
            folder = tmp_dir / video_id
            if not folder.exists():
                folder.mkdir(parents=True, exist_ok=True)

        print("[DEBUG] Refresh-status completed successfully")
        return {"message": f"Refreshed status for {len(updates)} videos."}

    except Exception as e:
        print(f"[ERROR] Exception in refresh-status: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error refreshing status: {str(e)}")

@router.post("/reset-step/{video_id}")
def reset_step(video_id: str, step: str):
    """
    Force le reset d'une étape bloquée (remet à NEW)
    
    Args:
        video_id: ID de la vidéo
        step: 'audio', 'asr', 'diar', ou 'merge'
    """
    try:
        from shared.db import VIDEOS_TABLE_NAME
        
        # Vérifier que la vidéo existe
        response = supabase.table(VIDEOS_TABLE_NAME).select("id").eq("id", video_id).single().execute()
        if not response.data:
            raise HTTPException(status_code=404, detail=f"Video {video_id} not found")
        
        # Mapper le step au nom de colonne
        step_map = {
            "audio": "audio_status",
            "asr": "asr_status",
            "diar": "diar_status",
            "merge": "merge_status"
        }
        
        if step not in step_map:
            raise HTTPException(status_code=400, detail=f"Step invalide. Utilisez: audio, asr, diar, ou merge")
        
        status_column = step_map[step]
        
        # Réinitialiser le statut à NEW
        update_data = {status_column: "NEW"}
        
        # Réinitialiser aussi les progressions si nécessaire
        if step == "asr":
            update_data["asr_progress"] = 0
        elif step == "diar":
            update_data["diar_progress"] = 0
        
        supabase.table(VIDEOS_TABLE_NAME).update(update_data).eq("id", video_id).execute()
        
        logger.info(f"Step {step} réinitialisé pour {video_id}")
        
        return {
            "message": f"Step {step} réinitialisé pour {video_id}",
            "video_id": video_id,
            "step": step,
            "new_status": "NEW"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur reset step: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.options("/refresh-status")
def options_refresh_status(response: Response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "*"
    return response

@router.delete("/{video_id}")
def delete_video(video_id: str, response: Response):
    """
    Supprime une vidéo de la base de données et tous ses fichiers associés.
    """
    try:
        from shared.db import VIDEOS_TABLE_NAME
        import shutil
        
        # Headers CORS
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "*"
        
        # Vérifier que la vidéo existe
        video_response = supabase.table(VIDEOS_TABLE_NAME).select("id, title").eq("id", video_id).single().execute()
        if not video_response.data:
            raise HTTPException(status_code=404, detail=f"Video {video_id} not found")
        
        video_title = video_response.data.get("title", video_id)
        
        # Arrêter d'abord tous les traitements en cours
        try:
            from shared.cancellation import set_cancelled
            video_status = supabase.table(VIDEOS_TABLE_NAME).select("audio_status, asr_status, diar_status, merge_status").eq("id", video_id).single().execute()
            if video_status.data:
                if video_status.data.get("audio_status") == "RUNNING":
                    set_cancelled(video_id, "download")
                if video_status.data.get("asr_status") == "RUNNING":
                    set_cancelled(video_id, "asr")
                if video_status.data.get("diar_status") == "RUNNING":
                    set_cancelled(video_id, "diarization")
                if video_status.data.get("merge_status") == "RUNNING":
                    set_cancelled(video_id, "merge")
        except Exception as e:
            logger.warning(f"Failed to cancel running tasks for {video_id}: {e}")
        
        files_deleted = []
        
        # Supprimer les fichiers locaux
        tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
        final_file = Path(f"dataOvirank/transcripts/json/final/{video_id}.json")
        
        # Supprimer le dossier tmp
        if tmp_dir.exists():
            try:
                shutil.rmtree(tmp_dir)
                files_deleted.append(f"tmp/{video_id}/")
                logger.info(f"Deleted tmp directory for {video_id}")
            except Exception as e:
                logger.warning(f"Failed to delete tmp directory for {video_id}: {e}")
        
        # Supprimer le fichier final
        if final_file.exists():
            try:
                final_file.unlink()
                files_deleted.append(f"final/{video_id}.json")
                logger.info(f"Deleted final file for {video_id}")
            except Exception as e:
                logger.warning(f"Failed to delete final file for {video_id}: {e}")
        
        # Supprimer de ChromaDB si disponible
        try:
            from services.vector_search import delete_transcription
            delete_transcription(video_id)
            files_deleted.append("ChromaDB index")
            logger.info(f"Deleted ChromaDB index for {video_id}")
        except Exception as e:
            logger.warning(f"Failed to delete from ChromaDB for {video_id}: {e}")
        
        # Supprimer de la base de données
        supabase.table(VIDEOS_TABLE_NAME).delete().eq("id", video_id).execute()
        logger.info(f"Deleted video {video_id} from database")
        
        return {
            "message": f"Video '{video_title}' deleted successfully",
            "video_id": video_id,
            "files_deleted": files_deleted
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete video {video_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error deleting video: {str(e)}")

@router.options("/{video_id}")
def options_delete_video(video_id: str, response: Response):
    """Options pour DELETE"""
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "*"
    return response

@router.post("/{video_id}/stop")
def stop_video_processing(video_id: str):
    """
    Arrête tous les traitements en cours pour une vidéo.
    Met les flags de cancellation et met à jour immédiatement les statuts dans la DB.
    """
    try:
        from shared.db import VIDEOS_TABLE_NAME
        from shared.cancellation import set_cancelled, clear_all_cancellations
        
        # Vérifier que la vidéo existe
        response = supabase.table(VIDEOS_TABLE_NAME).select("id, title, audio_status, asr_status, diar_status, merge_status").eq("id", video_id).single().execute()
        if not response.data:
            raise HTTPException(status_code=404, detail=f"Video {video_id} not found")
        
        video = response.data
        video_title = video.get("title", video_id)
        
        # Vérifier s'il y a des étapes en cours
        running_steps = []
        if video.get("audio_status") == "RUNNING":
            running_steps.append("download")
            set_cancelled(video_id, "download")
        if video.get("asr_status") == "RUNNING":
            running_steps.append("asr")
            set_cancelled(video_id, "asr")
        if video.get("diar_status") == "RUNNING":
            running_steps.append("diarization")
            set_cancelled(video_id, "diarization")
        if video.get("merge_status") == "RUNNING":
            running_steps.append("merge")
            set_cancelled(video_id, "merge")
        
        if not running_steps:
            return {
                "message": f"No running steps to stop for '{video_title}'",
                "video_id": video_id,
                "status": "no_action"
            }
        
        # Mettre tous les statuts RUNNING à NEW IMMÉDIATEMENT dans la DB
        updates = {}
        if video.get("audio_status") == "RUNNING":
            updates["audio_status"] = "NEW"
        if video.get("asr_status") == "RUNNING":
            updates["asr_status"] = "NEW"
            updates["asr_progress"] = 0
        if video.get("diar_status") == "RUNNING":
            updates["diar_status"] = "NEW"
            updates["diar_progress"] = 0
        if video.get("merge_status") == "RUNNING":
            updates["merge_status"] = "NEW"
        
        # Mettre global_status à NEW si toutes les étapes sont arrêtées
        if updates:
            updates["global_status"] = "NEW"
            updates["global_progress"] = 0
        
        # Mettre à jour la base de données IMMÉDIATEMENT
        supabase.table(VIDEOS_TABLE_NAME).update(updates).eq("id", video_id).execute()
        
        logger.info(f"Stopped processing for {video_id}: {running_steps}")
        
        return {
            "message": f"Stopped processing for '{video_title}'. Steps reset: {', '.join(running_steps)}",
            "video_id": video_id,
            "stopped_steps": running_steps,
            "status": "stopped"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to stop video processing for {video_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error stopping video processing: {str(e)}")

@router.get("/steps/status/{video_id}")
def get_step_status(video_id: str):
    try:
        # Fetch the video status from the database
        from shared.db import VIDEOS_TABLE_NAME
        video = supabase.table(VIDEOS_TABLE_NAME).select("status", "asr_status", "progress", "asr_progress", "last_error").eq("id", video_id).single().execute()
        if not video.data:
            raise HTTPException(status_code=404, detail="Video not found.")

        return {"status": video.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching status: {str(e)}")

@router.post("")
def create_video(req: VideoRequest):
    try:
        video_data = fetch_video_metadata(req.url)
        process_video_request(req.url, supabase, logger)
        return {"message": "Video added", "video": video_data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/process/")
async def process_video(request: Request):
    try:
        body = await request.json()
        video_url = body.get("url")

        if not video_url:
            logger.error("URL de la vidéo manquante.")
            raise HTTPException(status_code=400, detail="URL de la vidéo manquante.")

        logger.info(f"Processing video URL: {video_url}")

        # Fetch video metadata
        video_info = fetch_video_metadata_youtube(video_url)
        if not video_info or not video_info.get("title"):
            logger.error("Impossible de récupérer les métadonnées de la vidéo.")
            raise HTTPException(status_code=500, detail="Impossible de récupérer les métadonnées de la vidéo.")

        logger.debug(f"Video metadata fetched: {video_info}")

        # Process video request
        try:
            process_video_request(video_url, supabase, logger, video_info)  # Pass metadata to the function
        except Exception as e:
            logger.exception("Erreur lors du traitement de la vidéo.")
            raise HTTPException(status_code=500, detail=f"Erreur lors du traitement de la vidéo : {str(e)}")

        logger.info("Vidéo ajoutée avec succès.")
        return {"message": "Vidéo ajoutée avec succès.", "data": video_info}

    except HTTPException as e:
        logger.warning(f"HTTPException: {e.detail}")
        raise e
    except Exception as e:
        logger.exception("Erreur interne.")
        raise HTTPException(status_code=500, detail=f"Erreur interne : {str(e)}")



