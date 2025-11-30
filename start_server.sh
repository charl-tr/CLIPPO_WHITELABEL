#!/bin/bash

# Script pour démarrer le serveur CLIPPO avec les bonnes configurations

# Couleurs
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${GREEN}🚀 Démarrage du serveur CLIPPO...${NC}"

# Vérifier si le port 8000 est déjà utilisé
if lsof -ti:8000 > /dev/null 2>&1; then
    echo -e "${RED}⚠️  Le port 8000 est déjà utilisé${NC}"
    echo -e "${YELLOW}💡 Utilisez ./stop_server.sh pour arrêter les processus existants${NC}"
    exit 1
fi

# Aller dans le bon répertoire
cd "$(dirname "$0")" || exit 1

# Déterminer quel Python utiliser
# Priorité: gavebot conda env > whisperx_env > python système
if [ -f "/Users/charlesterrier/anaconda3/envs/gavebot/bin/python" ]; then
    PYTHON_CMD="/Users/charlesterrier/anaconda3/envs/gavebot/bin/python"
    echo -e "${GREEN}✅ Utilisation de l'environnement conda 'gavebot'${NC}"
elif [ -f "whisperx_env/bin/python" ]; then
    PYTHON_CMD="whisperx_env/bin/python"
    echo -e "${GREEN}✅ Utilisation de l'environnement virtuel whisperx_env${NC}"
else
    PYTHON_CMD="python3"
    echo -e "${YELLOW}⚠️  Utilisation de Python système${NC}"
fi

# Vérifier que FastAPI et uvicorn sont disponibles
if ! $PYTHON_CMD -c "import fastapi, uvicorn" 2>/dev/null; then
    echo -e "${RED}❌ FastAPI ou uvicorn non disponibles${NC}"
    exit 1
fi

# Variable d'environnement pour OpenMP
export KMP_DUPLICATE_LIB_OK=TRUE

echo -e "${GREEN}✅ Configuration prête${NC}"
echo -e "${GREEN}📡 Serveur sur http://localhost:8000${NC}"
echo -e "${YELLOW}📚 Documentation: http://localhost:8000/docs${NC}"
echo -e "${YELLOW}⏹️  Pour arrêter: Ctrl+C ou ./stop_server.sh${NC}"
echo ""

# Lancer le serveur avec logs visibles
# Les logs apparaissent directement dans ce terminal
$PYTHON_CMD -m uvicorn main:app --reload --host 0.0.0.0 --port 8000 --log-level info

