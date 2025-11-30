"""
Endpoints de monitoring et gestion des jobs
"""
from fastapi import APIRouter, BackgroundTasks
from typing import List, Dict
import logging

from shared.job_manager import job_manager
from shared.auto_cleanup import detect_and_fix_blocked_jobs

router = APIRouter()
logger = logging.getLogger("monitoring")


@router.get("/jobs/running")
async def get_running_jobs():
    """
    Récupère tous les jobs en cours avec leur statut détaillé
    """
    try:
        running_jobs = job_manager.get_all_running_jobs()
        return {
            "count": len(running_jobs),
            "jobs": [
                {
                    "video_id": job.video_id,
                    "step": job.step,
                    "status": job.status,
                    "progress": job.progress,
                    "lock_active": job.lock_active,
                    "pid": job.pid,
                    "error": job.error,
                    "retry_count": job.retry_count
                }
                for job in running_jobs
            ]
        }
    except Exception as e:
        logger.error(f"Error getting running jobs: {e}")
        return {"error": str(e), "count": 0, "jobs": []}


@router.get("/jobs/stale")
async def get_stale_jobs():
    """
    Détecte et retourne tous les jobs stale/bloqués
    """
    try:
        stale_jobs = job_manager.detect_stale_jobs()
        return {
            "count": len(stale_jobs),
            "jobs": [
                {"video_id": video_id, "step": step}
                for video_id, step in stale_jobs
            ]
        }
    except Exception as e:
        logger.error(f"Error detecting stale jobs: {e}")
        return {"error": str(e), "count": 0, "jobs": []}


@router.post("/jobs/auto-retry")
async def auto_retry_stale_jobs(background_tasks: BackgroundTasks):
    """
    Relance automatiquement tous les jobs stale détectés
    """
    try:
        result = job_manager.auto_retry_stale_jobs()
        
        # Relancer les jobs via smart-run
        from routes.video_endpoints import launch_download, launch_asr, launch_diarization, launch_merge
        
        for job in result["jobs"]:
            video_id = job["video_id"]
            step = job["step"]
            
            try:
                if step == "download":
                    launch_download(video_id, background_tasks, force=True)
                elif step == "asr":
                    launch_asr(video_id, background_tasks, model_name="medium", force=True)
                elif step == "diarization":
                    launch_diarization(video_id, background_tasks, force=True)
                elif step == "merge":
                    launch_merge(video_id, background_tasks, force=True)
            except Exception as e:
                logger.error(f"Error relaunching {video_id}:{step}: {e}")
        
        return {
            "message": f"Auto-retry initiated for {result['retried']} jobs",
            "retried": result["retried"],
            "jobs": result["jobs"]
        }
    except Exception as e:
        logger.error(f"Error auto-retrying stale jobs: {e}")
        return {"error": str(e)}


@router.get("/jobs/status/{video_id}/{step}")
async def get_job_status(video_id: str, step: str):
    """
    Récupère le statut détaillé d'un job spécifique
    """
    try:
        status = job_manager.get_job_status(video_id, step)
        return {
            "video_id": status.video_id,
            "step": status.step,
            "status": status.status,
            "progress": status.progress,
            "lock_active": status.lock_active,
            "pid": status.pid,
            "error": status.error,
            "retry_count": status.retry_count,
            "last_heartbeat": status.last_heartbeat
        }
    except Exception as e:
        logger.error(f"Error getting job status {video_id}:{step}: {e}")
        return {"error": str(e)}


@router.post("/cleanup/blocked-jobs")
async def cleanup_blocked_jobs():
    """
    Nettoie manuellement les jobs bloqués (RUNNING sans lock/activité)
    """
    try:
        result = detect_and_fix_blocked_jobs()
        return {
            "message": f"Cleanup completed: {result.get('fixed', 0)} jobs fixed",
            "fixed": result.get("fixed", 0),
            "jobs": result.get("jobs", [])
        }
    except Exception as e:
        logger.error(f"Error cleaning up blocked jobs: {e}")
        return {"error": str(e)}


@router.get("/health")
async def health_check():
    """
    Vérifie la santé du système de monitoring
    """
    try:
        running_jobs = job_manager.get_all_running_jobs()
        stale_jobs = job_manager.detect_stale_jobs()
        
        return {
            "status": "healthy",
            "running_jobs": len(running_jobs),
            "stale_jobs": len(stale_jobs),
            "needs_attention": len(stale_jobs) > 0
        }
    except Exception as e:
        logger.error(f"Error in health check: {e}")
        return {
            "status": "unhealthy",
            "error": str(e)
        }

