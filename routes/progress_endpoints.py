# routes/progress_endpoints.py
from fastapi import APIRouter, Response
from fastapi.responses import StreamingResponse
import json
import asyncio
from shared.db import supabase
from datetime import datetime

router = APIRouter()

@router.get("/{video_id}")
async def stream_video_progress(video_id: str):
    """
    Stream en temps réel de la progression d'une vidéo
    Utilise Server-Sent Events (SSE) pour un tracking smooth
    Avec heartbeat pour maintenir la connexion
    """
    
    async def progress_generator():
        last_status = None
        heartbeat_counter = 0
        no_update_counter = 0
        max_no_updates = 30  # 60 secondes sans update = timeout (30 * 2s)
        
        while True:
            try:
                # Récupérer le statut actuel depuis Supabase
                from shared.db import VIDEOS_TABLE_NAME
                response = supabase.table(VIDEOS_TABLE_NAME).select(
                    "id, title, global_status, global_progress, current_stage, "
                    "audio_status, audio_progress, asr_status, asr_progress, "
                    "diar_status, diar_progress, merge_status, merge_progress, "
                    "last_error, updated_at, thumbnail_url, url"
                ).eq("id", video_id).execute()
                
                # Gérer le cas où la vidéo n'existe pas
                if not response.data or len(response.data) == 0:
                    yield f"data: {json.dumps({'type': 'error', 'message': 'Video not found'})}\n\n"
                    break
                
                current_status = response.data[0]
                
                # PRIORITÉ 1 : Lire progress.json (source de vérité temps réel)
                from shared.db import DATA_DIR
                from pathlib import Path
                import os
                import time as time_module
                progress_file = Path(f"{DATA_DIR}/tmp/{video_id}/progress.json")
                
                if progress_file.exists():
                    try:
                        with open(progress_file, 'r') as f:
                            progress_data = json.load(f)
                        
                        # Mettre à jour la progression depuis progress.json (plus récent que DB)
                        if "progress" in progress_data:
                            progress_pct = progress_data.get("progress", 0)
                            phase = progress_data.get("phase", "")
                            
                            # Mettre à jour selon la phase
                            if phase in ["duration_extraction", "transcription"]:
                                current_status["asr_progress"] = progress_pct
                                if 0 < progress_pct < 100:
                                    current_status["asr_status"] = "RUNNING"
                            elif phase == "diarization":
                                current_status["diar_progress"] = progress_pct
                                if 0 < progress_pct < 100:
                                    current_status["diar_status"] = "RUNNING"
                            
                            # Ajouter le timestamp de progress.json pour tracking
                            if "timestamp" in progress_data:
                                current_status["progress_timestamp"] = progress_data["timestamp"]
                            else:
                                # Utiliser le mtime du fichier comme fallback
                                current_status["progress_timestamp"] = progress_file.stat().st_mtime
                    except Exception as e:
                        # En cas d'erreur, continuer avec les données DB
                        pass
                
                # Ne pas envoyer de doublons
                if str(current_status) != str(last_status):
                    # Calculer la progression globale si nécessaire
                    if current_status.get("global_progress") is None:
                        current_status["global_progress"] = calculate_global_progress(current_status)
                    
                    # Ajouter un timestamp
                    current_status["timestamp"] = datetime.utcnow().isoformat()
                    
                    yield f"data: {json.dumps(current_status)}\n\n"
                    last_status = current_status
                    no_update_counter = 0  # Reset counter on update
                else:
                    no_update_counter += 1
                    
                    # Heartbeat toutes les 10 secondes (toutes les 5 itérations à 2s)
                    heartbeat_counter += 1
                    if heartbeat_counter >= 5:
                        yield f": heartbeat\n\n"  # Comment SSE pour maintenir la connexion
                        heartbeat_counter = 0
                
                # Timeout si pas de mise à jour depuis trop longtemps
                if no_update_counter >= max_no_updates:
                    yield f"data: {json.dumps({'type': 'timeout', 'message': 'No updates for too long'})}\n\n"
                    break
                
                # Arrêter si terminé ou en erreur
                if current_status.get("global_status") in ["COMPLETE", "ERROR"]:
                    yield f"data: {json.dumps({'type': 'complete', 'status': current_status['global_status']})}\n\n"
                    break
                
                # Attendre avant la prochaine vérification (équilibré entre réactivité et charge serveur)
                await asyncio.sleep(2)  # Mise à jour toutes les 2 secondes
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                break
    
    return StreamingResponse(
        progress_generator(),
        media_type="text/plain",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "*"
        }
    )

def calculate_global_progress(video_data):
    """Calcule la progression globale basée sur les étapes"""
    
    # Définir les étapes et leurs poids (exclure audio et merge car très rapides)
    steps = [
        ("asr", 70),  # Étape la plus longue
        ("diar", 30),  # Étape longue si nécessaire
        # ("audio", 0),  # Exclu car binaire rapide
        # ("merge", 0),  # Exclu car binaire rapide
    ]
    
    total_progress = 0
    total_weight = 0
    
    for step, weight in steps:
        status = video_data.get(f"{step}_status", "NEW")
        progress = video_data.get(f"{step}_progress", 0)
        
        # Si la diarisation est SKIPPED, on l'exclut du calcul
        if status == "SKIPPED" and step == "diar":
            continue  # Exclure cette étape du calcul
        
        if status == "COMPLETE":
            total_progress += weight
            total_weight += weight
        elif status == "RUNNING":
            total_progress += (progress * weight) / 100
            total_weight += weight
        else:
            # Pour NEW, ERROR, etc. on compte quand même le poids
            total_weight += weight
    
    # Calculer le pourcentage sur 100
    if total_weight > 0:
        result = int(total_progress * 100 / total_weight)
    else:
        result = 0
    
    return result

@router.get("/bulk")
async def stream_bulk_progress():
    """
    Stream de la progression de toutes les vidéos en cours
    """
    
    async def bulk_progress_generator():
        while True:
            try:
                # Récupérer toutes les vidéos en cours
                from shared.db import VIDEOS_TABLE_NAME
                response = supabase.table(VIDEOS_TABLE_NAME).select(
                    "id, title, global_status, global_progress, current_stage, "
                    "audio_status, asr_status, asr_progress, "
                    "diar_status, diar_progress, merge_status, "
                    "last_error, updated_at"
                ).in_("global_status", ["PENDING", "RUNNING", "RETRYING"]).execute()
                
                videos = response.data or []
                
                # Calculer les statistiques
                stats = {
                    "total_in_progress": len(videos),
                    "by_status": {},
                    "by_stage": {},
                    "videos": []
                }
                
                for video in videos:
                    # Calculer la progression globale
                    video["global_progress"] = calculate_global_progress(video)
                    
                    # Statistiques par statut
                    status = video.get("global_status", "UNKNOWN")
                    stats["by_status"][status] = stats["by_status"].get(status, 0) + 1
                    
                    # Statistiques par étape
                    stage = video.get("current_stage", "unknown")
                    stats["by_stage"][stage] = stats["by_stage"].get(stage, 0) + 1
                    
                    stats["videos"].append(video)
                
                stats["timestamp"] = datetime.utcnow().isoformat()
                
                yield f"data: {json.dumps(stats)}\n\n"
                
                # Attendre avant la prochaine vérification
                await asyncio.sleep(2)  # Mise à jour toutes les 2 secondes
                
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                break
    
    return StreamingResponse(
        bulk_progress_generator(),
        media_type="text/plain",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "*"
        }
    )

@router.get("/summary")
async def get_progress_summary():
    """
    Récupère un résumé de la progression (sans stream)
    """
    try:
        # Statistiques globales
        from shared.db import VIDEOS_TABLE_NAME
        all_videos = supabase.table(VIDEOS_TABLE_NAME).select("global_status").execute()
        
        status_counts = {}
        for video in all_videos.data:
            status = video["global_status"]
            status_counts[status] = status_counts.get(status, 0) + 1
        
        # Vidéos en cours
        in_progress = supabase.table(VIDEOS_TABLE_NAME).select(
            "id, title, global_status, global_progress, current_stage, last_error"
        ).in_("global_status", ["PENDING", "RUNNING", "RETRYING"]).execute()
        
        # Vidéos en erreur
        failed = supabase.table(VIDEOS_TABLE_NAME).select(
            "id, title, current_stage, last_error, updated_at"
        ).eq("global_status", "ERROR").execute()
        
        return {
            "overview": status_counts,
            "in_progress": in_progress.data,
            "failed": failed.data,
            "total_videos": len(all_videos.data)
        }
        
    except Exception as e:
        return {"error": str(e)}
