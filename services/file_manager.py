import os

def list_local_files(video_id: str):
    """Liste les fichiers locaux pour une vidéo donnée."""
    base_path = f"dataOvirank/tmp/{video_id}/"
    if not os.path.exists(base_path):
        return []
    return [f for f in os.listdir(base_path) if os.path.isfile(os.path.join(base_path, f))]