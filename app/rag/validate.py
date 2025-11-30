"""
Validate Module
Valide la pertinence de chaque passage avec OpenAI
"""
import os
import time
import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

# OpenAI client
try:
    from openai import OpenAI
    import httpx
    # Créer un client avec timeout configuré
    api_key = os.getenv("OPENAI_API_KEY")
    if api_key:
        client = OpenAI(
            api_key=api_key,
            timeout=httpx.Timeout(30.0, connect=10.0)  # 30s total, 10s pour connexion
        )
    else:
        client = None
except ImportError:
    client = None


def validate(
    passages: List[Dict[str, Any]],
    user_query: str
) -> List[Dict[str, Any]]:
    """
    Valide la pertinence de chaque passage avec OpenAI.
    
    Args:
        passages: Liste de passages à valider
        user_query: Question originale de l'utilisateur
    
    Returns:
        Liste de passages avec champ 'keep' (bool) et 'reason' (str)
    """
    t0 = time.time()
    
    if not client:
        logger.warning("[RAG/validate] OpenAI non disponible, tous les passages acceptés")
        return [{"passage": p, "keep": True, "reason": "OpenAI non disponible"} for p in passages]
    
    if not passages:
        return []
    
    try:
        # Préparer le prompt avec tous les passages
        passages_list = []
        for i, p in enumerate(passages):
            passages_list.append(f"[{i+1}] {p['text'][:400]}...")
        
        passages_text = "\n\n".join(passages_list)
        
        prompt = f"""Tu es un expert en validation de pertinence de contenu SEO/marketing digital.

Question utilisateur: "{user_query}"

Passages à valider:
{passages_text}

Pour chaque passage, détermine s'il est PERTINENT pour répondre DIRECTEMENT à l'INTENTION de la question.

✅ PERTINENT si:
- **Répond à l'intention** : Le passage explique, décrit ou donne des exemples qui répondent à ce que l'utilisateur cherche (directement ou indirectement)
- **Contient des informations exploitables** : Le passage apporte des détails, des étapes, des exemples, des informations utilisables
- **Traite du même sujet/thème** : Le passage apporte des informations sur le même domaine et peut aider à répondre à la question
- **Apporte de la valeur** : Le passage contient des informations utiles, même si indirectes
- **Règle d'inclusion** : En cas de doute, privilégie l'inclusion - mieux vaut avoir tous les segments pertinents

❌ NON PERTINENT si:
- **Complètement hors sujet** : Le passage ne traite pas du tout du domaine de la question
- **Aucune information utile** : Le passage mentionne juste le sujet sans apporter de contenu exploitable, sans détails, sans exemples
- **Trop vague ou générique** : Le passage est trop général et n'apporte rien de spécifique ou d'exploitable
- **Ne répond pas à l'intention** : Le passage traite du domaine mais ne répond pas vraiment à ce que l'utilisateur cherche

⚠️ RÈGLE : 
- Privilégie la pertinence DIRECTE et les informations EXPLOITABLES
- Un passage qui mentionne juste le sujet sans donner de détails = NON PERTINENT
- Un passage qui répond indirectement mais apporte des informations utiles = PERTINENT
- Si la question est vraiment hors sujet (jamais abordé dans les vidéos), alors rejette les passages non pertinents
- Sinon, privilégie l'inclusion : mieux vaut avoir tous les segments pertinents même s'ils sont indirects

Réponds au format JSON:
{{
  "results": [
    {{"index": 1, "keep": true, "reason": "..."}},
    {{"index": 2, "keep": false, "reason": "..."}},
    ...
  ]
}}"""

        logger.info(f"[RAG/validate] Validation de {len(passages)} passages...")
        logger.debug(f"[RAG/validate] Prompt length: {len(prompt)} caractères")
        
        try:
            logger.info(f"[RAG/validate] ⏳ Appel OpenAI en cours (timeout: 30s)...")
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "Tu valides la pertinence de passages. Réponds en JSON uniquement."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
                max_tokens=2000  # Augmenté pour éviter le JSON tronqué
            )
            logger.info(f"[RAG/validate] ✅ Réponse OpenAI reçue")
        except Exception as api_error:
            logger.error(f"[RAG/validate] ❌ Erreur API OpenAI: {api_error}", exc_info=True)
            raise
        
        # Parser la réponse JSON
        import json
        import re
        try:
            response_content = response.choices[0].message.content.strip()
            logger.info(f"[RAG/validate] 📝 Contenu reçu: {len(response_content)} caractères")
            
            # Essayer de nettoyer le JSON si nécessaire (retirer markdown code blocks)
            if response_content.startswith("```"):
                # Extraire le JSON du code block
                json_match = re.search(r'```(?:json)?\s*(\{.*\})\s*```', response_content, re.DOTALL)
                if json_match:
                    response_content = json_match.group(1)
            
            # Essayer de parser le JSON
            try:
                result_data = json.loads(response_content)
                logger.info(f"[RAG/validate] ✅ JSON parsé avec succès")
            except json.JSONDecodeError as json_error:
                # Si le JSON est tronqué, essayer de le réparer
                logger.warning(f"[RAG/validate] ⚠️ JSON malformé, tentative de réparation: {json_error}")
                
                # Essayer de trouver et fermer les structures JSON ouvertes
                # Chercher le dernier objet/array complet
                if '"results"' in response_content and '[' in response_content:
                    # Trouver le début de results
                    results_start = response_content.find('"results"')
                    if results_start != -1:
                        # Trouver le [ après results
                        bracket_start = response_content.find('[', results_start)
                        if bracket_start != -1:
                            # Compter les brackets pour trouver la fin
                            bracket_count = 0
                            last_valid_pos = bracket_start
                            for i in range(bracket_start, len(response_content)):
                                if response_content[i] == '[':
                                    bracket_count += 1
                                elif response_content[i] == ']':
                                    bracket_count -= 1
                                    if bracket_count == 0:
                                        last_valid_pos = i
                                        break
                            
                            # Si on a trouvé une structure complète, utiliser seulement cette partie
                            if last_valid_pos > bracket_start:
                                partial_json = response_content[:last_valid_pos + 1] + ']}'
                                try:
                                    result_data = json.loads(partial_json)
                                    logger.info(f"[RAG/validate] ✅ JSON réparé et parsé avec succès")
                                except:
                                    pass
                
                # Si la réparation a échoué, utiliser un fallback : garder tous les passages
                if 'result_data' not in locals() or result_data is None:
                    logger.warning(f"[RAG/validate] ⚠️ Impossible de parser JSON, fallback: garder tous les passages")
                    # Fallback : créer un résultat qui garde tous les passages
                    result_data = {
                        "results": [
                            {"index": i + 1, "keep": True, "reason": "Fallback: JSON parsing failed"}
                            for i in range(len(passages))
                        ]
                    }
        except Exception as e:
            logger.error(f"[RAG/validate] ❌ Erreur inattendue lors du parsing: {e}")
            logger.error(f"[RAG/validate] Contenu reçu: {response_content[:500] if 'response_content' in locals() else 'N/A'}...")
            # Fallback : garder tous les passages
            result_data = {
                "results": [
                    {"index": i + 1, "keep": True, "reason": "Fallback: parsing error"}
                    for i in range(len(passages))
                ]
            }
        
        validated = []
        for item in result_data.get("results", []):
            idx = item.get("index", 0) - 1  # Convertir en index 0-based
            if 0 <= idx < len(passages):
                validated.append({
                    "passage": passages[idx],
                    "keep": item.get("keep", True),
                    "reason": item.get("reason", "")
                })
        
        # Si parsing échoue, accepter tous les passages
        if not validated:
            logger.warning("[RAG/validate] Échec parsing, tous les passages acceptés")
            return [{"passage": p, "keep": True, "reason": "Parsing échoué"} for p in passages]
        
        duration = time.time() - t0
        kept = sum(1 for v in validated if v["keep"])
        logger.info(f"[RAG/validate] {kept}/{len(passages)} passages validés in {duration:.2f}s")
        
        return validated
        
    except Exception as e:
        logger.error(f"[RAG/validate] ❌ Erreur: {e}", exc_info=True)
        import traceback
        logger.error(f"[RAG/validate] Stack trace: {traceback.format_exc()}")
        # Fallback: accepter tous les passages
        return [{"passage": p, "keep": True, "reason": f"Erreur: {str(e)}"} for p in passages]

