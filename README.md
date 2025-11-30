# CLIPPO - Application de traitement vidéo

Application FastAPI backend pour le traitement de vidéos YouTube avec transcription (ASR), diarisation et fusion.

**Frontend** : Lovable (React)  
**Backend** : FastAPI (ce repository)

> 📖 **Pour connecter Lovable au backend** : Voir [`LOVABLE_SETUP.md`](LOVABLE_SETUP.md)

## Prérequis

- Python 3.10+
- Environnement Conda `gavebot` (contient PyAV/ffmpeg/libiconv)
  ```bash
  conda env create -f env.yml   # si besoin
  conda activate gavebot
  ```
- Environnement virtuel Python secondaire (`whisperx_env/`) toujours disponible, mais **toutes les commandes critiques sont testées dans `gavebot`**.

## Installation

1. **Activer l'environnement virtuel** :
```bash
source whisperx_env/bin/activate
```

2. **Installer les dépendances** (si nécessaire) :
```bash
pip install -r requirements.txt
```

## Configuration

L'application utilise Supabase pour la base de données. Les credentials sont configurés par défaut dans `shared/db.py`, mais vous pouvez les surcharger avec des variables d'environnement :

```bash
export SUPABASE_URL="votre_url_supabase"
export SUPABASE_SERVICE_ROLE_KEY="votre_clé_supabase"
```

## Lancement de l'application

### 🚀 Méthode 0 : Tout lancer d’un coup (conda + backend + studio)

```bash
chmod +x run_all.sh
./run_all.sh            # utilise gavebot par défaut
# ou ./run_all.sh autre_env
```

Ce script :
1. Active l’environnement conda (gavebot par défaut)
2. Lance `uvicorn main:app` sur `127.0.0.1:8000`
3. Lance `serve_studio.py` sur `127.0.0.1:3000`
4. Relie l’arrêt (Ctrl+C) aux deux processus

### 🚀 Méthode 1 : Script shell (backend seul)

```bash
./run.sh
```

Ce script active automatiquement l'environnement virtuel, vérifie les dépendances et lance l'application.

### 🐍 Méthode 2 : Script Python

```bash
./run.sh
```

Alternative au script shell, fonctionne de la même manière.

### ⚙️ Méthode 3 : Manuellement avec uvicorn

```bash
# Activer l'environnement virtuel
source whisperx_env/bin/activate

# Lancer le serveur
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 📝 Méthode 4 : Directement avec Python

```bash
# Activer l'environnement virtuel
source whisperx_env/bin/activate

# Lancer l'application
python main.py
```

## Accès à l'application

Une fois lancée, l'application sera accessible sur :

- **API** : http://localhost:8000
- **Documentation interactive** : http://localhost:8000/docs
- **Documentation alternative** : http://localhost:8000/redoc

## Endpoints principaux

- `GET /` - Statut de l'API
- `GET /videos/status` - Liste toutes les vidéos avec leur statut
- `GET /videos/status/{video_id}` - Statut d'une vidéo spécifique
- `POST /videos/smart-run/{video_id}` - Lance intelligemment les étapes de traitement
- `GET /progress/{video_id}` - Suivi de progression d'une vidéo
- `GET /channels` - Gestion des chaînes YouTube
- `GET /youtube-oauth` - Authentification OAuth YouTube

## Connecter votre frontend Lovable

Voir le guide complet dans [`LOVABLE_SETUP.md`](LOVABLE_SETUP.md) pour :
- Configuration de l'URL du backend dans Lovable
- Utilisation de ngrok pour tester en ligne
- Exemples de code pour intégrer les endpoints

## Arrêter l'application

Appuyez sur `Ctrl+C` dans le terminal où l'application tourne.

## Dépendances principales

- FastAPI : Framework web
- Uvicorn : Serveur ASGI
- Supabase : Base de données
- WhisperX : Transcription audio
- Pyannote.audio : Diarisation
- yt-dlp : Téléchargement vidéos YouTube

