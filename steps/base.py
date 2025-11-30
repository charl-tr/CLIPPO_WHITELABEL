import sys
from pathlib import Path

# Ajouter le chemin de la racine du projet au sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT_DIR))

# Importer les modules partagés ici
from shared.db import supabase

import os
import json

from typing import Optional

class StepResult:
    def __init__(self, ok: bool, path_out: Optional[str] = None, error_code: Optional[str] = None, error_msg: Optional[str] = None):
        self.ok = ok
        self.path_out = path_out
        self.error_code = error_code
        self.error_msg = error_msg

    def __repr__(self):
        if self.ok:
            return f"StepResult(ok=True, path_out={self.path_out})"
        else:
            return f"StepResult(ok=False, error_code={self.error_code}, error_msg={self.error_msg})"
        


def load_progress(base_dir: str):
    """
    Charge les progrès des vidéos depuis les fichiers progress.json.
    """
    job_progress = {}
    tmp_dir = os.path.join(base_dir, "dataOvirank", "tmp")
    for video_id in os.listdir(tmp_dir):
        progress_path = os.path.join(tmp_dir, video_id, "progress.json")
        if os.path.exists(progress_path):
            with open(progress_path, 'r') as f:
                job_progress[video_id] = json.load(f)
    return job_progress