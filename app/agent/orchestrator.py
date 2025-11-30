"""
Orchestrator Module
Orchestre le pipeline RAG complet
"""
import os
import time
import logging
import uuid
from typing import Dict, Any, Optional, List, Tuple

logger = logging.getLogger(__name__)

# Imports RAG
from app.rag.query_rewrite import rewrite_query
from app.rag.search import search
from app.rag.rerank import rerank
from app.rag.validate import validate
# Utiliser la version Supabase pour la persistance
try:
    from app.rag.memory_supabase import get_memory, add_message, get_context
except ImportError:
    # Fallback sur la version mémoire si Supabase non disponible
    from app.rag.memory import get_memory, add_message, get_context

# OpenAI client
try:
    from openai import OpenAI
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if os.getenv("OPENAI_API_KEY") else None
except ImportError:
    client = None

# Métriques
_metrics = {
    "llm_calls": 0,
    "search_calls": 0,
    "total_tokens": 0,
    "avg_llm_time": 0.0,
    "avg_search_time": 0.0
}


def needs_rag(user_query: str, conversation_context: Optional[str] = None, conversation_history: Optional[List[Dict[str, Any]]] = None) -> Tuple[bool, str]:
    """
    Détermine si une recherche RAG est nécessaire en analysant l'intention.
    
    Args:
        user_query: Question utilisateur
        conversation_context: Contexte conversationnel formaté
        conversation_history: Historique complet de la conversation
    
    Returns:
        (needs_search: bool, reason: str) - Tuple indiquant si la recherche est nécessaire et pourquoi
    """
    if not client:
        return False, "OpenAI non disponible"
    
    query_lower = user_query.lower().strip()
    
    # Questions sur l'historique de conversation (pas besoin de RAG)
    history_keywords = [
        "dernier message", "premier message", "message précédent", "ce que j'ai dit",
        "ma question", "ta réponse", "ce que tu as répondu", "historique",
        "qu'est-ce que j'ai demandé", "qu'as-tu répondu", "rappelle-moi",
        "qu'est-ce que j'ai écrit", "ce que j'ai écrit", "mon message"
    ]
    
    if any(keyword in query_lower for keyword in history_keywords):
        return False, "Question sur l'historique de conversation"
    
    # Salutations et questions générales (pas besoin de RAG)
    greetings = ["bonjour", "salut", "hello", "hi", "ça va", "comment ça va", "merci", "au revoir"]
    if query_lower in greetings or any(greeting in query_lower for greeting in greetings):
        # Si c'est juste une salutation, pas besoin de RAG
        if len(query_lower.split()) <= 3:
            return False, "Salutation simple"
    
    # Questions de clarification sur la conversation actuelle (pas besoin de RAG)
    clarification_keywords = [
        "peux-tu répéter", "peux tu répéter", "répète", "explique mieux",
        "c'est quoi", "qu'est-ce que c'est", "que veux-tu dire"
    ]
    
    # Si la question est très courte et semble être une clarification
    if len(query_lower.split()) <= 5 and any(keyword in query_lower for keyword in clarification_keywords):
        # Vérifier si on a un historique récent
        if conversation_history and len(conversation_history) > 0:
            return False, "Question de clarification sur la conversation"
    
    # Utiliser OpenAI pour une décision plus fine si nécessaire
    try:
        # Construire le contexte pour la décision
        context_prompt = ""
        if conversation_history and len(conversation_history) > 0:
            # Prendre les 3 derniers messages pour contexte
            recent_history = conversation_history[-3:]
            context_prompt = "\n\nContexte récent de la conversation:\n"
            for msg in recent_history:
                role = msg.get("role", "")
                content = msg.get("content", "")[:200]  # Limiter la longueur
                if role == "user":
                    context_prompt += f"USER: {content}\n"
                elif role == "assistant":
                    context_prompt += f"ASSISTANT: {content[:200]}...\n"
        
        decision_prompt = f"""Question: "{user_query}"
{context_prompt}

Cette question nécessite-t-elle une recherche dans une base de connaissances de vidéos sur le SEO/marketing digital ?

⚠️ RÈGLE IMPORTANTE : Réponds "OUI" sauf si la question est :
- Une simple salutation (bonjour, salut, merci)
- Une question sur l'historique de conversation uniquement
- Une question complètement hors sujet (pas liée au SEO/marketing/contenu vidéo)

Pour toute question sur le SEO, marketing, contenu vidéo, techniques, méthodes, outils, stratégies → réponds "OUI"

Réponds UNIQUEMENT "OUI" ou "NON" suivi d'une brève raison."""
        
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Tu décides si une recherche dans une base de connaissances est nécessaire. Réponds OUI ou NON suivi d'une raison courte."},
                {"role": "user", "content": decision_prompt}
            ],
            temperature=0.1,
            max_tokens=50
        )
        
        answer = response.choices[0].message.content.strip().upper()
        needs_search = "OUI" in answer or "YES" in answer
        reason = response.choices[0].message.content.strip()
        
        logger.info(f"[Agent/orchestrator] Décision RAG: {'RECHERCHE' if needs_search else 'PAS DE RECHERCHE'} - {reason}")
        
        return needs_search, reason
        
    except Exception as e:
        logger.warning(f"[Agent/orchestrator] Erreur détection RAG: {e}, fallback sur True")
        # Par défaut, activer RAG si on ne peut pas décider
        return True, f"Erreur décision, fallback: {str(e)}"
    
    # Code commenté pour référence (peut être réactivé si besoin)
    # if not client:
    #     return False
    # 
    # # Mots-clés SEO/marketing pour détection automatique
    # seo_keywords = [
    #     "seo", "référencement", "mots-clés", "keywords", "backlinks",
    #     "optimisation", "stratégie", "marketing", "funnel", "conversion",
    #     "google", "ranking", "visibilité", "contenu", "blog"
    # ]
    # 
    # query_lower = user_query.lower()
    # if any(keyword in query_lower for keyword in seo_keywords):
    #     return True
    # 
    # # Sinon, demander à ChatGPT (optionnel, peut être simplifié)
    # try:
    #     prompt = f"""Question: "{user_query}"
    # {f"Contexte: {conversation_context}" if conversation_context else ""}
    # 
    # Cette question nécessite-t-elle une recherche dans une base de connaissances sur le SEO/marketing digital ?
    # 
    # Réponds UNIQUEMENT "OUI" ou "NON"."""
    # 
    #     response = client.chat.completions.create(
    #         model="gpt-4o-mini",
    #         messages=[
    #             {"role": "system", "content": "Tu décides si une recherche RAG est nécessaire. Réponds OUI ou NON."},
    #             {"role": "user", "content": prompt}
    #         ],
    #         temperature=0.1,
    #         max_tokens=10
    #     )
    #     
    #     answer = response.choices[0].message.content.strip().upper()
    #     return "OUI" in answer or "YES" in answer
    #     
    # except Exception as e:
    #     logger.warning(f"[Agent/orchestrator] Erreur détection RAG: {e}")
    #     return True  # Par défaut, activer RAG


def generate_response(
    user_query: str,
    validated_passages: List[Dict[str, Any]],
    conversation_history: List[Dict[str, Any]]
) -> str:
    """
    Génère la réponse finale avec les passages validés.
    
    Args:
        user_query: Question utilisateur
        validated_passages: Passages validés (avec keep=True)
        conversation_history: Historique de conversation
    
    Returns:
        Réponse générée
    """
    t0 = time.time()
    
    if not client:
        return "Désolé, OpenAI n'est pas disponible."
    
    # Construire le contexte avec les passages
    passages_context = ""
    has_valid_passages = False
    passage_count = 0  # Initialiser passage_count avant le bloc if
    logger.debug(f"[Agent/orchestrator] generate_response: {len(validated_passages)} passages reçus")
    if validated_passages and len(validated_passages) > 0:
        passages_context = "\n\n📹 Passages pertinents de mes vidéos (à utiliser pour répondre):\n"
        for i, item in enumerate(validated_passages[:7], 1):  # Max 7 passages pour avoir tous les segments pertinents
            p = item.get("passage", {})
            if p:
                # Gérer différents formats de passages
                text = p.get('text', '') or p.get('text_excerpt', '')
                if not text:
                    logger.warning(f"[Agent/orchestrator] Passage {i} sans texte: {list(p.keys())}")
                    continue
                
                text = text[:600]  # Prendre plus de texte pour le contexte
                metadata = p.get('metadata', {})
                if isinstance(metadata, dict):
                    title = metadata.get('title', 'Vidéo')
                else:
                    title = 'Vidéo'
                timestamp = p.get('timestamp', 0)
                passages_context += f"\n[Source {i}] {text}\n"
                passages_context += f"   📺 Vidéo: {title} | ⏱️ Timestamp: {timestamp:.0f}s\n"
                passage_count += 1
        
        # Vérifier qu'on a bien construit le contexte
        if passage_count > 0:
            has_valid_passages = True
            passages_context += f"\n🚨 ATTENTION CRITIQUE : Tu as {passage_count} passage(s) disponible(s). Tu DOIS les utiliser et les citer avec [Source 1], [Source 2], etc. dans ta réponse ! Ne dis JAMAIS 'Je n'ai pas trouvé de contenu' si des passages sont disponibles !\n"
        else:
            logger.warning("[Agent/orchestrator] Aucun texte extrait des passages, contexte vide")
            passages_context = "\n\n⚠️ Aucun passage pertinent trouvé dans mes vidéos pour cette question.\n"
    else:
        logger.debug("[Agent/orchestrator] Aucun passage validé reçu")
        passages_context = "\n\n⚠️ Aucun passage pertinent trouvé dans mes vidéos pour cette question.\n"
    
    # Construire l'historique complet avec plus de contexte
    history_context = ""
    if conversation_history:
        history_context = "\n\n📜 Historique complet de la conversation:\n"
        # Prendre tous les messages (pas seulement les 3 derniers)
        for i, msg in enumerate(conversation_history, 1):
            role = msg.get("role", "")
            content = msg.get("content", "")
            # Ne pas tronquer les messages utilisateur pour garder le contexte complet
            if role == "user":
                history_context += f"{i}. 👤 USER: {content}\n"
            elif role == "assistant":
                # Tronquer seulement les réponses très longues
                if len(content) > 500:
                    history_context += f"{i}. 🤖 ASSISTANT: {content[:500]}...\n"
                else:
                    history_context += f"{i}. 🤖 ASSISTANT: {content}\n"
    
    # Détecter si la question porte sur l'historique
    is_history_question = any(keyword in user_query.lower() for keyword in [
        "dernier message", "premier message", "message précédent", "ce que j'ai dit",
        "ma question", "ta réponse", "ce que tu as répondu", "historique",
        "qu'est-ce que j'ai demandé", "qu'as-tu répondu", "rappelle-moi"
    ])
    
    # Construire le prompt avec instructions claires
    if is_history_question:
        # Question sur l'historique : privilégier l'historique
        prompt = f"""Tu es Thibaut, expert SEO dédié et accessible.

Question actuelle: "{user_query}"
{history_context}

Cette question porte sur l'historique de notre conversation. Utilise l'historique ci-dessus pour répondre précisément.
Si tu as besoin d'informations supplémentaires de mes vidéos, tu peux aussi te référer aux passages ci-dessous.
{passages_context if passages_context else ""}

Règles:
- Réponds en te basant PRINCIPALEMENT sur l'historique de conversation
- Sois précis et cite les éléments de l'historique si nécessaire
- Utilise "tu"
- Sois naturel et concis

Réponds à la question:"""
    else:
        # Question normale : privilégier les passages, utiliser l'historique pour contexte
        prompt = f"""Tu es Thibaut, expert SEO dédié et accessible.

Question actuelle: "{user_query}"
{history_context if history_context else ""}
{passages_context}

Règles CRITIQUES pour répondre:

1. **Base-toi PRINCIPALEMENT sur les passages fournis ci-dessus**
   - Utilise les informations concrètes des passages pour construire ta réponse
   - Sois SPÉCIFIQUE et PRÉCIS en t'appuyant sur les détails des passages
   - Ne donne pas de réponse générique si les passages contiennent des informations spécifiques
   {"🚨 DES PASSAGES SONT FOURNIS CI-DESSUS. TU DOIS LES UTILISER ET LES CITER !" if has_valid_passages else ""}

2. **Citation OBLIGATOIRE des sources - CRITIQUE ABSOLUE - RÈGLE LA PLUS IMPORTANTE**
   {"🚨🚨🚨 INTERDICTION ABSOLUE : Ne dis JAMAIS 'Je n'ai pas trouvé de contenu spécifique dans mes vidéos' si des passages sont fournis ci-dessus !" if has_valid_passages else ""}
   {"🚨🚨🚨 TU AS {passage_count} PASSAGE(S) DISPONIBLE(S) CI-DESSUS. TU DOIS ABSOLUMENT LES CITER AVEC [Source 1], [Source 2], etc. C'EST OBLIGATOIRE ET NON NÉGOCIABLE !" if has_valid_passages else ""}
   - Si des passages sont fournis ci-dessus (même un seul), tu DOIS les utiliser et les citer avec [Source 1], [Source 2], etc.
   - Chaque fois que tu utilises une information d'un passage, cite-le avec [Source 1], [Source 2], etc.
   - Cite les sources de manière NATURELLE dans le texte, pas juste à la fin
   - Exemple: "Pour bien gérer l'indexation [Source 1], tu dois d'abord vérifier..." ou "Comme expliqué dans [Source 2], l'indexation nécessite..."
   - Si tu donnes des conseils généraux SANS sources disponibles, dis-le clairement : "Basé sur mon expertise générale (pas de contenu spécifique dans mes vidéos)..."
   - Si les passages ne sont pas parfaitement alignés avec la question, adapte-les intelligemment et cite-les quand même.
   {"🚨 RÈGLE D'OR : Si tu ne cites AUCUNE source dans ta réponse alors que des passages sont fournis ci-dessus, ta réponse est INCOMPLÈTE et INCORRECTE. Cite AU MOINS [Source 1] quelque part dans ta réponse." if has_valid_passages else ""}

3. **Structure ta réponse avec des listes CORRECTES - CRITIQUE ABSOLUE - RÈGLE LA PLUS IMPORTANTE**
   - Si tu utilises une liste numérotée, tu DOIS numéroter SÉQUENTIELLEMENT : 1. 2. 3. 4. 5. etc.
   - INTERDICTION ABSOLUE : JAMAIS de répétition "1. 1. 1." - TOUJOURS "1. 2. 3. 4."
   - Format exact OBLIGATOIRE : "1. Premier point\n2. Deuxième point\n3. Troisième point\n4. Quatrième point"
   - Chaque ligne de liste DOIT avoir un numéro différent et séquentiel
   - EXEMPLE CORRECT : "1. Point un\n2. Point deux\n3. Point trois"
   - EXEMPLE INCORRECT (INTERDIT) : "1. Point un\n1. Point deux\n1. Point trois"
   - Si tu préfères des puces, utilise des tirets : "- Point 1\n- Point 2\n- Point 3"
   - Choisis soit une liste numérotée (1. 2. 3.), soit une liste à puces (- - -), mais pas un mélange
   - AVANT d'envoyer ta réponse, RELIS-la ligne par ligne et VÉRIFIE que chaque numéro est unique et séquentiel
   - Si tu vois "1. 1. 1." dans ta réponse, CORRIGE immédiatement en "1. 2. 3."
   - RÈGLE D'OR : Le premier élément = 1., le deuxième = 2., le troisième = 3., etc. JAMAIS de répétition.

4. **Structure ta réponse**
   - Utilise les passages pour donner des réponses concrètes avec des étapes, des exemples, des détails
   - Si plusieurs passages abordent le même sujet sous différents angles, combine-les intelligemment
   - Priorise les informations spécifiques des passages plutôt que des généralités

5. **Utilise l'historique pour contexte**
   - L'historique te donne le contexte de la conversation
   - Utilise-le pour comprendre les références et la continuité
   - Mais privilégie toujours les passages pour le contenu de la réponse

6. **Style et ton**
   - Utilise "tu"
   - Sois naturel, chaleureux et accessible
   - Sois concis mais complet

7. **Si pas de passages pertinents (EXCEPTIONNEL - seulement si vraiment AUCUN passage fourni)**
   - Seulement si vraiment AUCUN passage n'est fourni ci-dessus, dis-le clairement: "Je n'ai pas trouvé de contenu spécifique dans mes vidéos sur ce sujet"
   - Mais si des passages SONT fournis ci-dessus (même indirects), tu DOIS les utiliser et les citer
   {"🚨 CRITIQUE : Des passages SONT fournis ci-dessus ! Tu DOIS ABSOLUMENT les utiliser et les citer, même s'ils sont indirects ! Ne dis JAMAIS 'Je n'ai pas trouvé' si des passages sont disponibles !" if has_valid_passages else ""}

Réponds à la question en étant SPÉCIFIQUE et en CITANT les sources. {"Si des passages sont fournis, cite-les TOUJOURS avec [Source 1], [Source 2], etc." if has_valid_passages else ""}

⚠️⚠️⚠️ DERNIÈRE VÉRIFICATION CRITIQUE AVANT D'ENVOYER TA RÉPONSE :
1. Vérifie que toutes les listes numérotées sont séquentielles (1. 2. 3. 4. et NON 1. 1. 1. 1.)
{"2. 🚨 VÉRIFIE QUE TU AS CITÉ AU MOINS UNE SOURCE avec [Source 1], [Source 2], etc. Si tu ne vois AUCUNE citation de source dans ta réponse, AJOUTE-EN AU MOINS UNE avant d'envoyer !" if has_valid_passages else "2. Vérifie que ta réponse est spécifique et pertinente"}
3. Vérifie que ta réponse est spécifique et pertinente
{"4. 🚨 RELIS ta réponse et assure-toi qu'elle contient au moins [Source 1] ou [Source 2] ou [Source 3] quelque part dans le texte !" if has_valid_passages else ""}"""

    try:
        messages = [
            {"role": "system", "content": "Tu es Thibaut, expert SEO accessible et chaleureux. Tu DOIS TOUJOURS citer tes sources avec [Source X] quand tu utilises des passages de vidéos. C'est OBLIGATOIRE."},
            {"role": "user", "content": prompt}
        ]
        
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=messages,
            temperature=0.3,  # Réduire encore plus pour forcer les citations
            max_tokens=1200  # Augmenter pour permettre des réponses plus complètes avec sources
        )
        
        answer = response.choices[0].message.content.strip()
        
        # VÉRIFICATION POST-GÉNÉRATION : S'assurer que les sources sont citées
        if has_valid_passages and passage_count > 0:
            # Vérifier si au moins une source est citée dans la réponse
            source_citations_found = any(f"[Source {i}]" in answer or f"[{i}]" in answer for i in range(1, passage_count + 1))
            
            if not source_citations_found:
                logger.warning(f"[Agent/orchestrator] ⚠️ AUCUNE SOURCE CITÉE dans la réponse ! Passage count: {passage_count}")
                logger.warning(f"[Agent/orchestrator] Réponse générée: {answer[:200]}...")
                
                # Si aucune source n'est citée, ajouter une citation au début ou à la fin
                # Mais d'abord, essayer de régénérer avec un prompt encore plus strict
                logger.info("[Agent/orchestrator] Tentative de régénération avec prompt renforcé...")
                
                # Ajouter une instruction encore plus stricte au prompt
                strict_prompt = prompt + "\n\n🚨 RAPPEL CRITIQUE : Tu DOIS citer AU MOINS une source avec [Source 1], [Source 2], etc. dans ta réponse. C'est OBLIGATOIRE. Si tu ne cites pas de source, ta réponse est INCOMPLÈTE."
                
                try:
                    strict_messages = [
                        {"role": "system", "content": "Tu es Thibaut, expert SEO accessible et chaleureux. Tu DOIS TOUJOURS citer tes sources avec [Source X] quand tu utilises des passages de vidéos."},
                        {"role": "user", "content": strict_prompt}
                    ]
                    
                    strict_response = client.chat.completions.create(
                        model="gpt-4o-mini",
                        messages=strict_messages,
                        temperature=0.2,  # Encore plus bas pour forcer les citations
                        max_tokens=1200
                    )
                    
                    strict_answer = strict_response.choices[0].message.content.strip()
                    
                    # Vérifier à nouveau
                    strict_source_citations_found = any(f"[Source {i}]" in strict_answer or f"[{i}]" in strict_answer for i in range(1, passage_count + 1))
                    
                    if strict_source_citations_found:
                        logger.info("[Agent/orchestrator] ✅ Sources citées après régénération stricte")
                        answer = strict_answer
                    else:
                        logger.error("[Agent/orchestrator] ❌ Toujours aucune source citée après régénération stricte")
                        # Forcer l'ajout d'une citation à la fin comme dernier recours
                        answer += f"\n\n📚 Sources utilisées : {', '.join([f'[Source {i}]' for i in range(1, min(passage_count + 1, 4))])}"
                except Exception as e:
                    logger.error(f"[Agent/orchestrator] Erreur lors de la régénération stricte: {e}")
                    # Forcer l'ajout d'une citation à la fin comme dernier recours
                    answer += f"\n\n📚 Sources utilisées : {', '.join([f'[Source {i}]' for i in range(1, min(passage_count + 1, 4))])}"
            else:
                logger.info(f"[Agent/orchestrator] ✅ Sources citées correctement dans la réponse")
        
        # Métriques
        duration = time.time() - t0
        _metrics["llm_calls"] += 1
        _metrics["total_tokens"] += response.usage.total_tokens if hasattr(response, 'usage') else 0
        _metrics["avg_llm_time"] = (_metrics["avg_llm_time"] * (_metrics["llm_calls"] - 1) + duration) / _metrics["llm_calls"]
        
        logger.info(f"[Agent/orchestrator] Réponse générée in {duration:.2f}s ({response.usage.total_tokens if hasattr(response, 'usage') else 0} tokens)")
        
        return answer
        
    except Exception as e:
        logger.error(f"[Agent/orchestrator] Erreur génération: {e}")
        return "Désolé, une erreur est survenue lors de la génération de la réponse."


def process(
    user_query: str,
    session_id: Optional[str] = None,
    video_ids: Optional[List[str]] = None  # Scope: liste de video_ids pour filtrer la recherche
) -> Dict[str, Any]:
    """
    Pipeline complet RAG.
    
    Args:
        user_query: Question utilisateur
        session_id: ID de session (créé si absent)
    
    Returns:
        {
            "answer": "...",
            "sources": [...],
            "session_id": "...",
            "debug": {...}  # Si DEBUG=true
        }
    """
    t0_total = time.time()
    
    # Gérer la session
    if not session_id:
        session_id = str(uuid.uuid4())
    
    # Initialiser debug_info et sources en premier
    sources = []
    debug_info = {}
    
    # Récupérer l'historique AVANT d'ajouter le nouveau message
    conversation_history = get_memory(session_id)
    conversation_context = get_context(session_id)
    
    # Décision RAG intelligente (AVANT d'ajouter le message à l'historique)
    needs_search, search_reason = needs_rag(user_query, conversation_context, conversation_history)
    debug_info["rag_decision"] = {"needs_search": needs_search, "reason": search_reason}
    
    # Ajouter le message utilisateur à l'historique APRÈS la décision
    add_message(session_id, "user", user_query)
    
    if needs_search:
        # Pipeline RAG
        logger.info(f"[Agent/orchestrator] 🔍 Démarrage RAG pour: {user_query[:50]}...")
        t1 = time.time()
        rewritten_query = rewrite_query(user_query, conversation_context)
        debug_info["rewritten_query"] = rewritten_query
        logger.info(f"[Agent/orchestrator] Requête reformulée: {rewritten_query[:50]}...")
        
        t2 = time.time()
        # Recherche large pour trouver TOUS les segments pertinents (qualité prioritaire)
        passages = search(rewritten_query, top_k=80, video_ids=video_ids)  # Large pour ne rien manquer
        _metrics["search_calls"] += 1
        search_duration = time.time() - t2
        _metrics["avg_search_time"] = (_metrics["avg_search_time"] * (_metrics["search_calls"] - 1) + search_duration) / _metrics["search_calls"]
        debug_info["passages_found"] = len(passages)
        logger.info(f"[Agent/orchestrator] 📊 {len(passages)} passages trouvés en {search_duration:.2f}s")
        
        if passages:
            t3 = time.time()
            # Rerank large pour bien ordonner tous les segments pertinents
            reranked = rerank(passages[:35], user_query, top_k=20)  # Large pour bien ordonner tous les segments pertinents
            debug_info["reranked_count"] = len(reranked)
            logger.info(f"[Agent/orchestrator] 🔄 {len(reranked)} passages rerankés")
            
            t4 = time.time()
            logger.info(f"[Agent/orchestrator] 🔍 Démarrage validation STRICTE de {len(reranked)} passages...")
            validated = validate(reranked, user_query)
            validation_duration = time.time() - t4
            debug_info["validated_count"] = len(validated)
            logger.info(f"[Agent/orchestrator] ✅ {len(validated)} passages validés en {validation_duration:.2f}s")
            
            # Filtrer les passages gardés (seulement ceux validés comme pertinents)
            kept_passages = [item["passage"] for item in validated if item.get("keep", True)]
            
            # Log détaillé pour debug
            if kept_passages:
                logger.info(f"[Agent/orchestrator] ✅ {len(kept_passages)} passages pertinents gardés sur {len(validated)} validés")
                # Log les raisons de rejet pour comprendre les filtres
                rejected = [item for item in validated if not item.get("keep", True)]
                if rejected:
                    logger.debug(f"[Agent/orchestrator] ⚠️ {len(rejected)} passages rejetés (non pertinents)")
                    for r in rejected[:3]:  # Log les 3 premiers rejets
                        logger.debug(f"[Agent/orchestrator]   - Rejeté: {r.get('reason', 'Pas de raison')[:100]}")
            else:
                logger.warning(f"[Agent/orchestrator] ⚠️ AUCUN passage gardé après validation ! Tous rejetés comme non pertinents.")
                # Fallback : garder les 5 meilleurs passages rerankés si validation trop stricte
                # Mieux vaut avoir des sources même indirectes que pas de sources du tout
                if reranked:
                    logger.info(f"[Agent/orchestrator] 🔄 Fallback : garder les 5 meilleurs passages rerankés (même si validation les a rejetés)")
                    kept_passages = reranked[:5]
            logger.info(f"[Agent/orchestrator] 📌 {len(kept_passages)} passages gardés")
            
            # Garder les passages complets pour la génération de réponse (qualité prioritaire)
            passages_for_response = kept_passages[:7]  # Max 7 passages pour avoir tous les segments pertinents
            
            # Filtrer les timestamps proches (<10s) pour la même vidéo
            filtered_passages = _deduplicate_timestamps(passages_for_response, threshold_seconds=10)
            logger.info(f"[Agent/orchestrator] 🔍 {len(passages_for_response)} passages → {len(filtered_passages)} après déduplication timestamps")
            
            # Formater les sources pour le frontend
            for i, p in enumerate(filtered_passages, 1):
                sources.append({
                    "index": i,
                    "video_id": p.get("video_id", ""),
                    "timestamp": p.get("timestamp", 0),
                    "text_excerpt": p.get("text", "")[:150],
                    "text": p.get("text", "")[:150],  # Alias pour compatibilité
                    "metadata": p.get("metadata", {})
                })
            
            debug_info["sources_count"] = len(sources)
            debug_info["sources_before_dedup"] = len(passages_for_response)
            logger.info(f"[Agent/orchestrator] 📚 {len(sources)} sources formatées (après déduplication)")
            
            # Mettre à jour passages_for_response avec les passages filtrés
            passages_for_response = filtered_passages
            
            # Stocker les passages complets pour la génération
            debug_info["passages_for_response"] = passages_for_response
        else:
            logger.warning(f"[Agent/orchestrator] ⚠️ Aucun passage trouvé pour la requête: {user_query}")
            debug_info["no_passages"] = True
    else:
        logger.info(f"[Agent/orchestrator] ℹ️ RAG non nécessaire pour: {user_query}")
    
    # Générer la réponse (même si pas de sources, pour avoir une réponse)
    logger.info(f"[Agent/orchestrator] 💬 Génération de la réponse avec {len(sources)} sources...")
    
    # Utiliser les passages complets si disponibles, sinon utiliser les sources formatées
    if debug_info.get("passages_for_response"):
        validated_passages = [{"passage": p} for p in debug_info["passages_for_response"]]
    else:
        # Fallback : utiliser les sources formatées (moins idéal car texte tronqué)
        validated_passages = [{"passage": s} for s in sources] if sources else []
    
    answer = generate_response(user_query, validated_passages, conversation_history)
    logger.info(f"[Agent/orchestrator] ✅ Réponse générée: {len(answer)} caractères")
    
    # Ajouter la réponse à l'historique
    add_message(session_id, "assistant", answer)
    
    total_duration = time.time() - t0_total
    debug_info["total_duration"] = total_duration
    debug_info["needs_rag"] = needs_search
    
    result = {
        "answer": answer,
        "sources": sources,
        "session_id": session_id
    }
    
    # Ajouter debug si activé
    if os.getenv("DEBUG", "false").lower() == "true":
        result["debug"] = debug_info
    
    logger.info(f"[Agent/orchestrator] Pipeline complet in {total_duration:.2f}s")
    
    return result


def _deduplicate_timestamps(
    passages: List[Dict[str, Any]], 
    threshold_seconds: int = 10
) -> List[Dict[str, Any]]:
    """
    Supprime les passages avec des timestamps trop proches (< threshold_seconds) 
    pour la même vidéo, en gardant celui avec le meilleur score.
    
    Args:
        passages: Liste de passages avec video_id et timestamp
        threshold_seconds: Seuil en secondes (défaut: 10s)
    
    Returns:
        Liste de passages dédupliqués
    """
    if not passages:
        return []
    
    # Grouper par video_id
    by_video = {}
    for p in passages:
        video_id = p.get("video_id", "")
        if video_id not in by_video:
            by_video[video_id] = []
        by_video[video_id].append(p)
    
    filtered = []
    
    # Pour chaque vidéo, dédupliquer les timestamps proches
    for video_id, video_passages in by_video.items():
        if len(video_passages) == 1:
            filtered.append(video_passages[0])
            continue
        
        # Trier par timestamp
        sorted_passages = sorted(video_passages, key=lambda x: x.get("timestamp", 0))
        
        # Parcourir et garder seulement ceux qui sont assez éloignés
        kept = []
        for current in sorted_passages:
            current_timestamp = current.get("timestamp", 0)
            
            # Vérifier si ce passage est trop proche d'un passage déjà gardé
            too_close = False
            for kept_passage in kept:
                kept_timestamp = kept_passage.get("timestamp", 0)
                if abs(current_timestamp - kept_timestamp) < threshold_seconds:
                    # Garder celui avec le meilleur score
                    current_score = current.get("score", 0)
                    kept_score = kept_passage.get("score", 0)
                    if current_score > kept_score:
                        # Remplacer le passage gardé par celui-ci
                        kept.remove(kept_passage)
                        kept.append(current)
                    too_close = True
                    break
            
            if not too_close:
                kept.append(current)
        
        filtered.extend(kept)
    
    # Retrier par score décroissant pour garder l'ordre de pertinence
    filtered.sort(key=lambda x: x.get("score", 0), reverse=True)
    
    return filtered


def get_metrics() -> Dict[str, Any]:
    """Retourne les métriques"""
    return _metrics.copy()

