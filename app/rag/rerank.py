"""
Rerank Module
Réordonne les passages par pertinence avec OpenAI
"""
import os
import time
import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

# OpenAI client
try:
    from openai import OpenAI
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if os.getenv("OPENAI_API_KEY") else None
except ImportError:
    client = None


def rerank(
    passages: List[Dict[str, Any]],
    user_query: str,
    top_k: int = 10
) -> List[Dict[str, Any]]:
    """
    Réordonne les passages par pertinence avec OpenAI.
    
    Args:
        passages: Liste de passages à réordonner (10-20 max recommandé)
        user_query: Question originale de l'utilisateur
        top_k: Nombre de passages à retourner après reranking
    
    Returns:
        Liste de passages réordonnés par pertinence
    """
    t0 = time.time()
    
    if not client:
        logger.warning("[RAG/rerank] OpenAI non disponible, retour ordre original")
        return passages[:top_k]
    
    if not passages:
        return []
    
    try:
        # Préparer le prompt avec tous les passages
        passages_text = "\n\n".join([
            f"[{i+1}] {p['text'][:300]}..." 
            for i, p in enumerate(passages[:20])  # Limiter à 20 pour éviter token limit
        ])
        
        prompt = f"""Tu es un expert en réordonnancement de passages par pertinence pour répondre à une question.

Question utilisateur: "{user_query}"

Passages à réordonner:
{passages_text}

Ta mission : Réordonner ces passages du PLUS PERTINENT au MOINS PERTINENT pour répondre DIRECTEMENT à l'intention de la question.

Critères de pertinence STRICTS (du plus au moins important):
1. **Répond DIRECTEMENT à la question** : Le passage explique, décrit ou donne des exemples CONCRETS qui répondent à la question. Priorise les passages qui CONTIENNENT DES RÉPONSES EXPLOITABLES.
2. **Pertinence intentionnelle précise** : Le passage traite du même sujet/thème avec la même intention. Même si les mots exacts ne correspondent pas, l'intention doit être clairement alignée.
3. **Niveau de détail et spécificité** : Les passages qui donnent des détails concrets, des étapes précises, des exemples spécifiques sont BEAUCOUP plus pertinents que ceux qui mentionnent juste le sujet sans approfondir.
4. **Complétude de la réponse** : Les passages qui apportent une réponse complète ou des informations exploitables sont plus pertinents que ceux qui ne donnent qu'un fragment vague.

⚠️ IMPORTANT : 
- Priorise les passages qui CONTIENNENT DES INFORMATIONS CONCRÈTES et EXPLOITABLES
- Dépriorise les passages qui mentionnent juste le sujet sans donner de détails
- Les passages qui répondent DIRECTEMENT à la question doivent être en premier

Réponds UNIQUEMENT avec les numéros des passages dans l'ordre de pertinence décroissante (ex: "3, 1, 5, 2..."), sans explication."""

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Tu réordonnes des passages par pertinence. Réponds uniquement avec les numéros séparés par des virgules."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1,
            max_tokens=50
        )
        
        # Parser la réponse
        ranked_indices_str = response.choices[0].message.content.strip()
        ranked_indices = []
        
        # Nettoyer et parser
        for idx_str in ranked_indices_str.replace("\n", ",").split(","):
            idx_str = idx_str.strip()
            if not idx_str:
                continue
            try:
                idx = int(idx_str) - 1  # Convertir en index 0-based
                if 0 <= idx < len(passages) and idx not in ranked_indices:
                    ranked_indices.append(idx)
            except ValueError:
                continue
        
        # Si parsing échoue, garder l'ordre original
        if not ranked_indices:
            logger.warning("[RAG/rerank] Échec parsing, ordre original conservé")
            return passages[:top_k]
        
        # Réordonner selon les indices
        reranked = [passages[idx] for idx in ranked_indices]
        
        # Ajouter les passages non mentionnés à la fin
        mentioned = set(ranked_indices)
        for i, p in enumerate(passages):
            if i not in mentioned:
                reranked.append(p)
        
        duration = time.time() - t0
        logger.info(f"[RAG/rerank] {len(reranked)} passages réordonnés in {duration:.2f}s")
        
        return reranked[:top_k]
        
    except Exception as e:
        logger.error(f"[RAG/rerank] Erreur: {e}")
        return passages[:top_k]  # Fallback sur ordre original

