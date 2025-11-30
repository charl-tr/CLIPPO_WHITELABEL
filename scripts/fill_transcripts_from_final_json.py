#!/usr/bin/env python3
"""
Script pour remplir la colonne transcript dans Supabase depuis les final.json existants
"""
import sys
from pathlib import Path
import json
import logging

# Ajouter le répertoire parent au path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from shared.db import supabase, VIDEOS_TABLE_NAME

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def fill_transcripts_from_final_json():
    """
    Remplit la colonne transcript dans Supabase depuis les fichiers final.json existants
    """
    logger.info("🚀 Démarrage du remplissage des transcripts depuis final.json...")
    
    # Chemins possibles pour final.json
    final_dir = Path("dataOvirank/transcripts/json/final")
    tmp_base = Path("dataOvirank/tmp")
    
    # Récupérer toutes les vidéos avec merge_status = COMPLETE
    try:
        response = supabase.table(VIDEOS_TABLE_NAME).select("id, title, merge_status").eq("merge_status", "COMPLETE").execute()
        videos = response.data if response.data else []
        logger.info(f"📹 {len(videos)} vidéos avec merge_status = COMPLETE trouvées")
    except Exception as e:
        logger.error(f"❌ Erreur lors de la récupération des vidéos: {e}")
        return
    
    filled_count = 0
    skipped_count = 0
    error_count = 0
    
    for video in videos:
        video_id = video.get("id")
        title = video.get("title", "Sans titre")
        
        if not video_id:
            skipped_count += 1
            continue
        
        # Chercher final.json dans les deux emplacements possibles
        final_file_final = final_dir / f"{video_id}.json"
        final_file_tmp = tmp_base / video_id / "final.json"
        
        final_file = None
        if final_file_final.exists():
            final_file = final_file_final
        elif final_file_tmp.exists():
            final_file = final_file_tmp
        
        if not final_file or not final_file.exists():
            logger.debug(f"⚠️ Pas de final.json trouvé pour {video_id}")
            skipped_count += 1
            continue
        
        # Lire le JSON
        try:
            with open(final_file, 'r', encoding='utf-8') as f:
                transcript_data = json.load(f)
            
            # Vérifier que le JSON contient des segments
            if not transcript_data.get("segments") or len(transcript_data.get("segments", [])) == 0:
                logger.warning(f"⚠️ final.json vide ou invalide pour {video_id}")
                skipped_count += 1
                continue
            
            # Vérifier si transcript existe déjà dans Supabase
            check_response = supabase.table(VIDEOS_TABLE_NAME).select("transcript").eq("id", video_id).single().execute()
            if check_response.data and check_response.data.get("transcript"):
                logger.debug(f"⏭️ Transcript déjà présent pour {video_id}, skip")
                skipped_count += 1
                continue
            
            # Sauvegarder dans Supabase
            result = supabase.table(VIDEOS_TABLE_NAME).update({
                "transcript": transcript_data
            }).eq("id", video_id).execute()
            
            if result.data:
                filled_count += 1
                logger.info(f"✅ Transcript sauvegardé pour {video_id} - {title[:50]}")
            else:
                error_count += 1
                logger.error(f"❌ Échec sauvegarde pour {video_id}")
                
        except json.JSONDecodeError as e:
            logger.error(f"❌ Erreur JSON pour {video_id}: {e}")
            error_count += 1
        except Exception as e:
            logger.error(f"❌ Erreur pour {video_id}: {e}")
            error_count += 1
    
    logger.info("")
    logger.info("=" * 60)
    logger.info(f"📊 Résumé:")
    logger.info(f"   ✅ Transcripts remplis: {filled_count}")
    logger.info(f"   ⏭️  Déjà présents ou skip: {skipped_count}")
    logger.info(f"   ❌ Erreurs: {error_count}")
    logger.info("=" * 60)


if __name__ == "__main__":
    fill_transcripts_from_final_json()

