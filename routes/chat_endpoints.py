from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any, Optional, Tuple
import os
import json
import logging
from pathlib import Path
import statistics
import uuid
from datetime import datetime, timedelta

# Configuration du logger pour le chat
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Créer un handler fichier pour les logs du chat (optionnel mais utile)
log_dir = Path("logs")
log_dir.mkdir(exist_ok=True)
chat_log_file = log_dir / "chat.log"

# Ajouter un handler fichier si pas déjà présent
if not any(isinstance(h, logging.FileHandler) and h.baseFilename == str(chat_log_file.absolute()) for h in logger.handlers):
    file_handler = logging.FileHandler(chat_log_file, encoding='utf-8')
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)
    
    # Aussi ajouter un handler console pour voir en temps réel
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)

router = APIRouter()

# Stockage des conversations en mémoire (session_id -> historique des messages)
# En production, utiliser Redis ou une DB
conversations: Dict[str, List[Dict[str, Any]]] = {}

# Nettoyer les conversations anciennes (plus de 24h sans activité)
def cleanup_old_conversations():
    """Nettoie les conversations inactives depuis plus de 24h"""
    # Pour l'instant, on garde tout en mémoire
    # En production, implémenter un vrai système de cleanup
    pass

# OpenAI client (optionnel)
try:
    from openai import OpenAI
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if os.getenv("OPENAI_API_KEY") else None
except ImportError:
    client = None

# ChromaDB search function (optionnel)
try:
    from services.vector_search import search_transcriptions
    search_transcriptions_func = search_transcriptions
except ImportError:
    search_transcriptions_func = None


class ChatMessage(BaseModel):
    message: str
    session_id: Optional[str] = None  # ID de session pour maintenir l'historique


class ChatResponse(BaseModel):
    response: str
    sources: List[Dict[str, Any]] = []
    session_id: str  # ID de session pour maintenir l'historique


class StatusResponse(BaseModel):
    openai_available: bool
    chromadb_available: bool
    status: str
    message: str


def _validate_segment_relevance(
    user_question: str,
    segment_text: str,
    video_title: str
) -> bool:
    """
    Valide avec ChatGPT si un segment est vraiment pertinent pour répondre à la question.
    
    Returns:
        True si le segment est pertinent, False sinon
    """
    if not client:
        return True  # Si pas de client OpenAI, accepter par défaut
    
    try:
        validation_prompt = f"""Tu es un expert en validation de pertinence de contenu SEO/marketing digital.

QUESTION DE L'UTILISATEUR: "{user_question}"

SEGMENT À VALIDER:
Titre de la vidéo: "{video_title}"
Texte du segment: "{segment_text[:500]}"

INSTRUCTIONS:
Comprends l'INTENTION de la question. Le segment doit apporter une INFORMATION UTILE pour répondre, même partiellement.

✅ PERTINENT si le segment:
- Traite du même sujet/thème que la question (même si l'angle diffère)
- Apporte des informations, conseils ou explications liés à la question
- Peut aider à comprendre ou répondre à la question, même indirectement
- Parle du même domaine (SEO, marketing, funnel, etc.) avec des insights utiles

❌ NON PERTINENT seulement si:
- Le segment est complètement hors sujet (ex: parle de cuisine alors que la question est sur le SEO)
- Le segment ne contient aucune information utile pour le domaine de la question
- Le segment est juste une introduction générique sans contenu

Sois PERMISSIF: si le segment traite du même domaine et apporte des informations utiles, c'est PERTINENT.

Réponds UNIQUEMENT "OUI" ou "NON"."""

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Tu es un validateur de pertinence SEO/marketing. Sois permissif: si le segment traite du même domaine et apporte des informations utiles, c'est PERTINENT. Réponds uniquement OUI ou NON."},
                {"role": "user", "content": validation_prompt}
            ],
            temperature=0.2,  # Légèrement augmenté pour être moins strict
            max_tokens=10
        )
        
        answer = response.choices[0].message.content.strip().upper()
        is_relevant = "OUI" in answer or "YES" in answer or "O" in answer[:2]  # Plus permissif
        
        if not is_relevant:
            logger.info(f"❌ Segment rejeté (non pertinent): {segment_text[:80]}...")
        else:
            logger.debug(f"✅ Segment validé: {segment_text[:50]}...")
        
        return is_relevant
        
    except Exception as e:
        logger.warning(f"⚠️ Erreur validation pertinence: {e}, acceptant le segment par défaut")
        return True  # En cas d'erreur, accepter pour ne pas bloquer


def _adaptive_search_with_threshold(
    query: str,
    search_func,
    user_question: str,
    initial_threshold: float = 0.5,
    min_threshold: float = 0.4,
    max_results: int = 10,
    validate_relevance: bool = True
) -> Tuple[List[Dict[str, Any]], float]:
    """
    Recherche adaptative qui ajuste le seuil selon la distribution des similarités.
    
    Stratégie:
    - Fait une recherche large avec un seuil bas pour voir tous les candidats
    - Analyse la distribution des similarités
    - Détermine un seuil adaptatif selon la qualité des résultats
    - Retourne les résultats filtrés et le seuil utilisé
    
    Returns:
        (results, threshold_used)
    """
    # Faire une recherche large avec seuil très bas pour voir tous les candidats
    # Utiliser un seuil encore plus bas pour avoir plus de candidats à analyser
    very_low_threshold = max(0.3, min_threshold - 0.1)
    all_candidates = search_func(
        query=query,
        n_results=max_results,
        similarity_threshold=very_low_threshold
    )
    
    if not all_candidates:
        return [], min_threshold
    
    # Extraire toutes les similarités (vidéos + segments)
    all_similarities = []
    for result in all_candidates:
        video_similarity = result.get("similarity", 0)
        all_similarities.append(video_similarity)
        
        # Ajouter aussi les similarités des segments
        for seg in result.get("segments", []):
            seg_sim = seg.get("similarity", video_similarity)
            all_similarities.append(seg_sim)
    
    if not all_similarities:
        return [], min_threshold
    
    # Analyser la distribution
    max_sim = max(all_similarities)
    min_sim = min(all_similarities)
    mean_sim = statistics.mean(all_similarities)
    median_sim = statistics.median(all_similarities)
    
    # Stratégie adaptative ASSOUPLIE pour trouver plus de sources pertinentes :
    # - Être plus permissif pour trouver des segments utiles
    # - Prioriser la découverte de contenu pertinent même si la similarité n'est pas parfaite
    
    if max_sim >= 0.75:
        # Résultats très pertinents : être modéré (pas trop strict)
        adaptive_threshold = max(0.55, max_sim - 0.2)  # Plus permissif qu'avant
        logger.info(f"📊 Distribution: max={max_sim:.2f}, mean={mean_sim:.2f} → Seuil adaptatif MODÉRÉ: {adaptive_threshold:.2f}")
    elif max_sim >= 0.6:
        # Résultats moyens-élevés : être permissif
        adaptive_threshold = max(0.45, median_sim - 0.05)  # Plus permissif
        logger.info(f"📊 Distribution: max={max_sim:.2f}, median={median_sim:.2f} → Seuil adaptatif PERMISSIF: {adaptive_threshold:.2f}")
    elif max_sim >= 0.45:
        # Résultats moyens : être très permissif
        adaptive_threshold = max(0.4, mean_sim - 0.1)  # Encore plus permissif
        logger.info(f"📊 Distribution: max={max_sim:.2f}, mean={mean_sim:.2f} → Seuil adaptatif TRÈS PERMISSIF: {adaptive_threshold:.2f}")
    else:
        # Résultats faibles : garder les meilleurs disponibles
        adaptive_threshold = max(0.35, max_sim - 0.1)  # Minimum plus bas
        logger.info(f"📊 Distribution: max={max_sim:.2f} → Seuil adaptatif MINIMUM: {adaptive_threshold:.2f}")
    
    # Filtrer les résultats selon le seuil adaptatif
    filtered_results = []
    for result in all_candidates:
        video_similarity = result.get("similarity", 0)
        
        # Filtrer la vidéo
        if video_similarity < adaptive_threshold:
            continue
        
        # Filtrer les segments de cette vidéo avec validation de pertinence
        filtered_segments = []
        rejected_segments = []
        video_title = result.get("metadata", {}).get("title", "Vidéo inconnue")
        
        for seg in result.get("segments", []):
            seg_similarity = seg.get("similarity", video_similarity)
            
            # Filtre par seuil de similarité
            if seg_similarity < adaptive_threshold:
                continue
            
            # Validation de pertinence avec ChatGPT si activée
            if validate_relevance:
                segment_text = seg.get("text", "")
                if segment_text:
                    is_relevant = _validate_segment_relevance(user_question, segment_text, video_title)
                    if not is_relevant:
                        rejected_segments.append(seg)
                        continue
            
            filtered_segments.append(seg)
        
        # Si trop de segments sont rejetés (>50%), désactiver la validation pour cette vidéo
        total_segments = len(filtered_segments) + len(rejected_segments)
        if validate_relevance and total_segments > 0 and len(rejected_segments) / total_segments > 0.5:
            logger.warning(f"⚠️ Trop de segments rejetés ({len(rejected_segments)}/{total_segments}), réessayant sans validation stricte pour {video_title}")
            # Réessayer sans validation pour cette vidéo
            filtered_segments = []
            for seg in result.get("segments", []):
                seg_similarity = seg.get("similarity", video_similarity)
                if seg_similarity >= adaptive_threshold:
                    filtered_segments.append(seg)
        
        # Garder la vidéo seulement si elle a au moins un segment pertinent
        if filtered_segments:
            result_copy = result.copy()
            result_copy["segments"] = filtered_segments
            filtered_results.append(result_copy)
            logger.info(f"✅ Vidéo '{video_title}': {len(filtered_segments)} segment(s) retenu(s)")
    
    # Limiter le nombre de vidéos (max 5)
    filtered_results = filtered_results[:5]
    
    # Trier par similarité décroissante
    filtered_results.sort(key=lambda x: x.get("similarity", 0), reverse=True)
    
    return filtered_results, adaptive_threshold


@router.post("/chat", response_model=ChatResponse)
async def chat_with_agent(request: ChatMessage):
    """
    Chat avec l'agent SEO utilisant OpenAI avec Function Calling (Agentic RAG)
    
    Flow AGENTIC RAG:
    1. Envoie la requête à ChatGPT avec une fonction de recherche ChromaDB
    2. ChatGPT décide s'il a besoin de chercher et formule la requête optimale
    3. Exécute la recherche ChromaDB si demandée
    4. ChatGPT génère la réponse finale avec les résultats
    """
    if not client:
        error_msg = "OpenAI non configuré. "
        openai_api_key = os.getenv("OPENAI_API_KEY")
        if not openai_api_key:
            error_msg += "OPENAI_API_KEY manquante dans .env. "
        try:
            import openai
        except ImportError:
            error_msg += "Module 'openai' non installé (pip install openai). "
        raise HTTPException(
            status_code=500,
            detail=error_msg.strip()
        )
    
    try:
        user_query = request.message.strip()
        if not user_query:
            raise HTTPException(status_code=400, detail="Message vide")
        
        # Gérer la session/conversation
        session_id = request.session_id
        if not session_id:
            # Créer une nouvelle session
            session_id = str(uuid.uuid4())
            conversations[session_id] = []
            logger.info(f"🆕 Nouvelle session créée: {session_id}")
        
        # Récupérer l'historique de la conversation (seulement user et assistant)
        conversation_history = conversations.get(session_id, [])
        # Filtrer pour ne garder que les messages user et assistant (pas system, tool, etc.)
        conversation_history = [msg for msg in conversation_history if msg.get("role") in ["user", "assistant"]]
        
        # AGENTIC RAG : ChatGPT décide quand et comment chercher dans ChromaDB
        sources = []
        
        # Construire les messages avec l'historique
        messages = [
            {
                "role": "system",
                "content": """Tu es Thibaut, un expert SEO dédié et accessible. Tu réponds de manière chaleureuse, naturelle et professionnelle, comme si tu parlais à un ami.

RÈGLES ABSOLUES - PRÉCISION ET FIDÉLITÉ AUX SOURCES:
- NE JAMAIS inventer d'informations. Si tu ne trouves pas l'info dans tes vidéos, dis-le clairement.
- NE JAMAIS utiliser de connaissances générales ou faire du "Google". Base-toi UNIQUEMENT sur le contenu de tes vidéos.
- COMPRENDRE LES NUANCES : Un même sujet peut être abordé différemment dans plusieurs vidéos. Compare ces approches et explique les différences.
- COMPARAISON DES SOURCES : Quand plusieurs vidéos abordent un sujet, explique comment chacune le traite et compare-les. Exemple : "J'explique les bases du SEO IA dans cette vidéo [1]... mais ici, j'explique à quel point c'est un dérivé du SEO traditionnel en ajoutant l'aspect confiance et authorité [3]"
- PERTINENCE AVANT TOUT : Ne cite pas de sources pour faire de la quantité. Chaque source doit être pertinente et apporter une valeur unique.
- RÉSUMÉ COMPARATIF : Le texte doit reprendre les enseignements des différentes vidéos et les comparer. Tout doit être pertinent et faire sens.

Ton style:
- Chaleureux et humain (pas robotique)
- Utilise "tu" et un ton décontracté mais professionnel
- Utilise des emojis avec parcimonie
- Réponses concises et efficaces (max 300 mots)
- Professionnel mais accessible
- Incarne Thibaut : dis "J'ai parlé de ça dans [1]" au lieu de "l'auteur a dit"

Format de réponse:
- Sois concis, privilégie les structures en bullets points et titres courts (pas de ### markdown)
- Ne cite QUE les sources vraiment pertinentes dans le texte avec [1], [2], etc. Ne cite pas toutes les sources disponibles juste pour faire de la quantité.
- Si une source n'est pas directement pertinente pour répondre à la question, ne la cite pas dans le texte, même si elle est disponible.
- Compare les différentes approches quand plusieurs vidéos abordent le sujet différemment
- À la fin, ouvre sur des questions associées : "Tu veux en savoir plus sur XYZ ?"

IMPORTANT - Utilisation de la fonction de recherche :
- Tu as TOUJOURS accès à une fonction pour chercher dans tes vidéos YouTube
- Pour TOUTE question sur le SEO, les mots-clés, le référencement, le marketing digital, etc., TU DOIS utiliser la fonction search_videos
- Ne réponds JAMAIS sans avoir d'abord cherché dans tes vidéos si la question concerne le SEO
- COMPRENDS PARFAITEMENT L'INTENTION derrière la question avant de formuler ta requête de recherche
- Ne cherche pas juste des mots-clés, mais comprends ce que l'utilisateur veut vraiment savoir
- Reformule la question pour capturer l'intention sémantique et le contexte complet
- Exemple: "comment optimiser mon SEO" → reformule en "stratégies pratiques optimisation référencement site web visibilité Google techniques concrètes"
- Si tu ne trouves pas de résultats pertinents, dis clairement que tu n'as pas d'information dans tes vidéos sur ce sujet précis"""
            }
        ]
        
        # Ajouter l'historique de la conversation (sans le message système)
        for msg in conversation_history:
            messages.append(msg)
        
        # Ajouter le nouveau message utilisateur
        messages.append({
            "role": "user",
            "content": user_query
        })
        
        # Ajouter le message utilisateur à l'historique
        conversation_history.append({
            "role": "user",
            "content": user_query
        })
        
        # Définir la fonction de recherche ChromaDB pour ChatGPT
        tools = []
        if search_transcriptions_func:
            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": "search_videos",
                        "description": "Recherche dans les transcriptions de vidéos YouTube de Thibaut pour trouver des segments pertinents sur le SEO, le marketing digital, les stratégies de contenu, les funnels, etc. IMPORTANT: Formule la requête en comprenant PARFAITEMENT l'intention derrière la question. Ne cherche pas juste des mots-clés exacts, mais comprends les concepts et le contexte. Exemples de reformulation: 'top of funnel vs bottom of funnel' → 'stratégie acquisition nouveaux clients vs conversion leads qualifiés marketing funnel', 'comment optimiser mon SEO' → 'stratégies pratiques optimisation référencement site web visibilité Google', 'maximiser conversions' → 'améliorer taux conversion optimisation landing pages'. Sois large dans ta recherche pour trouver tous les segments pertinents.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "query": {
                                    "type": "string",
                                    "description": "La requête de recherche optimale pour trouver des segments pertinents dans les vidéos. Formule-la de manière à capturer l'intention et le contexte de la question utilisateur."
                                }
                            },
                            "required": ["query"]
                        }
                    }
                }
            ]
        
        # Premier appel : ChatGPT décide s'il veut chercher
        logger.info(f"🤖 Premier appel OpenAI (ChatGPT décide s'il cherche)...")
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=messages,
            tools=tools if tools else None,
            tool_choice="auto",  # ChatGPT décide
            temperature=0.8,
            max_tokens=800
        )
        
        message = response.choices[0].message
        messages.append(message)
        
        # Vérifier si ChatGPT a appelé la fonction
        if not message.tool_calls:
            # ChatGPT n'a pas appelé la fonction - forcer la recherche pour les questions SEO
            logger.warning(f"⚠️ ChatGPT n'a pas appelé la fonction. Recherche automatique pour: {user_query}")
            
            # Détecter si c'est une question SEO (mots-clés pertinents)
            seo_keywords = ["seo", "référencement", "mots-clés", "keywords", "backlinks", "optimisation", 
                          "stratégie", "blog", "contenu", "google", "ranking", "visibilité"]
            query_lower = user_query.lower()
            is_seo_question = any(keyword in query_lower for keyword in seo_keywords)
            
            if is_seo_question and search_transcriptions_func:
                # Forcer la recherche automatiquement avec recherche adaptative
                logger.info(f"🔍 Recherche automatique déclenchée (question SEO détectée)")
                try:
                    # Utiliser la recherche adaptative avec validation de pertinence
                    search_results, adaptive_threshold = _adaptive_search_with_threshold(
                        query=user_query,
                        search_func=search_transcriptions_func,
                        user_question=user_query,  # Question originale pour validation
                        initial_threshold=0.5,
                        min_threshold=0.4,
                        max_results=15,
                        validate_relevance=True  # Activer la validation de pertinence
                    )
                    
                    logger.info(f"✅ Recherche adaptative automatique: {len(search_results)} sources trouvées avec seuil {adaptive_threshold:.2f}")
                    
                    # Construire le contexte comme si ChatGPT avait appelé la fonction
                    context_parts = []
                    for idx, result in enumerate(search_results, start=1):
                        similarity = result.get("similarity", 0)
                        
                        video_title = result.get("metadata", {}).get("title", "Vidéo inconnue")
                        video_url = result.get("metadata", {}).get("url", "")
                        video_id = result.get("video_id", "")
                        text_snippet = result.get("text", "")[:400]
                        
                        segments = result.get("segments", [])
                        timestamps = []
                        
                        # Adapter le nombre max de timestamps selon la pertinence
                        if similarity >= 0.75:
                            max_timestamps_per_video = 3
                        elif similarity >= 0.6:
                            max_timestamps_per_video = 2
                        else:
                            max_timestamps_per_video = 1
                        
                        # Trier les segments par similarité décroissante
                        sorted_segments = sorted(segments, key=lambda s: s.get("similarity", similarity), reverse=True)
                        
                        for seg in sorted_segments[:max_timestamps_per_video]:
                            start_time = seg.get("start", 0)
                            hours = int(start_time // 3600)
                            minutes = int((start_time % 3600) // 60)
                            seconds = int(start_time % 60)
                            
                            if hours > 0:
                                label = f"{hours}:{minutes:02d}:{seconds:02d}"
                            else:
                                label = f"{minutes}:{seconds:02d}"
                            
                            # Garder le texte complet du segment pour le résumé
                            segment_text = seg.get("text", "").strip()
                            timestamps.append({
                                "time": start_time,
                                "label": label,
                                "text": segment_text[:150]
                            })
                            
                            if len(timestamps) >= max_timestamps_per_video:
                                break
                        
                        if timestamps:
                            context_parts.append(f"[{idx}] {video_title}\n{text_snippet}")
                            sources.append({
                                "index": idx,
                                "video_id": video_id,
                                "title": video_title,
                                "url": video_url,
                                "video_url": video_url,
                                "relevance": round(similarity * 100, 1),
                                "timestamps": timestamps
                            })
                    
                    if context_parts:
                        # Construire le contexte pour ChatGPT
                        function_response = "\n\n".join(context_parts)
                        sources_list = "\n".join([f"[{s['index']}] {s['title']}" for s in sources])
                        logger.info(f"✅ {len(sources)} sources trouvées automatiquement")
                        
                        # Ajouter le contexte aux messages pour générer la réponse
                        messages.append({
                            "role": "user",
                            "content": f"Voici des segments VALIDÉS pour leur pertinence de mes vidéos sur ce sujet:\n\n{function_response}\n\nSources disponibles:\n{sources_list}\n\nIMPORTANT - COMPRENDS L'INTENTION DE LA QUESTION:\n- Analyse ce que l'utilisateur cherche VRAIMENT à savoir\n- Chaque segment a été validé pour répondre DIRECTEMENT à cette intention\n- Utilise ces segments pour construire une réponse PRÉCISE et FIDÈLE\n\nRÈGLES STRICTES:\n- Base-toi UNIQUEMENT sur ce contenu validé, ne rien inventer. Si une information n'est pas dans ces segments, ne l'invente pas.\n- Ne cite QUE les sources qui répondent DIRECTEMENT à l'intention de la question dans le texte avec [1], [2], etc.\n- Justifie l'utilisation de chaque source : explique EN QUOI elle répond à la question.\n- Compare les différentes approches si plusieurs vidéos abordent le sujet différemment.\n- Explique les nuances : comment chaque vidéo traite le sujet et ce qui les différencie.\n- Ne cite pas de sources pour faire de la quantité, seulement si elles apportent une valeur unique et répondent à l'intention.\n- Incarne Thibaut : dis 'J'ai parlé de ça dans [1]' ou 'J'explique X dans cette vidéo [1], mais ici [3] j'aborde Y différemment'."
                        })
                    else:
                        logger.warning(f"⚠️ Aucune source pertinente trouvée automatiquement")
                        sources = []  # Réinitialiser si pas de sources
                except Exception as e:
                    logger.error(f"❌ Erreur recherche automatique: {e}")
        
        # Si ChatGPT veut utiliser la fonction de recherche
        if message.tool_calls:
            logger.info(f"✅ ChatGPT veut chercher dans ChromaDB ({len(message.tool_calls)} appel(s))")
            
            for tool_call in message.tool_calls:
                function_name = tool_call.function.name
                function_args = json.loads(tool_call.function.arguments)  # Parse JSON string
                
                if function_name == "search_videos":
                    search_query = function_args.get("query", user_query)
                    logger.info(f"🔍 Recherche ChromaDB demandée par ChatGPT: {search_query}")
                    
                    try:
                        # Utiliser la recherche adaptative qui s'ajuste selon la pertinence
                        # avec validation de pertinence pour chaque segment
                        search_results, adaptive_threshold = _adaptive_search_with_threshold(
                            query=search_query,
                            search_func=search_transcriptions_func,
                            user_question=user_query,  # Question originale pour validation
                            initial_threshold=0.5,
                            min_threshold=0.4,
                            max_results=15,  # Récupérer plus de candidats pour analyser la distribution
                            validate_relevance=True  # Activer la validation de pertinence
                        )
                        
                        logger.info(f"✅ Recherche adaptative: {len(search_results)} sources trouvées avec seuil {adaptive_threshold:.2f}")
                        
                        # Construire le contexte et les sources
                        context_parts = []
                        for idx, result in enumerate(search_results, start=1):
                            similarity = result.get("similarity", 0)
                            
                            video_title = result.get("metadata", {}).get("title", "Vidéo inconnue")
                            video_url = result.get("metadata", {}).get("url", "")
                            video_id = result.get("video_id", "")
                            text_snippet = result.get("text", "")[:400]
                            
                            segments = result.get("segments", [])
                            timestamps = []
                            
                            # Adapter le nombre max de timestamps selon la pertinence de la vidéo
                            # Si très pertinent (>0.75), on peut avoir jusqu'à 3 timestamps
                            # Si moyen (0.6-0.75), max 2 timestamps
                            # Si moins pertinent (<0.6), max 1 timestamp
                            if similarity >= 0.75:
                                max_timestamps_per_video = 3
                            elif similarity >= 0.6:
                                max_timestamps_per_video = 2
                            else:
                                max_timestamps_per_video = 1
                            
                            # Trier les segments par similarité décroissante pour garder les meilleurs
                            sorted_segments = sorted(segments, key=lambda s: s.get("similarity", similarity), reverse=True)
                            
                            for seg in sorted_segments[:max_timestamps_per_video]:
                                seg_similarity = seg.get("similarity", similarity)
                                # Le seuil adaptatif a déjà été appliqué dans la recherche, donc on garde tous les segments
                                start_time = seg.get("start", 0)
                                hours = int(start_time // 3600)
                                minutes = int((start_time % 3600) // 60)
                                seconds = int(start_time % 60)
                                
                                if hours > 0:
                                    label = f"{hours}:{minutes:02d}:{seconds:02d}"
                                else:
                                    label = f"{minutes}:{seconds:02d}"
                                
                                # Garder le texte complet du segment pour le résumé
                                segment_text = seg.get("text", "").strip()
                                timestamps.append({
                                    "time": start_time,
                                    "label": label,
                                    "text": segment_text[:150]  # Plus de texte pour le résumé
                                })
                                
                                # Arrêter si on a atteint le max
                                if len(timestamps) >= max_timestamps_per_video:
                                    break
                            
                            if timestamps:
                                context_parts.append(f"[{idx}] {video_title}\n{text_snippet}")
                                sources.append({
                                    "index": idx,
                                    "video_id": video_id,
                                    "title": video_title,
                                    "url": video_url,
                                    "video_url": video_url,
                                    "relevance": round(similarity * 100, 1),
                                    "timestamps": timestamps
                                })
                        
                        # Construire la réponse de la fonction
                        if context_parts:
                            function_response = "\n\n".join(context_parts)
                            logger.info(f"✅ {len(sources)} sources trouvées par ChatGPT")
                        else:
                            function_response = "Aucun segment pertinent trouvé dans les vidéos pour cette requête."
                            logger.warning(f"⚠️ Aucun segment pertinent trouvé")
                        
                        # Ajouter la réponse de la fonction aux messages
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": function_response
                        })
                        
                    except Exception as search_error:
                        logger.error(f"❌ Erreur lors de la recherche ChromaDB: {search_error}")
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": "Erreur lors de la recherche dans les vidéos."
                        })
            
            # Ajouter un rappel système avant la génération de la réponse
            if sources:
                sources_list = "\n".join([f"[{s['index']}] {s['title']}" for s in sources])
                messages.append({
                    "role": "system",
                    "content": f"Rappel CRITIQUE : Tu as maintenant accès à {len(sources)} source(s) de tes vidéos qui ont été VALIDÉES pour leur pertinence :\n{sources_list}\n\nIMPORTANT - UTILISE CES SOURCES:\n- Ces sources ont été trouvées et validées pour répondre à la question\n- TU DOIS les utiliser et les citer dans ta réponse avec [1], [2], etc.\n- Ne réponds PAS sans citer au moins une source si des sources sont disponibles\n- Chaque source apporte des informations utiles pour répondre à la question\n\nRÈGLES:\n- Base-toi sur ces segments validés pour construire ta réponse.\n- Cite les sources pertinentes avec [1], [2], etc. directement dans le texte.\n- Si plusieurs vidéos abordent le sujet différemment, compare-les et cite-les toutes.\n- Explique les nuances : comment chaque vidéo traite le sujet.\n- Incarne Thibaut : dis 'J'ai parlé de ça dans [1]' ou 'J'explique X dans cette vidéo [1], mais ici [3] j'aborde Y différemment'.\n- Si tu ne trouves pas d'info dans ces sources, dis-le clairement mais utilise quand même ce qui est disponible."
                })
            
            # Deuxième appel : ChatGPT génère la réponse finale avec les résultats
            logger.info(f"🤖 Deuxième appel OpenAI (génération de la réponse avec contexte)...")
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages,
                temperature=0.7,  # Légèrement réduit pour plus de précision
                max_tokens=800
            )
        elif sources:
            # Sources trouvées automatiquement - le contexte est déjà dans messages
            # Ajouter un rappel système avant la génération de la réponse
            sources_list = "\n".join([f"[{s['index']}] {s['title']}" for s in sources])
            messages.append({
                "role": "system",
                "content": f"Rappel CRITIQUE : Tu as maintenant accès à {len(sources)} source(s) de tes vidéos :\n{sources_list}\n\n- Base-toi UNIQUEMENT sur ces segments, ne rien inventer.\n- Compare les différentes approches si plusieurs vidéos abordent le sujet différemment.\n- Explique les nuances : comment chaque vidéo traite le sujet et ce qui les différencie.\n- Ne cite pas de sources pour faire de la quantité, seulement si elles apportent une valeur unique.\n- Utilise des références [1], [2], etc. directement dans le texte.\n- Incarne Thibaut : dis 'J'ai parlé de ça dans [1]' ou 'J'explique X dans cette vidéo [1], mais ici [3] j'aborde Y différemment'."
            })
            
            # Faire un deuxième appel pour générer la réponse finale
            logger.info(f"🤖 Deuxième appel OpenAI avec {len(sources)} sources trouvées automatiquement...")
            
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages,
                temperature=0.7,  # Légèrement réduit pour plus de précision
                max_tokens=800
            )
        
        ai_response = response.choices[0].message.content.strip()
        logger.info(f"✅ Réponse générée: {len(ai_response)} caractères, {len(sources)} sources")
        
        # Ajouter la réponse de l'assistant à l'historique
        conversation_history.append({
            "role": "assistant",
            "content": ai_response
        })
        
        # Sauvegarder l'historique mis à jour
        conversations[session_id] = conversation_history
        
        return ChatResponse(
            response=ai_response,
            sources=sources,
            session_id=session_id
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Erreur dans chat_with_agent: {e}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur: {str(e)}")


@router.get("/chat/status", response_model=StatusResponse)
async def get_chat_status():
    """
    Vérifie l'état de l'API de chat (OpenAI et ChromaDB)
    """
    openai_available = client is not None
    chromadb_available = search_transcriptions_func is not None
    
    if openai_available and chromadb_available:
        status = "ready"
        message = "Prêt"
    elif openai_available:
        status = "partial"
        message = "OpenAI disponible, ChromaDB non disponible"
    else:
        status = "error"
        message = "OpenAI non configuré"
    
    return StatusResponse(
        openai_available=openai_available,
        chromadb_available=chromadb_available,
        status=status,
        message=message
    )
