from typing import List, Dict, Any, Optional
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

# ChromaDB (optionnel)
try:
    import chromadb
    from chromadb.config import Settings
    
    # Client ChromaDB (persistant)
    chroma_path = os.path.join(os.getcwd(), "data", "chromadb")
    os.makedirs(chroma_path, exist_ok=True)
    
    client = chromadb.PersistentClient(path=chroma_path)
    
    # Collection pour les transcriptions
    collection = client.get_or_create_collection(
        name="video_transcriptions",
        metadata={"description": "Transcriptions de vidéos YouTube"}
    )
    CHROMADB_AVAILABLE = True
except ImportError:
    logger.warning("Module 'chromadb' non installé. Les fonctionnalités de recherche vectorielle ne seront pas disponibles.")
    client = None
    collection = None
    CHROMADB_AVAILABLE = False


def index_transcription(
    video_id: str,
    transcription_text: str,
    metadata: Dict[str, Any],
    final_json_path: Optional[str] = None,
    segments_data: Optional[List[Dict[str, Any]]] = None
) -> bool:
    """
    Indexe une transcription dans ChromaDB par segments (chunks) pour une meilleure précision
    
    Args:
        video_id: ID de la vidéo
        transcription_text: Texte de la transcription complète (fallback si pas de segments)
        metadata: Métadonnées (title, url, duration, etc.)
        final_json_path: Chemin vers le fichier final.json avec segments (optionnel mais recommandé)
        segments_data: Liste de segments directement (prioritaire sur final_json_path)
    
    Returns:
        bool: True si succès
    """
    if not CHROMADB_AVAILABLE:
        logger.warning("ChromaDB non disponible, indexation ignorée")
        return False
    
    try:
        # Supprimer toutes les anciennes entrées pour cette vidéo
        try:
            # Supprimer par préfixe video_id (format: video_id_segment_index)
            existing = collection.get(where={"video_id": video_id})
            if existing and existing.get("ids"):
                collection.delete(ids=existing["ids"])
        except Exception as e:
            logger.debug(f"Aucune entrée existante à supprimer pour {video_id}: {e}")
        
        documents = []
        metadatas_list = []
        ids_list = []
        
        segments_to_index = None
        
        # Priorité 1: Utiliser segments_data si fourni
        if segments_data:
            segments_to_index = segments_data
            logger.debug(f"Utilisation de segments_data fourni pour {video_id}: {len(segments_to_index)} segments")
        # Priorité 2: Lire depuis final_json_path si disponible
        elif final_json_path and os.path.exists(final_json_path):
            try:
                import json
                with open(final_json_path, "r", encoding="utf-8") as f:
                    final_data = json.load(f)
                
                segments_to_index = final_data.get("segments", [])
                logger.debug(f"Segments lus depuis final.json pour {video_id}: {len(segments_to_index)} segments")
            except Exception as e:
                logger.warning(f"⚠️ Erreur lecture final.json, fallback sur texte complet: {e}")
                segments_to_index = None
        
        # Indexer les segments si disponibles
        if segments_to_index:
            # Indexer chaque segment comme un chunk séparé
            for idx, segment in enumerate(segments_to_index):
                segment_text = segment.get("text", "").strip()
                if not segment_text or len(segment_text) < 10:
                    continue
                
                start_time = segment.get("start", 0)
                end_time = segment.get("end", 0)
                
                # ID unique pour chaque segment: video_id_segment_index
                segment_id = f"{video_id}_seg_{idx}"
                
                documents.append(segment_text)
                metadatas_list.append({
                    "video_id": video_id,
                    "title": metadata.get("title", ""),
                    "url": metadata.get("url", ""),
                    "duration": metadata.get("duration", 0),
                    "timestamp": metadata.get("timestamp", ""),
                    "segment_start": start_time,
                    "segment_end": end_time,
                    "segment_index": idx,
                })
                ids_list.append(segment_id)
            
            logger.info(f"✅ Indexation par segments: {len(documents)} segments pour {video_id}")
        else:
            # Fallback: indexer le texte complet
            documents = [transcription_text]
            metadatas_list = [{
                "video_id": video_id,
                "title": metadata.get("title", ""),
                "url": metadata.get("url", ""),
                "duration": metadata.get("duration", 0),
                "timestamp": metadata.get("timestamp", ""),
                "segment_start": 0,
                "segment_end": metadata.get("duration", 0),
                "segment_index": -1,
            }]
            ids_list = [video_id]
            logger.info(f"✅ Indexation complète (pas de segments) pour {video_id}")
            # Fallback: indexer le texte complet
            documents = [transcription_text]
            metadatas_list = [{
                "video_id": video_id,
                "title": metadata.get("title", ""),
                "url": metadata.get("url", ""),
                "duration": metadata.get("duration", 0),
                "timestamp": metadata.get("timestamp", ""),
                "segment_start": 0,
                "segment_end": metadata.get("duration", 0),
                "segment_index": -1,
            }]
            ids_list = [video_id]
        
        if documents:
            collection.add(
                documents=documents,
                metadatas=metadatas_list,
                ids=ids_list
            )
            logger.info(f"✅ Transcription indexée pour {video_id} ({len(documents)} chunks)")
            return True
        else:
            logger.warning(f"⚠️ Aucun document à indexer pour {video_id}")
            return False
            
    except Exception as e:
        logger.error(f"❌ Erreur lors de l'indexation: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def _find_segments_with_text(final_json_path: str, query_lower: str, max_segments: int = 3) -> List[Dict[str, Any]]:
    """
    Trouve les segments pertinents dans un fichier final.json en cherchant le texte de la requête
    
    Returns:
        Liste de segments avec leurs timestamps (start, end, text)
    """
    try:
        import json
        with open(final_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        segments = data.get("segments", [])
        matching_segments = []
        
        for seg in segments:
            text = seg.get("text", "").lower()
            if query_lower in text:
                matching_segments.append({
                    "start": seg.get("start", 0),
                    "end": seg.get("end", 0),
                    "text": seg.get("text", ""),
                })
                if len(matching_segments) >= max_segments:
                    break
        
        return matching_segments
    except Exception as e:
        logger.debug(f"Erreur lors de la recherche de segments dans {final_json_path}: {e}")
        return []


def search_transcriptions(
    query: str,
    n_results: int = 5,
    filter_metadata: Optional[Dict[str, Any]] = None,
    video_ids: Optional[List[str]] = None,
    similarity_threshold: float = 0.7  # Seuil de similarité (0.7 = 70% de similarité minimum)
) -> List[Dict[str, Any]]:
    """
    Recherche dans les transcriptions avec ChromaDB par segments
    Filtre intelligemment selon la pertinence (cosine similarity)
    
    Args:
        query: Texte de recherche
        n_results: Nombre maximum de vidéos à retourner (peut être moins si pas assez pertinent)
        filter_metadata: Filtres optionnels (ex: {"video_id": "..."}) - pour un seul video_id
        video_ids: Liste de video_ids pour filtrer la recherche sur plusieurs vidéos spécifiques
        similarity_threshold: Seuil de similarité minimum (0.0-1.0). Plus élevé = plus strict
    
    Returns:
        Liste de résultats avec métadonnées et timestamps des segments pertinents
        Seulement les résultats pertinents (distance < seuil)
    """
    if not CHROMADB_AVAILABLE:
        logger.warning("ChromaDB non disponible, recherche impossible")
        return []
    
    try:
        # Construire le filtre where pour ChromaDB
        where = None
        
        # Si video_ids est fourni, créer un filtre pour plusieurs vidéos
        if video_ids and len(video_ids) > 0:
            # ChromaDB supporte les filtres avec $in pour plusieurs valeurs
            if len(video_ids) == 1:
                where = {"video_id": video_ids[0]}
            else:
                # Pour plusieurs vidéos, utiliser $in (syntaxe ChromaDB)
                where = {"video_id": {"$in": video_ids}}
            logger.debug(f"🔍 Filtre par video_ids: {len(video_ids)} vidéos")
        elif filter_metadata:
            # Utiliser filter_metadata si fourni (pour compatibilité)
            where = filter_metadata
        
        # Récupérer plus de résultats pour filtrer par pertinence
        max_candidates = 50  # Augmenter pour avoir plus de chances de trouver des résultats pertinents
        logger.debug(f"🔍 Recherche ChromaDB: query='{query}', seuil={similarity_threshold}, max_candidates={max_candidates}, where={where}")
        
        # Si plusieurs video_ids, faire plusieurs requêtes et fusionner
        if video_ids and len(video_ids) > 1:
            # ChromaDB peut avoir des limitations avec $in, donc on fait plusieurs requêtes
            all_results = {"ids": [[]], "metadatas": [[]], "documents": [[]], "distances": [[]]}
            
            for vid in video_ids:
                try:
                    vid_results = collection.query(
                        query_texts=[query],
                        n_results=max_candidates,
                        where={"video_id": vid}
                    )
                    # Fusionner les résultats
                    if vid_results.get("ids") and len(vid_results["ids"][0]) > 0:
                        all_results["ids"][0].extend(vid_results["ids"][0])
                        all_results["metadatas"][0].extend(vid_results["metadatas"][0])
                        all_results["documents"][0].extend(vid_results["documents"][0])
                        all_results["distances"][0].extend(vid_results["distances"][0])
                except Exception as e:
                    logger.warning(f"Erreur requête pour {vid}: {e}")
            
            # Trier par distance (meilleur en premier)
            if all_results["distances"][0]:
                sorted_indices = sorted(range(len(all_results["distances"][0])), 
                                       key=lambda i: all_results["distances"][0][i])
                all_results["ids"][0] = [all_results["ids"][0][i] for i in sorted_indices]
                all_results["metadatas"][0] = [all_results["metadatas"][0][i] for i in sorted_indices]
                all_results["documents"][0] = [all_results["documents"][0][i] for i in sorted_indices]
                all_results["distances"][0] = [all_results["distances"][0][i] for i in sorted_indices]
            
            results = all_results
        else:
            # Requête normale (un seul video_id ou aucun filtre)
            results = collection.query(
                query_texts=[query],
                n_results=max_candidates,
                where=where
            )
        
        # Log pour déboguer
        if results.get("ids") and len(results["ids"]) > 0:
            total_segments_found = len(results["ids"][0])
            logger.debug(f"📊 ChromaDB a retourné {total_segments_found} segments bruts")
        else:
            logger.warning(f"⚠️ ChromaDB n'a retourné aucun segment pour la requête: '{query}'")
        
        formatted_results = []
        seen_videos = {}  # Pour grouper par vidéo
        
        if results.get("ids") and len(results["ids"]) > 0:
            for i in range(len(results["ids"][0])):
                segment_id = results["ids"][0][i]
                metadata = results["metadatas"][0][i] if results.get("metadatas") else {}
                video_id = metadata.get("video_id", "")
                
                if not video_id:
                    if "_seg_" in segment_id:
                        video_id = segment_id.split("_seg_")[0]
                    else:
                        video_id = segment_id
                
                segment_start = metadata.get("segment_start", 0)
                segment_end = metadata.get("segment_end", 0)
                segment_text = results["documents"][0][i] if results.get("documents") else ""
                distance = results["distances"][0][i] if results.get("distances") else 1.0
                
                # Convertir distance en similarité
                # ChromaDB utilise cosine distance : 0 = identique, 2 = opposé
                # Pour cosine similarity : similarity = 1 - distance (si distance normalisée entre 0 et 1)
                # Mais ChromaDB peut retourner des distances > 1, donc on utilise directement la distance
                # Plus la distance est faible, plus c'est similaire
                # On convertit en similarité : similarity = 1 - (distance / 2) pour normaliser entre 0 et 1
                # Ou plus simple : on utilise directement 1 - distance si distance <= 1
                if distance <= 1.0:
                    similarity = 1.0 - distance
                else:
                    # Si distance > 1, on normalise
                    similarity = max(0.0, 1.0 - (distance / 2.0))
                
                # Log pour déboguer les premières recherches
                if i < 3:
                    logger.debug(f"🔍 Segment {i}: distance={distance:.3f}, similarity={similarity:.3f}, seuil={similarity_threshold:.3f}")
                
                # FILTRER par seuil de similarité - seulement les résultats pertinents
                if similarity < similarity_threshold:
                    continue  # Skip ce résultat, pas assez pertinent
                
                # Grouper par vidéo
                if video_id not in seen_videos:
                    seen_videos[video_id] = {
                        "video_id": video_id,
                        "title": metadata.get("title", "Vidéo inconnue"),
                        "url": metadata.get("url", ""),
                        "duration": metadata.get("duration", 0),
                        "segments": [],
                        "best_distance": distance,
                        "best_similarity": similarity,
                    }
                
                # Ajouter les segments pertinents selon le seuil de la recherche
                # Le seuil pour les segments est le même que celui de la vidéo (plus flexible)
                max_segments_per_video = 5 if similarity > 0.7 else 3  # Plus de segments si très pertinent
                min_similarity_for_segment = similarity_threshold  # Utiliser le même seuil que la recherche
                
                # Ajouter le segment s'il passe le seuil
                if similarity >= min_similarity_for_segment and len(seen_videos[video_id]["segments"]) < max_segments_per_video:
                    seen_videos[video_id]["segments"].append({
                        "start": segment_start,
                        "end": segment_end,
                        "text": segment_text[:200],  # Contexte limité pour rester focalisé
                        "distance": distance,
                        "similarity": similarity,
                    })
                    # Mettre à jour la meilleure distance/similarité
                    if distance < seen_videos[video_id]["best_distance"]:
                        seen_videos[video_id]["best_distance"] = distance
                        seen_videos[video_id]["best_similarity"] = similarity
            
            # Convertir en liste et trier par pertinence
            for video_id, video_data in seen_videos.items():
                # Trier les segments par distance (meilleur en premier)
                video_data["segments"].sort(key=lambda x: x["distance"])
                
                formatted_results.append({
                    "video_id": video_id,
                    "text": video_data["segments"][0]["text"] if video_data["segments"] else "",
                    "metadata": {
                        "title": video_data["title"],
                        "url": video_data["url"],
                        "duration": video_data["duration"],
                    },
                    "distance": video_data["best_distance"],
                    "similarity": video_data["best_similarity"],
                    "segments": [
                        {
                            "start": seg["start"],
                            "end": seg["end"],
                            "text": seg["text"],
                            "similarity": seg.get("similarity", video_data["best_similarity"]),  # Inclure la similarité du segment
                            "distance": seg.get("distance", video_data["best_distance"]),
                        }
                        for seg in video_data["segments"]
                    ],
                })
            
            # Trier par distance (meilleur en premier)
            formatted_results.sort(key=lambda x: x["distance"])
            
            # Filtrer selon le seuil demandé (plus flexible maintenant)
            # Le seuil est déjà appliqué dans la boucle principale, donc on garde tous les résultats
            # qui ont passé le filtre initial
            # Limiter au nombre demandé
            formatted_results = formatted_results[:n_results]
        
        # Log détaillé pour déboguer
        if len(formatted_results) == 0:
            logger.warning(f"⚠️ Aucune source trouvée pour '{query}' avec seuil {similarity_threshold}")
            # Si on a des résultats bruts mais qu'ils ont été filtrés, logger les distances
            if results.get("ids") and len(results["ids"]) > 0 and results.get("distances"):
                distances = results["distances"][0][:5]  # Premiers 5
                similarities = [1.0 - d if d <= 1.0 else max(0.0, 1.0 - (d / 2.0)) for d in distances]
                logger.warning(f"📊 Distances des 5 premiers résultats: {distances}")
                logger.warning(f"📊 Similarités calculées: {similarities}")
        else:
            logger.info(f"✅ Recherche: {len(formatted_results)} sources pertinentes trouvées (seuil: {similarity_threshold})")
            # Logger les similarités des sources trouvées
            for idx, result in enumerate(formatted_results[:3], 1):
                logger.debug(f"  [{idx}] {result.get('metadata', {}).get('title', 'Sans titre')} - similarité: {result.get('similarity', 0):.3f}")
        
        return formatted_results
    except Exception as e:
        logger.error(f"❌ Erreur lors de la recherche: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return []


def delete_transcription(video_id: str) -> bool:
    """Supprime toutes les transcriptions d'une vidéo de l'index (tous les segments)"""
    if not CHROMADB_AVAILABLE:
        return False
    
    try:
        # Récupérer tous les IDs de segments pour cette vidéo
        existing = collection.get(where={"video_id": video_id})
        if existing and existing.get("ids"):
            collection.delete(ids=existing["ids"])
            logger.info(f"✅ Transcription supprimée pour {video_id} ({len(existing['ids'])} segments)")
        else:
            logger.info(f"ℹ️ Aucune transcription trouvée pour {video_id}")
        return True
    except Exception as e:
        logger.error(f"❌ Erreur lors de la suppression: {e}")
        return False


def get_collection_stats() -> Dict[str, Any]:
    """Retourne les statistiques de la collection"""
    if not CHROMADB_AVAILABLE:
        return {"total_videos": 0, "collection_name": "N/A", "error": "ChromaDB non disponible"}
    
    try:
        count = collection.count()
        return {
            "total_videos": count,
            "collection_name": collection.name
        }
    except Exception as e:
        logger.error(f"❌ Erreur lors de la récupération des stats: {e}")
        return {}


def list_all_indexed_videos() -> List[Dict[str, Any]]:
    """
    Liste toutes les vidéos indexées dans ChromaDB avec leurs statistiques
    
    Returns:
        Liste de vidéos avec nombre de segments par vidéo
    """
    if not CHROMADB_AVAILABLE:
        return []
    
    try:
        # Récupérer tous les documents de la collection
        all_data = collection.get()
        
        if not all_data or not all_data.get("ids"):
            return []
        
        # Grouper par video_id
        videos_dict = {}
        
        for i, segment_id in enumerate(all_data["ids"]):
            metadata = all_data["metadatas"][i] if all_data.get("metadatas") else {}
            video_id = metadata.get("video_id", "")
            
            if not video_id:
                # Extraire video_id depuis l'ID du segment
                if "_seg_" in segment_id:
                    video_id = segment_id.split("_seg_")[0]
                else:
                    video_id = segment_id
            
            if video_id not in videos_dict:
                videos_dict[video_id] = {
                    "video_id": video_id,
                    "title": metadata.get("title", "Sans titre"),
                    "url": metadata.get("url", ""),
                    "duration": metadata.get("duration", 0),
                    "segment_count": 0,
                    "first_indexed": None
                }
            
            videos_dict[video_id]["segment_count"] += 1
            
            # Garder la date la plus ancienne (premier segment indexé)
            segment_index = metadata.get("segment_index", -1)
            if segment_index == 0 or videos_dict[video_id]["first_indexed"] is None:
                videos_dict[video_id]["first_indexed"] = metadata.get("timestamp", "")
        
        # Convertir en liste et trier
        videos_list = list(videos_dict.values())
        videos_list.sort(key=lambda x: x.get("first_indexed", ""), reverse=True)
        
        return videos_list
        
    except Exception as e:
        logger.error(f"❌ Erreur lors de la liste des vidéos: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return []

