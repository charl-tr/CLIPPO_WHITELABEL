#!/bin/bash

# Script pour arrêter proprement tous les processus du serveur CLIPPO

echo "🛑 Arrêt des processus CLIPPO..."

# Trouver et arrêter tous les processus uvicorn/main.py
PIDS=$(ps aux | grep -E "uvicorn.*main:app|python.*main\.py" | grep -v grep | awk '{print $2}')

if [ -z "$PIDS" ]; then
    echo "✅ Aucun processus serveur trouvé"
else
    echo "📋 Processus trouvés: $PIDS"
    echo "$PIDS" | xargs kill -15 2>/dev/null
    sleep 2
    
    # Si toujours actif, kill -9
    REMAINING=$(ps aux | grep -E "uvicorn.*main:app|python.*main\.py" | grep -v grep | awk '{print $2}')
    if [ ! -z "$REMAINING" ]; then
        echo "⚠️  Arrêt forcé des processus restants..."
        echo "$REMAINING" | xargs kill -9 2>/dev/null
    fi
fi

# Libérer le port 8000
PORT_PIDS=$(lsof -ti:8000 2>/dev/null)
if [ ! -z "$PORT_PIDS" ]; then
    echo "🔌 Libération du port 8000..."
    echo "$PORT_PIDS" | xargs kill -9 2>/dev/null
fi

sleep 1

# Vérification finale
REMAINING=$(ps aux | grep -E "uvicorn.*main:app|python.*main\.py" | grep -v grep)
if [ -z "$REMAINING" ]; then
    echo "✅ Tous les processus sont arrêtés"
    echo "✅ Port 8000 libéré"
else
    echo "⚠️  Processus restants:"
    echo "$REMAINING"
fi

