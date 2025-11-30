import re, json, subprocess, datetime as dt
from fastapi import HTTPException
from supabase import Client
from typing import Dict, Any
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.oauth2.credentials import Credentials
import os
from postgrest.exceptions import APIError
import sys
from pathlib import Path

# Ajouter le chemin racine du projet au sys.path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from shared.db import supabase, VIDEOS_TABLE_NAME

YID = re.compile(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})")

SCOPES = ["https://www.googleapis.com/auth/youtube.readonly"]

def extract_youtube_id(url: str) -> str:
    m = YID.search(url or "")
    if not m:
        raise HTTPException(status_code=400, detail="URL YouTube invalide (impossible d'extraire l'ID).")
    return m.group(1)

def parse_upload_date_yyyymmdd(s: str | None) -> str | None:
    if not s or len(s) != 8:
        return None
    try:
        return dt.datetime.strptime(s, "%Y%m%d").date().isoformat()  # 'YYYY-MM-DD'
    except ValueError:
        return None

def fetch_video_metadata(url: str) -> Dict[str, Any]:
    """Essaye yt-dlp -j, sinon fallback minimal."""
    vid = extract_youtube_id(url)
    fallback = {
        "id": vid,
        "url": url,
        "title": None,
        "thumbnail_url": f"https://img.youtube.com/vi/{vid}/hqdefault.jpg",
        "upload_date": None,
        "global_status": "NEW",
        "global_progress": 0,
        "current_stage": None,
        "message": None,
        "transcript_final": None,
    }
    try:
        p = subprocess.run(["yt-dlp", "-j", url], capture_output=True, text=True, timeout=20, check=True)
        data = json.loads(p.stdout)
        return {
            **fallback,
            "title": data.get("title") or fallback["title"],
            "thumbnail_url": data.get("thumbnail") or fallback["thumbnail_url"],
            "upload_date": parse_upload_date_yyyymmdd(data.get("upload_date")),
        }
    except Exception:
        # On log à l'appelant; on renvoie quand même un minimum pour ne pas bloquer le flux.
        return fallback

def fetch_video_metadata_youtube(video_url: str):
    try:
        youtube = authenticate_youtube()
        video_id = extract_youtube_id(video_url)
        request = youtube.videos().list(part="snippet", id=video_id)
        response = request.execute()

        if "items" in response and len(response["items"]) > 0:
            snippet = response["items"][0]["snippet"]
            upload_date_iso = snippet["publishedAt"]
            upload_date = upload_date_iso.split("T")[0]  # Convertir en YYYY-MM-DD
            return {
                "id": video_id,
                "title": snippet["title"],
                "thumbnail_url": snippet["thumbnails"]["high"]["url"],
                "id_channel": snippet["channelId"],
                "upload_date": upload_date
            }
        else:
            raise HTTPException(status_code=404, detail="Vidéo non trouvée.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur lors de la récupération des informations : {str(e)}")

def authenticate_youtube():
    """Authentifie l'utilisateur et retourne un client YouTube."""
    token_path = "secrets/google/token.json"

    if os.path.exists(token_path):
        credentials = Credentials.from_authorized_user_file(token_path, SCOPES)
    else:
        flow = InstalledAppFlow.from_client_secrets_file(
            "secrets/google/credentials.json", SCOPES
        )
        credentials = flow.run_local_server(port=0)
        with open(token_path, "w") as token_file:
            token_file.write(credentials.to_json())

    youtube = build("youtube", "v3", credentials=credentials)
    return youtube

def extract_video_id(url: str, logger) -> str:
    """Extract the video ID from the YouTube URL."""
    try:
        video_id = extract_youtube_id(url)
        logger.debug(f"Extracted video_id: {video_id}")
        return video_id
    except Exception as e:
        logger.error(f"Failed to extract video ID: {e}")
        raise

def check_video_exists(video_id: str, supabase: Client, logger) -> dict | None:
    """Check if the video already exists in Supabase."""
    try:
        res = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
        logger.debug(f"[check_video_exists] Résultat Supabase pour {video_id}: {res}")
        
        # Vérifier si on a des données
        if hasattr(res, "data") and res.data:
            logger.debug(f"[check_video_exists] ✅ Vidéo {video_id} trouvée dans la base")
            return res.data[0] if isinstance(res.data, list) and len(res.data) > 0 else res.data
        elif hasattr(res, "data") and not res.data:
            logger.debug(f"[check_video_exists] ❌ Aucune donnée retournée pour {video_id}")
            return None
        else:
            # Format inattendu
            logger.warning(f"[check_video_exists] ⚠️ Format de réponse inattendu pour {video_id}: {type(res)}")
            return None
            
    except APIError as e:
        if e.code == "PGRST116":  # Aucun résultat trouvé
            logger.debug(f"[check_video_exists] ✅ Vidéo {video_id} non trouvée (PGRST116)")
            return None  # Retourner None si la vidéo n'existe pas
        else:
            error_msg = str(e) if str(e) else f"APIError code {e.code}"
            logger.error(f"[check_video_exists] ❌ Erreur API Supabase pour {video_id}: {error_msg}")
            raise Exception(f"Erreur Supabase lors de la vérification: {error_msg}") from e
    except Exception as e:
        error_type = type(e).__name__
        error_msg = str(e) if str(e) else f"Exception de type {error_type}"
        logger.error(f"[check_video_exists] ❌ Erreur inattendue pour {video_id}: {error_type} - {error_msg}", exc_info=True)
        raise Exception(f"Erreur lors de la vérification de l'existence de la vidéo {video_id}: {error_type} - {error_msg}") from e

def insert_new_video(video_id: str, url: str, supabase: Client, logger, metadata: dict) -> dict:
    """Insert a new video into Supabase."""
    try:
        # Extraire upload_date depuis metadata (la table n'a pas published_at, seulement upload_date)
        upload_date = metadata.get("upload_date") or metadata.get("published_at")
        
        # Si c'est une date ISO (YYYY-MM-DDTHH:MM:SS), extraire juste la date YYYY-MM-DD
        if upload_date and "T" in str(upload_date):
            upload_date = str(upload_date).split("T")[0]
        
        # Extraire duration depuis metadata (en secondes)
        duration = metadata.get("duration")
        if duration:
            # S'assurer que c'est un nombre (peut être string depuis YouTube API)
            try:
                duration = float(duration)
            except (ValueError, TypeError):
                duration = None
        
        new_video = {
            "id": video_id,
            "url": url,
            "title": metadata.get("title", "Untitled"),  # Default title if not provided
            "thumbnail_url": metadata.get("thumbnail_url"),  # Include thumbnail URL
            "upload_date": upload_date,  # Date d'upload (format date YYYY-MM-DD)
            "duration": duration,  # Durée en secondes (NUMERIC avec décimales)
            "channel_id": metadata.get("id_channel") or metadata.get("channel_id"),  # Support les deux formats
            "global_status": "NEW",
            "audio_status": "NEW",
            "asr_status": "NEW",
            "diar_status": "NEW",
            "merge_status": "NEW",
            "global_progress": 0,
            "audio_progress": 0,
            "asr_progress": 0,
            "diar_progress": 0,
            "merge_progress": 0,
            "diar_needed": False,  # Par défaut, diarization non nécessaire
        }
        
        # Nettoyer les valeurs None pour éviter les erreurs de contrainte NOT NULL
        cleaned_video = {k: v for k, v in new_video.items() if v is not None}
        logger.debug(f"[insert_new_video] Données nettoyées pour insertion: {cleaned_video}")
        
        insert_res = supabase.table(VIDEOS_TABLE_NAME).insert(cleaned_video).execute()
        logger.debug(f"[insert_new_video] Résultat insertion: {insert_res}")
        
        # Vérifier les erreurs Supabase
        if hasattr(insert_res, "error") and insert_res.error:
            error_msg = str(insert_res.error) if insert_res.error else "Erreur Supabase inconnue"
            logger.error(f"[insert_new_video] ❌ Erreur Supabase lors de l'insertion: {error_msg}")
            raise Exception(f"Erreur Supabase lors de l'insertion: {error_msg}")
        
        # Vérifier si les données ont été insérées
        if not hasattr(insert_res, "data") or not insert_res.data:
            logger.warning(f"[insert_new_video] ⚠️ Aucune donnée retournée après insertion pour {video_id}")
            # Ne pas lever d'erreur, peut-être que l'insertion a réussi mais sans retour
        
        logger.info(f"[insert_new_video] ✅ Vidéo {video_id} insérée avec succès")
        return cleaned_video
    except HTTPException:
        raise
    except Exception as e:
        error_type = type(e).__name__
        error_msg = str(e) if str(e) else f"Exception de type {error_type}"
        logger.error(f"[insert_new_video] ❌ Erreur insertion vidéo {video_id}: {error_type} - {error_msg}", exc_info=True)
        raise Exception(f"Erreur lors de l'insertion de la vidéo {video_id}: {error_type} - {error_msg}") from e

def check_and_insert_video(video_id: str, url: str, supabase: Client, logger) -> dict:
    """Check if the video exists in Supabase, and insert it if not."""
    try:
        # Vérifier si la vidéo existe
        res = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
        logger.info(f"Video with ID {video_id} already exists.")
        return {"message": "Video already exists", "data": res}
    except APIError as e:
        if e.code == "PGRST116":  # Aucun résultat trouvé
            logger.info(f"Video with ID {video_id} not found. Inserting new video.")
            # Insérer une nouvelle vidéo
            new_video = {
                "id": video_id,
                "url": url,
                "global_status": "NEW",
                "audio_status": "NEW",
                "asr_status": "NEW",
                "diar_status": "NEW",
                "merge_status": "NEW",
                "global_progress": 0,
                "audio_progress": 0,
                "asr_progress": 0,
                "diar_progress": 0,
                "merge_progress": 0,
            }
            insert_res = supabase.table(VIDEOS_TABLE_NAME).insert(new_video).execute()
            if getattr(insert_res, "error", None):
                logger.error(f"Failed to insert video: {insert_res.error}")
                raise Exception(f"Failed to insert video: {insert_res.error}")
            return {"message": "Video inserted successfully", "data": new_video}
        else:
            logger.error(f"Unexpected error: {e}")
            raise

def process_video_request(url: str, supabase: Client, logger, metadata: dict) -> dict:
    """
    Process a video request:
    - Extract video ID.
    - Check if the video exists in Supabase.
    - Insert a new video if it doesn't exist.
    - Update existing video with metadata if it exists.
    """
    try:
        video_id = extract_video_id(url, logger)
        logger.debug(f"[process_video_request] Video ID extrait: {video_id}")
        
        res = check_video_exists(video_id, supabase, logger)
        logger.debug(f"[process_video_request] Résultat check_video_exists: {res}")

        if res is None:  # Si la vidéo n'existe pas
            logger.info(f"[process_video_request] Video with ID {video_id} not found, proceeding to insert.")
            logger.debug(f"[process_video_request] Métadonnées pour insertion: {metadata}")
            result = insert_new_video(video_id, url, supabase, logger, metadata)
            logger.info(f"[process_video_request] ✅ Vidéo {video_id} insérée avec succès")
            return result

        # Update existing video with metadata
        logger.info(f"[process_video_request] Video with ID {video_id} already exists. Updating metadata.")
        update_data = {
            "title": metadata.get("title"),
            "thumbnail_url": metadata.get("thumbnail_url"),
            "upload_date": metadata.get("upload_date") or metadata.get("published_at"),
            "duration": metadata.get("duration"),
            "channel_id": metadata.get("id_channel"),
        }
        # Nettoyer les valeurs None
        update_data = {k: v for k, v in update_data.items() if v is not None}
        logger.debug(f"[process_video_request] Données de mise à jour: {update_data}")
        
        supabase.table(VIDEOS_TABLE_NAME).update(update_data).eq("id", video_id).execute()
        logger.info(f"[process_video_request] ✅ Vidéo {video_id} mise à jour avec succès")
        return {"message": "Video updated successfully", "data": update_data}

    except HTTPException:
        raise
    except Exception as e:
        error_type = type(e).__name__
        error_msg = str(e) if str(e) else f"Exception de type {error_type}"
        logger.error(f"[process_video_request] ❌ Erreur traitement vidéo {url}: {error_type} - {error_msg}", exc_info=True)
        raise Exception(f"Erreur lors du traitement de la vidéo: {error_type} - {error_msg}") from e

if __name__ == "__main__":
    import logging

    # Configurer le logger
    logger = logging.getLogger("test_video_service")
    logger.setLevel(logging.DEBUG)
    handler = logging.StreamHandler()
    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    # Simuler une URL de vidéo
    video_url = "https://www.youtube.com/watch?v=2L7DP2T50Yk"

    try:
        # Étape 1 : Traiter la vidéo
        logger.info("Processing video request...")
        metadata = fetch_video_metadata(video_url)
        result = process_video_request(video_url, supabase, logger, metadata)
        logger.info(f"Result: {result}")
    except Exception as e:
        logger.critical(f"Critical error: {e}")
