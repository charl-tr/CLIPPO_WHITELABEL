# ⚡ Test RAG Rapide - Guide Express

## 🚀 Démarrage Ultra-Rapide

### 1. Sans Supabase (Recommandé pour tester)

```bash
# Démarrer le serveur RAG uniquement
./start_rag_test.sh
```

**OU directement :**
```bash
python main_rag.py
```

### 2. Ouvrir l'interface de test

```
http://localhost:8000/test-rag
```

### 3. Tester une question

Entrer : `comment optimiser mon SEO ?`

**Tu verras immédiatement :**
- ✅ Décision RAG (besoin de chercher ?)
- ✅ Requête reformulée
- ✅ Passages trouvés (avec scores)
- ✅ Après reranking
- ✅ Après validation (gardés/rejetés)
- ✅ Sources finales

---

## 🔄 Itération Rapide

1. **Modifier le code** (ex: `app/rag/search.py`)
2. **Sauvegarder** → Le serveur se recharge automatiquement
3. **Re-tester** dans l'interface web
4. **Voir les résultats** immédiatement
5. **Itérer** jusqu'à satisfaction

---

## 📊 Ce que tu peux tester

### Tests Individuels

```bash
# Query rewrite
curl "http://localhost:8000/api/test/query_rewrite?q=SEO"

# Search
curl "http://localhost:8000/api/test/search?q=SEO&top_k=10"

# Pipeline complet
curl -X POST http://localhost:8000/api/test/pipeline \
  -H "Content-Type: application/json" \
  -d '{"query": "comment optimiser mon SEO ?", "show_intermediate": true}'
```

### Chat avec Debug

```bash
curl -X POST http://localhost:8000/api/debug/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "comment optimiser mon SEO ?"}'
```

---

## 🎯 Résumé

**Pour tester le RAG rapidement :**
1. `./start_rag_test.sh` (ou `python main_rag.py`)
2. Ouvrir `http://localhost:8000/test-rag`
3. Tester et itérer

**Pas besoin de Supabase pour tester le RAG !**

