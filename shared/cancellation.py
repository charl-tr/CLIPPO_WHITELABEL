"""
Système de cancellation pour arrêter les processus en cours
"""
from typing import Dict

# Dictionnaire global pour tracker les cancellations
_cancellation_flags: Dict[str, bool] = {}

def set_cancelled(video_id: str, step: str = None):
    """Marque une vidéo (ou un step spécifique) comme annulée"""
    key = f"{video_id}:{step}" if step else video_id
    _cancellation_flags[key] = True

def is_cancelled(video_id: str, step: str = None) -> bool:
    """Vérifie si une vidéo (ou un step spécifique) est annulée"""
    key = f"{video_id}:{step}" if step else video_id
    return _cancellation_flags.get(key, False)

def clear_cancellation(video_id: str, step: str = None):
    """Efface le flag de cancellation"""
    key = f"{video_id}:{step}" if step else video_id
    _cancellation_flags.pop(key, None)

def clear_all_cancellations(video_id: str):
    """Efface tous les flags de cancellation pour une vidéo"""
    keys_to_remove = [k for k in _cancellation_flags.keys() if k.startswith(f"{video_id}:") or k == video_id]
    for key in keys_to_remove:
        _cancellation_flags.pop(key, None)

