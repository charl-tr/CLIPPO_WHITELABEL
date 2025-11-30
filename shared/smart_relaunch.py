"""
Fonction de relance intelligente basée sur locks + fichiers + DB
"""
import time
from pathlib import Path
from typing import Tuple, Optional
import logging

from shared.process_lock import ProcessLock
from shared.db import supabase, VIDEOS_TABLE_NAME

logger = logging.getLogger("smart_relaunch")


def should_relaunch_step(video_id: str, step: str) -> Tuple[bool, str]:
    """
    Détermine si un step doit être relancé.
    
    Retourne (should_relaunch: bool, reason: str)
    
    Raisons possibles :
    - "lock_stale" : Lock existe mais est stale (processus mort)
    - "no_lock" : Pas de lock mais statut RUNNING dans DB
    - "no_activity" : Pas d'activité récente dans progress.json
    - "error" : Statut ERROR dans DB
    - "not_running" : Pas en cours, peut être lancé
    """
    try:
        # 1. Vérifier le lock
        lock = ProcessLock(video_id, step)
        
        if lock.is_locked():
            if lock._is_stale():
                return True, "lock_stale"
            else:
                return False, "lock_active"  # Processus actif
        
        # 2. Vérifier progress.json (dernière activité)
        progress_file = Path(f"dataOvirank/tmp/{video_id}/progress.json")
        if progress_file.exists():
            try:
                import json
                with open(progress_file, 'r') as f:
                    progress_data = json.load(f)
                
                # Vérifier le timestamp
                timestamp = progress_data.get("timestamp")
                if timestamp:
                    time_since_update = time.time() - timestamp
                    if time_since_update < 60:  # Activité récente (< 1 min)
                        return False, "recent_activity"
                
                # Vérifier aussi le mtime du fichier
                file_mtime = progress_file.stat().st_mtime
                time_since_file_update = time.time() - file_mtime
                if time_since_file_update < 60:
                    return False, "recent_file_activity"
            except Exception as e:
                logger.debug(f"Error reading progress.json: {e}")
        
        # 3. Pour merge : vérifier si final.json existe déjà
        if step == "merge":
            final_file_tmp = Path(f"dataOvirank/tmp/{video_id}/final.json")
            final_file_final = Path(f"dataOvirank/transcripts/json/final/{video_id}.json")
            
            if final_file_tmp.exists() or final_file_final.exists():
                # Vérifier que le fichier est valide
                final_file = final_file_tmp if final_file_tmp.exists() else final_file_final
                try:
                    import json
                    with open(final_file, 'r') as f:
                        final_data = json.load(f)
                        if final_data.get("segments") and len(final_data.get("segments", [])) > 0:
                            # Fichier valide, merge déjà fait
                            return False, "final_json_exists"
                except:
                    pass
        
        # 4. Vérifier DB (statut déclaré)
        try:
            response = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
            if response.data:
                video = response.data[0]
                
                # Déterminer le statut selon le step
                if step == "download":
                    status = video.get("audio_status", "NEW")
                elif step == "asr":
                    status = video.get("asr_status", "NEW")
                elif step == "diarization":
                    status = video.get("diar_status", "NEW")
                elif step == "merge":
                    status = video.get("merge_status", "NEW")
                else:
                    status = "NEW"
                
                if status == "COMPLETE":
                    return False, "already_complete"
                elif status == "ERROR":
                    return True, "error_status"
                elif status == "RUNNING":
                    # RUNNING dans DB mais pas de lock ni activité récente → bloqué
                    return True, "no_lock_but_running"
        except Exception as e:
            logger.error(f"Error checking DB status: {e}")
        
        # Par défaut, peut être lancé si pas de lock actif
        return True, "not_running"
        
    except Exception as e:
        logger.error(f"Error in should_relaunch_step: {e}")
        # En cas d'erreur, permettre le relancement pour être sûr
        return True, "error_checking"


def get_step_status_summary(video_id: str, step: str) -> dict:
    """
    Retourne un résumé complet du statut d'un step
    """
    try:
        lock = ProcessLock(video_id, step)
        lock_active = lock.is_locked()
        lock_stale = lock._is_stale() if lock_active else False
        
        # Vérifier progress.json
        progress_file = Path(f"dataOvirank/tmp/{video_id}/progress.json")
        progress_data = None
        last_activity = None
        if progress_file.exists():
            try:
                import json
                with open(progress_file, 'r') as f:
                    progress_data = json.load(f)
                last_activity = progress_data.get("timestamp") or progress_file.stat().st_mtime
            except:
                pass
        
        # Vérifier DB
        db_status = None
        db_progress = None
        try:
            response = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
            if response.data:
                video = response.data[0]
                if step == "download":
                    db_status = video.get("audio_status")
                    db_progress = video.get("audio_progress")
                elif step == "asr":
                    db_status = video.get("asr_status")
                    db_progress = video.get("asr_progress")
                elif step == "diarization":
                    db_status = video.get("diar_status")
                    db_progress = video.get("diar_progress")
                elif step == "merge":
                    db_status = video.get("merge_status")
                    db_progress = video.get("merge_progress")
        except:
            pass
        
        should_relaunch, reason = should_relaunch_step(video_id, step)
        
        return {
            "video_id": video_id,
            "step": step,
            "lock_active": lock_active,
            "lock_stale": lock_stale,
            "progress_file_exists": progress_file.exists(),
            "progress_data": progress_data,
            "last_activity": last_activity,
            "time_since_activity": time.time() - last_activity if last_activity else None,
            "db_status": db_status,
            "db_progress": db_progress,
            "should_relaunch": should_relaunch,
            "relaunch_reason": reason
        }
    except Exception as e:
        logger.error(f"Error getting step status summary: {e}")
        return {
            "video_id": video_id,
            "step": step,
            "error": str(e)
        }

