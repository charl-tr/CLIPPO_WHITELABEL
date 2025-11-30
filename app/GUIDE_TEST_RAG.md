# 🧪 Guide de Test RAG - Visibilité Complète

## 🎯 Objectif

Tester et itérer sur la logique RAG avec **visibilité complète** sur chaque étape du pipeline.

---

## 🚀 Méthodes de Test

### 1. **Interface Web de Test** (Recommandé)

**URL :** `http://localhost:8000/test-rag`

Interface visuelle qui montre :
- ✅ Chaque étape du pipeline
- ✅ Durée de chaque étape
- ✅ Résultats intermédiaires
- ✅ Sources finales
- ✅ Statistiques (scores, taux de rejet, etc.)

**Utilisation :**
1. Lancer le serveur : `python main.py`
2. Ouvrir : `http://localhost:8000/test-rag`
3. Entrer une question et cliquer "Tester Pipeline"
4. Voir tous les détails en temps réel

---

### 2. **Endpoint Pipeline Complet**

**POST** `/api/test/pipeline`

```bash
curl -X POST http://localhost:8000/api/test/pipeline \
  -H "Content-Type: application/json" \
  -d '{
    "query": "comment optimiser mon SEO ?",
    "show_intermediate": true
  }'
```

**Réponse détaillée :**
```json
{
  "query": "comment optimiser mon SEO ?",
  "needs_rag": true,
  "steps": {
    "decision_rag": {
      "needs_search": true,
      "duration_ms": 0.5
    },
    "query_rewrite": {
      "original": "...",
      "rewritten": "...",
      "duration_ms": 450.2
    },
    "search": {
      "count": 50,
      "duration_ms": 230.5,
      "top_5_scores": [0.85, 0.82, 0.78, 0.75, 0.72],
      "passages": [...]  // Si show_intermediate=true
    },
    "rerank": {
      "input_count": 20,
      "output_count": 10,
      "duration_ms": 670.3,
      "top_5_scores": [...],
      "reranked": [...]  // Si show_intermediate=true
    },
    "validate": {
      "input_count": 10,
      "kept": 7,
      "rejected": 3,
      "duration_ms": 890.1,
      "kept_passages": [...],
      "rejected_passages": [...]
    },
    "format_sources": {
      "count": 5,
      "sources": [...]
    }
  },
  "summary": {
    "passages_found": 50,
    "after_rerank": 10,
    "after_validate": 7,
    "final_sources": 5
  },
  "total_duration_ms": 2241.6
}
```

---

### 3. **Tests Individuels par Étape**

#### Test Query Rewrite

```bash
GET /api/test/query_rewrite?q=comment optimiser mon SEO&context=...
```

**Voir :**
- Requête originale vs reformulée
- Impact du contexte conversationnel
- Durée de reformulation

#### Test Search

```bash
GET /api/test/search?q=SEO&top_k=50
```

**Voir :**
- Nombre de passages trouvés
- Distribution des scores (min/max/avg)
- Top passages avec scores
- Durée de recherche
- Cache hit/miss

#### Test Rerank

```bash
POST /api/test/rerank
{
  "passages": [...],
  "query": "comment optimiser mon SEO"
}
```

**Voir :**
- Ordre avant/après reranking
- Changement des scores
- Durée de reranking

#### Test Validate

```bash
POST /api/test/validate
{
  "passages": [...],
  "query": "comment optimiser mon SEO"
}
```

**Voir :**
- Passages gardés vs rejetés
- Raisons de rejet pour chaque passage
- Taux de rejet
- Durée de validation

---

### 4. **Chat avec Debug** (Dans l'interface normale)

**POST** `/api/debug/chat`

Version du chat qui retourne **tout** :
- Réponse normale
- Sources
- **+ Détails complets du pipeline**

```bash
curl -X POST http://localhost:8000/api/debug/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "comment optimiser mon SEO ?",
    "show_pipeline": true
  }'
```

---

### 5. **Test Mémoire Conversationnelle**

```bash
# Voir la mémoire d'une session
GET /api/test/memory?session_id=uuid-...

# Ajouter un message (pour test)
POST /api/test/memory/add?session_id=uuid-...&role=user&content=test
```

---

## 📊 Métriques et Diagnostics

### Diagnostics Généraux

```bash
GET /api/diagnostics
```

**Retourne :**
- Nombre d'appels LLM
- Temps moyen LLM
- Tokens consommés
- Appels recherche
- Temps moyen recherche
- Cache hit rate
- Sessions actives
- Messages en mémoire

---

## 🔍 Workflow de Test Recommandé

### Étape 1 : Test Pipeline Complet

```bash
# Via interface web
http://localhost:8000/test-rag

# Ou via curl
curl -X POST http://localhost:8000/api/test/pipeline \
  -H "Content-Type: application/json" \
  -d '{"query": "comment optimiser mon SEO ?", "show_intermediate": true}'
```

**Vérifier :**
- ✅ Pipeline s'exécute sans erreur
- ✅ Chaque étape a une durée raisonnable
- ✅ Nombre de passages à chaque étape
- ✅ Sources finales pertinentes

---

### Étape 2 : Identifier les Goulots d'Étranglement

Regarder les durées dans `steps` :
- `query_rewrite.duration_ms` : ~400-600ms normal
- `search.duration_ms` : ~200-400ms normal
- `rerank.duration_ms` : ~600-1000ms normal
- `validate.duration_ms` : ~800-1200ms normal

**Si trop lent :**
- Vérifier le nombre de passages
- Vérifier les appels OpenAI
- Vérifier le cache

---

### Étape 3 : Tester Chaque Étape Individuellement

Si un problème est identifié, tester l'étape spécifique :

```bash
# Exemple : problème avec la recherche
GET /api/test/search?q=SEO&top_k=50

# Vérifier :
# - Nombre de résultats
# - Scores (sont-ils pertinents ?)
# - Durée
```

---

### Étape 4 : Itérer sur les Paramètres

**Modifier les paramètres dans le code :**

1. **Seuils de recherche** : `app/rag/search.py`
   - `top_k` initial
   - `similarity_threshold`

2. **Reranking** : `app/rag/rerank.py`
   - `top_k` après reranking
   - Température OpenAI

3. **Validation** : `app/rag/validate.py`
   - Critères de validation
   - Température OpenAI

4. **Orchestrator** : `app/agent/orchestrator.py`
   - Logique de décision RAG
   - Nombre max de sources

**Puis re-tester immédiatement** via l'interface web.

---

## 🎨 Interface de Test Web

L'interface `/test-rag` permet de :

1. **Tester rapidement** : Entrer une question, voir tout
2. **Comparer** : Tester plusieurs questions côte à côte
3. **Itérer** : Modifier le code, re-tester immédiatement
4. **Visualiser** : Voir les scores, les rejets, les durées

**Fonctionnalités :**
- ✅ Affichage de chaque étape
- ✅ JSON formaté pour chaque résultat
- ✅ Statistiques visuelles
- ✅ Sources finales avec scores
- ✅ Durées colorées (vert = rapide, rouge = lent)

---

## 🔧 Mode Debug dans Chat Normal

Pour tester dans l'interface `chat.html` avec visibilité :

1. **Activer DEBUG** :
```bash
export DEBUG=true
python main.py
```

2. **Utiliser `/api/debug/chat`** au lieu de `/api/chat`

Ou modifier temporairement `chat.html` :
```javascript
const response = await fetch('http://localhost:8000/api/debug/chat', {
  // ...
});
```

3. **Voir les détails** dans la console ou dans `response.debug`

---

## 📝 Checklist de Test

### Test Fonctionnel

- [ ] Pipeline s'exécute sans erreur
- [ ] Sources retournées pour questions SEO
- [ ] Pas de sources pour questions hors sujet
- [ ] Mémoire conversationnelle fonctionne
- [ ] Timestamps corrects dans les sources

### Test Performance

- [ ] Durée totale < 3s pour questions simples
- [ ] Cache fonctionne (2ème appel plus rapide)
- [ ] Pas de timeout sur questions complexes

### Test Qualité

- [ ] Sources pertinentes (vérifier manuellement)
- [ ] Réponses citent les sources [1], [2]
- [ ] Pas de sources inventées
- [ ] Réponses cohérentes avec le contexte

---

## 🐛 Dépannage

### Problème : Aucun passage trouvé

**Tester :**
```bash
GET /api/test/search?q=SEO&top_k=50
```

**Vérifier :**
- ChromaDB contient des vidéos indexées
- Les scores sont > 0
- Les métadonnées sont présentes

### Problème : Tous les passages rejetés

**Tester :**
```bash
POST /api/test/validate
```

**Vérifier :**
- Les raisons de rejet dans `rejected_passages`
- Ajuster les critères de validation si nécessaire

### Problème : Pipeline trop lent

**Vérifier :**
- Durée de chaque étape dans `steps`
- Identifier l'étape la plus lente
- Tester cette étape individuellement

---

## 🚀 Itération Rapide

**Workflow recommandé :**

1. **Modifier le code** (ex: seuils, prompts)
2. **Recharger le serveur** (si --reload activé)
3. **Tester via `/test-rag`** (interface web)
4. **Voir les résultats** immédiatement
5. **Itérer** jusqu'à satisfaction

**Avantage :** Pas besoin de curl, tout est visuel et immédiat.

---

## 📊 Exemple de Test Complet

```bash
# 1. Test pipeline complet
curl -X POST http://localhost:8000/api/test/pipeline \
  -d '{"query": "top of funnel vs bottom of funnel", "show_intermediate": true}'

# 2. Voir les résultats détaillés
# → Vérifier : passages trouvés, reranking, validation

# 3. Si problème, tester étape par étape
curl "http://localhost:8000/api/test/search?q=top%20of%20funnel&top_k=20"

# 4. Vérifier la validation
curl -X POST http://localhost:8000/api/test/validate \
  -d '{"passages": [...], "query": "top of funnel vs bottom of funnel"}'

# 5. Itérer sur les paramètres et re-tester
```

---

## 🎯 Points Clés

- **Interface web** : `/test-rag` pour test visuel rapide
- **Endpoint pipeline** : `/api/test/pipeline` pour test programmatique
- **Tests individuels** : `/api/test/*` pour déboguer étape par étape
- **Debug chat** : `/api/debug/chat` pour voir tout dans le chat normal
- **Diagnostics** : `/api/diagnostics` pour métriques globales

**Tout est testable indépendamment et visuellement !**

