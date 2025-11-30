#!/bin/bash

# Script de lancement pour CLIPPO en local

# Couleurs pour les messages
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}🚀 Lancement de CLIPPO en local...${NC}"

# Vérifier si l'environnement virtuel existe
if [ ! -d "whisperx_env" ]; then
    echo -e "${YELLOW}⚠️  Environnement virtuel non trouvé. Création en cours...${NC}"
    python3 -m venv whisperx_env
    source whisperx_env/bin/activate
    pip install -r requirements.txt
else
    # Activer l'environnement virtuel
    source whisperx_env/bin/activate
fi

# Vérifier si les dépendances sont installées
if ! python -c "import fastapi" 2>/dev/null; then
    echo -e "${YELLOW}⚠️  Installation des dépendances...${NC}"
    pip install -r requirements.txt
fi

echo -e "${GREEN}✅ Environnement prêt${NC}"
echo -e "${GREEN}📡 Démarrage du serveur sur http://localhost:8000${NC}"
echo -e "${YELLOW}📚 Documentation: http://localhost:8000/docs${NC}"
echo -e "${YELLOW}⏹️  Pour arrêter: Ctrl+C${NC}"
echo ""

# Fix pour l'erreur OpenMP (libomp.dylib déjà initialisé)
export KMP_DUPLICATE_LIB_OK=TRUE

# Lancer l'application sur localhost uniquement
uvicorn main:app --reload --host 127.0.0.1 --port 8000

