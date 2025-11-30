"""
Query Rewrite Module
Reformule la question utilisateur pour optimiser la recherche vectorielle
"""
import os
import time
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# OpenAI client
try:
    from openai import OpenAI
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if os.getenv("OPENAI_API_KEY") else None
except ImportError:
    client = None


def rewrite_query(user_query: str, conversation_context: Optional[str] = None) -> str:
    """
    Reformule la question utilisateur pour optimiser la recherche vectorielle.
    Génère une requête qui capture l'intention de recherche plutôt que des mots-clés.
    
    Args:
        user_query: Question originale de l'utilisateur
        conversation_context: Contexte conversationnel (optionnel)
    
    Returns:
        Requête reformulée optimisée pour la recherche sémantique
    """
    t0 = time.time()
    
    if not client:
        logger.warning("[RAG/query_rewrite] OpenAI non disponible, retour de la requête originale")
        return user_query
    
    try:
        prompt = f"""Tu es un expert en reformulation de requêtes pour recherche sémantique dans des transcriptions vidéo.

Question utilisateur: "{user_query}"
{f"Contexte conversationnel: {conversation_context}" if conversation_context else ""}

Ta mission : Reformuler cette question pour trouver les segments vidéo les plus pertinents qui répondent DIRECTEMENT à l'INTENTION de l'utilisateur.

Règles CRITIQUES:
1. **Capture l'intention précise ET les variantes**, pas seulement les mots-clés exacts
   - Si l'utilisateur demande "404" ou "erreurs 404", cherche aussi : "pages non trouvées", "erreurs 404", "gestion erreurs", "redirections", "liens brisés", "pages supprimées"
   - Si l'utilisateur demande "comment gérer l'indexation", cherche les segments qui EXPLIQUENT les méthodes, processus, étapes CONCRÈTES pour l'indexation
   - Ne cherche pas juste le mot exact mais TOUS les concepts liés et variantes
   - Priorise les segments qui DONNENT DES RÉPONSES CONCRÈTES, mais inclus aussi les segments qui mentionnent le sujet même indirectement

2. **Explicite les concepts implicites et les variantes**
   - "gérer l'indexation" → "méthodes vérifier optimiser indexation pages, soumission sitemap, gestion erreurs indexation, processus vérification"
   - "améliorer le SEO" → "techniques optimisation référencement, stratégies mots-clés, amélioration classement, méthodes concrètes SEO"
   - Inclus TOUTES les façons d'exprimer le même concept pour capturer tous les angles

3. **Priorise la recherche de RÉPONSES DIRECTES**
   - Cherche les segments qui EXPLIQUENT, DÉCRIVENT, DONNENT DES EXEMPLES, ou FOURNISSENT DES ÉTAPES
   - Évite les segments qui mentionnent juste le sujet sans approfondir ou donner de détails
   - Privilégie les segments qui CONTIENNENT DES INFORMATIONS EXPLOITABLES

4. **Sois spécifique et complet**
   - Inclus les termes techniques du domaine SEO/marketing
   - Génère des variantes sémantiques pour capturer tous les angles pertinents
   - Sois large mais ciblé : capture l'intention complète sans être trop vague

Réponds UNIQUEMENT avec la requête reformulée optimisée pour la recherche sémantique, sans explication. La requête doit capturer l'intention complète pour trouver les passages les plus pertinents."""

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Tu reformules des questions pour optimiser la recherche sémantique en capturant l'intention plutôt que les mots-clés."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.4,
            max_tokens=150
        )
        
        rewritten = response.choices[0].message.content.strip()
        duration = time.time() - t0
        
        logger.info(f"[RAG/query_rewrite] '{user_query}' → '{rewritten}' in {duration:.2f}s")
        
        return rewritten
        
    except Exception as e:
        logger.error(f"[RAG/query_rewrite] Erreur: {e}")
        return user_query  # Fallback sur requête originale

