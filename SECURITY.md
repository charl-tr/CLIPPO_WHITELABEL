# 🔒 GUIDE DE SÉCURITÉ - CLIPPO

## ⚠️ IMPORTANT - LISEZ-MOI EN PREMIER

Ce projet contient des **secrets sensibles** (clés API, tokens). Suivez ces instructions pour éviter de les exposer.

---

## ✅ SÉCURISATION EFFECTUÉE

### 1. `.gitignore` créé
- ✅ Tous les fichiers sensibles sont maintenant ignorés par git
- ✅ `.env`, tokens, secrets protégés

### 2. Secrets hardcodés supprimés
- ✅ Clé Supabase retirée du code source
- ✅ Utilisation exclusive de variables d'environnement

### 3. Template de configuration
- ✅ `.env.example` créé (sans secrets réels)

---

## 🚨 ACTIONS REQUISES IMMÉDIATEMENT

### 1. Créer votre fichier `.env`

```bash
# Copier le template
cp .env.example .env

# Éditer avec vos vraies valeurs
nano .env  # ou votre éditeur préféré
```

### 2. Remplir les variables dans `.env`

```bash
# OpenAI (requis pour le chat RAG)
OPENAI_API_KEY=sk-proj-votre-cle-ici

# Supabase (requis)
SUPABASE_URL=https://votre-projet.supabase.co
SUPABASE_SERVICE_ROLE_KEY=votre-cle-service-role

# YouTube (optionnel)
YOUTUBE_API_KEY=votre-cle-youtube
```

### 3. Vérifier que `.env` n'est PAS dans git

```bash
# Vérifier le statut
git status .env

# Si .env apparaît, le retirer :
git rm --cached .env
```

---

## 🔐 FICHIERS SENSIBLES PROTÉGÉS

Ces fichiers sont maintenant dans `.gitignore` et **ne seront jamais commités** :

- ✅ `.env` - Variables d'environnement (clés API)
- ✅ `token.json` - Token OAuth Google
- ✅ `youtube_token.json` - Token YouTube
- ✅ `cookies.txt` - Cookies de session
- ✅ `secrets/` - Dossier de secrets
- ✅ `*.log` - Logs (peuvent contenir des infos sensibles)

---

## ⚠️ SI VOUS AVEZ DÉJÀ COMMITÉ DES SECRETS

### Option 1 : Secrets déjà dans git (URGENT)

Si vous avez déjà commité `.env` ou des tokens :

```bash
# 1. Retirer du tracking git
git rm --cached .env
git rm --cached token.json
git rm --cached youtube_token.json

# 2. Commit la suppression
git commit -m "Remove sensitive files from git"

# 3. RÉGÉNÉRER TOUS LES SECRETS EXPOSÉS
# - Régénérer OPENAI_API_KEY sur OpenAI
# - Régénérer SUPABASE_SERVICE_ROLE_KEY sur Supabase
# - Régénérer les tokens OAuth
```

### Option 2 : Secrets dans l'historique git

Si les secrets sont dans l'historique git, utilisez `git filter-branch` ou `BFG Repo-Cleaner` :

```bash
# Avec BFG (recommandé)
bfg --replace-text passwords.txt

# Ou avec git filter-branch
git filter-branch --force --index-filter \
  "git rm --cached --ignore-unmatch .env" \
  --prune-empty --tag-name-filter cat -- --all
```

**⚠️ Après nettoyage, RÉGÉNÉRER tous les secrets exposés !**

---

## 📋 CHECKLIST DE SÉCURITÉ

Avant chaque commit :

- [ ] Vérifier que `.env` n'est pas dans `git status`
- [ ] Vérifier qu'aucun token n'est dans le code source
- [ ] Vérifier que les secrets ne sont pas dans les logs
- [ ] Vérifier que `.gitignore` est à jour

Avant de partager le repo :

- [ ] Vérifier que tous les secrets sont dans `.gitignore`
- [ ] Vérifier l'historique git pour des secrets exposés
- [ ] Créer `.env.example` avec des valeurs d'exemple

---

## 🛡️ BONNES PRATIQUES

### ✅ À FAIRE

- ✅ Utiliser `.env` pour tous les secrets
- ✅ Utiliser `os.getenv()` dans le code
- ✅ Créer `.env.example` avec des valeurs d'exemple
- ✅ Documenter les variables requises
- ✅ Vérifier `.gitignore` régulièrement

### ❌ À NE JAMAIS FAIRE

- ❌ Commiter `.env` dans git
- ❌ Hardcoder des secrets dans le code
- ❌ Partager des tokens dans les issues/PRs
- ❌ Logger des secrets (même en debug)
- ❌ Utiliser des secrets de production en dev

---

## 🔍 VÉRIFICATION RAPIDE

Pour vérifier que tout est sécurisé :

```bash
# Vérifier les fichiers sensibles
ls -la .env token.json youtube_token.json 2>/dev/null

# Vérifier qu'ils sont dans .gitignore
grep -E "\.env|token\.json" .gitignore

# Vérifier qu'ils ne sont pas trackés par git
git ls-files | grep -E "\.env|token\.json"
```

---

## 📞 EN CAS DE FUITE DE SECRETS

1. **Régénérer immédiatement** tous les secrets exposés
2. **Révoquer** les tokens compromis
3. **Nettoyer** l'historique git si nécessaire
4. **Auditer** les accès aux services concernés

---

**Dernière mise à jour**: 2025-01-21
**Statut**: ✅ Sécurisé

