# Simplified main.py

from fastapi import FastAPI, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import logging
import os
from routes.videos import router as videos_router
from routes.video_endpoints import router as video_endpoints_router
from routes.progress_endpoints import router as progress_router
from routes.channel_endpoints import router as channel_router
from routes.youtube_oauth_endpoints import router as youtube_oauth_router
from routes.channel_bulk_endpoints import router as channel_bulk_router
# Nouvelle architecture RAG
from app.routes import chat as chat_new, diagnostics, test_endpoints, debug_chat
from routes.chromadb_endpoints import router as chromadb_router
from routes.monitoring_endpoints import router as monitoring_router

# Configuration du logging
log_level = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, log_level, logging.INFO),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)
logger.info(f"🔧 Logging configuré au niveau: {log_level}")

# Initialize FastAPI app
app = FastAPI()

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Autorise toutes les origines
    allow_credentials=True,
    allow_methods=["*"],  # Autorise toutes les méthodes HTTP
    allow_headers=["*"],  # Autorise tous les en-têtes
)

# Mount static files directory for branding.js and other assets
static_dir = Path("static")
if static_dir.exists():
    app.mount("/static", StaticFiles(directory="static"), name="static")

# Include the videos router (après les routes définies dans main.py pour éviter les conflits)
app.include_router(video_endpoints_router, prefix="/videos", tags=["Video Endpoints"])
app.include_router(videos_router, prefix="/videos", tags=["Videos"])
app.include_router(progress_router, prefix="/progress", tags=["Progress Tracking"])
app.include_router(channel_router, prefix="/channels", tags=["YouTube Channels"])
app.include_router(youtube_oauth_router, prefix="/youtube-oauth", tags=["YouTube OAuth"])
app.include_router(channel_bulk_router, prefix="/channels-bulk", tags=["Channel Bulk Operations"])
# Ancien système chat (désactivé pour tester le nouveau)
# app.include_router(chat_router_old, prefix="/api", tags=["Chat (old)"])

# Nouveau système RAG modulaire
app.include_router(chat_new.router, prefix="/api", tags=["Chat"])
app.include_router(diagnostics.router, prefix="/api", tags=["Diagnostics"])
app.include_router(test_endpoints.router, prefix="/api", tags=["Test RAG"])
app.include_router(debug_chat.router, prefix="/api", tags=["Debug Chat"])
app.include_router(chromadb_router, tags=["ChromaDB"])
app.include_router(monitoring_router, prefix="/monitoring", tags=["Monitoring"])

@app.get("/")
async def root():
    """Root endpoint - Redirige vers le frontend"""
    return FileResponse("studio.html", media_type="text/html")

@app.get("/studio")
async def studio():
    """Interface frontend Studio"""
    return FileResponse("studio.html", media_type="text/html")

@app.get("/chat.html")
async def chat():
    """Interface de chat SEO"""
    return FileResponse("chat.html", media_type="text/html")

@app.get("/test-rag")
async def test_rag():
    """Interface de test RAG avec visibilité complète"""
    return FileResponse("test_rag.html", media_type="text/html")

@app.get("/chromadb-admin")
async def chromadb_admin():
    """Interface d'administration ChromaDB"""
    return FileResponse("chromadb_admin.html", media_type="text/html")

@app.get("/api")
async def api_info():
    """Info API endpoint"""
    return {"message": "CLIPPO API is running", "version": "1.0"}

@app.get("/api/branding")
async def get_branding():
    """Retourne la configuration de branding pour le frontend"""
    try:
        from config.branding import branding
        return branding.to_dict()
    except ImportError:
        # Fallback si le module branding n'est pas disponible
        return {
            "app_name": "CLIPPO",
            "company_name": "CLIPPO",
            "tagline": "Assistant intelligent",
            "description": "Transformez vos vidéos YouTube en base de connaissances intelligente",
            "colors": {
                "primary": "#007AFF",
                "primary_dark": "#0051D5",
                "primary_light": "rgba(0, 122, 255, 0.1)",
            },
            "logo": {
                "url": None,
                "text": "CLIPPO",
            },
            "favicon_url": None,
            "language": "fr",
            "timezone": "Europe/Paris",
        }

@app.get("/debug/supabase")
async def debug_supabase():
    """Endpoint de diagnostic Supabase"""
    try:
        from shared.db import supabase
        
        # Test 1: Requête simple
        from shared.db import VIDEOS_TABLE_NAME
        simple_response = supabase.table(VIDEOS_TABLE_NAME).select("id, title").limit(3).execute()
        
        # Test 2: Compter les vidéos
        count_response = supabase.table(VIDEOS_TABLE_NAME).select("id", count="exact").execute()
        
        # Test 3: Requête avec toutes les colonnes
        full_response = supabase.table(VIDEOS_TABLE_NAME).select("*").limit(1).execute()
        
        return {
            "status": "ok",
            "simple_query": {
                "count": len(simple_response.data) if simple_response.data else 0,
                "data": simple_response.data[:2] if simple_response.data else []
            },
            "total_count": count_response.count if hasattr(count_response, 'count') else "unknown",
            "full_query": {
                "success": full_response.data is not None,
                "columns": list(full_response.data[0].keys()) if full_response.data and len(full_response.data) > 0 else []
            }
        }
    except Exception as e:
        return {"status": "error", "error": str(e), "type": type(e).__name__}

# Routes /videos/simple et /videos/status déplacées dans routes/video_endpoints.py
# pour éviter les conflits avec la route générique /{video_id}

@app.get("/videos/status/{video_id}")
async def get_video_status(video_id: str):
    """Récupère l'état d'une vidéo spécifique"""
    try:
        from shared.db import supabase, VIDEOS_TABLE_NAME
        
        response = supabase.table(VIDEOS_TABLE_NAME).select(
            "id, title, url, thumbnail_url, global_status, global_progress, "
            "current_stage, audio_status, audio_progress, asr_status, asr_progress, "
            "diar_status, diar_progress, merge_status, merge_progress, "
            "last_error, added_at, updated_at, diar_needed"
        ).eq("id", video_id).execute()
        
        if response.data and len(response.data) > 0:
            return response.data[0]
        else:
            return {"error": "Video not found"}
    except Exception as e:
        return {"error": str(e)}

@app.post("/videos/smart-run/{video_id}")
async def smart_run_video(video_id: str, background_tasks: BackgroundTasks, model_name: str = "medium"):
    """Lance intelligemment les étapes nécessaires pour une vidéo
    
    Détecte automatiquement les processus bloqués et les relance.
    """
    try:
        from shared.db import supabase
        from routes.video_endpoints import launch_download, launch_asr, launch_diarization, launch_merge
        from shared.process_lock import ProcessLock, cleanup_stale_locks
        from shared.smart_relaunch import should_relaunch_step
        
        # Nettoyer les locks stale en premier
        cleanup_stale_locks()
        
        # Récupérer l'état actuel de la vidéo
        from shared.db import VIDEOS_TABLE_NAME
        response = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).execute()
        
        if not response.data or len(response.data) == 0:
            return {"error": "Video not found"}
        
        video = response.data[0]
        steps_launched = []
        warnings = []
        
        # 1. Nettoyer les jobs bloqués AVANT toute vérification
        from shared.auto_cleanup import detect_and_fix_blocked_jobs
        detect_and_fix_blocked_jobs()
        
        # 2. Vérifier si déjà terminé
        # VÉRIFICATION CRITIQUE : Pour que la vidéo soit vraiment COMPLETE, il faut que le merge soit COMPLETE ET que le transcript soit dans Supabase
        global_status = video.get("global_status", "NEW")
        merge_status = video.get("merge_status", "NEW")
        transcript = video.get("transcript")
        
        if global_status == "COMPLETE" and merge_status == "COMPLETE":
            # Vérifier que le transcript est présent et valide
            has_valid_transcript = transcript and isinstance(transcript, dict) and transcript.get("segments") and len(transcript.get("segments", [])) > 0
            
            if has_valid_transcript:
                return {
                    "message": "Vidéo déjà entièrement traitée",
                    "status": "already_complete",
                    "steps_launched": []
                }
            else:
                # COMPLETE dans DB mais transcript manquant → corriger le statut et permettre le relancement
                logger.warning(f"⚠️ Vidéo {video_id} marquée COMPLETE mais transcript manquant, correction du statut...")
                supabase.table(VIDEOS_TABLE_NAME).update({
                    "merge_status": "NEW",
                    "merge_progress": 0,
                    "global_status": "RUNNING",
                    "last_error": "Transcript manquant - merge à relancer"
                }).eq("id", video_id).execute()
                # Mettre à jour l'objet video pour continuer le traitement
                video["merge_status"] = "NEW"
                video["global_status"] = "RUNNING"
                logger.info(f"✅ Statut corrigé pour {video_id}, merge peut être relancé")
        
        # 3. Vérifier les étapes en cours, les erreurs et détecter les blocages avec les locks
        running_steps = []
        blocked_steps = []
        error_steps = []
        error_details = {}
        
        # Vérifier si download est vraiment en cours, en erreur ou bloqué
        from pathlib import Path
        import time
        tmp_dir = Path(f"dataOvirank/tmp/{video_id}")
        audio_file = tmp_dir / "audio.wav"
        audio_status = video.get("audio_status", "NEW")
        last_error = video.get("last_error", "")
        
        download_blocked = False
        download_error = False
        
        # Utiliser la relance intelligente pour download
        if audio_status == "ERROR":
            download_error = True
            error_steps.append("download")
            error_details["download"] = last_error or "Erreur inconnue lors du téléchargement"
            warnings.append(f"⚠️ Download en erreur détecté, retry automatique")
        elif audio_status == "RUNNING":
            should_relaunch, reason = should_relaunch_step(video_id, "download")
            if should_relaunch:
                download_blocked = True
                blocked_steps.append("download")
                warnings.append(f"⏸️ Download bloqué détecté ({reason}), relancement forcé")
            else:
                running_steps.append("download")
        
        # Vérifier ASR - état RÉEL avec relance intelligente
        asr_blocked = False
        asr_error = False
        asr_status = video.get("asr_status", "NEW")
        raw_file = tmp_dir / "raw.json"
        
        if asr_status == "ERROR":
            asr_error = True
            error_steps.append("asr")
            error_details["asr"] = last_error or "Erreur inconnue lors de l'ASR"
            warnings.append(f"⚠️ ASR en erreur détecté, retry automatique")
        elif asr_status == "RUNNING":
            should_relaunch, reason = should_relaunch_step(video_id, "asr")
            if should_relaunch:
                asr_blocked = True
                blocked_steps.append("asr")
                warnings.append(f"⏸️ ASR bloqué détecté ({reason}), relancement forcé")
            else:
                running_steps.append("asr")
        elif asr_status == "COMPLETE":
            # Vérifier que le fichier existe vraiment
            if not raw_file.exists():
                warnings.append(f"⚠️ ASR marqué COMPLETE mais fichier manquant, relancement nécessaire")
                asr_error = True
                error_steps.append("asr")
                error_details["asr"] = "Fichier raw.json manquant malgré statut COMPLETE"
        
        # Vérifier Diarization avec relance intelligente
        diar_status = video.get("diar_status", "NEW")
        diar_blocked = False
        diar_error = False
        
        if diar_status == "ERROR":
            diar_error = True
            error_steps.append("diarization")
            error_details["diarization"] = last_error or "Erreur inconnue lors de la diarisation"
            warnings.append(f"⚠️ Diarization en erreur détectée, retry automatique")
        elif diar_status == "RUNNING":
            should_relaunch, reason = should_relaunch_step(video_id, "diarization")
            if should_relaunch:
                diar_blocked = True
                blocked_steps.append("diarization")
                warnings.append(f"⏸️ Diarization bloquée détectée ({reason}), relancement forcé")
            else:
                running_steps.append("diarization")
        
        # Vérifier Merge avec relance intelligente
        merge_status = video.get("merge_status", "NEW")
        merge_blocked = False
        merge_error = False
        
        if merge_status == "ERROR":
            merge_error = True
            error_steps.append("merge")
            error_details["merge"] = last_error or "Erreur inconnue lors de la fusion"
            warnings.append(f"⚠️ Merge en erreur détecté, retry automatique")
        elif merge_status == "RUNNING":
            should_relaunch, reason = should_relaunch_step(video_id, "merge")
            if should_relaunch:
                merge_blocked = True
                blocked_steps.append("merge")
                warnings.append(f"⏸️ Merge bloqué détecté ({reason}), relancement forcé")
            else:
                running_steps.append("merge")
        
        # 3. Lancer les étapes nécessaires (seulement si pas vraiment en cours)
        # Download si pas terminé ET (pas vraiment en cours OU bloqué OU en erreur)
        if audio_status not in ["COMPLETE"] and (audio_status not in ["RUNNING"] or download_blocked or download_error):
            try:
                retry_msg = ""
                if download_error:
                    retry_msg = " (retry après erreur)"
                elif download_blocked:
                    retry_msg = " (relance forcé - bloqué)"
                steps_launched.append("download" + retry_msg)
                launch_download(video_id, background_tasks, force=(download_blocked or download_error))
            except Exception as e:
                error_msg = f"Erreur lancement download: {str(e)}"
                warnings.append(error_msg)
                error_details["download_launch"] = error_msg
        
        # ASR si audio terminé ET fichier existe ET (pas terminé ou erreur) ET (pas vraiment en cours OU bloqué OU en erreur)
        # Normaliser les statuts : "Nouveau" -> "NEW" (pour compatibilité)
        asr_status_normalized = video.get("asr_status", "NEW")
        if asr_status_normalized == "Nouveau":
            asr_status_normalized = "NEW"
        
        # Vérifier que le fichier audio existe réellement
        audio_file_exists = False
        if video.get("audio_status") == "COMPLETE":
            audio_path = tmp_dir / "audio.wav"
            audio_file_exists = audio_path.exists()
            if not audio_file_exists:
                warnings.append(f"Audio marqué COMPLETE mais fichier audio.wav introuvable, relance du download")
                # Relancer le download si le fichier n'existe pas
                if not download_blocked and not download_error and audio_status != "RUNNING":
                    try:
                        steps_launched.append("download (relance - fichier manquant)")
                        launch_download(video_id, background_tasks, force=True)
                    except Exception as e:
                        error_msg = f"Erreur relance download: {str(e)}"
                        warnings.append(error_msg)
                        error_details["download_launch"] = error_msg
        
        if (video.get("audio_status") == "COMPLETE" and 
            audio_file_exists and
            asr_status_normalized in ["NEW", "ERROR"] and 
            (asr_status_normalized != "RUNNING" or asr_blocked or asr_error)):
            try:
                retry_msg = ""
                if asr_error:
                    retry_msg = " (retry après erreur)"
                elif asr_blocked:
                    retry_msg = " (relance forcé - bloqué)"
                steps_launched.append(f"asr ({model_name})" + retry_msg)
                launch_asr(video_id, background_tasks, model_name, force=(asr_blocked or asr_error))
            except Exception as e:
                error_msg = f"Erreur lancement ASR: {str(e)}"
                warnings.append(error_msg)
                error_details["asr_launch"] = error_msg
        
        # Diarisation si ASR terminé ET nécessaire ET (pas terminé ou erreur) ET (pas vraiment en cours OU bloqué)
        # Normaliser les statuts : "Nouveau" -> "NEW"
        diar_status_normalized = video.get("diar_status", "NEW")
        if diar_status_normalized == "Nouveau":
            diar_status_normalized = "NEW"
        
        if (video.get("asr_status") == "COMPLETE" and 
            video.get("diar_needed", False) and 
            diar_status_normalized in ["NEW", "ERROR"] and 
            (diar_status_normalized != "RUNNING" or diar_blocked or diar_error)):
            try:
                retry_msg = ""
                if diar_error:
                    retry_msg = " (retry après erreur)"
                elif diar_blocked:
                    retry_msg = " (relance forcé - bloqué)"
                steps_launched.append("diarization" + retry_msg)
                launch_diarization(video_id, background_tasks, force=(diar_blocked or diar_error))
            except Exception as e:
                error_msg = f"Erreur lancement diarization: {str(e)}"
                warnings.append(error_msg)
                error_details["diarization_launch"] = error_msg
        
        # Merge si (ASR terminé ET diarisation terminée ou pas nécessaire) ET (pas terminé ou erreur) ET (pas vraiment en cours OU bloqué)
        # Normaliser les statuts : "Nouveau" -> "NEW"
        merge_status_normalized = video.get("merge_status", "NEW")
        if merge_status_normalized == "Nouveau":
            merge_status_normalized = "NEW"
        
        diar_status_for_merge = video.get("diar_status", "NEW")
        if diar_status_for_merge == "Nouveau":
            diar_status_for_merge = "NEW"
        
        diar_complete_or_skipped = (diar_status_for_merge == "COMPLETE" or 
                                   diar_status_for_merge == "SKIPPED" or 
                                   not video.get("diar_needed", False))
        if (video.get("asr_status") == "COMPLETE" and 
            diar_complete_or_skipped and
            merge_status_normalized in ["NEW", "ERROR"] and 
            (merge_status_normalized != "RUNNING" or merge_blocked or merge_error)):
            try:
                retry_msg = ""
                if merge_error:
                    retry_msg = " (retry après erreur)"
                elif merge_blocked:
                    retry_msg = " (relance forcé - bloqué)"
                steps_launched.append("merge" + retry_msg)
                launch_merge(video_id, background_tasks, force=(merge_blocked or merge_error))
            except Exception as e:
                error_msg = f"Erreur lancement merge: {str(e)}"
                warnings.append(error_msg)
                error_details["merge_launch"] = error_msg
        
        # 4. Corriger global_status si aucun step n'est vraiment RUNNING
        # (peut arriver si global_status est resté RUNNING après un crash)
        if not running_steps and video.get("global_status") == "RUNNING":
            # Aucun step vraiment en cours, corriger global_status
            audio_status_check = video.get("audio_status", "NEW")
            asr_status_check = video.get("asr_status", "NEW")
            diar_status_check = video.get("diar_status", "NEW")
            merge_status_check = video.get("merge_status", "NEW")
            
            # Calculer le bon global_status
            # Si merge est COMPLETE → tout est terminé
            if merge_status_check == "COMPLETE":
                new_global_status = "COMPLETE"
            # Si tous les steps nécessaires sont COMPLETE mais merge pas encore fait → RUNNING pour permettre le lancement
            elif (audio_status_check == "COMPLETE" and 
                  asr_status_check == "COMPLETE" and 
                  (diar_status_check in ["COMPLETE", "SKIPPED"] or not video.get("diar_needed", False)) and
                  merge_status_check != "COMPLETE"):
                # Tous les steps critiques sont faits, mais merge pas encore fait
                # On garde RUNNING pour permettre le lancement du merge
                new_global_status = "RUNNING"
            # Si un step est vraiment RUNNING
            elif audio_status_check == "RUNNING" or asr_status_check == "RUNNING" or diar_status_check == "RUNNING" or merge_status_check == "RUNNING":
                new_global_status = "RUNNING"
            # Sinon, NEW
            else:
                new_global_status = "NEW"
            
            if new_global_status != "RUNNING":
                # Mettre à jour la DB
                supabase.table(VIDEOS_TABLE_NAME).update({
                    "global_status": new_global_status
                }).eq("id", video_id).execute()
                warnings.append(f"🔧 global_status corrigé : RUNNING → {new_global_status}")
        
        # 5. Retourner le résultat avec détails complets
        if steps_launched:
            message_parts = [f"✅ Étapes lancées : {', '.join(steps_launched)}"]
            if error_steps:
                message_parts.append(f"⚠️ Retry automatique pour : {', '.join(error_steps)}")
            if blocked_steps:
                message_parts.append(f"⏸️ Relance forcée pour : {', '.join(blocked_steps)}")
            
            return {
                "message": " | ".join(message_parts),
                "status": "launched",
                "steps_launched": steps_launched,
                "warnings": warnings,
                "video_id": video_id,
                "blocked_steps_reset": blocked_steps,
                "error_steps_retried": error_steps,
                "error_details": error_details if error_details else None
            }
        elif error_steps:
            # Erreurs détectées mais pas relancées (peut-être dépendances manquantes)
            return {
                "message": f"⚠️ Étapes en erreur détectées : {', '.join(error_steps)}. Détails : {error_details}",
                "status": "error_detected",
                "steps_launched": [],
                "error_steps": error_steps,
                "error_details": error_details,
                "warnings": warnings,
                "video_id": video_id
            }
        elif blocked_steps:
            # Si on a détecté des blocages mais qu'on n'a pas pu les relancer
            return {
                "message": f"⏸️ Étapes bloquées détectées : {', '.join(blocked_steps)}. Utilisez /reset-step pour les réinitialiser.",
                "status": "blocked",
                "steps_launched": [],
                "blocked_steps": blocked_steps,
                "warnings": warnings,
                "video_id": video_id
            }
        elif running_steps:
            return {
                "message": f"⏸️  Étapes déjà en cours : {', '.join(running_steps)}",
                "status": "already_running",
                "steps_launched": [],
                "running_steps": running_steps,
                "warnings": warnings,
                "video_id": video_id
            }
        else:
            return {
                "message": "ℹ️  Toutes les étapes sont déjà terminées ou en cours",
                "status": "no_action_needed",
                "steps_launched": [],
                "warnings": warnings,
                "video_id": video_id
            }
            
    except Exception as e:
        return {"error": str(e)}

# Health Monitor - Démarrer au démarrage de l'application
@app.on_event("startup")
async def startup_health_monitor():
    """Démarre le health monitor au démarrage de l'application"""
    from shared.health_monitor import health_monitor
    await health_monitor.start()


@app.on_event("shutdown")
async def shutdown_health_monitor():
    """Arrête le health monitor à l'arrêt de l'application"""
    from shared.health_monitor import health_monitor
    await health_monitor.stop()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)