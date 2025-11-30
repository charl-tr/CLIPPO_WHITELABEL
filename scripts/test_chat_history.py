#!/usr/bin/env python3
"""
Script de test pour vérifier que l'historique de conversation fonctionne avec Supabase
"""
import sys
import os
from pathlib import Path

# Ajouter le répertoire racine au path
root_dir = Path(__file__).parent.parent
sys.path.insert(0, str(root_dir))

from dotenv import load_dotenv
load_dotenv()

from app.rag.memory_supabase import get_memory, add_message, get_context, clear_memory
import uuid

def test_chat_history():
    """Test complet de l'historique de conversation"""
    print("🧪 Test de l'historique de conversation avec Supabase\n")
    
    # Créer une session de test
    test_session_id = f"test_{uuid.uuid4()}"
    print(f"📝 Session de test: {test_session_id}\n")
    
    # Test 1: Ajouter des messages
    print("1️⃣ Test: Ajout de messages")
    try:
        add_message(test_session_id, "user", "Bonjour, comment ça va ?")
        add_message(test_session_id, "assistant", "Bonjour ! Je vais bien, merci. Comment puis-je t'aider ?")
        add_message(test_session_id, "user", "Qu'est-ce que le SEO ?")
        add_message(test_session_id, "assistant", "Le SEO (Search Engine Optimization) est l'optimisation pour les moteurs de recherche.")
        print("   ✅ Messages ajoutés avec succès\n")
    except Exception as e:
        print(f"   ❌ Erreur lors de l'ajout: {e}\n")
        return False
    
    # Test 2: Récupérer l'historique
    print("2️⃣ Test: Récupération de l'historique")
    try:
        history = get_memory(test_session_id)
        print(f"   ✅ {len(history)} messages récupérés")
        for i, msg in enumerate(history, 1):
            role = msg.get("role", "unknown")
            content = msg.get("content", "")[:50]
            print(f"      {i}. [{role.upper()}]: {content}...")
        print()
    except Exception as e:
        print(f"   ❌ Erreur lors de la récupération: {e}\n")
        return False
    
    # Test 3: Récupérer le contexte formaté
    print("3️⃣ Test: Contexte formaté")
    try:
        context = get_context(test_session_id)
        print(f"   ✅ Contexte généré ({len(context)} caractères)")
        print(f"   📄 Aperçu: {context[:200]}...\n")
    except Exception as e:
        print(f"   ❌ Erreur lors de la génération du contexte: {e}\n")
        return False
    
    # Test 4: Nettoyer la session de test
    print("4️⃣ Test: Nettoyage")
    try:
        clear_memory(test_session_id)
        history_after = get_memory(test_session_id)
        if len(history_after) == 0:
            print("   ✅ Session nettoyée avec succès\n")
        else:
            print(f"   ⚠️  {len(history_after)} messages restants\n")
    except Exception as e:
        print(f"   ❌ Erreur lors du nettoyage: {e}\n")
        return False
    
    print("✅ Tous les tests sont passés avec succès !")
    return True

if __name__ == "__main__":
    success = test_chat_history()
    sys.exit(0 if success else 1)

