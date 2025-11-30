"""
Fonction de nettoyage automatique pour corriger les statuts RUNNING bloqués
et prévenir les doublons de jobs
"""
import time
import logging
from pathlib import Path
from typing import List, Tuple, Dict
from shared.process_lock import ProcessLock, cleanup_stale_locks
from shared.smart_relaunch import should_relaunch_step
from shared.db import supabase, VIDEOS_TABLE_NAME

logger = logging.getLogger("auto_cleanup")

# Timeout pour considérer un job comme bloqué
# Pour merge : timeout plus court (2 minutes) car c'est rapide
STALE_TIMEOUT = 300  # 5 minutes par défaut
MERGE_STALE_TIMEOUT = 120  # 2 minutes pour merge


def detect_and_fix_blocked_jobs() -> Dict[str, any]:
    """
    Détecte et corrige automatiquement les jobs bloqués en RUNNING
    
    Retourne un dict avec le nombre de jobs corrigés et les détails
    """
    fixed_jobs = []
    
    try:
        # 1. Nettoyer les locks stale d'abord
        cleanup_stale_locks()
        
        # 2. Récupérer toutes les vidéos avec au moins un statut RUNNING
        try:
            response = supabase.table(VIDEOS_TABLE_NAME).select(
                "id, title, audio_status, asr_status, diar_status, merge_status, "
                "audio_progress, asr_progress, diar_progress, merge_progress, "
                "last_error, updated_at"
            ).execute()
        except Exception as db_error:
            error_str = str(db_error)
            if "556" in error_str or "JSON could not be generated" in error_str:
                logger.debug(f"[CLEANUP] DB temporarily unavailable (non-critical): {error_str}")
            else:
                logger.error(f"[CLEANUP] Error querying DB: {db_error}")
            return {"fixed": 0, "jobs": []}
        
        if not response.data:
            return {"fixed": 0, "jobs": []}
        
        # 3. Vérifier chaque vidéo
        for video in response.data:
            video_id = video["id"]
            video_title = video.get("title", video_id)
            
            # Vérifier chaque step
            steps_to_check = [
                ("download", "audio_status", "audio_progress"),
                ("asr", "asr_status", "asr_progress"),
                ("diarization", "diar_status", "diar_progress"),
                ("merge", "merge_status", "merge_progress")
            ]
            
            for step, status_field, progress_field in steps_to_check:
                status = video.get(status_field, "NEW")
                
                # Seulement traiter les statuts RUNNING
                if status != "RUNNING":
                    continue
                
                # Pour merge : vérifier si final.json existe déjà (merge déjà fait)
                if step == "merge":
                    final_file_tmp = Path(f"dataOvirank/tmp/{video_id}/final.json")
                    final_file_final = Path(f"dataOvirank/transcripts/json/final/{video_id}.json")
                    
                    if final_file_tmp.exists() or final_file_final.exists():
                        final_file = final_file_tmp if final_file_tmp.exists() else final_file_final
                        try:
                            import json
                            with open(final_file, 'r') as f:
                                final_data = json.load(f)
                                if final_data.get("segments") and len(final_data.get("segments", [])) > 0:
                                    # Fichier valide, merge déjà fait → marquer comme COMPLETE
                                    try:
                                        supabase.table(VIDEOS_TABLE_NAME).update({
                                            "merge_status": "COMPLETE",
                                            "merge_progress": 100,
                                            "global_status": "COMPLETE",
                                            "global_progress": 100
                                        }).eq("id", video_id).execute()
                                        
                                        fixed_jobs.append({
                                            "video_id": video_id,
                                            "video_title": video_title,
                                            "step": step,
                                            "old_status": "RUNNING",
                                            "new_status": "COMPLETE",
                                            "reason": "final_json_exists",
                                            "error": None
                                        })
                                        
                                        logger.info(f"[CLEANUP] Fixed merge: {video_id} -> COMPLETE (final.json exists)")
                                        continue  # Passer au suivant
                                    except Exception as e:
                                        logger.error(f"[CLEANUP] Error updating merge status: {e}")
                        except Exception as e:
                            logger.debug(f"[CLEANUP] Error reading final.json: {e}")
                
                # Vérifier si le job doit être relancé (signifie qu'il est bloqué)
                should_relaunch, reason = should_relaunch_step(video_id, step)
                
                if should_relaunch and reason in ["lock_stale", "no_lock_but_running", "no_activity"]:
                    # Job bloqué détecté
                    logger.warning(f"[CLEANUP] Blocked job detected: {video_id}:{step} - reason: {reason}")
                    
                    # Vérifier s'il y a une erreur récente
                    last_error = video.get("last_error")
                    updated_at = video.get("updated_at")
                    
                    # Si une erreur existe ou si le job est bloqué depuis trop longtemps
                    should_mark_error = False
                    if last_error:
                        # Si une erreur existe, marquer comme ERROR
                        should_mark_error = True
                    elif updated_at:
                        try:
                            # Vérifier l'âge de la dernière mise à jour
                            from datetime import datetime
                            if isinstance(updated_at, str):
                                update_time = datetime.fromisoformat(updated_at.replace('Z', '+00:00')).timestamp()
                            else:
                                update_time = updated_at
                            
                            time_since_update = time.time() - update_time
                            # Timeout plus court pour merge
                            timeout = MERGE_STALE_TIMEOUT if step == "merge" else STALE_TIMEOUT
                            if time_since_update > timeout:
                                # Bloqué depuis trop longtemps sans erreur → remettre à NEW pour retry
                                should_mark_error = False
                            else:
                                # Trop récent, ne pas toucher
                                continue
                        except:
                            pass
                    
                    # Déterminer le nouveau statut
                    if should_mark_error:
                        new_status = "ERROR"
                        error_msg = last_error or f"Job blocked/stale detected (reason: {reason})"
                    else:
                        new_status = "NEW"
                        error_msg = None
                    
                    # Mettre à jour la DB
                    try:
                        update_data = {status_field: new_status}
                        if progress_field:
                            update_data[progress_field] = 0
                        if error_msg:
                            update_data["last_error"] = error_msg
                        
                        # Si c'est le dernier step, mettre à jour global_status aussi
                        if step == "merge":
                            update_data["global_status"] = new_status
                        elif new_status == "ERROR":
                            # Si une étape échoue, mettre global_status à ERROR seulement si toutes les étapes précédentes sont complètes
                            # Sinon, garder RUNNING pour permettre le retry
                            pass
                        
                        supabase.table(VIDEOS_TABLE_NAME).update(update_data).eq("id", video_id).execute()
                        
                        # Nettoyer le lock stale si présent
                        lock = ProcessLock(video_id, step)
                        if lock.is_locked():
                            lock.release()
                        
                        fixed_jobs.append({
                            "video_id": video_id,
                            "video_title": video_title,
                            "step": step,
                            "old_status": "RUNNING",
                            "new_status": new_status,
                            "reason": reason,
                            "error": error_msg
                        })
                        
                        logger.info(f"[CLEANUP] Fixed blocked job: {video_id}:{step} -> {new_status}")
                        
                    except Exception as e:
                        logger.error(f"[CLEANUP] Error fixing job {video_id}:{step}: {e}")
        
        return {
            "fixed": len(fixed_jobs),
            "jobs": fixed_jobs
        }
        
    except Exception as e:
        logger.error(f"[CLEANUP] Error in detect_and_fix_blocked_jobs: {e}")
        return {"fixed": 0, "jobs": [], "error": str(e)}


def ensure_no_duplicate_jobs(video_id: str, step: str) -> Tuple[bool, str]:
    """
    Vérifie qu'aucun job dupliqué n'est en cours pour ce step
    
    Retourne (is_safe: bool, reason: str)
    """
    try:
        # 1. Vérifier le lock
        lock = ProcessLock(video_id, step)
        
        if lock.is_locked():
            if lock._is_stale():
                # Lock stale, peut être pris
                lock.release()
                return True, "stale_lock_cleaned"
            else:
                # Lock actif, processus en cours
                return False, "lock_active"
        
        # 2. Vérifier le statut dans la DB
        response = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
        if not response.data:
            return True, "video_not_found"
        
        video = response.data[0]
        
        # Déterminer le statut selon le step
        if step == "download":
            db_status = video.get("audio_status", "NEW")
        elif step == "asr":
            db_status = video.get("asr_status", "NEW")
        elif step == "diarization":
            db_status = video.get("diar_status", "NEW")
        elif step == "merge":
            db_status = video.get("merge_status", "NEW")
        else:
            db_status = "NEW"
        
        if db_status == "RUNNING":
            # Statut RUNNING mais pas de lock → bloqué, peut être relancé
            should_relaunch, reason = should_relaunch_step(video_id, step)
            if should_relaunch:
                return True, f"blocked_job_detected_{reason}"
            else:
                return False, "job_running_no_relaunch_needed"
        
        # 3. Vérifier progress.json pour activité récente
        progress_file = Path(f"dataOvirank/tmp/{video_id}/progress.json")
        if progress_file.exists():
            try:
                import json
                with open(progress_file, 'r') as f:
                    progress_data = json.load(f)
                
                timestamp = progress_data.get("timestamp")
                if timestamp:
                    time_since_update = time.time() - timestamp
                    if time_since_update < 60:  # Activité récente
                        return False, "recent_activity_detected"
                
                # Vérifier aussi le mtime
                file_mtime = progress_file.stat().st_mtime
                time_since_file_update = time.time() - file_mtime
                if time_since_file_update < 60:
                    return False, "recent_file_activity"
            except:
                pass
        
        # Tout est OK, peut lancer
        return True, "safe_to_launch"
        
    except Exception as e:
        logger.error(f"[CLEANUP] Error checking duplicate jobs: {e}")
        # En cas d'erreur, permettre le lancement pour éviter les blocages
        return True, f"error_checking_{str(e)}"

