#!/usr/bin/env python3
"""
Script pour indexer toutes les vidéos existantes dans ChromaDB
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).resolve().parent.parent))

import os
import json
import logging
from dotenv import load_dotenv
from shared.db import supabase, VIDEOS_TABLE_NAME
from services.vector_search import index_transcription
from services.auto_indexer import index_video_from_supabase

load_dotenv()

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def extract_text_from_transcript(transcript_path: str) -> str:
    """Extrait le texte complet d'un fichier de transcription JSON"""
    try:
        with open(transcript_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # Extraire le texte des segments
        full_text = " ".join([
            word.get("w", "") 
            for segment in data.get("segments", [])
            for word in segment.get("words", [])
        ])
        
        return full_text
    except Exception as e:
        logger.error(f"Erreur lecture {transcript_path}: {e}")
        return ""


def index_all_videos():
    """Indexe toutes les vidéos qui ont un transcript (depuis Supabase en priorité)"""
    logger.info("🚀 Démarrage de l'indexation dans ChromaDB...")
    
    # Récupérer toutes les vidéos avec transcript depuis Supabase
    try:
        response = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("merge_status", "COMPLETE").not_.is_("transcript", "null").execute()
        videos = response.data if response.data else []
        logger.info(f"📹 {len(videos)} vidéos avec transcript trouvées dans Supabase")
    except Exception as e:
        logger.error(f"❌ Erreur récupération vidéos: {e}")
        return
    
    indexed_count = 0
    skipped_count = 0
    error_count = 0
    
    # Indexer chaque vidéo depuis Supabase
    for video_data in videos:
        video_id = video_data.get("id")
        if not video_id:
            skipped_count += 1
            continue
        
        try:
            # Utiliser le service auto_indexer qui récupère depuis Supabase
            success = index_video_from_supabase(video_id)
            
            if success:
                indexed_count += 1
                logger.info(f"✅ Indexée: {video_id} - {video_data.get('title', 'Sans titre')[:50]}")
            else:
                error_count += 1
                logger.error(f"❌ Échec indexation: {video_id}")
                
        except Exception as e:
            error_count += 1
            logger.error(f"❌ Erreur indexation {video_id}: {e}")
    
    # Résumé
    logger.info("")
    logger.info("=" * 50)
    logger.info("📊 RÉSUMÉ DE L'INDEXATION")
    logger.info("=" * 50)
    logger.info(f"✅ Indexées: {indexed_count}")
    logger.info(f"⏭️ Skippées: {skipped_count}")
    logger.info(f"❌ Erreurs: {error_count}")
    logger.info(f"📹 Total: {indexed_count + skipped_count + error_count}")
    logger.info("=" * 50)


if __name__ == "__main__":
    index_all_videos()

