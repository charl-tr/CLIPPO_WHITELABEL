#!/usr/bin/env python3
"""
Script pour vérifier et synchroniser ChromaDB avec Supabase

Vérifie que :
1. Toutes les vidéos avec transcript dans Supabase sont indexées dans ChromaDB
2. Toutes les vidéos indexées dans ChromaDB existent dans Supabase
3. Supprime les entrées orphelines dans ChromaDB
4. Indexe les vidéos manquantes dans ChromaDB
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from shared.db import supabase, VIDEOS_TABLE_NAME
from services.vector_search import list_all_indexed_videos, delete_transcription, CHROMADB_AVAILABLE
from services.auto_indexer import index_video_from_supabase
from dotenv import load_dotenv
import logging

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def sync_chromadb_supabase(dry_run: bool = False, fix_orphans: bool = True, index_missing: bool = True):
    """
    Synchronise ChromaDB avec Supabase
    
    Args:
        dry_run: Si True, affiche seulement ce qui serait fait sans modifier
        fix_orphans: Si True, supprime les vidéos dans ChromaDB qui n'existent plus dans Supabase
        index_missing: Si True, indexe les vidéos avec transcript dans Supabase mais pas dans ChromaDB
    """
    logger.info("=" * 60)
    logger.info("🔄 Synchronisation ChromaDB ↔ Supabase")
    logger.info("=" * 60)
    
    if not CHROMADB_AVAILABLE:
        logger.error("❌ ChromaDB non disponible")
        return
    
    if supabase is None:
        logger.error("❌ Supabase non disponible")
        return
    
    # 1. Récupérer toutes les vidéos avec transcript dans Supabase
    logger.info("\n📊 Étape 1: Récupération des vidéos depuis Supabase...")
    try:
        response = supabase.table(VIDEOS_TABLE_NAME).select("id, title, transcript, merge_status").not_.is_("transcript", "null").execute()
        supabase_videos = {video["id"]: video for video in (response.data if response.data else [])}
        logger.info(f"✅ {len(supabase_videos)} vidéos avec transcript trouvées dans Supabase")
    except Exception as e:
        logger.error(f"❌ Erreur récupération Supabase: {e}")
        return
    
    # 2. Récupérer toutes les vidéos indexées dans ChromaDB
    logger.info("\n📊 Étape 2: Récupération des vidéos depuis ChromaDB...")
    try:
        chromadb_videos = list_all_indexed_videos()
        chromadb_video_ids = {video["video_id"]: video for video in chromadb_videos}
        logger.info(f"✅ {len(chromadb_video_ids)} vidéos indexées dans ChromaDB")
    except Exception as e:
        logger.error(f"❌ Erreur récupération ChromaDB: {e}")
        return
    
    # 3. Identifier les différences
    logger.info("\n📊 Étape 3: Analyse des différences...")
    
    # Vidéos dans Supabase mais pas dans ChromaDB
    missing_in_chromadb = set(supabase_videos.keys()) - set(chromadb_video_ids.keys())
    
    # Vidéos dans ChromaDB mais pas dans Supabase (orphelines)
    orphaned_in_chromadb = set(chromadb_video_ids.keys()) - set(supabase_videos.keys())
    
    # Vidéos dans les deux (synchronisées)
    synced = set(supabase_videos.keys()) & set(chromadb_video_ids.keys())
    
    logger.info(f"✅ Synchronisées: {len(synced)}")
    logger.info(f"⚠️  Manquantes dans ChromaDB: {len(missing_in_chromadb)}")
    logger.info(f"⚠️  Orphelines dans ChromaDB: {len(orphaned_in_chromadb)}")
    
    if missing_in_chromadb:
        logger.info(f"\n📋 Vidéos manquantes dans ChromaDB:")
        for video_id in sorted(missing_in_chromadb)[:10]:  # Afficher les 10 premières
            video = supabase_videos[video_id]
            logger.info(f"  - {video_id}: {video.get('title', 'Sans titre')[:50]}")
        if len(missing_in_chromadb) > 10:
            logger.info(f"  ... et {len(missing_in_chromadb) - 10} autres")
    
    if orphaned_in_chromadb:
        logger.info(f"\n📋 Vidéos orphelines dans ChromaDB (n'existent plus dans Supabase):")
        for video_id in sorted(orphaned_in_chromadb)[:10]:  # Afficher les 10 premières
            video = chromadb_video_ids[video_id]
            logger.info(f"  - {video_id}: {video.get('title', 'Sans titre')[:50]}")
        if len(orphaned_in_chromadb) > 10:
            logger.info(f"  ... et {len(orphaned_in_chromadb) - 10} autres")
    
    # 4. Actions correctives
    if dry_run:
        logger.info("\n🔍 MODE DRY RUN - Aucune modification ne sera effectuée")
    
    indexed_count = 0
    deleted_count = 0
    errors = 0
    
    # 4a. Indexer les vidéos manquantes
    if index_missing and missing_in_chromadb:
        logger.info(f"\n📥 Indexation des vidéos manquantes dans ChromaDB...")
        for video_id in sorted(missing_in_chromadb):
            video = supabase_videos[video_id]
            logger.info(f"  📹 {video_id}: {video.get('title', 'Sans titre')[:50]}")
            
            if not dry_run:
                try:
                    success = index_video_from_supabase(video_id)
                    if success:
                        indexed_count += 1
                        logger.info(f"    ✅ Indexée")
                    else:
                        errors += 1
                        logger.error(f"    ❌ Échec indexation")
                except Exception as e:
                    errors += 1
                    logger.error(f"    ❌ Erreur: {e}")
            else:
                indexed_count += 1
    
    # 4b. Supprimer les vidéos orphelines
    if fix_orphans and orphaned_in_chromadb:
        logger.info(f"\n🗑️  Suppression des vidéos orphelines dans ChromaDB...")
        for video_id in sorted(orphaned_in_chromadb):
            video = chromadb_video_ids[video_id]
            logger.info(f"  📹 {video_id}: {video.get('title', 'Sans titre')[:50]}")
            
            if not dry_run:
                try:
                    success = delete_transcription(video_id)
                    if success:
                        deleted_count += 1
                        logger.info(f"    ✅ Supprimée")
                    else:
                        errors += 1
                        logger.error(f"    ❌ Échec suppression")
                except Exception as e:
                    errors += 1
                    logger.error(f"    ❌ Erreur: {e}")
            else:
                deleted_count += 1
    
    # Résumé final
    logger.info("\n" + "=" * 60)
    logger.info("📊 RÉSUMÉ")
    logger.info("=" * 60)
    logger.info(f"✅ Synchronisées: {len(synced)}")
    if not dry_run:
        logger.info(f"📥 Indexées: {indexed_count}")
        logger.info(f"🗑️  Supprimées: {deleted_count}")
        logger.info(f"❌ Erreurs: {errors}")
    else:
        logger.info(f"📥 [DRY RUN] Seraient indexées: {indexed_count}")
        logger.info(f"🗑️  [DRY RUN] Seraient supprimées: {deleted_count}")
    
    logger.info("=" * 60)
    
    if dry_run:
        logger.info("\n💡 Pour appliquer les corrections, relancez sans --dry-run")
    else:
        logger.info("\n✅ Synchronisation terminée!")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Synchronise ChromaDB avec Supabase")
    parser.add_argument("--dry-run", action="store_true", help="Mode dry-run : affiche ce qui serait fait sans modifier")
    parser.add_argument("--no-fix-orphans", action="store_true", help="Ne pas supprimer les vidéos orphelines")
    parser.add_argument("--no-index-missing", action="store_true", help="Ne pas indexer les vidéos manquantes")
    
    args = parser.parse_args()
    
    sync_chromadb_supabase(
        dry_run=args.dry_run,
        fix_orphans=not args.no_fix_orphans,
        index_missing=not args.no_index_missing
    )

