# 📋 Note de Duplication

Ce dossier est une **copie de CLIPPO** créée pour développer la version **White Label**.

## 🎯 Objectif

- **CLIPPO/** → Version originale avec branding "Ovirank" (à conserver intacte)
- **CLIPPO_WHITELABEL/** → Version modifiable pour créer une base whitelabel générique

## ⚠️ Important

Les modifications de branding ont été appliquées dans ce dossier (`CLIPPO_WHITELABEL`).

Le dossier original `CLIPPO` reste inchangé et fonctionne toujours avec le branding "Ovirank".

## 🔄 Utilisation

### Pour travailler sur Ovirank (version originale)
```bash
cd CLIPPO
./run.sh
```

### Pour travailler sur la version White Label
```bash
cd CLIPPO_WHITELABEL
./run.sh
```

## 📝 Configuration

Chaque dossier peut avoir son propre fichier `.env` :
- `CLIPPO/.env` → Configuration Ovirank
- `CLIPPO_WHITELABEL/.env` → Configuration White Label

## 🗄️ Base de données

Les deux versions peuvent utiliser :
- **Soit** la même base Supabase avec des tables différentes
- **Soit** des bases Supabase différentes

Pour utiliser des tables différentes dans la même base :
- CLIPPO : `videos_Ovirank` (par défaut)
- CLIPPO_WHITELABEL : Configurez `VIDEOS_TABLE_NAME` dans `.env`

---

**Date de duplication** : $(date)
**Raison** : Création d'une base whitelabel tout en conservant la version Ovirank fonctionnelle

