# 🔧 Configuration Supabase - Guide Rapide

## 📍 Ton Projet Supabase

**Project ID** : `ktqxbfrpawufhiwfczjn`

## 🔑 Comment Récupérer les Credentials

### 1. SUPABASE_URL

Ton URL Supabase est :
```
https://ktqxbfrpawufhiwfczjn.supabase.co
```

**Où la trouver :**
- Dashboard Supabase → Settings → API → Project URL

### 2. SUPABASE_SERVICE_ROLE_KEY

**Où la trouver :**
1. Va sur : https://supabase.com/dashboard/project/ktqxbfrpawufhiwfczjn/settings/api
2. Dans la section **"Project API keys"**
3. Copie la clé **"service_role"** (⚠️ PAS la clé "anon" !)
4. C'est une longue chaîne qui commence souvent par `eyJ...`

**⚠️ IMPORTANT :**
- La clé `service_role` a des **droits administrateur complets**
- Ne la partage JAMAIS publiquement
- Ne la commite JAMAIS dans git

---

## ✅ Configuration du `.env`

Une fois que tu as les deux valeurs, édite ton `.env` :

```bash
# Supabase
SUPABASE_URL=https://ktqxbfrpawufhiwfczjn.supabase.co
SUPABASE_SERVICE_ROLE_KEY=eyJ...ta-cle-service-role-complete...
```

---

## 🧪 Tester la Connexion

Après avoir configuré `.env`, teste :

```bash
python -c "from shared.db import supabase; print('✅ Connexion OK!' if supabase else '❌ Erreur')"
```

---

## 📚 Liens Utiles

- **Dashboard** : https://supabase.com/dashboard/project/ktqxbfrpawufhiwfczjn
- **API Settings** : https://supabase.com/dashboard/project/ktqxbfrpawufhiwfczjn/settings/api
- **Table Editor** : https://supabase.com/dashboard/project/ktqxbfrpawufhiwfczjn/editor

