#!/usr/bin/env python3
"""
Script de vérification de la configuration
Vérifie que toutes les variables d'environnement sont bien définies
"""
import os
from dotenv import load_dotenv

# Charger le .env
load_dotenv()

print("🔍 Vérification de la configuration...\n")

# Vérifier chaque variable
checks = {
    "SUPABASE_URL": os.getenv("SUPABASE_URL"),
    "SUPABASE_SERVICE_ROLE_KEY": os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
    "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY") or os.getenv("OPEN_API_KEY"),  # Support les deux
    "HUGGINGFACE_TOKEN": os.getenv("HUGGINGFACE_TOKEN"),
}

all_ok = True
for key, value in checks.items():
    if value:
        if key.endswith("_KEY") or key.endswith("_TOKEN"):
            print(f"✅ {key}: défini ({len(value)} caractères)")
        else:
            print(f"✅ {key}: {value[:50]}...")
    else:
        print(f"❌ {key}: MANQUANT")
        all_ok = False

print("\n" + "="*50)

# Test connexion Supabase
if checks["SUPABASE_URL"] and checks["SUPABASE_SERVICE_ROLE_KEY"]:
    try:
        from shared.db import supabase, SUPABASE_AVAILABLE
        if SUPABASE_AVAILABLE and supabase:
            print("✅ Connexion Supabase: OK")
        else:
            print("❌ Connexion Supabase: ÉCHEC")
            all_ok = False
    except Exception as e:
        print(f"❌ Erreur test Supabase: {e}")
        all_ok = False
else:
    print("⚠️  Supabase: Credentials manquants")

# Test OpenAI
if checks["OPENAI_API_KEY"]:
    try:
        from openai import OpenAI
        client = OpenAI(api_key=checks["OPENAI_API_KEY"])
        print("✅ OpenAI API: Configuré")
    except Exception as e:
        print(f"⚠️  OpenAI: {e}")
else:
    print("❌ OpenAI API: Clé manquante")
    all_ok = False

print("\n" + "="*50)

if all_ok:
    print("✅ Configuration complète ! Tu peux démarrer le serveur avec ./start_server.sh")
else:
    print("❌ Configuration incomplète. Vérifie ton fichier .env")

