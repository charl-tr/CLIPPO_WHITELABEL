"""
Job Manager Centralisé pour le tracking et la gestion des processus vidéo
"""
import time
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging

from shared.process_lock import ProcessLock, cleanup_stale_locks
from shared.db import supabase, VIDEOS_TABLE_NAME

logger = logging.getLogger("job_manager")

# Timeouts
HEARTBEAT_TIMEOUT = 300  # 5 minutes
HEARTBEAT_INTERVAL = 30  # Mise à jour toutes les 30 secondes


@dataclass
class JobStatus:
    """Statut d'un job"""
    video_id: str
    step: str
    status: str  # NEW, QUEUED, RUNNING, COMPLETE, ERROR, BLOCKED
    progress: int
    last_heartbeat: Optional[float]
    lock_active: bool
    pid: Optional[int]
    error: Optional[str]
    retry_count: int = 0


class JobManager:
    """Gestionnaire centralisé des jobs de traitement vidéo"""
    
    def __init__(self):
        self.steps = ["download", "asr", "diarization", "merge"]
    
    def track_job(self, video_id: str, step: str, status: str, progress: int = 0, error: Optional[str] = None):
        """
        Enregistre ou met à jour le statut d'un job
        """
        try:
            lock = ProcessLock(video_id, step)
            
            # Mettre à jour la DB selon le step
            update_data = {}
            if step == "download":
                update_data = {
                    "audio_status": status,
                    "audio_progress": progress
                }
                # Mettre global_status à RUNNING seulement si le step est RUNNING
                if status == "RUNNING":
                    update_data["global_status"] = "RUNNING"
            elif step == "asr":
                update_data = {
                    "asr_status": status,
                    "asr_progress": progress
                }
                # Mettre global_status à RUNNING seulement si le step est RUNNING
                if status == "RUNNING":
                    update_data["global_status"] = "RUNNING"
            elif step == "diarization":
                update_data = {
                    "diar_status": status,
                    "diar_progress": progress
                }
                # Mettre global_status à RUNNING seulement si le step est RUNNING
                if status == "RUNNING":
                    update_data["global_status"] = "RUNNING"
            elif step == "merge":
                update_data = {
                    "merge_status": status
                }
                # Pour merge, global_status suit le statut du merge
                if status in ["COMPLETE", "ERROR"]:
                    update_data["global_status"] = status
            
            if error:
                update_data["last_error"] = error
            
            # Ne mettre à jour que si on a des données à mettre à jour
            if update_data:
                supabase.table(VIDEOS_TABLE_NAME).update(update_data).eq("id", video_id).execute()
            
            logger.info(f"[JOB] Tracked {video_id}:{step} -> {status} ({progress}%)")
            
        except Exception as e:
            logger.error(f"[JOB] Error tracking job {video_id}:{step}: {e}")
    
    def update_heartbeat(self, video_id: str, step: str):
        """
        Met à jour le heartbeat d'un job
        """
        try:
            lock = ProcessLock(video_id, step)
            lock.update_heartbeat()
            
            # Mettre à jour aussi le timestamp dans la DB pour tracking
            supabase.table(VIDEOS_TABLE_NAME).update({
                "updated_at": datetime.utcnow().isoformat()
            }).eq("id", video_id).execute()
            
        except Exception as e:
            logger.error(f"[JOB] Error updating heartbeat {video_id}:{step}: {e}")
    
    def get_job_status(self, video_id: str, step: str) -> JobStatus:
        """
        Récupère le statut complet d'un job
        """
        try:
            # Récupérer depuis la DB
            try:
                response = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
            except Exception as db_error:
                error_str = str(db_error)
                # Erreur 556 = problème temporaire Supabase, ne pas logger comme erreur critique
                if "556" in error_str or "JSON could not be generated" in error_str:
                    logger.debug(f"[JOB] DB temporarily unavailable for {video_id}:{step} (non-critical)")
                elif "PGRST116" in error_str or "No rows" in error_str:
                    # Vidéo non trouvée, ce n'est pas une erreur critique
                    logger.debug(f"[JOB] Video not found: {video_id}:{step}")
                else:
                    logger.warning(f"[JOB] DB error getting job status {video_id}:{step}: {error_str}")
                # Retourner un statut par défaut
                return JobStatus(video_id, step, "NEW", 0, None, False, None, None, 0)
            
            # Gérer différents formats de réponse
            if not response or not hasattr(response, 'data'):
                return JobStatus(video_id, step, "NEW", 0, None, False, None, None, 0)
            
            if not response.data:
                return JobStatus(video_id, step, "NEW", 0, None, False, None, None, 0)
            
            # .single() retourne directement un dict, pas une liste
            video = response.data if isinstance(response.data, dict) else (response.data[0] if isinstance(response.data, list) and len(response.data) > 0 else {})
            
            if not video:
                return JobStatus(video_id, step, "NEW", 0, None, False, None, None, 0)
            
            # Déterminer le statut selon le step
            if step == "download":
                status = video.get("audio_status", "NEW")
                progress = video.get("audio_progress", 0) or 0
            elif step == "asr":
                status = video.get("asr_status", "NEW")
                progress = video.get("asr_progress", 0) or 0
            elif step == "diarization":
                status = video.get("diar_status", "NEW")
                progress = video.get("diar_progress", 0) or 0
            elif step == "merge":
                status = video.get("merge_status", "NEW")
                progress = video.get("merge_progress", 0) or 0
            else:
                status = "NEW"
                progress = 0
            
            # Vérifier le lock
            try:
                lock = ProcessLock(video_id, step)
                lock_active = lock.is_locked()
            except Exception as lock_error:
                logger.debug(f"[JOB] Error checking lock for {video_id}:{step}: {lock_error}")
                lock_active = False
            
            # Récupérer le PID et le dernier heartbeat depuis le lock file
            pid = None
            last_heartbeat = None
            if lock_active:
                try:
                    lock_file = lock.lock_file
                    if lock_file.exists():
                        with open(lock_file, 'r') as f:
                            lines = f.readlines()
                            if len(lines) >= 2:
                                pid = int(lines[0].strip())
                                last_heartbeat = float(lines[1].strip())
                except Exception as lock_file_error:
                    logger.debug(f"[JOB] Error reading lock file for {video_id}:{step}: {lock_file_error}")
                    pass
            
            # Vérifier si bloqué
            if status == "RUNNING" and lock_active:
                try:
                    if lock._is_stale():
                        status = "BLOCKED"
                except:
                    pass
            elif status == "RUNNING" and not lock_active:
                status = "BLOCKED"
            
            return JobStatus(
                video_id=video_id,
                step=step,
                status=status,
                progress=int(progress) if progress else 0,
                last_heartbeat=last_heartbeat,
                lock_active=lock_active,
                pid=pid,
                error=video.get("last_error"),
                retry_count=0  # TODO: tracker les retries
            )
            
        except Exception as e:
            error_msg = str(e) if e else "Unknown error"
            error_type = type(e).__name__
            # Ne pas logger comme erreur si c'est juste une erreur de DB temporaire ou une erreur attendue
            if "556" in error_msg or "JSON could not be generated" in error_msg:
                logger.debug(f"[JOB] DB temporarily unavailable for {video_id}:{step} (non-critical)")
            elif "PGRST116" in error_msg or "No rows" in error_msg or error_msg == "0":
                # Erreurs attendues (vidéo non trouvée, réponse vide) - ne pas logger comme erreur
                logger.debug(f"[JOB] Video not found or empty response for {video_id}:{step}")
            else:
                # Logger seulement les vraies erreurs inattendues
                logger.warning(f"[JOB] Unexpected error getting job status {video_id}:{step}: {error_type}: {error_msg}")
            return JobStatus(video_id, step, "NEW", 0, None, False, None, None, 0)
    
    def detect_stale_jobs(self) -> List[Tuple[str, str]]:
        """
        Détecte tous les jobs stale/bloqués
        Retourne une liste de (video_id, step)
        """
        stale_jobs = []
        
        try:
            # Nettoyer les locks stale d'abord
            cleanup_stale_locks()
            
            # Récupérer toutes les vidéos et filtrer celles avec au moins un statut RUNNING
            # (Supabase Python client ne supporte pas .or_(), donc on filtre côté Python)
            try:
                response = supabase.table(VIDEOS_TABLE_NAME).select(
                    "id, audio_status, asr_status, diar_status, merge_status"
                ).execute()
            except Exception as db_error:
                error_str = str(db_error)
                # Erreur 556 = problème temporaire Supabase, ne pas logger comme erreur critique
                if "556" in error_str or "JSON could not be generated" in error_str:
                    logger.debug(f"[JOB] DB temporarily unavailable (non-critical): {error_str}")
                else:
                    logger.error(f"[JOB] Error querying DB: {db_error}")
                return stale_jobs
            
            if not response.data:
                return stale_jobs
            
            for video in response.data:
                # Vérifier si au moins un step est RUNNING
                has_running = (
                    video.get("audio_status") == "RUNNING" or
                    video.get("asr_status") == "RUNNING" or
                    video.get("diar_status") == "RUNNING" or
                    video.get("merge_status") == "RUNNING"
                )
                
                if not has_running:
                    continue
                
                video_id = video["id"]
                
                # Vérifier chaque step
                for step in self.steps:
                    step_status = self.get_job_status(video_id, step)
                    
                    if step_status.status == "BLOCKED":
                        stale_jobs.append((video_id, step))
                        logger.warning(f"[JOB] Stale job detected: {video_id}:{step}")
            
            return stale_jobs
            
        except Exception as e:
            error_str = str(e)
            # Erreur 556 = problème temporaire Supabase
            if "556" in error_str or "JSON could not be generated" in error_str:
                logger.debug(f"[JOB] DB temporarily unavailable (non-critical): {error_str}")
            else:
                logger.error(f"[JOB] Error detecting stale jobs: {e}")
            return stale_jobs
    
    def auto_retry_stale_jobs(self, max_retries: int = 3):
        """
        Relance automatiquement les jobs stale
        """
        stale_jobs = self.detect_stale_jobs()
        
        if not stale_jobs:
            return {"retried": 0, "jobs": []}
        
        retried = []
        for video_id, step in stale_jobs:
            try:
                # Marquer comme NEW pour permettre le relancement
                self.track_job(video_id, step, "NEW", 0)
                
                # Nettoyer le lock stale
                lock = ProcessLock(video_id, step)
                if lock.is_locked():
                    lock.release()
                
                retried.append({"video_id": video_id, "step": step})
                logger.info(f"[JOB] Auto-retry scheduled for {video_id}:{step}")
                
            except Exception as e:
                logger.error(f"[JOB] Error auto-retrying {video_id}:{step}: {e}")
        
        return {"retried": len(retried), "jobs": retried}
    
    def get_all_running_jobs(self) -> List[JobStatus]:
        """
        Récupère tous les jobs en cours
        """
        running_jobs = []
        
        try:
            # Récupérer toutes les vidéos et filtrer celles avec au moins un statut RUNNING
            try:
                response = supabase.table(VIDEOS_TABLE_NAME).select(
                    "id, audio_status, asr_status, diar_status, merge_status"
                ).execute()
            except Exception as db_error:
                error_str = str(db_error)
                # Erreur 556 = problème temporaire Supabase, ne pas logger comme erreur critique
                if "556" in error_str or "JSON could not be generated" in error_str:
                    logger.debug(f"[JOB] DB temporarily unavailable (non-critical): {error_str}")
                else:
                    logger.error(f"[JOB] Error querying DB: {db_error}")
                return running_jobs
            
            if not response.data:
                return running_jobs
            
            for video in response.data:
                # Vérifier si au moins un step est RUNNING
                has_running = (
                    video.get("audio_status") == "RUNNING" or
                    video.get("asr_status") == "RUNNING" or
                    video.get("diar_status") == "RUNNING" or
                    video.get("merge_status") == "RUNNING"
                )
                
                if not has_running:
                    continue
                
                video_id = video["id"]
                
                for step in self.steps:
                    status = self.get_job_status(video_id, step)
                    if status.status == "RUNNING":
                        running_jobs.append(status)
            
            return running_jobs
            
        except Exception as e:
            error_str = str(e)
            # Erreur 556 = problème temporaire Supabase
            if "556" in error_str or "JSON could not be generated" in error_str:
                logger.debug(f"[JOB] DB temporarily unavailable (non-critical): {error_str}")
            else:
                logger.error(f"[JOB] Error getting running jobs: {e}")
            return running_jobs


# Instance globale
job_manager = JobManager()

