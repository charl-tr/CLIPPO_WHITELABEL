# 🚀 Next Steps - Mise à l'épreuve du système

## ✅ Ce qui est fait

1. ✅ Table `chat_history` créée dans Supabase
2. ✅ Code modifié pour utiliser `memory_supabase.py`
3. ✅ Script de test créé

---

## 🧪 Étape 1 : Tester la connexion Supabase

### Test rapide

```bash
python scripts/test_chat_history.py
```

**Ce que ça teste :**
- ✅ Connexion à Supabase
- ✅ Ajout de messages dans la table
- ✅ Récupération de l'historique
- ✅ Génération du contexte
- ✅ Nettoyage

**Résultat attendu :**
```
🧪 Test de l'historique de conversation avec Supabase

📝 Session de test: test_xxxx-xxxx-xxxx

1️⃣ Test: Ajout de messages
   ✅ Messages ajoutés avec succès

2️⃣ Test: Récupération de l'historique
   ✅ 4 messages récupérés
      ...

3️⃣ Test: Contexte formaté
   ✅ Contexte généré (XXX caractères)

4️⃣ Test: Nettoyage
   ✅ Session nettoyée avec succès

✅ Tous les tests sont passés avec succès !
```

---

## 🔄 Étape 2 : Tester avec le serveur en cours

### 1. Redémarrer le serveur

```bash
./stop_server.sh  # Si déjà lancé
./start_server.sh
```

### 2. Tester via l'interface chat

1. Va sur `http://localhost:8000/chat.html`
2. Envoie un premier message : "Bonjour"
3. Envoie un deuxième message : "Qu'est-ce que le SEO ?"
4. Envoie un troisième message : "Quel est mon dernier message ?"

**Vérifications :**
- ✅ Les messages sont sauvegardés dans Supabase
- ✅ L'historique est conservé entre les messages
- ✅ L'IA peut répondre à "Quel est mon dernier message ?"

### 3. Vérifier dans Supabase

1. Va sur : https://supabase.com/dashboard/project/ktqxbfrpawufhiwfczjn/editor
2. Clique sur la table `chat_history`
3. Tu devrais voir tes messages avec :
   - `session_id` (UUID)
   - `role` (user ou assistant)
   - `content` (le texte)
   - `created_at` (timestamp)

---

## 🐛 Étape 3 : Vérifier les logs

### Si ça ne marche pas

Vérifie les logs du serveur pour voir les erreurs :

```bash
# Les logs devraient montrer :
[RAG/memory] Message ajouté à Supabase pour session xxxx
[RAG/memory] X messages récupérés depuis Supabase pour session xxxx
```

### Erreurs possibles

**Erreur : "relation chat_history does not exist"**
- ✅ La table n'a pas été créée → Exécute le SQL dans Supabase

**Erreur : "permission denied"**
- ✅ Vérifie que `SUPABASE_SERVICE_ROLE_KEY` est bien dans `.env`
- ✅ Vérifie que la clé est correcte

**Erreur : "connection refused"**
- ✅ Vérifie que `SUPABASE_URL` est correct dans `.env`

---

## 📊 Étape 4 : Vérifier la persistance

### Test de redémarrage

1. Envoie quelques messages dans le chat
2. Note le `session_id` (dans les logs ou dans Supabase)
3. Redémarre le serveur : `./stop_server.sh && ./start_server.sh`
4. Envoie un nouveau message avec le même `session_id`
5. ✅ L'IA devrait avoir accès à l'historique précédent

**Comment récupérer le session_id :**
- Dans les logs du serveur
- Dans Supabase (colonne `session_id`)
- Dans le localStorage du navigateur (clé `chat_session_id`)

---

## 🎯 Étape 5 : Tests avancés

### Test multi-sessions

1. Ouvre deux onglets du chat
2. Chaque onglet aura un `session_id` différent
3. Envoie des messages différents dans chaque onglet
4. ✅ Chaque session devrait avoir son propre historique

### Test de nettoyage automatique

1. Envoie plus de 20 messages dans une session
2. ✅ Seuls les 20 derniers messages devraient être conservés
3. Vérifie dans Supabase que les anciens sont supprimés

---

## 🔍 Debugging

### Vérifier que Supabase est bien utilisé

Ajoute dans `app/rag/memory_supabase.py` :

```python
logger.info(f"[RAG/memory] Utilisation de Supabase: {SUPABASE_AVAILABLE}")
```

### Vérifier les requêtes SQL

Dans Supabase Dashboard → Logs → Postgres Logs, tu peux voir toutes les requêtes SQL exécutées.

---

## ✅ Checklist de validation

- [ ] Script de test passe (`python scripts/test_chat_history.py`)
- [ ] Messages sauvegardés dans Supabase après envoi dans le chat
- [ ] Historique conservé entre les messages
- [ ] Historique conservé après redémarrage du serveur
- [ ] L'IA peut répondre à "Quel est mon dernier message ?"
- [ ] Nettoyage automatique fonctionne (> 20 messages)

---

## 🚀 Prochaines étapes (après validation)

Une fois que tout fonctionne :

1. **Multi-tenant** : Ajouter `user_id` dans les routes
2. **Authentification** : Implémenter l'auth utilisateur
3. **Isolation** : Filtrer les vidéos par `user_id`
4. **Billing** : Ajouter les limites et quotas

Voir `MULTI_TENANT_GUIDE.md` pour plus de détails.

