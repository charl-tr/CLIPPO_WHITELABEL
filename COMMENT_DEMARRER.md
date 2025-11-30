# 🚀 Comment Démarrer le Serveur

## ⚠️ Problème Supabase

Si tu as l'erreur `Supabase credentials are missing`, tu as **2 options** :

### Option 1 : Tester uniquement le RAG (sans Supabase) ✅

**Utiliser `main_rag.py`** qui n'inclut que les routes RAG :

```bash
./start_rag_test.sh
# Ou directement
python main_rag.py
```

**Avantages :**
- ✅ Pas besoin de configurer Supabase
- ✅ Parfait pour tester et itérer sur le RAG
- ✅ Toutes les fonctionnalités RAG disponibles

**Limitations :**
- ❌ Pas d'accès aux routes vidéos/studio
- ❌ Pas de gestion de vidéos

---

### Option 2 : Configurer Supabase (pour tout)

Ajouter dans `.env` :
```bash
SUPABASE_URL=https://ton-projet.supabase.co
SUPABASE_SERVICE_ROLE_KEY=ton-service-role-key
```

Puis utiliser `./start_server.sh` normalement.

---

## 📋 Différence entre les méthodes

### 1. **`./start_server.sh`** (Recommandé ✅)

**Ce que fait le script :**
- ✅ Vérifie que le port 8000 est libre
- ✅ Utilise le bon environnement Python (conda `gavebot` ou `whisperx_env`)
- ✅ Active le **reload automatique** (`--reload`) → Modifications de code rechargées automatiquement
- ✅ Configure les variables d'environnement nécessaires
- ✅ Affiche les logs directement dans le terminal

**Commande :**
```bash
./start_server.sh
```

**Avantages :**
- **Rechargement automatique** : Modifie le code → sauvegarde → rechargement automatique
- **Environnement correct** : Utilise toujours le bon Python
- **Sécurité** : Vérifie le port avant de démarrer

---

### 2. **`python main.py`**

**Ce que fait la commande :**
- Lance directement l'app FastAPI via uvicorn
- **Pas de reload automatique** → Il faut redémarrer manuellement après chaque modification

**Commande :**
```bash
python main.py
```

**Avantages :**
- Simple et direct
- Pas besoin de script

**Inconvénients :**
- Pas de reload automatique
- Peut utiliser le mauvais Python si plusieurs environnements

---

## 🎯 Pour Tester le RAG

### Méthode Recommandée (SANS Supabase)

```bash
# 1. Démarrer le serveur RAG uniquement
./start_rag_test.sh
# Ou: python main_rag.py

# 2. Ouvrir l'interface de test
# http://localhost:8000/test-rag

# 3. Itérer rapidement :
#    - Modifier app/rag/search.py
#    - Sauvegarder → reload automatique
#    - Re-tester dans l'interface
```

### Méthode Alternative (avec Supabase configuré)

```bash
# 1. Démarrer le serveur avec reload
./start_server.sh

# 2. Dans un autre terminal, ouvrir l'interface de test
open http://localhost:8000/test-rag
# Ou dans le navigateur : http://localhost:8000/test-rag

# 3. Modifier le code (ex: app/rag/search.py)
# → Le serveur se recharge automatiquement

# 4. Re-tester immédiatement dans l'interface
# → Pas besoin de redémarrer !
```

---

## 🧪 Où Faire les Tests

### 1. **Interface Web de Test** (Le plus pratique)

**URL :** `http://localhost:8000/test-rag`

**Avantages :**
- ✅ Visuel et immédiat
- ✅ Voir tous les détails d'un coup
- ✅ Pas besoin de curl
- ✅ Parfait pour itérer rapidement

**Utilisation :**
1. Démarrer : `./start_server.sh`
2. Ouvrir : `http://localhost:8000/test-rag`
3. Tester une question
4. Modifier le code
5. Re-tester (reload automatique)

---

### 2. **Interface Chat Normale**

**URL :** `http://localhost:8000/chat.html`

**Pour tester :**
- Le comportement utilisateur réel
- L'affichage des sources
- La conversation

**Avec debug :**
- Modifier temporairement `chat.html` pour utiliser `/api/debug/chat`
- Ou activer `DEBUG=true` dans l'environnement

---

### 3. **Endpoints de Test** (Pour scripts/curl)

**Pipeline complet :**
```bash
curl -X POST http://localhost:8000/api/test/pipeline \
  -H "Content-Type: application/json" \
  -d '{"query": "comment optimiser mon SEO ?", "show_intermediate": true}'
```

**Tests individuels :**
```bash
# Query rewrite
curl "http://localhost:8000/api/test/query_rewrite?q=SEO"

# Search
curl "http://localhost:8000/api/test/search?q=SEO&top_k=10"

# Rerank
curl -X POST http://localhost:8000/api/test/rerank \
  -H "Content-Type: application/json" \
  -d '{"passages": [...], "query": "SEO"}'

# Validate
curl -X POST http://localhost:8000/api/test/validate \
  -H "Content-Type: application/json" \
  -d '{"passages": [...], "query": "SEO"}'
```

---

## 🔄 Workflow d'Itération Recommandé

### Avec `start_server.sh` (reload automatique)

```bash
# Terminal 1 : Serveur
./start_server.sh

# Terminal 2 : Tests
# Ouvrir http://localhost:8000/test-rag dans le navigateur

# Workflow :
# 1. Modifier app/rag/search.py (ex: changer top_k)
# 2. Sauvegarder
# 3. Le serveur se recharge automatiquement (voir dans Terminal 1)
# 4. Re-tester dans l'interface web
# 5. Itérer jusqu'à satisfaction
```

### Avec `python main.py` (reload manuel)

```bash
# Terminal 1 : Serveur
python main.py

# Terminal 2 : Tests
# Ouvrir http://localhost:8000/test-rag

# Workflow :
# 1. Modifier le code
# 2. Arrêter le serveur (Ctrl+C)
# 3. Redémarrer : python main.py
# 4. Re-tester dans l'interface
```

---

## 📊 Résumé

| Méthode | Reload Auto | Environnement | Recommandé pour |
|---------|-------------|----------------|-----------------|
| `./start_server.sh` | ✅ Oui | ✅ Vérifié | **Itération rapide** |
| `python main.py` | ❌ Non | ⚠️ Dépend du Python actif | Tests simples |

---

## 🎯 Pour Tester le RAG Spécifiquement

**Meilleure méthode :**

1. **Démarrer** : `./start_server.sh`
2. **Ouvrir** : `http://localhost:8000/test-rag`
3. **Tester** : Entrer une question, voir tous les détails
4. **Itérer** : Modifier le code → sauvegarder → rechargement auto → re-tester

**Tout est visible et itératif !**

