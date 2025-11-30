"""
Service pour rafraîchir les métadonnées d'une vidéo depuis YouTube
"""
import json
import subprocess
import re
import logging
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime

from shared.db import supabase, VIDEOS_TABLE_NAME

logger = logging.getLogger("video_refresh")

YID = re.compile(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})")


def extract_youtube_id(url: str) -> str:
    """Extrait l'ID YouTube depuis une URL"""
    m = YID.search(url or "")
    if not m:
        raise ValueError("URL YouTube invalide")
    return m.group(1)


def parse_duration_iso8601(duration_str: str) -> Optional[float]:
    """
    Parse une durée ISO 8601 (PT1H2M30S) en secondes
    Exemples:
    - PT1H2M30S -> 3750.0
    - PT5M30S -> 330.0
    - PT30S -> 30.0
    """
    try:
        match = re.match(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', duration_str)
        if not match:
            return None
        
        hours = int(match.group(1) or 0)
        minutes = int(match.group(2) or 0)
        seconds = int(match.group(3) or 0)
        
        return hours * 3600 + minutes * 60 + seconds
    except Exception as e:
        logger.warning(f"Erreur parsing duration {duration_str}: {e}")
        return None


def fetch_video_metadata_from_youtube(video_id: str, url: str) -> Dict[str, Any]:
    """
    Récupère les métadonnées complètes d'une vidéo depuis YouTube avec yt-dlp
    Retourne un dict avec toutes les infos disponibles
    """
    try:
        # Utiliser yt-dlp pour récupérer toutes les infos
        cmd = ["yt-dlp", "-j", "--no-warnings", url]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            check=True
        )
        
        data = json.loads(result.stdout)
        
        # Extraire les infos pertinentes
        metadata = {
            "title": data.get("title"),
            "thumbnail_url": data.get("thumbnail"),
            "channel_id": data.get("channel_id"),
            "channel": data.get("channel"),
            "uploader_id": data.get("uploader_id"),
        }
        
        # Parser la durée (en secondes, NUMERIC avec décimales)
        duration_str = data.get("duration")
        if duration_str:
            if isinstance(duration_str, (int, float)):
                # Garder comme float pour NUMERIC
                metadata["duration"] = float(duration_str)
            elif isinstance(duration_str, str):
                # Essayer de parser ISO 8601
                parsed = parse_duration_iso8601(duration_str)
                if parsed is not None:
                    metadata["duration"] = float(parsed)
                else:
                    # Essayer de convertir directement
                    try:
                        metadata["duration"] = float(duration_str)
                    except:
                        pass
        
        # Parser la date de publication
        upload_date = data.get("upload_date")
        published_at = data.get("published_at") or data.get("release_date")
        
        if upload_date:
            # Format YYYYMMDD -> YYYY-MM-DD
            if len(str(upload_date)) == 8:
                try:
                    date_obj = datetime.strptime(str(upload_date), "%Y%m%d")
                    metadata["upload_date"] = date_obj.strftime("%Y-%m-%d")
                except:
                    pass
        
        if published_at:
            # Format ISO 8601 complet
            try:
                # S'assurer que c'est au format ISO 8601
                if isinstance(published_at, str):
                    # Si c'est déjà au bon format
                    if "T" in published_at:
                        metadata["published_at"] = published_at
                    else:
                        # Essayer de parser différents formats
                        for fmt in ["%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y%m%d"]:
                            try:
                                date_obj = datetime.strptime(published_at, fmt)
                                metadata["published_at"] = date_obj.isoformat() + "Z"
                                break
                            except:
                                continue
            except Exception as e:
                logger.warning(f"Erreur parsing published_at {published_at}: {e}")
        
        return metadata
        
    except subprocess.TimeoutExpired:
        logger.error(f"Timeout lors de la récupération des métadonnées pour {video_id}")
        raise Exception("Timeout lors de la récupération des métadonnées")
    except subprocess.CalledProcessError as e:
        logger.error(f"Erreur yt-dlp pour {video_id}: {e.stderr}")
        raise Exception(f"Vidéo non trouvée ou inaccessible: {e.stderr}")
    except json.JSONDecodeError as e:
        logger.error(f"Erreur parsing JSON pour {video_id}: {e}")
        raise Exception("Erreur lors du parsing des métadonnées")
    except Exception as e:
        logger.error(f"Erreur inattendue pour {video_id}: {e}")
        raise


def compare_and_update_video(video_id: str, current_data: Dict[str, Any], new_metadata: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """
    Compare les données actuelles avec les nouvelles métadonnées
    et retourne les updates à faire + les changements détectés
    
    Retourne: (updates_dict, changes_list)
    - updates_dict: dict des champs à mettre à jour
    - changes_list: liste des messages de changements (seulement si remplacement, pas si remplissage NULL)
    """
    updates = {}
    changes = []
    
    # Champs à comparer
    fields_to_check = {
        "title": "Titre",
        "thumbnail_url": "Miniature",
        "channel_id": "ID Chaîne",
        "duration": "Durée",
        "published_at": "Date de publication",
        "upload_date": "Date d'upload"
    }
    
    for field, label in fields_to_check.items():
        current_value = current_data.get(field)
        new_value = new_metadata.get(field)
        
        if new_value is None:
            continue  # Pas de nouvelle valeur disponible
        
        # Pour duration, s'assurer que c'est un float pour NUMERIC
        if field == "duration" and new_value is not None:
            new_value = float(new_value)
        
        # Si le champ actuel est NULL, on le remplit (pas de changement à signaler)
        if current_value is None:
            updates[field] = new_value
            continue
        
        # Si les valeurs sont différentes, c'est un remplacement (changement à signaler)
        # Pour duration, comparer avec une tolérance pour éviter les problèmes de précision flottante
        if field == "duration":
            current_float = float(current_value) if current_value is not None else None
            new_float = float(new_value) if new_value is not None else None
            if abs(current_float - new_float) > 0.01:  # Tolérance de 0.01 seconde
                updates[field] = new_value
                changes.append(f"{label}: '{current_value}' → '{new_value}'")
        elif str(current_value) != str(new_value):
            updates[field] = new_value
            changes.append(f"{label}: '{current_value}' → '{new_value}'")
    
    return updates, changes


def refresh_video_metadata(video_id: str) -> Dict[str, Any]:
    """
    Rafraîchit les métadonnées d'une vidéo depuis YouTube
    
    Retourne:
    {
        "success": bool,
        "video_id": str,
        "updated": bool,
        "changes": List[str],  # Liste des changements (remplacements seulement)
        "updates": Dict,  # Champs mis à jour
        "error": Optional[str]
    }
    """
    try:
        # Récupérer les données actuelles de la vidéo
        response = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
        
        if not response.data:
            return {
                "success": False,
                "video_id": video_id,
                "error": "Vidéo non trouvée dans la base de données"
            }
        
        # response.data est déjà un dict avec .single(), pas une liste
        current_data = response.data
        url = current_data.get("url")
        
        if not url:
            return {
                "success": False,
                "video_id": video_id,
                "error": "URL de la vidéo manquante"
            }
        
        # Récupérer les nouvelles métadonnées depuis YouTube
        new_metadata = fetch_video_metadata_from_youtube(video_id, url)
        
        # Comparer et déterminer les updates
        updates, changes = compare_and_update_video(video_id, current_data, new_metadata)
        
        # Mettre à jour la base de données si nécessaire
        if updates:
            supabase.table(VIDEOS_TABLE_NAME).update(updates).eq("id", video_id).execute()
            
            return {
                "success": True,
                "video_id": video_id,
                "video_title": current_data.get("title", video_id),
                "updated": True,
                "changes": changes,
                "updates": updates,
                "message": f"{len(changes)} changement(s) détecté(s)" if changes else "Métadonnées mises à jour (remplissage de champs vides)"
            }
        else:
            return {
                "success": True,
                "video_id": video_id,
                "video_title": current_data.get("title", video_id),
                "updated": False,
                "changes": [],
                "updates": {},
                "message": "Aucun changement détecté"
            }
            
    except Exception as e:
        logger.error(f"Erreur lors du refresh de {video_id}: {e}")
        return {
            "success": False,
            "video_id": video_id,
            "error": str(e),
            "updated": False
        }

