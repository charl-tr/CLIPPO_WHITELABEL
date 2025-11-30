#!/usr/bin/env python3
"""
Script pour corriger les vidéos avec merge_status = COMPLETE mais sans transcript dans Supabase.

Ce script :
1. Trouve toutes les vidéos avec merge_status = COMPLETE mais transcript IS NULL
2. Vérifie si final.json existe localement
3. Si oui, charge le transcript depuis final.json et le sauvegarde dans Supabase
4. Si non, marque le merge comme incomplet (merge_status = NEW) pour relancer le traitement
"""

import sys
import os
import json
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from shared.db import supabase, VIDEOS_TABLE_NAME
from dotenv import load_dotenv
import logging

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def find_videos_without_transcript():
    """
    Trouve toutes les vidéos avec merge_status = COMPLETE mais sans transcript
    """
    try:
        if supabase is None:
            logger.error("❌ Supabase non disponible")
            return []
        
        # Récupérer toutes les vidéos avec merge_status = COMPLETE
        response = supabase.table(VIDEOS_TABLE_NAME).select("id, title, merge_status, transcript").eq("merge_status", "COMPLETE").execute()
        
        if not response.data:
            logger.info("✅ Aucune vidéo avec merge_status = COMPLETE trouvée")
            return []
        
        # Filtrer celles sans transcript
        videos_without_transcript = [
            video for video in response.data 
            if not video.get("transcript") or video.get("transcript") is None
        ]
        
        logger.info(f"📊 {len(videos_without_transcript)} vidéo(s) avec merge_status = COMPLETE mais sans transcript")
        return videos_without_transcript
        
    except Exception as e:
        logger.error(f"❌ Erreur lors de la recherche des vidéos: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return []


def load_final_json(video_id: str, base_dir: str = "dataOvirank") -> dict | None:
    """
    Charge le fichier final.json pour une vidéo donnée
    
    Cherche dans :
    - dataOvirank/tmp/<video_id>/final.json
    - dataOvirank/transcripts/json/final/<video_id>.json
    """
    paths_to_try = [
        Path(base_dir) / "tmp" / video_id / "final.json",
        Path(base_dir) / "transcripts" / "json" / "final" / f"{video_id}.json",
        Path("data") / "tmp" / video_id / "final.json",  # Ancien chemin
    ]
    
    for path in paths_to_try:
        if path.exists():
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    logger.info(f"✅ final.json trouvé pour {video_id} : {path}")
                    return data
            except Exception as e:
                logger.warning(f"⚠️ Erreur lors de la lecture de {path}: {e}")
                continue
    
    logger.warning(f"⚠️ Aucun final.json trouvé pour {video_id}")
    return None


def save_transcript_to_supabase(video_id: str, transcript_data: dict) -> bool:
    """
    Sauvegarde le transcript dans Supabase
    """
    try:
        if supabase is None:
            logger.error("❌ Supabase non disponible")
            return False
        
        result = supabase.table(VIDEOS_TABLE_NAME).update({
            "transcript": transcript_data
        }).eq("id", video_id).execute()
        
        if result.data:
            logger.info(f"✅ Transcript sauvegardé dans Supabase pour {video_id}")
            return True
        else:
            logger.error(f"❌ Aucune donnée retournée lors de la sauvegarde pour {video_id}")
            return False
            
    except Exception as e:
        logger.error(f"❌ Erreur lors de la sauvegarde du transcript pour {video_id}: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def mark_merge_as_incomplete(video_id: str) -> bool:
    """
    Marque le merge comme incomplet (NEW) pour permettre de relancer le traitement
    """
    try:
        if supabase is None:
            logger.error("❌ Supabase non disponible")
            return False
        
        result = supabase.table(VIDEOS_TABLE_NAME).update({
            "merge_status": "NEW",
            "merge_progress": 0,
            "global_status": "RUNNING",  # On garde RUNNING car les autres étapes sont peut-être complètes
            "last_error": "Transcript manquant - merge à relancer"
        }).eq("id", video_id).execute()
        
        if result.data:
            logger.info(f"✅ Merge marqué comme incomplet pour {video_id}")
            return True
        else:
            logger.error(f"❌ Aucune donnée retournée lors de la mise à jour pour {video_id}")
            return False
            
    except Exception as e:
        logger.error(f"❌ Erreur lors de la mise à jour pour {video_id}: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def fix_missing_transcripts(dry_run: bool = False):
    """
    Corrige toutes les vidéos avec merge_status = COMPLETE mais sans transcript
    
    Args:
        dry_run: Si True, affiche seulement ce qui serait fait sans modifier
    """
    logger.info("=" * 60)
    logger.info("🔧 Correction des transcripts manquants")
    logger.info("=" * 60)
    
    if supabase is None:
        logger.error("❌ Supabase non disponible. Vérifiez vos credentials dans .env")
        return
    
    videos = find_videos_without_transcript()
    
    if not videos:
        logger.info("✅ Aucune vidéo à corriger")
        return
    
    logger.info(f"\n📋 {len(videos)} vidéo(s) à traiter:\n")
    for video in videos:
        logger.info(f"  - {video.get('id')}: {video.get('title', 'Sans titre')}")
    
    if dry_run:
        logger.info("\n🔍 MODE DRY RUN - Aucune modification ne sera effectuée\n")
    
    fixed = 0
    marked_incomplete = 0
    errors = 0
    
    for video in videos:
        video_id = video.get("id")
        video_title = video.get("title", "Sans titre")
        
        logger.info(f"\n📹 Traitement de {video_id}: {video_title}")
        
        # Chercher final.json localement
        transcript_data = load_final_json(video_id)
        
        if transcript_data:
            # Vérifier que le transcript a bien des segments
            if transcript_data.get("segments") and len(transcript_data.get("segments", [])) > 0:
                if not dry_run:
                    if save_transcript_to_supabase(video_id, transcript_data):
                        fixed += 1
                    else:
                        errors += 1
                else:
                    logger.info(f"  ✅ [DRY RUN] Sauvegarderait le transcript depuis final.json")
                    fixed += 1
            else:
                logger.warning(f"  ⚠️ final.json trouvé mais sans segments valides")
                if not dry_run:
                    if mark_merge_as_incomplete(video_id):
                        marked_incomplete += 1
                    else:
                        errors += 1
                else:
                    logger.info(f"  ✅ [DRY RUN] Marquerait le merge comme incomplet (pas de segments)")
                    marked_incomplete += 1
        else:
            # Pas de final.json trouvé, marquer comme incomplet
            logger.warning(f"  ⚠️ Aucun final.json trouvé")
            if not dry_run:
                if mark_merge_as_incomplete(video_id):
                    marked_incomplete += 1
                else:
                    errors += 1
            else:
                logger.info(f"  ✅ [DRY RUN] Marquerait le merge comme incomplet (pas de final.json)")
                marked_incomplete += 1
    
    logger.info("\n" + "=" * 60)
    logger.info("📊 RÉSUMÉ")
    logger.info("=" * 60)
    logger.info(f"✅ Transcripts sauvegardés: {fixed}")
    logger.info(f"⚠️  Merges marqués comme incomplets: {marked_incomplete}")
    logger.info(f"❌ Erreurs: {errors}")
    logger.info(f"📋 Total traité: {len(videos)}")
    
    if dry_run:
        logger.info("\n💡 Pour appliquer les corrections, relancez sans --dry-run")
    else:
        logger.info("\n✅ Correction terminée!")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Corrige les vidéos avec merge_status = COMPLETE mais sans transcript")
    parser.add_argument("--dry-run", action="store_true", help="Mode dry-run : affiche ce qui serait fait sans modifier")
    
    args = parser.parse_args()
    
    fix_missing_transcripts(dry_run=args.dry_run)

