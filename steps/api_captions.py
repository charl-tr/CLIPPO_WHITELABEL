# steps/api_captions.py

import os
import io
import json
from pathlib import Path
from typing import Optional, List, Dict

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

import webvtt


# Scope minimal : lecture seule YouTube captions
SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]


# ---------- Auth & client ----------
def get_creds(credentials_path: str, token_path: str) -> Credentials:
    """
    Charge ou génère un token OAuth (token.json).
    - credentials_path = chemin vers credentials.json (OAuth Desktop)
    - token_path = token.json (créé au 1er run)
    """
    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
            creds = flow.run_local_server(port=0)
        Path(token_path).parent.mkdir(parents=True, exist_ok=True)
        with open(token_path, "w") as f:
            f.write(creds.to_json())

    return creds


def yt(creds: Credentials):
    return build("youtube", "v3", credentials=creds)


# ---------- VTT → segments ----------
def vtt_to_segments(vtt_bytes: bytes) -> List[Dict]:
    """Parse un fichier VTT (bytes) en segments start/end/text en ms."""
    f = io.StringIO(vtt_bytes.decode("utf-8", "ignore"))
    segs = []
    for c in webvtt.read_buffer(f):
        segs.append({
            "start_ms": int(c.start_in_seconds * 1000),
            "end_ms": int(c.end_in_seconds * 1000),
            "text": c.text.replace("\n", " ").strip()
        })
    return segs


# ---------- Captions API ----------
class NoCaptionsAvailable(Exception):
    pass


def api_captions_segments(
    youtube,
    video_id: str,
    prefer_langs: Optional[List[str]] = None,
    etag: Optional[str] = None,
    outdir: Optional[str] = None,
) -> Dict:
    """
    Récupère les captions YouTube (si dispo), parse VTT en segments.
    - youtube : client `yt(creds)`
    - video_id : ID de la vidéo
    - prefer_langs : liste de langues préférées ["fr","en"]
    - etag : valeur If-None-Match (évite de re-télécharger si pas changé)
    - outdir : si fourni, écrit raw.json dans ce dossier

    Retourne dict {meta, segments, stats}
    """
    try:
        resp = youtube.captions().list(part="id,snippet", videoId=video_id).execute()
        items = resp.get("items", [])
    except HttpError as e:
        raise RuntimeError(f"Erreur API YouTube captions: {e}")

    if not items:
        raise NoCaptionsAvailable(f"Aucune caption pour {video_id}")

    # Choisir la meilleure caption selon prefer_langs
    chosen = None
    if prefer_langs:
        for lang in prefer_langs:
            for it in items:
                if it["snippet"].get("language") == lang:
                    chosen = it
                    break
            if chosen:
                break
    if not chosen:
        # fallback : premier standard, sinon premier item
        chosen = next((it for it in items if it["snippet"].get("trackKind") == "standard"), items[0])

    cap_id = chosen["id"]
    lang = chosen["snippet"].get("language")
    kind = chosen["snippet"].get("trackKind")

    # Télécharger la caption au format VTT
    req = youtube.captions().download(id=cap_id, tfmt="vtt")
    if etag:
        req.headers["If-None-Match"] = etag
    try:
        resp = req.execute()
    except HttpError as e:
        if e.resp.status == 304:  # Not Modified
            return {"meta": {"video_id": video_id, "unchanged": True}, "segments": [], "stats": {}}
        raise

    # `resp` est déjà en bytes (selon googleapiclient)
    if isinstance(resp, dict) and "body" in resp:
        vtt_bytes = resp["body"]
    elif isinstance(resp, bytes):
        vtt_bytes = resp
    else:
        raise RuntimeError("Format inattendu pour captions.download")

    segments = vtt_to_segments(vtt_bytes)

    result = {
        "meta": {
            "video_id": video_id,
            "source": "youtube_api",
            "language": lang,
            "caption_kind": kind,
            "caption_id": cap_id,
            "caption_etag": chosen.get("etag"),
        },
        "segments": segments,
        "stats": {
            "nb_segments": len(segments),
            "duration_ms": segments[-1]["end_ms"] if segments else 0,
        },
    }

    if outdir:
        Path(outdir).mkdir(parents=True, exist_ok=True)
        (Path(outdir) / "raw.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))

    return result
