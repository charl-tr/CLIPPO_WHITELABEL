# 🏢 Guide Multi-Tenant - Préparation à la Commercialisation

## 📊 État Actuel vs Multi-Tenant

### ❌ Système Actuel (Monolithique)
- ✅ Fonctionne pour un seul utilisateur
- ❌ Pas d'isolation entre utilisateurs
- ❌ Pas d'authentification
- ❌ Tous les utilisateurs voient les mêmes données

### ✅ Système Multi-Tenant (Objectif)
- ✅ Chaque utilisateur a ses propres sessions
- ✅ Isolation complète des données
- ✅ Authentification utilisateur
- ✅ Prêt pour la commercialisation

---

## 🔧 Ce qui est fait côté Supabase

### 1. **Création de la Table** (À FAIRE MANUELLEMENT)

**OUI, tu dois créer la table manuellement** :

1. Va sur : https://supabase.com/dashboard/project/ktqxbfrpawufhiwfczjn/editor
2. Clique sur **"SQL Editor"** dans le menu de gauche
3. Ouvre le fichier `create_chat_history_table.sql`
4. Copie-colle le contenu dans l'éditeur SQL
5. Clique sur **"Run"** (ou Ctrl+Enter)
6. ✅ La table `chat_history` sera créée avec :
   - Colonne `user_id` (pour le multi-tenant)
   - Colonnes `session_id`, `role`, `content`
   - Index optimisés pour les requêtes

### 2. **Ce que fait le Code Python**

Le module `memory_supabase.py` :
- ✅ **Lit** depuis Supabase : `SELECT * FROM chat_history WHERE session_id = ...`
- ✅ **Écrit** dans Supabase : `INSERT INTO chat_history (session_id, role, content) VALUES (...)`
- ✅ **Nettoie** automatiquement les anciens messages (garde seulement les 20 derniers)
- ✅ **Fallback** sur mémoire si Supabase indisponible

**Aucune action manuelle nécessaire** - le code gère tout automatiquement !

---

## 🚀 Préparation Multi-Tenant

### Étape 1 : Ajouter `user_id` dans les Requêtes

**Fichier à modifier** : `app/routes/chat.py`

```python
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    video_ids: Optional[List[str]] = None
    user_id: Optional[str] = None  # ← AJOUTER ÇA
```

**Fichier à modifier** : `app/agent/orchestrator.py`

```python
def process(
    user_query: str,
    session_id: Optional[str] = None,
    video_ids: Optional[List[str]] = None,
    user_id: Optional[str] = None  # ← AJOUTER ÇA
) -> Dict[str, Any]:
    # Passer user_id à get_memory et add_message
    conversation_history = get_memory(session_id, user_id=user_id)
    add_message(session_id, "user", user_query, user_id=user_id)
```

### Étape 2 : Modifier `memory_supabase.py` pour Filtrer par `user_id`

**Fichier à modifier** : `app/rag/memory_supabase.py`

```python
def get_memory(session_id: str, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    if SUPABASE_AVAILABLE and supabase:
        query = supabase.table("chat_history") \
            .select("*") \
            .eq("session_id", session_id)
        
        # Filtrer par user_id si fourni
        if user_id:
            query = query.eq("user_id", user_id)
        else:
            # Mode anonyme : seulement les sessions sans user_id
            query = query.is_("user_id", "null")
        
        response = query.order("created_at", desc=False) \
            .limit(MAX_MESSAGES) \
            .execute()
        # ... reste du code
```

### Étape 3 : Ajouter l'Authentification

**Option A : Supabase Auth** (Recommandé)
- Utilise l'authentification native de Supabase
- JWT tokens automatiques
- Row Level Security (RLS) pour l'isolation

**Option B : JWT Custom**
- Crée tes propres tokens JWT
- Plus de contrôle mais plus de travail

**Option C : API Keys**
- Simple pour commencer
- Moins sécurisé pour la production

---

## 🔒 Sécurité Multi-Tenant

### 1. **Row Level Security (RLS)** dans Supabase

Une fois l'auth activée, active RLS :

```sql
ALTER TABLE chat_history ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can only see their own messages" ON chat_history
    FOR SELECT USING (auth.uid()::text = user_id);

CREATE POLICY "Users can only insert their own messages" ON chat_history
    FOR INSERT WITH CHECK (auth.uid()::text = user_id);
```

### 2. **Isolation des Sessions**

- Chaque `session_id` est lié à un `user_id`
- Impossible pour User A de voir les sessions de User B
- Les requêtes sont automatiquement filtrées

### 3. **Isolation des Vidéos** (À FAIRE)

Actuellement, tous les utilisateurs voient les mêmes vidéos. Pour le multi-tenant :

```sql
-- Ajouter user_id à la table videos_Ovirank
ALTER TABLE videos_Ovirank ADD COLUMN user_id TEXT;
CREATE INDEX idx_videos_user_id ON videos_Ovirank(user_id);
```

---

## 📈 Checklist pour la Commercialisation

### Phase 1 : Multi-Tenant Basique ✅
- [x] Table `chat_history` avec `user_id`
- [ ] Code modifié pour passer `user_id`
- [ ] Tests avec plusieurs utilisateurs

### Phase 2 : Authentification 🔄
- [ ] Système d'authentification (Supabase Auth ou JWT)
- [ ] Middleware pour extraire `user_id` du token
- [ ] Protection des endpoints

### Phase 3 : Isolation Complète 🔄
- [ ] `user_id` dans la table `videos_Ovirank`
- [ ] Filtrage des vidéos par `user_id`
- [ ] Isolation ChromaDB (ou namespace par user)

### Phase 4 : Billing & Limits 🔄
- [ ] Limite de messages par utilisateur
- [ ] Limite de vidéos par utilisateur
- [ ] Système de quotas
- [ ] Intégration Stripe/Paddle

### Phase 5 : Production 🚀
- [ ] Tests de charge
- [ ] Monitoring et alertes
- [ ] Backup automatique
- [ ] Documentation API

---

## 🎯 Prochaines Étapes Recommandées

1. **Immédiat** : Créer la table dans Supabase (5 min)
2. **Court terme** : Ajouter `user_id` dans le code (30 min)
3. **Moyen terme** : Implémenter l'authentification (2-3h)
4. **Long terme** : Isolation complète + billing (1-2 jours)

---

## 💡 Notes Importantes

- **Mode Anonyme** : Le système fonctionne toujours sans `user_id` (pour les tests)
- **Migration** : Les sessions existantes restent valides (avec `user_id = NULL`)
- **Performance** : Les index sont optimisés pour les requêtes multi-tenant
- **Scalabilité** : Supabase peut gérer des milliers d'utilisateurs sans problème

