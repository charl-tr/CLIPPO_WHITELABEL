#!/usr/bin/env python3
"""
Script de test pour le pipeline RAG
Permet de tester et déboguer le système RAG étape par étape
"""
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

import os
from dotenv import load_dotenv
import logging

load_dotenv()

# Configuration du logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Activer DEBUG pour voir tous les détails
os.environ["DEBUG"] = "true"

from app.agent.orchestrator import process

def test_rag(query: str, video_ids: list = None):
    """
    Teste le pipeline RAG complet
    
    Args:
        query: Question à tester
        video_ids: Liste optionnelle de video_ids pour le scope
    """
    print("=" * 80)
    print(f"🧪 TEST RAG")
    print("=" * 80)
    print(f"📝 Question: {query}")
    if video_ids:
        print(f"🎯 Scope: {len(video_ids)} vidéo(s) - {', '.join(video_ids[:3])}{'...' if len(video_ids) > 3 else ''}")
    else:
        print(f"🎯 Scope: Toutes les vidéos")
    print("=" * 80)
    print()
    
    try:
        print("⏳ Appel du pipeline RAG...")
        result = process(
            user_query=query,
            session_id=None,
            video_ids=video_ids
        )
        print("✅ Pipeline terminé")
        
        print("\n" + "=" * 80)
        print("✅ RÉSULTAT")
        print("=" * 80)
        print(f"📝 Réponse ({len(result.get('answer', ''))} caractères):")
        print("-" * 80)
        print(result.get('answer', 'Aucune réponse'))
        print("-" * 80)
        
        sources = result.get('sources', [])
        print(f"\n📚 Sources trouvées: {len(sources)}")
        for i, source in enumerate(sources, 1):
            print(f"\n  [{i}] {source.get('metadata', {}).get('title', 'Sans titre')}")
            print(f"      Video ID: {source.get('video_id', 'N/A')}")
            print(f"      Timestamp: {source.get('timestamp', 0):.0f}s")
            print(f"      Extrait: {source.get('text_excerpt', '')[:100]}...")
        
        debug = result.get('debug', {})
        if debug:
            print("\n" + "=" * 80)
            print("🔍 DEBUG INFO")
            print("=" * 80)
            print(f"Requête reformulée: {debug.get('rewritten_query', 'N/A')}")
            print(f"Passages trouvés: {debug.get('passages_found', 0)}")
            print(f"Passages rerankés: {debug.get('reranked_count', 0)}")
            print(f"Passages validés: {debug.get('validated_count', 0)}")
            print(f"Sources finales: {debug.get('sources_count', 0)}")
            print(f"Durée totale: {debug.get('total_duration', 0):.2f}s")
            print(f"RAG activé: {debug.get('needs_rag', False)}")
        
        print("\n" + "=" * 80)
        return result
        
    except Exception as e:
        print(f"\n❌ ERREUR: {e}")
        import traceback
        traceback.print_exc()
        return None


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Teste le pipeline RAG")
    parser.add_argument("query", help="Question à tester")
    parser.add_argument("--video-ids", nargs="+", help="Liste de video_ids pour le scope (optionnel)")
    
    args = parser.parse_args()
    
    test_rag(args.query, args.video_ids)

