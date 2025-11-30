# steps/diar.py
import os
import logging
import json
import time
from typing import Optional, List, Dict, Any, Tuple
import torch
from pyannote.audio import Pipeline
import argparse
from dotenv import load_dotenv
import sys
from pathlib import Path

# Ajouter le répertoire racine au sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT_DIR))

# --- DB helper (comme pour l'ASR) ---
try:
    from steps.base import supabase
    from shared.db import VIDEOS_TABLE_NAME
except Exception:
    supabase = None  # permettra de logguer proprement si non dispo
    VIDEOS_TABLE_NAME = None

def update_progress_in_db(video_id: str, progress_data: dict):
    """
    Met à jour la progression dans la table 'videos' (champ diar_*).
    Identique à la logique utilisée pour asr_progress.
    """
    if supabase is None:
        logging.warning("[DIAR] Supabase client not available; skipping DB update.")
        return
    try:
        supabase.table(VIDEOS_TABLE_NAME).update(progress_data).eq("id", video_id).execute()
        logging.info(f"[DIAR] DB updated: {progress_data}")
    except Exception as e:
        logging.warning(f"[DIAR] Failed to update DB: {e}")

def _write_progress_json(video_id: str, progress: int, phase: str = "diarization"):
    """
    Écrit la progression dans progress.json (source de vérité temps réel)
    """
    try:
        progress_path = Path(f"dataOvirank/tmp/{video_id}/progress.json")
        progress_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Lire le fichier existant ou créer un nouveau dict
        if progress_path.exists():
            try:
                with open(progress_path, 'r') as f:
                    data = json.load(f)
            except:
                data = {}
        else:
            data = {}
        
        # Mettre à jour avec les données de diarization
        data.update({
            "phase": phase,
            "progress": progress,
            "timestamp": time.time()
        })
        
        # Écrire atomiquement
        tmp_path = progress_path.with_suffix('.json.tmp')
        with open(tmp_path, 'w') as f:
            json.dump(data, f)
        tmp_path.replace(progress_path)
        
    except Exception as e:
        logging.warning(f"[DIAR] Failed to write progress.json: {e}")

def fetch_diar_flag(video_id: str) -> bool:
    """
    Lit le flag de contrôle 'diar_needed' depuis la table videos.
    - Retourne False par défaut si la colonne est absente ou si une erreur survient.
    """
    if supabase is None:
        logging.warning("[DIAR] Supabase client not available; assuming diar_needed=False.")
        return False
    try:
        # Récupération stricte de la colonne diar_needed
        sel = "id, diar_needed"
        resp = supabase.table(VIDEOS_TABLE_NAME).select(sel).eq("id", video_id).limit(1).execute()
        rows = getattr(resp, "data", None) or getattr(resp, "json", None) or []
        if not rows:
            logging.info(f"[DIAR] No video row found for id={video_id}; assuming diar_needed=False.")
            return False
        row = rows[0]
        if "diar_needed" in row:
            val = row["diar_needed"]
            if isinstance(val, bool):
                logging.debug(f"[DIAR] diar_needed={val} for video_id={video_id}.")
                return val
            # tolère 'true'/'false' en string
            if isinstance(val, str):
                parsed_val = val.strip().lower() in ("1", "true", "t", "yes", "y")
                logging.debug(f"[DIAR] diar_needed (parsed)={parsed_val} for video_id={video_id}.")
                return parsed_val
        logging.warning(f"[DIAR] Column 'diar_needed' is NULL or invalid for video_id={video_id}; assuming False.")
        return False
    except Exception as e:
        logging.warning(f"[DIAR] Failed to fetch diar_needed flag: {e} -> assuming False.")
        return False

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Réduire les logs des bibliothèques externes
for logger_name in ["httpx", "httpcore"]:
    logging.getLogger(logger_name).setLevel(logging.WARNING)

# Load environment variables from .env file
load_dotenv()

def _round2(x: float) -> float:
    return float(f"{x:.2f}")

def _rttm_line(file_id: str, start: float, dur: float, spk: str) -> str:
    return f"SPEAKER {file_id} 1 {_round2(start):.2f} {_round2(dur):.2f} <NA> <NA> {spk} <NA>"

def _annotation_to_segments(annotation) -> list:
    segs = []
    for (segment, _track, label) in annotation.itertracks(yield_label=True):
        segs.append({"start": float(segment.start), "end": float(segment.end), "speaker": str(label)})
    segs.sort(key=lambda s: s["start"])
    return segs

def _write_empty_rttm(path: str, reason: str = "SKIPPED"):
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# RTTM {reason}\n")
        logging.info(f"[DIAR] Wrote empty RTTM at {path} ({reason})")
    except Exception as e:
        logging.warning(f"[DIAR] Failed to write empty RTTM: {e}")

def run_diarization(
    video_id: str,
    audio_path: str,
    output_path: str,
    device: str = "cpu",
    chunk_sec: float = 45.0,
    overlap_sec: float = 1.5,
    min_speaker_dur: float = 0.4,
    collar: float = 0.05,
) -> None:
    """
    Diarisation par chunks avec logs de progression en temps réel.
    - Respecte le flag 'diar?' en BDD : si False -> SKIP (pas de diarisation).
    - Ecrit un RTTM **incrémental** (append) pour debug live.
    - Produit aussi un RTTM final (fusion minimale) à la fin (écrasement du fichier avec version propre).
    - Met à jour la DB 'videos' en continu dans les champs diar_status/diar_progress.
    """
    try:
        # 0) Vérifier la politique de diarisation via BDD
        diar_flag = fetch_diar_flag(video_id)
        if not diar_flag:
            logging.info(f"[DIAR] diar? flag is False for video_id={video_id} → SKIP diarization.")
            update_progress_in_db(video_id, {"diar_status": "SKIPPED", "diar_progress": 100})
            # On écrit un RTTM vide pour éviter les surprises dans les étapes aval
            _write_empty_rttm(output_path, reason="SKIPPED_BY_FLAG")
            return

        logging.info(f"[DIAR] Starting diarization for: {audio_path}")
        if not os.path.exists(audio_path):
            logging.error("[DIAR] Audio file not found.")
            update_progress_in_db(video_id, {"diar_status": "ERROR", "last_error": "AUDIO_NOT_FOUND"})
            # Écrit un RTTM vide pour signaler l'erreur de manière non bloquante
            _write_empty_rttm(output_path, reason="AUDIO_NOT_FOUND")
            return

        # Token HF
        hf_token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")
        if not hf_token:
            logging.error("[DIAR] Hugging Face token not found in env (HF_TOKEN/HUGGINGFACE_TOKEN).")
            update_progress_in_db(video_id, {"diar_status": "ERROR", "last_error": "NO_HF_TOKEN"})
            _write_empty_rttm(output_path, reason="NO_HF_TOKEN")
            return

        # Chargement audio et durée
        import torchaudio
        import math
        waveform, sr = torchaudio.load(audio_path)
        if sr <= 0 or waveform.numel() == 0:
            logging.error("[DIAR] Invalid audio.")
            update_progress_in_db(video_id, {"diar_status": "ERROR", "last_error": "INVALID_AUDIO"})
            _write_empty_rttm(output_path, reason="INVALID_AUDIO")
            return
        duration = waveform.shape[1] / sr
        logging.info(f"[DIAR] Audio loaded: sr={sr}, duration={duration:.2f}s")

        # Status DB → RUNNING
        update_progress_in_db(video_id, {"diar_status": "RUNNING", "diar_progress": 0})
        _write_progress_json(video_id, 0, "diarization")
        
        # Initialiser le lock et heartbeat pour diarization
        from shared.process_lock import ProcessLock
        diar_lock = ProcessLock(video_id, "diarization")
        diar_lock.update_heartbeat()
        last_heartbeat_time = time.time()
        last_db_update_pct = -1
        last_db_update_time = time.time()

        # Pipeline
        pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-3.1",
            use_auth_token=hf_token
        ).to(torch.device(device))
        logging.info("[DIAR] Pipeline loaded.")

        # Préparation chunking
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        tmp_append_path = output_path + ".part"  # pour append atomique simple

        # Nettoie le partiel précédent s'il existe
        if os.path.exists(tmp_append_path):
            os.remove(tmp_append_path)

        # Calcul du nombre de chunks
        step = chunk_sec  # pas de déplacement de fenêtrage (recouvrement à la fin du chunk)
        n_chunks = max(1, math.ceil(max(0.0, duration - overlap_sec) / step))
        logging.info(f"[DIAR] Chunks: {n_chunks} × {chunk_sec}s (+{overlap_sec}s overlap sauf dernier)")

        all_segments: List[Dict[str, Any]] = []
        last_pct = -1

        def _rttm_line_inner(uri: str, start: float, dur: float, spk: str) -> str:
            return f"SPEAKER {uri} 1 {start:.2f} {dur:.2f} <NA> <NA> {spk} <NA> <NA>"

        # Boucle chunks
        for i in range(n_chunks):
            start = i * step
            end = min(duration, start + chunk_sec + (overlap_sec if i < n_chunks - 1 else 0.0))

            s_idx = int(start * sr)
            e_idx = int(end * sr)
            chunk = waveform[:, s_idx:e_idx]

            # Exécute la pipeline sur le chunk
            diar = pipeline({"waveform": chunk, "sample_rate": sr})
            segs_chunk: List[Dict[str, Any]] = []
            rttm_lines: List[str] = []

            for (turn, _track, spk) in diar.itertracks(yield_label=True):
                s = start + float(turn.start)
                e = start + float(turn.end)
                if e <= s:
                    continue
                segs_chunk.append({"start": round(s, 2), "end": round(e, 2), "speaker": str(spk)})
                rttm_lines.append(_rttm_line_inner(uri="audio", start=s, dur=(e - s), spk=str(spk)))

            # Append RTTM partiel (pour voir en direct)
            if rttm_lines:
                with open(tmp_append_path, "a", encoding="utf-8") as f:
                    f.write("\n".join(rttm_lines) + "\n")

            all_segments.extend(segs_chunk)

            # Progress basé sur la timeline couverte
            pct = int(min(99, (end / max(1e-6, duration)) * 100))
            current_time = time.time()
            
            if pct > last_pct:
                last_pct = pct
                logging.info(f"[DIAR] chunk {i+1}/{n_chunks} → progress={pct}% (segments cumulés={len(all_segments)})")
                
                # TOUJOURS mettre à jour progress.json (source de vérité temps réel)
                _write_progress_json(video_id, pct, "diarization")
                
                # Mettre à jour DB moins fréquemment (toutes les 10-15% OU toutes les 30 secondes)
                should_update_db = (
                    (pct - last_db_update_pct >= 10) or  # Toutes les 10%
                    (current_time - last_db_update_time >= 30)  # OU toutes les 30 secondes
                )
                
                if should_update_db:
                    last_db_update_pct = pct
                    last_db_update_time = current_time
                    update_progress_in_db(video_id, {
                        "diar_status": "RUNNING",
                        "diar_progress": pct,
                    })
                    logging.info(f"[DIAR] DB updated: {pct}%")
            # Mettre à jour le heartbeat toutes les 30 secondes
            if current_time - last_heartbeat_time >= 30:
                diar_lock.update_heartbeat()
                last_heartbeat_time = current_time

        # Post-traitement minimal: trier, fusionner les segments adjacents du même speaker,
        # supprimer les micro-segments trop courts, combler micro-gaps selon 'collar'
        def _merge_and_smooth(segs, min_dur=min_speaker_dur, small_gap=collar):
            if not segs:
                return []
            segs = sorted(segs, key=lambda x: (x["start"], x["end"]))
            merged = []
            cur = segs[0].copy()
            for s in segs[1:]:
                if s["speaker"] == cur["speaker"] and (s["start"] - cur["end"]) <= small_gap:
                    cur["end"] = max(cur["end"], s["end"])
                else:
                    if (cur["end"] - cur["start"]) >= min_dur:
                        merged.append(cur)
                    cur = s.copy()
            if (cur["end"] - cur["start"]) >= min_dur:
                merged.append(cur)
            return merged

        merged = _merge_and_smooth(all_segments)

        # Ecrit RTTM final propre (remplace output_path)
        final_lines = []
        for seg in merged:
            final_lines.append(_rttm_line("audio", seg["start"], seg["end"] - seg["start"], seg["speaker"]))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("\n".join(final_lines) + "\n")

        # Fin → 100%
        if last_pct < 100:
            logging.info("[DIAR] progress=100%")
        logging.info(f"[DIAR] Done. Segments final: {len(merged)} -> RTTM: {output_path}")

        # Mettre à jour progress.json et DB
        _write_progress_json(video_id, 100, "completed")
        update_progress_in_db(video_id, {
            "diar_status": "COMPLETE",
            "diar_progress": 100,
        })
        
        # Libérer le lock
        diar_lock.release()

    except Exception as e:
        logging.exception(f"[DIAR] Error during diarization: {e}")
        # Libérer le lock en cas d'erreur
        try:
            from shared.process_lock import ProcessLock
            diar_lock = ProcessLock(video_id, "diarization")
            diar_lock.release()
        except:
            pass
        # Optionnel: marquer l'erreur côté DB
        update_progress_in_db(video_id, {
            "diar_status": "ERROR",
            "last_error": str(e)
        })
        # RTTM vide pour signaler l'échec de manière non bloquante
        try:
            _write_empty_rttm(output_path, reason="ERROR")
        except Exception:
            pass

if __name__ == "__main__":
    # Parse command-line arguments
    parser = argparse.ArgumentParser(description="Run diarization on a specific video ID.")
    parser.add_argument("video_id", type=str, help="The video ID to process.")
    parser.add_argument("--device", type=str, default="cpu", help="Device to use for processing (cpu or cuda).")
    parser.add_argument("--chunk-sec", type=float, default=45.0, help="Chunk size in seconds.")
    parser.add_argument("--overlap-sec", type=float, default=1.5, help="Chunk overlap in seconds (except last).")
    parser.add_argument("--min-speaker-dur", type=float, default=0.4, help="Min duration to keep a speaker segment.")
    parser.add_argument("--collar", type=float, default=0.05, help="Max gap to fuse adjacent same-speaker segments.")
    args = parser.parse_args()

    # Construct paths dynamically based on video_id
    from pathlib import Path
    project_root = Path(__file__).resolve().parent.parent
    base_path = str(project_root / "dataOvirank" / "tmp")
    audio_path = os.path.join(base_path, args.video_id, "audio.wav")
    output_path = os.path.join(base_path, args.video_id, "diar.rttm")

    # Run diarization
    run_diarization(
        video_id=args.video_id,
        audio_path=audio_path,
        output_path=output_path,
        device=args.device,
        chunk_sec=args.chunk_sec,
        overlap_sec=args.overlap_sec,
        min_speaker_dur=args.min_speaker_dur,
        collar=args.collar,
    )
