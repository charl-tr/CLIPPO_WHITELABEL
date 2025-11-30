"""
Health Monitor - Surveille et corrige automatiquement les jobs bloqués
"""
import asyncio
import logging
from typing import List
from shared.job_manager import job_manager
from shared.auto_cleanup import detect_and_fix_blocked_jobs

logger = logging.getLogger("health_monitor")

# Configuration
CHECK_INTERVAL = 60  # Vérifier toutes les 60 secondes (moins fréquent pour réduire la charge)
AUTO_RETRY_ENABLED = True  # Activer le retry automatique


class HealthMonitor:
    """Moniteur de santé qui détecte et corrige les problèmes automatiquement"""
    
    def __init__(self):
        self.running = False
        self.task = None
    
    async def start(self):
        """Démarre le moniteur en arrière-plan"""
        if self.running:
            logger.warning("[HEALTH] Monitor already running")
            return
        
        self.running = True
        self.task = asyncio.create_task(self._monitor_loop())
        logger.info("[HEALTH] Health monitor started")
    
    async def stop(self):
        """Arrête le moniteur"""
        self.running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        logger.info("[HEALTH] Health monitor stopped")
    
    async def _monitor_loop(self):
        """Boucle principale de monitoring"""
        while self.running:
            try:
                await self._check_and_fix()
                await asyncio.sleep(CHECK_INTERVAL)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[HEALTH] Error in monitor loop: {e}")
                await asyncio.sleep(CHECK_INTERVAL)
    
    async def _check_and_fix(self):
        """Vérifie les jobs et corrige les problèmes"""
        try:
            # 1. Détecter et corriger les jobs bloqués (RUNNING sans lock/activité)
            cleanup_result = detect_and_fix_blocked_jobs()
            if cleanup_result.get("fixed", 0) > 0:
                logger.warning(f"[HEALTH] Fixed {cleanup_result['fixed']} blocked jobs")
                for job in cleanup_result.get("jobs", []):
                    logger.info(f"[HEALTH] Fixed: {job['video_id']}:{job['step']} -> {job['new_status']} (reason: {job['reason']})")
            
            # 2. Détecter les jobs stale (via job_manager)
            stale_jobs = job_manager.detect_stale_jobs()
            
            if stale_jobs:
                logger.warning(f"[HEALTH] Detected {len(stale_jobs)} stale jobs: {stale_jobs}")
                
                if AUTO_RETRY_ENABLED:
                    # Auto-retry des jobs stale
                    result = job_manager.auto_retry_stale_jobs()
                    logger.info(f"[HEALTH] Auto-retried {result['retried']} stale jobs")
                else:
                    logger.info(f"[HEALTH] Auto-retry disabled, {len(stale_jobs)} jobs need manual attention")
            
            # Log des jobs en cours
            running_jobs = job_manager.get_all_running_jobs()
            if running_jobs:
                logger.debug(f"[HEALTH] {len(running_jobs)} jobs currently running")
            
        except Exception as e:
            logger.error(f"[HEALTH] Error in check_and_fix: {e}")


# Instance globale
health_monitor = HealthMonitor()


# Note: Les événements startup/shutdown doivent être ajoutés dans main.py

