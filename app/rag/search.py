"""
Search Module
Recherche vectorielle dans ChromaDB avec cache
"""
import os
import time
import logging
from typing import List, Dict, Any, Optional
from functools import lru_cache

logger = logging.getLogger(__name__)

# Cache simple in-memory (peut être remplacé par Redis)
_search_cache: Dict[str, tuple] = {}  # query -> (results, timestamp)

# ChromaDB
try:
    import chromadb
    chroma_path = os.path.join(os.getcwd(), "data", "chromadb")
    os.makedirs(chroma_path, exist_ok=True)
    chroma_client = chromadb.PersistentClient(path=chroma_path)
    collection = chroma_client.get_or_create_collection(
        name="video_transcriptions",
        metadata={"description": "Transcriptions de vidéos YouTube"}
    )
    CHROMADB_AVAILABLE = True
except ImportError:
    logger.warning("[RAG/search] ChromaDB non disponible")
    chroma_client = None
    collection = None
    CHROMADB_AVAILABLE = False


def search(
    query: str,
    top_k: int = 50,
    use_cache: bool = True,
    cache_ttl: int = 300,  # 5 minutes
    video_ids: Optional[List[str]] = None  # Scope: liste de video_ids pour filtrer la recherche
) -> List[Dict[str, Any]]:
    """
    Recherche vectorielle dans ChromaDB.
    
    Args:
        query: Requête de recherche (reformulée)
        top_k: Nombre maximum de passages à retourner
        use_cache: Utiliser le cache si disponible
        cache_ttl: Durée de vie du cache en secondes
    
    Returns:
        Liste de passages avec: id, text, score, video_id, timestamp, metadata
    """
    t0 = time.time()
    
    # Construire la clé de cache (inclure video_ids dans la clé)
    cache_key = f"{query}_{','.join(sorted(video_ids or []))}"
    
    # Vérifier le cache
    if use_cache and cache_key in _search_cache:
        results, cached_time = _search_cache[cache_key]
        if time.time() - cached_time < cache_ttl:
            duration = time.time() - t0
            logger.info(f"[RAG/search] Cache hit pour '{query[:50]}...' (scope: {len(video_ids or [])} vidéos) in {duration:.3f}s")
            return results
    
    if not CHROMADB_AVAILABLE:
        logger.warning("[RAG/search] ChromaDB non disponible")
        return []
    
    try:
        # Construire le filtre where si video_ids fourni
        if video_ids and len(video_ids) > 0:
            if len(video_ids) == 1:
                # Un seul video_id : requête simple avec filtre
                results_raw = collection.query(
                    query_texts=[query],
                    n_results=top_k,
                    where={"video_id": video_ids[0]}
                )
            else:
                # Plusieurs vidéos : faire plusieurs requêtes et fusionner
                all_results = {"ids": [[]], "metadatas": [[]], "documents": [[]], "distances": [[]]}
                
                for vid in video_ids:
                    try:
                        vid_results = collection.query(
                            query_texts=[query],
                            n_results=top_k,
                            where={"video_id": vid}
                        )
                        if vid_results.get("ids") and len(vid_results["ids"][0]) > 0:
                            all_results["ids"][0].extend(vid_results["ids"][0])
                            all_results["metadatas"][0].extend(vid_results["metadatas"][0])
                            all_results["documents"][0].extend(vid_results["documents"][0])
                            all_results["distances"][0].extend(vid_results["distances"][0])
                    except Exception as e:
                        logger.warning(f"[RAG/search] Erreur requête pour {vid}: {e}")
                
                # Trier par distance (meilleur en premier)
                if all_results["distances"][0]:
                    sorted_indices = sorted(range(len(all_results["distances"][0])), 
                                           key=lambda i: all_results["distances"][0][i])
                    all_results["ids"][0] = [all_results["ids"][0][i] for i in sorted_indices]
                    all_results["metadatas"][0] = [all_results["metadatas"][0][i] for i in sorted_indices]
                    all_results["documents"][0] = [all_results["documents"][0][i] for i in sorted_indices]
                    all_results["distances"][0] = [all_results["distances"][0][i] for i in sorted_indices]
                
                results_raw = all_results
        else:
            # Recherche ChromaDB normale (sans filtre)
            results_raw = collection.query(
                query_texts=[query],
                n_results=top_k
            )
        
        # Formater les résultats
        passages = []
        if results_raw.get("ids") and len(results_raw["ids"]) > 0:
            for i in range(len(results_raw["ids"][0])):
                segment_id = results_raw["ids"][0][i]
                metadata = results_raw["metadatas"][0][i] if results_raw.get("metadatas") else {}
                text = results_raw["documents"][0][i] if results_raw.get("documents") else ""
                distance = results_raw["distances"][0][i] if results_raw.get("distances") else 1.0
                
                # Convertir distance en score (similarité)
                score = 1.0 - distance if distance <= 1.0 else max(0.0, 1.0 - (distance / 2.0))
                
                # Extraire video_id depuis segment_id ou metadata
                video_id = metadata.get("video_id", "")
                if not video_id and "_seg_" in segment_id:
                    video_id = segment_id.split("_seg_")[0]
                
                # Extraire timestamp
                segment_start = metadata.get("segment_start", 0)
                
                passages.append({
                    "id": segment_id,
                    "text": text,
                    "score": score,
                    "video_id": video_id,
                    "timestamp": segment_start,
                    "metadata": {
                        "title": metadata.get("title", ""),
                        "url": metadata.get("url", ""),
                        "duration": metadata.get("duration", 0)
                    }
                })
        
        # Trier par score décroissant
        passages.sort(key=lambda x: x["score"], reverse=True)
        
        # Mettre en cache (avec video_ids dans la clé)
        if use_cache:
            _search_cache[cache_key] = (passages, time.time())
        
        duration = time.time() - t0
        logger.info(f"[RAG/search] {len(passages)} passages trouvés in {duration:.2f}s")
        
        return passages
        
    except Exception as e:
        logger.error(f"[RAG/search] Erreur: {e}")
        return []


def clear_cache():
    """Vide le cache de recherche"""
    global _search_cache
    _search_cache.clear()
    logger.info("[RAG/search] Cache vidé")

