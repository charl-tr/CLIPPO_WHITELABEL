# 🔍 Guide de Débogage - Comment voir ce qui se passe en backend

## 📋 Méthodes pour déboguer

### 1. **Voir les logs directement dans le terminal** (Recommandé ✅)

Quand tu lances le serveur avec `./start_server.sh`, **tous les logs apparaissent directement dans le terminal**.

Les logs incluent maintenant :
- 🔍 Démarrage RAG
- 📊 Nombre de passages trouvés
- 🔄 Reranking
- ✅ Validation
- 📚 Sources formatées
- ⚠️ Erreurs avec stack trace

**Exemple de ce que tu verras :**
```
INFO - [Agent/orchestrator] 🔍 Démarrage RAG pour: salut tu as accès...
INFO - [Agent/orchestrator] Requête reformulée: accès vidéos contenu...
INFO - [RAG/search] 📊 15 passages trouvés en 0.23s
INFO - [Agent/orchestrator] 🔄 10 passages rerankés
INFO - [Agent/orchestrator] ✅ 8 passages validés
INFO - [Agent/orchestrator] 📌 5 passages gardés
INFO - [Agent/orchestrator] 📚 5 sources formatées
```

---

### 2. **Activer le mode DEBUG pour plus de détails**

Pour voir **encore plus de détails** (durées, scores, etc.) :

```bash
# Dans le terminal où tu lances le serveur
export DEBUG=true
export LOG_LEVEL=DEBUG
./start_server.sh
```

Ou directement dans `.env` :
```bash
DEBUG=true
LOG_LEVEL=DEBUG
```

**Ce que tu verras en plus :**
- Durées de chaque étape
- Scores de similarité
- Détails des passages rejetés
- Informations de cache

---

### 3. **Tester directement avec le script Python**

J'ai créé un script de test pour tester le RAG directement :

```bash
# Tester une question simple
python scripts/test_rag.py "salut tu as accès à toutes les vidéos ?"

# Tester avec un scope spécifique
python scripts/test_rag.py "comment optimiser le SEO ?" --video-ids VIDEO_ID_1 VIDEO_ID_2
```

**Ce script affiche :**
- ✅ La réponse complète
- 📚 Toutes les sources trouvées
- 🔍 Toutes les infos de debug (durées, passages, etc.)
- ❌ Les erreurs avec stack trace complète

---

### 4. **Utiliser l'endpoint de debug dans le navigateur**

Tu peux tester directement via l'API :

**Dans ton navigateur ou avec curl :**
```bash
curl -X POST http://localhost:8000/api/debug/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "salut tu as accès à toutes les vidéos ?"}'
```

**Ou via l'interface Swagger :**
1. Va sur http://localhost:8000/docs
2. Trouve l'endpoint `/api/debug/chat`
3. Clique sur "Try it out"
4. Entre ta question
5. Vois tous les détails dans la réponse

---

### 5. **Vérifier les logs dans la console du navigateur**

Dans `chat.html`, ouvre la console du navigateur (F12) et regarde les logs JavaScript.

Les requêtes API sont loggées avec :
- La requête envoyée
- La réponse reçue
- Les erreurs éventuelles

---

## 🎯 Checklist de débogage

### Si le RAG ne fonctionne pas :

1. **Vérifier que ChromaDB contient des données**
   ```bash
   curl http://localhost:8000/chromadb/list
   ```

2. **Vérifier que le serveur tourne**
   ```bash
   curl http://localhost:8000/api/chat/status
   ```

3. **Vérifier les logs du serveur**
   - Regarde le terminal où `./start_server.sh` tourne
   - Cherche les messages d'erreur en rouge
   - Vérifie que les étapes RAG s'exécutent

4. **Tester avec le script Python**
   ```bash
   python scripts/test_rag.py "ta question"
   ```

5. **Vérifier que `needs_rag` retourne `True`**
   - Maintenant, il retourne toujours `True` (j'ai modifié ça)
   - Donc le RAG devrait toujours s'activer

---

## 🔧 Variables d'environnement utiles

Ajoute dans `.env` pour plus de visibilité :

```bash
# Activer le debug
DEBUG=true

# Niveau de log (DEBUG, INFO, WARNING, ERROR)
LOG_LEVEL=DEBUG

# Désactiver le cache pour tester
# (modifier dans app/rag/search.py si besoin)
```

---

## 📊 Comprendre les logs

### Logs normaux (INFO) :
- `🔍 Démarrage RAG` → Le pipeline RAG commence
- `📊 X passages trouvés` → Recherche vectorielle réussie
- `🔄 X passages rerankés` → Reranking effectué
- `✅ X passages validés` → Validation effectuée
- `📚 X sources formatées` → Sources prêtes pour la réponse

### Logs d'erreur :
- `⚠️ Aucun passage trouvé` → ChromaDB vide ou requête non pertinente
- `❌ Erreur` → Problème technique (voir la stack trace)

---

## 🚀 Test rapide

Pour tester rapidement si tout fonctionne :

```bash
# 1. Lancer le serveur (dans un terminal)
./start_server.sh

# 2. Dans un autre terminal, tester
python scripts/test_rag.py "test"

# 3. Regarder les logs dans le premier terminal
```

Si tu vois des erreurs, copie-les et je t'aide à les résoudre !

