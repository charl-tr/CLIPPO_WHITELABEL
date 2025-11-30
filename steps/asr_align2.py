"""
UNDERSTANDING:
1. This script processes 'audio.wav' to generate 'raw.json' using ASR (Automatic Speech Recognition).
2. Idempotence: If 'raw.json' already exists with non-empty 'words', the process is skipped.
3. Meta information (e.g., model_name, provider, want_diar) is stored in the output JSON.
4. Progress tracking is implemented via direct updates to progress.json and DB.
5. Modular ASR: Default uses faster-whisper (streaming); whisperx kept for backward compatibility; no diarization here.
6. Reliable audio duration extraction is required for meta.duration.
7. Atomic file writing ensures safe output generation.
8. Errors are normalized and returned via StepResult without raising exceptions.
9. No database access beyond 'videos' table updates; all I/O is confined to the temporary directory of the video_id.
10. When want_diar=False (or no RTTM later), downstream merge must exclude speaker in final.json.
"""

import os
import re
import json
import datetime
import logging
import time
from typing import Optional, Dict, List

# (optionnel) conservé si tu veux l'utiliser ailleurs, mais on ne l'emploie pas pour détecter la langue d'un fichier
try:
    from langdetect import detect  # noqa: F401
except Exception:
    detect = None  # noqa: F811

from steps.base import StepResult, supabase
from shared.db import VIDEOS_TABLE_NAME


# ---------- Logging bootstrap (robuste) ----------
def _ensure_log_dir_for_filehandler(path: str) -> None:
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
    except Exception:
        pass


LOG_PATH = "/Users/charlesterrier/yt/OLD/CLIPPO/logs/asr_align.log"
_ensure_log_dir_for_filehandler(LOG_PATH)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_PATH),
        logging.StreamHandler()
    ]
)


# ---------- Utils ----------
def _round2(value: float) -> float:
    """Round a float to 2 decimal places."""
    return round(float(value), 2)


def get_wav_duration(wav_path: str) -> float:
    """
    Extract the duration of a WAV file in seconds.
    Prefer librosa if available, else fallback to wave.
    """
    try:
        import librosa  # type: ignore
        return float(librosa.get_duration(filename=wav_path))
    except Exception:
        import wave, contextlib
        try:
            with contextlib.closing(wave.open(wav_path, "rb")) as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                return float(frames) / float(rate) if rate else 0.0
        except Exception:
            return 0.0


def write_json_atomic(data: Dict, output_path: str) -> None:
    """
    Write JSON data atomically to avoid corruption.
    """
    tmp_path = f"{output_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, output_path)


def _resolve_tmp_dir(base_dir: str, video_id: str) -> str:
    """
    Resolve the temporary directory for the video_id.
    """
    audio_path = os.path.join(base_dir, "audio.wav")
    if os.path.isfile(audio_path):
        return base_dir
    candidate = os.path.join(base_dir, "dataOvirank", "tmp", video_id)
    if os.path.isdir(candidate):
        return candidate
    return candidate


def _progress_write_atomic(progress_path: str, patch: Dict) -> None:
    """Merge-like write for progress.json, atomique."""
    cur = {}
    try:
        if os.path.exists(progress_path):
            with open(progress_path, "r", encoding="utf-8") as f:
                cur = json.load(f) or {}
    except Exception:
        cur = {}
    cur.update(patch)
    write_json_atomic(cur, progress_path)


# ---------- DB Progress ----------
def update_progress_in_db(video_id: str, progress_data: dict):
    """
    Update the progress in the Supabase database.
    Force la mise à jour même si le statut est déjà RUNNING.
    """
    try:
        # Toujours mettre à jour, même si déjà RUNNING (pour la progression)
        result = supabase.table(VIDEOS_TABLE_NAME).update(progress_data).eq("id", video_id).execute()
        logging.info(f"[ASR] DB progress updated: {progress_data}")
        return result
    except Exception as e:
        error_msg = str(e)
        # Ne pas logger les erreurs 556 (JSON could not be generated) comme des erreurs critiques
        # Ce sont souvent des problèmes temporaires de Supabase
        if "556" in error_msg or "JSON could not be generated" in error_msg:
            logging.debug(f"[ASR] DB update temporarily failed (non-critical): {error_msg}")
        else:
            logging.error(f"[ASR] Failed to update DB: {error_msg}")
        return None


# ---------- ASR Engines ----------
def transcribe_with_whisperx(
    wav_path: str,
    model_name: str,
    language: Optional[str],
    device: str,
    compute_type: str,
    video_id: str,
    update_interval: int = 10
) -> Dict:
    """
    Perform transcription using WhisperX (no diarization here).
    NOTE: WhisperX transcribe() est bloquant; la progression ne peut être poussée
    qu'après avoir récupéré la liste des segments.
    Returns: {"words": [...]}, where words = [{w, t, d}, ...]
    """
    import whisperx

    # Initialize progress to 0
    update_progress_in_db(video_id, {"asr_progress": 0})

    logging.info(f"[ASR_WX] Loading model: {model_name}")
    model = whisperx.load_model(model_name, device=device, compute_type=compute_type)

    logging.info("[ASR_WX] Loading audio")
    audio = whisperx.load_audio(wav_path)

    logging.info("[ASR_WX] Transcribing audio (blocking)")
    asr = model.transcribe(audio, language=language or None, task="transcribe")

    segments = asr.get("segments") or []
    words: List[Dict] = []
    total_segments = len(segments)

    for idx, seg in enumerate(segments):
        t = float(seg.get("start", 0.0))
        e = float(seg.get("end", t))
        txt = (seg.get("text") or "").strip()
        if txt:
            words.append({"w": txt, "t": _round2(t), "d": _round2(max(0.0, e - t))})

        # Update "fake" progress par lots (post-hoc)
        if total_segments > 0 and (((idx + 1) % update_interval == 0) or ((idx + 1) == total_segments)):
            progress_percentage = int(((idx + 1) / total_segments) * 100)
            update_progress_in_db(video_id, {"asr_status": "RUNNING", "asr_progress": min(99, progress_percentage)})

    # fin
    update_progress_in_db(video_id, {"asr_progress": 100})
    return {"words": words}


def transcribe_streaming_faster_whisper(
    wav_path: str,
    model_size: str,
    language: Optional[str],
    device: str,
    compute_type: str,
    video_id: str,
    total_duration_s: float,
    progress_path: Optional[str] = None,
    update_every_n_segments: int = 3,  # Mise à jour plus fréquente
    min_progress_step: int = 1,  # Progression fluide : mise à jour à chaque 1%
) -> Dict:
    """
    Transcribes audio in streaming mode with optimized progress updates.
    Updates 'asr_progress' in the database only when progress increases by at least `min_progress_step`.
    """
    from faster_whisper import WhisperModel

    logging.info(f"[ASR_STREAM] Loading faster-whisper: model={model_size} device={device} compute_type={compute_type}")
    model = WhisperModel(model_size, device=device, compute_type=compute_type)

    segments, info = model.transcribe(
        wav_path,
        language=language,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500),
        beam_size=5,
        temperature=0.0,
    )

    detected_lang = getattr(info, "language", None)
    logging.info(f"[ASR_STREAM] Detected language: {detected_lang}")

    words: List[Dict] = []
    seg_count = 0
    last_pct_pushed = -1
    last_db_update_pct = -1  # Pour tracker les updates DB
    last_word_count = 0
    last_heartbeat_time = time.time()
    last_db_update_time = time.time()

    # status → RUNNING (au cas où)
    update_progress_in_db(video_id, {"asr_status": "RUNNING", "asr_progress": 0})
    
    # Le lock devrait déjà être acquis dans launch_asr, mais on s'assure qu'on peut mettre à jour le heartbeat
    from shared.process_lock import ProcessLock
    asr_lock = ProcessLock(video_id, "asr")
    asr_lock.update_heartbeat()  # Mettre à jour le heartbeat initial

    # Streaming loop
    for seg in segments:
        t = float(seg.start or 0.0)
        e = float(seg.end or t)
        txt = (seg.text or "").strip()
        if txt:
            words.append({"w": txt, "t": _round2(t), "d": _round2(max(0.0, e - t))})

        seg_count += 1

        # Calculate progress based on time covered
        if total_duration_s and total_duration_s > 0:
            pct = int(min(99, (e / total_duration_s) * 100))
        else:
            pct = min(99, (last_pct_pushed + 1) if last_pct_pushed >= 0 else 0)

        current_time = time.time()
        
        # TOUJOURS mettre à jour progress.json (source de vérité temps réel)
        # Mais seulement si le pourcentage a vraiment changé pour éviter les logs répétés
        if progress_path and pct != last_pct_pushed:
            last_pct_pushed = pct
            _progress_write_atomic(progress_path, {
                "phase": "transcription",
                "progress": pct,
                "timestamp": current_time,
                "segments_processed": seg_count
            })
            # Log seulement si changement significatif (tous les 5% ou premier segment)
            if pct % 5 == 0 or seg_count == 1:
                logging.info(f"[ASR_STREAM] progress.json updated: {pct}%")
        
        # Mettre à jour DB moins fréquemment (toutes les 10-15% OU toutes les 30 secondes)
        should_update_db = (
            (pct - last_db_update_pct >= 10) or  # Toutes les 10%
            (current_time - last_db_update_time >= 30)  # OU toutes les 30 secondes
        )
        
        if should_update_db:
            last_db_update_pct = pct
            last_db_update_time = current_time
            payload = {"asr_status": "RUNNING", "asr_progress": pct}
            update_progress_in_db(video_id, payload)
            logging.info(f"[ASR_STREAM] DB updated: {pct}%")
        
        # Mettre à jour le heartbeat toutes les 30 secondes
        if current_time - last_heartbeat_time >= 30:
            asr_lock.update_heartbeat()
            last_heartbeat_time = current_time

    # Final update → 100%
    update_progress_in_db(video_id, {"asr_progress": 100})
    if progress_path:
        _progress_write_atomic(progress_path, {"phase": "transcription", "progress": 100})
    
    # Dernier heartbeat avant de terminer
    asr_lock.update_heartbeat()

    logging.info(f"[ASR_STREAM] Done. segments={seg_count} words={len(words)}")
    return {"words": words}


def transcribe_asr(
    engine: str,
    wav_path: str,
    model_name: str,
    language: Optional[str],
    device: str,
    compute_type: str,
    video_id: str,
    total_duration_s: float,
    progress_path: Optional[str] = None,
) -> Dict:
    """
    Sélectionne l'engine ASR.
    - "whisperx"        -> transcribe_with_whisperx(...)
    - "faster-whisper"  -> transcribe_streaming_faster_whisper(...)
    """
    engine = (engine or "whisperx").lower()
    if engine == "faster-whisper":
        return transcribe_streaming_faster_whisper(
            wav_path=wav_path,
            model_size=model_name,
            language=language or None,
            device=device,
            compute_type=compute_type,
            video_id=video_id,
            total_duration_s=total_duration_s,
            progress_path=progress_path,
        )
    # fallback par défaut: comportement existant
    return transcribe_with_whisperx(
        wav_path=wav_path,
        model_name=model_name,
        language=(language or "en"),
        device=device,
        compute_type=compute_type,
        video_id=video_id,
        update_interval=10
    )


# ---------- Main pipeline ----------
def run(video_id: str, base_dir: str, **kwargs) -> StepResult:
    """
    Main function to process ASR using the selected engine.
    Produces dataOvirank/tmp/<video_id>/raw.json with:
      {
        "meta": {video_id, duration, asr_model, provider, created_at, ...},
        "words": [{w, t, d}, ...]
      }
    """
    try:
        logging.info(f"[ASR_ALIGN] start video_id={video_id}")

        tmp_dir = _resolve_tmp_dir(base_dir, video_id)
        wav_path = os.path.join(tmp_dir, "audio.wav")
        raw_path = os.path.join(tmp_dir, "raw.json")
        progress_path = os.path.join(tmp_dir, "progress.json")

        # Update database to indicate ASR start
        update_progress_in_db(video_id, {"asr_status": "RUNNING", "asr_progress": 0})

        # Charger progress.json existant si présent
        progress = {}
        if os.path.exists(progress_path):
            try:
                with open(progress_path, "r", encoding="utf-8") as f:
                    progress = json.load(f) or {}
            except Exception:
                progress = {}

        # Idempotence
        if os.path.exists(raw_path):
            try:
                with open(raw_path, "r", encoding="utf-8") as f:
                    existing = json.load(f)
                if existing.get("words"):
                    logging.info("[ASR_ALIGN] raw.json already present → skip")
                    return StepResult(ok=True, path_out=raw_path)
            except Exception:
                pass

        logging.info(f"[ASR_ALIGN] Checking WAV file at {wav_path}")
        if not os.path.exists(wav_path):
            logging.error(f"[ASR_ALIGN] audio.wav missing at {wav_path}")
            return StepResult(ok=False, error_code="ASR_NO_WAV", error_msg="audio.wav missing")

        logging.info(f"[ASR_ALIGN] Extracting duration for {wav_path}")
        duration = get_wav_duration(wav_path)
        logging.info(f"[ASR_ALIGN] Duration extracted: {duration} seconds")

        progress.update({"phase": "duration_extraction", "progress": 1, "duration": duration})
        write_json_atomic(progress, progress_path)
        # S'assurer que le statut est RUNNING et mettre à jour le progress + durée
        update_progress_in_db(video_id, {
            "asr_status": "RUNNING", 
            "asr_progress": 1,
            "duration": round(duration, 2)  # Sauvegarder la durée en secondes (2 décimales)
        })
        logging.info(f"[ASR_ALIGN] Progress updated: {progress}")

        # Langue: laisse None pour auto-détection côté ASR (plus fiable que langdetect sur un path)
        language = kwargs.get("language") or None

        # Choix du modèle/engine
        model_name = kwargs.get("model_name", "medium")  # ex: "tiny", "base", "small", "medium", "large-v3"
        device = kwargs.get("device", "cpu")
        compute_type = kwargs.get("compute_type", "int8")
        asr_engine = (kwargs.get("asr_engine") or "faster-whisper").lower()  # default: faster-whisper

        # Validation souple des modèles (autorise large-v2/v3, etc.)
        valid_prefixes = ["tiny", "base", "small", "medium", "large"]
        if not any(str(model_name).startswith(p) for p in valid_prefixes):
            logging.warning(f"[ASR_ALIGN] Unusual model_name '{model_name}'. Proceeding anyway.")

        logging.info(f"[ASR_ALIGN] Starting transcription engine={asr_engine} model={model_name}")

        # --- APPEL UNIFIÉ ---
        result = transcribe_asr(
            engine=asr_engine,
            wav_path=wav_path,
            model_name=model_name,
            language=language,
            device=device,
            compute_type=compute_type,
            video_id=video_id,
            total_duration_s=duration,
            progress_path=progress_path,
        )
        # ---------------------

        logging.info("[ASR_ALIGN] Transcription completed")

        words = result.get("words") or []
        logging.info(f"[ASR_ALIGN] Word count: {len(words)}")

        progress.update({"phase": "transcription", "progress": 92})
        write_json_atomic(progress, progress_path)
        update_progress_in_db(video_id, {"asr_progress": 92})

        meta = {
            "video_id": video_id,
            "duration": _round2(duration),
            "asr_model": model_name,
            "asr_engine": asr_engine,
            "provider": "local",
            "created_at": datetime.datetime.utcnow().isoformat() + "Z",
        }
        output = {"meta": meta, "words": words}
        write_json_atomic(output, raw_path)
        logging.info(f"[ASR_ALIGN] Output written to {raw_path}")

        progress.update({"phase": "completed", "progress": 100})
        write_json_atomic(progress, progress_path)
        update_progress_in_db(video_id, {"asr_status": "COMPLETE", "asr_progress": 100})

        logging.info(f"[ASR_ALIGN] Final progress updated: {progress}")
        return StepResult(ok=True, path_out=raw_path)

    except Exception as e:
        logging.exception("[ASR_ALIGN] exception")
        # Libérer le lock en cas d'erreur
        try:
            from shared.process_lock import ProcessLock
            asr_lock = ProcessLock(video_id, "asr")
            asr_lock.release()
        except:
            pass
        update_progress_in_db(video_id, {"asr_status": "ERROR", "last_error": str(e)})
        return StepResult(ok=False, error_code="ASR_EXC", error_msg=str(e))


# ---------- CLI ----------
def _parse_extra_kwargs(argv: List[str]) -> Dict:
    """
    Parse extra CLI args of the form key=value into a dict.
    Example: asr_engine=faster-whisper device=cuda compute_type=float16 language=fr
    """
    out: Dict[str, str] = {}
    kv_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.+)$")
    for tok in argv:
        m = kv_re.match(tok)
        if m:
            out[m.group(1)] = m.group(2)
    return out


if __name__ == "__main__":
    import sys
    from pathlib import Path

    # Ajouter le chemin de la racine du projet au sys.path
    ROOT_DIR = Path(__file__).resolve().parent.parent
    sys.path.append(str(ROOT_DIR))

    if len(sys.argv) < 3:
        print("Usage: python -m steps.asr_align <video_id> <tmp_dir|audio.wav> [model_name] [language] [extra key=value ...]")
        print("Exemples:")
        print("  python -m steps.asr_align vid123 /path/to/tmp large-v3 fr asr_engine=faster-whisper device=cuda compute_type=float16")
        print("  python -m steps.asr_align vid123 /path/to/audio.wav base en asr_engine=whisperx")
        sys.exit(1)

    video_id = sys.argv[1]
    arg2 = sys.argv[2]
    model_name = sys.argv[3] if len(sys.argv) > 3 and "=" not in sys.argv[3] else "base"
    language = sys.argv[4] if len(sys.argv) > 4 and "=" not in sys.argv[4] else None

    # Extra kwargs (key=value)
    extra_kwargs_start = 3
    if model_name != "base":
        extra_kwargs_start += 1
    if language is not None:
        extra_kwargs_start += 1
    extra_kwargs = _parse_extra_kwargs(sys.argv[extra_kwargs_start:]) if len(sys.argv) > extra_kwargs_start else {}

    # Defaults that can be overridden by extra kwargs
    kwargs = {
        "model_name": model_name,
        "language": language,
        "asr_engine": extra_kwargs.get("asr_engine", "faster-whisper"),
        "device": extra_kwargs.get("device", "cpu"),
        "compute_type": extra_kwargs.get("compute_type", "int8"),
    }

    # Si arg2 est un chemin vers un .wav, utilise-le comme tmp_dir et force la présence du fichier
    if arg2.endswith('.wav') and Path(arg2).exists():
        # On déduit le dossier parent comme tmp_dir
        tmp_dir = str(Path(arg2).parent)
        # On copie le fichier audio sous le nom attendu si besoin
        expected_wav = Path(tmp_dir) / 'audio.wav'
        if Path(arg2) != expected_wav:
            import shutil
            shutil.copy(arg2, expected_wav)
        out = run(
            video_id=video_id,
            base_dir=tmp_dir,
            **kwargs
        )
    else:
        out = run(
            video_id=video_id,
            base_dir=arg2,
            **kwargs
        )

    print("ASR JSON généré :", out)
