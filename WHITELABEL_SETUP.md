# 🎨 Guide de Configuration White Label - CLIPPO

Ce guide vous explique comment configurer CLIPPO pour votre propre marque, sans références à "Ovirank" ou autres marques spécifiques.

## 📋 Vue d'ensemble

CLIPPO est maintenant configuré pour être **white label**, ce qui signifie que vous pouvez facilement :
- ✅ Changer le nom de l'application
- ✅ Personnaliser les couleurs
- ✅ Ajouter votre logo
- ✅ Configurer les textes et descriptions
- ✅ Utiliser votre propre nom de table de base de données

Tout cela **sans modifier le code source** - uniquement via des variables d'environnement !

---

## 🚀 Démarrage Rapide

### 1. Copier le fichier de configuration

```bash
cp .env.example .env
```

### 2. Configurer Supabase (OBLIGATOIRE)

Éditez votre fichier `.env` et ajoutez vos credentials Supabase :

```bash
SUPABASE_URL=https://votre-projet.supabase.co
SUPABASE_SERVICE_ROLE_KEY=votre-cle-service-role
```

> 💡 **Besoin d'aide ?** Voir [`CONFIGURER_SUPABASE.md`](CONFIGURER_SUPABASE.md)

### 3. Personnaliser le branding (OPTIONNEL)

Éditez votre fichier `.env` et modifiez les variables de branding :

```bash
# Exemple pour une marque "MonApp"
BRANDING_APP_NAME=MonApp
BRANDING_COMPANY_NAME=MonApp Inc.
BRANDING_TAGLINE=Votre assistant vidéo intelligent
BRANDING_PRIMARY_COLOR=#FF6B6B
BRANDING_PRIMARY_COLOR_DARK=#EE5A5A
BRANDING_LOGO_URL=/static/logo.png
```

### 4. Créer la table dans Supabase

Le nom de la table sera automatiquement généré à partir de `BRANDING_APP_NAME`.

Par exemple, si `BRANDING_APP_NAME=MonApp`, la table sera `videos_monapp`.

**Créer la table dans Supabase :**

1. Allez dans votre dashboard Supabase → Table Editor
2. Créez une nouvelle table avec le nom généré (ex: `videos_monapp`)
3. Utilisez le schéma SQL fourni dans `create_videos_table.sql` (modifiez le nom de la table)

Ou utilisez directement SQL :

```sql
-- Remplacez 'videos_monapp' par votre nom de table
CREATE TABLE videos_monapp (
    id TEXT PRIMARY KEY,
    title TEXT,
    url TEXT,
    thumbnail_url TEXT,
    -- ... autres colonnes (voir create_videos_table.sql)
);
```

### 5. Lancer l'application

```bash
./run.sh
```

L'application sera accessible sur `http://localhost:8000` avec votre branding personnalisé !

---

## 🎨 Options de Branding Disponibles

### Variables de Base

| Variable | Description | Exemple | Par défaut |
|----------|-------------|---------|------------|
| `BRANDING_APP_NAME` | Nom de l'application | `MonApp` | `CLIPPO` |
| `BRANDING_COMPANY_NAME` | Nom de l'entreprise | `MonApp Inc.` | `CLIPPO` |
| `BRANDING_TAGLINE` | Slogan/tagline | `Votre assistant IA` | `Assistant intelligent` |
| `BRANDING_DESCRIPTION` | Description de l'app | `Transformez vos vidéos...` | Description par défaut |

### Couleurs

| Variable | Description | Format | Exemple |
|----------|-------------|--------|---------|
| `BRANDING_PRIMARY_COLOR` | Couleur primaire | Hex (#RRGGBB) | `#007AFF` |
| `BRANDING_PRIMARY_COLOR_DARK` | Couleur primaire foncée | Hex | `#0051D5` |
| `BRANDING_PRIMARY_COLOR_LIGHT` | Couleur primaire claire | rgba ou hex | `rgba(0, 122, 255, 0.1)` |

### Logo et Assets

| Variable | Description | Format | Exemple |
|----------|-------------|--------|---------|
| `BRANDING_LOGO_URL` | URL du logo | Chemin relatif ou URL | `/static/logo.png` |
| `BRANDING_LOGO_TEXT` | Texte du logo (fallback) | Texte | `MonApp` |
| `BRANDING_FAVICON_URL` | URL du favicon | Chemin relatif ou URL | `/static/favicon.ico` |

### Localisation

| Variable | Description | Options | Par défaut |
|----------|-------------|---------|------------|
| `BRANDING_DEFAULT_LANGUAGE` | Langue par défaut | `fr`, `en`, etc. | `fr` |
| `BRANDING_DEFAULT_TIMEZONE` | Timezone | Format IANA | `Europe/Paris` |

---

## 📁 Structure des Fichiers

### Fichiers Modifiés pour White Label

```
CLIPPO/
├── config/
│   └── branding.py          # Configuration centralisée du branding
├── static/
│   └── branding.js          # Script JS pour appliquer le branding
├── shared/
│   └── db.py                # Utilise la config de branding
├── main.py                  # Endpoint /api/branding
├── chat.html                # Interface chat (branding dynamique)
├── studio.html              # Interface studio (branding dynamique)
└── .env.example             # Template de configuration
```

### Comment ça fonctionne ?

1. **Backend** : Le module `config/branding.py` lit les variables d'environnement
2. **API** : L'endpoint `/api/branding` expose la configuration au frontend
3. **Frontend** : Le script `static/branding.js` charge la config et l'applique automatiquement

---

## 🔧 Configuration Avancée

### Utiliser votre propre logo

1. Placez votre logo dans le dossier `static/` :
   ```bash
   cp votre-logo.png static/logo.png
   ```

2. Configurez dans `.env` :
   ```bash
   BRANDING_LOGO_URL=/static/logo.png
   ```

### Personnaliser les couleurs

Les couleurs sont appliquées automatiquement via CSS variables. Vous pouvez aussi les modifier directement dans les fichiers HTML si nécessaire.

**Exemple de configuration de couleurs :**

```bash
# Thème bleu (par défaut)
BRANDING_PRIMARY_COLOR=#007AFF
BRANDING_PRIMARY_COLOR_DARK=#0051D5

# Thème rouge
BRANDING_PRIMARY_COLOR=#FF6B6B
BRANDING_PRIMARY_COLOR_DARK=#EE5A5A

# Thème vert
BRANDING_PRIMARY_COLOR=#51CF66
BRANDING_PRIMARY_COLOR_DARK=#40C057
```

### Nom de table personnalisé

Par défaut, le nom de la table est généré automatiquement : `videos_{app_name_lowercase}`.

Pour utiliser un nom personnalisé :

```bash
VIDEOS_TABLE_NAME=videos_custom_name
```

### Répertoire de données personnalisé

Par défaut, le répertoire de données est : `data{APP_NAME}`.

Pour utiliser un répertoire personnalisé :

```bash
DATA_DIR=data_custom
```

---

## 🧪 Tester la Configuration

### 1. Vérifier que l'API retourne le bon branding

```bash
curl http://localhost:8000/api/branding
```

Vous devriez voir un JSON avec votre configuration :

```json
{
  "app_name": "MonApp",
  "company_name": "MonApp Inc.",
  "tagline": "Votre assistant IA",
  "colors": {
    "primary": "#FF6B6B",
    "primary_dark": "#EE5A5A",
    "primary_light": "rgba(255, 107, 107, 0.1)"
  },
  ...
}
```

### 2. Vérifier dans le navigateur

1. Ouvrez `http://localhost:8000/chat.html`
2. Le titre de la page devrait afficher votre `BRANDING_APP_NAME`
3. Les couleurs devraient correspondre à votre `BRANDING_PRIMARY_COLOR`

### 3. Vérifier la console JavaScript

Ouvrez la console du navigateur (F12) et tapez :

```javascript
window.brandingConfig
```

Vous devriez voir votre configuration chargée.

---

## 🐛 Dépannage

### Le branding ne s'applique pas

1. **Vérifiez que le fichier `.env` existe** et contient vos variables
2. **Redémarrez le serveur** après avoir modifié `.env`
3. **Vérifiez la console du navigateur** pour les erreurs JavaScript
4. **Vérifiez que `/api/branding` retourne la bonne config** : `curl http://localhost:8000/api/branding`

### Les couleurs ne changent pas

- Les couleurs sont appliquées via CSS variables
- Certains éléments peuvent avoir des couleurs hardcodées dans le HTML
- Vérifiez que `branding.js` est bien chargé (onglet Network dans DevTools)

### Le logo ne s'affiche pas

1. Vérifiez que le fichier existe à l'URL spécifiée
2. Vérifiez les permissions du fichier
3. Vérifiez que le serveur statique est bien configuré dans `main.py`

### Erreur "Table not found"

1. Vérifiez que la table existe dans Supabase avec le bon nom
2. Vérifiez la variable `VIDEOS_TABLE_NAME` dans `.env`
3. Vérifiez les credentials Supabase

---

## 📚 Exemples de Configuration

### Exemple 1 : Startup Tech

```bash
BRANDING_APP_NAME=VideoAI
BRANDING_COMPANY_NAME=VideoAI Inc.
BRANDING_TAGLINE=L'intelligence artificielle pour vos vidéos
BRANDING_PRIMARY_COLOR=#6366F1
BRANDING_PRIMARY_COLOR_DARK=#4F46E5
BRANDING_LOGO_URL=/static/videoai-logo.png
```

### Exemple 2 : Entreprise Corporate

```bash
BRANDING_APP_NAME=KnowledgeHub
BRANDING_COMPANY_NAME=Acme Corporation
BRANDING_TAGLINE=Votre hub de connaissances vidéo
BRANDING_PRIMARY_COLOR=#1E40AF
BRANDING_PRIMARY_COLOR_DARK=#1E3A8A
BRANDING_LOGO_URL=https://acme.com/logo.png
```

### Exemple 3 : Marque Minimaliste

```bash
BRANDING_APP_NAME=Clip
BRANDING_COMPANY_NAME=Clip
BRANDING_TAGLINE=Simple. Intelligent.
BRANDING_PRIMARY_COLOR=#000000
BRANDING_PRIMARY_COLOR_DARK=#333333
BRANDING_LOGO_TEXT=Clip
```

---

## 🎯 Prochaines Étapes

Une fois le branding configuré, vous pouvez :

1. ✅ **Tester l'application** avec votre branding
2. ✅ **Ajouter votre logo** dans `static/`
3. ✅ **Personnaliser les couleurs** selon votre charte graphique
4. ✅ **Créer la table Supabase** avec le bon nom
5. ✅ **Déployer** avec votre configuration

---

## 💡 Astuces

- **Gardez un backup** de votre `.env` original
- **Testez en local** avant de déployer
- **Utilisez des noms de table cohérents** avec votre branding
- **Documentez vos couleurs** pour référence future

---

## 📞 Support

Si vous rencontrez des problèmes :

1. Vérifiez ce guide de dépannage
2. Consultez les logs du serveur
3. Vérifiez la console JavaScript du navigateur
4. Consultez [`CONFIGURER_SUPABASE.md`](CONFIGURER_SUPABASE.md) pour Supabase

---

**Bon branding ! 🎨**

