#!/bin/bash

# Script pour démarrer le serveur RAG en mode test (sans Supabase)

echo "🧪 Démarrage du serveur RAG (mode test)"
echo ""

# Vérifier si le port 8000 est déjà utilisé
if lsof -ti:8000 > /dev/null 2>&1; then
    echo "⚠️  Le port 8000 est déjà utilisé"
    echo "💡 Utilisez ./stop_server.sh pour arrêter les processus existants"
    exit 1
fi

# Aller dans le bon répertoire
cd "$(dirname "$0")" || exit 1

# Déterminer quel Python utiliser
if [ -f "/Users/charlesterrier/anaconda3/envs/gavebot/bin/python" ]; then
    PYTHON_CMD="/Users/charlesterrier/anaconda3/envs/gavebot/bin/python"
    echo "✅ Utilisation de l'environnement conda 'gavebot'"
elif [ -f "whisperx_env/bin/python" ]; then
    PYTHON_CMD="whisperx_env/bin/python"
    echo "✅ Utilisation de l'environnement virtuel whisperx_env"
else
    PYTHON_CMD="python3"
    echo "⚠️  Utilisation de Python système"
fi

# Vérifier que FastAPI et uvicorn sont disponibles
if ! $PYTHON_CMD -c "import fastapi, uvicorn" 2>/dev/null; then
    echo "❌ FastAPI ou uvicorn non disponibles"
    exit 1
fi

echo "✅ Configuration prête"
echo "📡 Serveur sur http://localhost:8000"
echo "🧪 Interface de test: http://localhost:8000/test-rag"
echo "💬 Interface chat: http://localhost:8000/chat.html"
echo "⏹️  Pour arrêter: Ctrl+C"
echo ""

# Lancer le serveur RAG uniquement
$PYTHON_CMD -m uvicorn main_rag:app --reload --host 0.0.0.0 --port 8000 --log-level info

