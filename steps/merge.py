# steps/merge.py
import sys
from pathlib import Path

# Add the parent directory to the Python path
sys.path.append(str(Path(__file__).resolve().parent.parent))

import os, json
import time
from typing import Optional, Callable, Dict, Any, List, Tuple
from datetime import datetime
from steps.base import StepResult
from shared.db import supabase, VIDEOS_TABLE_NAME
from dotenv import load_dotenv
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')



def _round2(x: float) -> float:
    return float(f"{x:.2f}")

def _write_json_atomic(path: str, data: Dict[str, Any]) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)

def _resolve_tmp_dir(base_dir: str, video_id: str) -> str:
    cand = os.path.join(base_dir, "dataOvirank", "tmp", video_id)
    if os.path.isdir(cand):
        return cand
    if base_dir.rstrip("/").endswith("/dataOvirank/tmp") and os.path.isdir(base_dir):
        cand2 = os.path.join(base_dir, video_id)
        if os.path.isdir(cand2):
            return cand2
    return cand

def _final_out_path(base_dir: str, video_id: str) -> str:
    out_dir = os.path.join(base_dir, "dataOvirank", "transcripts", "json", "final")
    os.makedirs(out_dir, exist_ok=True)
    return os.path.join(out_dir, f"{video_id}.json")

# Load environment variables from .env file
load_dotenv()

def _write_progress_json(video_id: str, progress: int, phase: str = "merge"):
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
        
        # Mettre à jour avec les données de merge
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
        logging.warning(f"[MERGE] Failed to write progress.json: {e}")

def update_supabase(video_id: str, progress: int = None, status: str = None):
    updates = {}
    if progress is not None:
        updates["merge_progress"] = progress
    if status is not None:
        updates["merge_status"] = status

    if updates:
        if supabase is None:
            logging.warning(f"[MERGE] Supabase not available, cannot update status for {video_id}")
            return
        try:
            supabase.table(VIDEOS_TABLE_NAME).update(updates).eq("id", video_id).execute()
        except Exception as e:
            logging.error(f"[MERGE] Failed to update Supabase: {e}")

# ---------- Diarization parsing (RTTM) ----------

def _parse_rttm(rttm_path: str) -> List[Dict[str, Any]]:
    """
    Parse minimal RTTM: lines like
    SPEAKER <fileid> 1 <start> <dur> <ortho> <stype> <name> <conf>
    Returns: [{"start": float, "end": float, "speaker": "SPEAKER_00"}, ...]
    """
    segs: List[Dict[str, Any]] = []
    with open(rttm_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.strip().split()
            if len(parts) < 9 or parts[0] != "SPEAKER":
                continue
            start = float(parts[3]); dur = float(parts[4]); spk = parts[7]
            segs.append({"start": start, "end": start + dur, "speaker": spk})
    segs.sort(key=lambda s: s["start"])
    return segs

def _assign_speakers(words: List[Dict[str, Any]], diar_segs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    For each word (w,t,d), find overlapping diar segment and attach speaker.
    Simple overlap by midpoint.
    """
    if not diar_segs:
        return [{"w": w["w"], "t": w["t"], "d": w["d"]} for w in words]

    out = []
    j = 0
    for w in words:
        t = float(w["t"]); d = float(w["d"]); mid = t + d/2.0
        while j + 1 < len(diar_segs) and diar_segs[j+1]["start"] <= mid:
            j += 1
        spk = diar_segs[j]["speaker"] if (diar_segs and diar_segs[j]["start"] <= mid <= diar_segs[j]["end"]) else None
        item = {"w": w["w"], "t": w["t"], "d": w["d"]}
        if spk:
            item["speaker"] = spk
        out.append(item)
    return out

# ---------- Segment builders ----------

def _group_words_into_segments(words: List[Dict[str, Any]], max_gap: float = 1.5, max_len: int = 280, keep_speaker: bool = False) -> List[Dict[str, Any]]:
    """
    Greedy grouping:
      - start a new segment if time gap between words > max_gap
      - or if current text would exceed max_len chars
      - if keep_speaker=True, split also when speaker changes
    Returns: [{"start", "end", "text", (optional)"speaker", "words":[...]}]
    """
    segs: List[Dict[str, Any]] = []
    cur_words: List[Dict[str, Any]] = []
    cur_speaker: Optional[str] = None
    cur_text_len = 0
    prev_end: Optional[float] = None

    def flush():
        nonlocal cur_words, cur_speaker, cur_text_len, prev_end
        if not cur_words:
            return
        start = float(cur_words[0]["t"])
        end = float(cur_words[-1]["t"]) + float(cur_words[-1]["d"])
        text = " ".join(w["w"].strip() for w in cur_words if w["w"].strip())
        seg = {"start": _round2(start), "end": _round2(end), "text": text, "words": cur_words.copy()}
        if keep_speaker and cur_speaker:
            seg["speaker"] = cur_speaker
        segs.append(seg)
        cur_words = []
        cur_speaker = None
        cur_text_len = 0
        prev_end = None

    for w in words:
        wtxt = (w["w"] or "").strip()
        if not wtxt:
            continue
        t = float(w["t"]); e = t + float(w["d"])
        gap_ok = True if prev_end is None else (t - prev_end) <= max_gap
        spk = w.get("speaker")
        spk_change = keep_speaker and ((cur_speaker is not None) and (spk != cur_speaker))

        would_len = cur_text_len + (1 if cur_text_len else 0) + len(wtxt)
        if (not gap_ok) or spk_change or (would_len > max_len):
            flush()
        # start new segment if empty
        if not cur_words:
            cur_speaker = spk if keep_speaker else None
        cur_words.append(w)
        cur_text_len = (cur_text_len + (1 if cur_text_len else 0) + len(wtxt))
        prev_end = e

    flush()
    return segs

# ---------- Main run ----------

def run(
    video_id: str,
    base_dir: str,
    report: Optional[Callable[..., None]] = None,
    **kwargs
) -> StepResult:
    """
    MERGE:
    - reads dataOvirank/tmp/<video_id>/raw.json
    - optional: dataOvirank/tmp/<video_id>/diar.rttm
    - writes dataOvirank/tmp/<video_id>/final.json

    Rules:
      * If diar_needed=False → segments WITHOUT "speaker"
      * If diar_needed=True → attach speakers and segments include "speaker"
    """
    try:
        # Initialiser le lock et heartbeat pour merge
        from shared.process_lock import ProcessLock
        merge_lock = ProcessLock(video_id, "merge")
        merge_lock.update_heartbeat()
        
        if report: report(0, {"phase": "init"})
        update_supabase(video_id, progress=0, status="RUNNING")
        _write_progress_json(video_id, 0, "init")
        tmp_dir = base_dir
        raw_path = os.path.join(tmp_dir, "raw.json")
        rttm_path = os.path.join(tmp_dir, "diar.rttm")
        out_path = os.path.join(tmp_dir, "final.json")

        logging.info(f"Expected raw.json path: {raw_path}")

        if not os.path.exists(raw_path):
            logging.error(f"Path does not exist: {raw_path}")
            return StepResult(False, error_code="MERGE_NO_RAW", error_msg="raw.json missing")
        else:
            logging.info(f"Path exists: {raw_path}")

        # Idempotence: if final exists and looks valid, skip
        if os.path.exists(out_path):
            try:
                with open(out_path, "r", encoding="utf-8") as f:
                    ex = json.load(f)
                if ex.get("segments"):
                    return StepResult(True, path_out=out_path)
            except Exception:
                pass

        if report: report(10, {"phase": "load_raw"})
        update_supabase(video_id, progress=10)
        _write_progress_json(video_id, 10, "load_raw")
        merge_lock.update_heartbeat()
        raw = json.load(open(raw_path, "r", encoding="utf-8"))
        words: List[Dict[str, Any]] = raw.get("words") or []
        meta: Dict[str, Any] = raw.get("meta") or {}
        want_diar: bool = bool(meta.get("want_diar", False))

        diar_segs: List[Dict[str, Any]] = []
        keep_speaker = False
        if want_diar:
            if os.path.exists(rttm_path):
                try:
                    if report: report(25, {"phase": "parse_rttm"})
                    update_supabase(video_id, progress=25)
                    _write_progress_json(video_id, 25, "parse_rttm")
                    merge_lock.update_heartbeat()
                    diar_segs = _parse_rttm(rttm_path)
                    keep_speaker = len(diar_segs) > 0
                except Exception:
                    diar_segs = []
                    keep_speaker = False
            else:
                return StepResult(False, error_code="MERGE_NO_RTTM", error_msg="diar.rttm missing")

        if report: report(45, {"phase": "assign_speakers" if keep_speaker else "no_diar"})
        update_supabase(video_id, progress=45)
        _write_progress_json(video_id, 45, "assign_speakers" if keep_speaker else "no_diar")
        merge_lock.update_heartbeat()
        words2 = _assign_speakers(words, diar_segs) if keep_speaker else [
            {"w": w["w"], "t": w["t"], "d": w["d"]} for w in words
        ]

        if report: report(70, {"phase": "group_segments"})
        update_supabase(video_id, progress=70)
        _write_progress_json(video_id, 70, "group_segments")
        merge_lock.update_heartbeat()
        segments = _group_words_into_segments(words2, max_gap=1.5, max_len=280, keep_speaker=keep_speaker)

        # Build final JSON (NO speaker field if keep_speaker=False)
        final_meta = {
            "video_id": meta.get("video_id", video_id),
            "duration": meta.get("duration"),
            "asr_model": meta.get("asr_model"),
            "provider": meta.get("provider", "local"),
            "want_diar": want_diar,
            "speakers_tagged": False,  # front pourra le passer à True après tagging manuel
            "created_at": meta.get("created_at"),
            "merged_at": datetime.utcnow().isoformat() + "Z",
        }
        # propagate optional fields if present
        for k in ("url", "title", "source_sha256", "published_at"):
            if k in meta:
                final_meta[k] = meta[k]

        out: Dict[str, Any] = {
            "meta": final_meta,
            "segments": segments
        }

        if report: report(90, {"phase": "write"})
        update_supabase(video_id, progress=90)
        _write_progress_json(video_id, 90, "write")
        merge_lock.update_heartbeat()
        _write_json_atomic(out_path, out)

        # ÉTAPE CRITIQUE : Sauvegarder final.json dans Supabase (colonne transcript)
        transcript_saved = False
        try:
            from shared.db import VIDEOS_TABLE_NAME
            
            # Vérifier que supabase est disponible avant de l'utiliser
            if supabase is None:
                logging.warning(f"[MERGE] Supabase not available, skipping transcript save")
            else:
                # Sauvegarder le JSON complet dans la colonne transcript
                result = supabase.table(VIDEOS_TABLE_NAME).update({
                    "transcript": out  # Le JSON complet avec meta et segments
                }).eq("id", video_id).execute()
                
                # Vérifier que la sauvegarde a bien fonctionné
                if result.data:
                    # Vérifier que transcript est bien présent dans la réponse
                    verify_result = supabase.table(VIDEOS_TABLE_NAME).select("transcript").eq("id", video_id).single().execute()
                    if verify_result.data and verify_result.data.get("transcript"):
                        transcript_saved = True
                        logging.info(f"✅ Transcript sauvegardé et vérifié dans Supabase pour {video_id}")
                    else:
                        logging.error(f"❌ Transcript sauvegardé mais non trouvé lors de la vérification pour {video_id}")
                else:
                    logging.error(f"❌ Aucune donnée retournée lors de la sauvegarde du transcript pour {video_id}")
        except Exception as e:
            logging.error(f"❌ Erreur lors de la sauvegarde du transcript dans Supabase: {e}")
            import traceback
            logging.error(traceback.format_exc())
            # Ne pas bloquer le processus, mais logger l'erreur

        # Indexer automatiquement dans ChromaDB après sauvegarde dans Supabase
        chromadb_indexed = False
        if transcript_saved:
            try:
                from services.vector_search import index_transcription, CHROMADB_AVAILABLE
                
                if not CHROMADB_AVAILABLE:
                    logging.warning(f"⚠️ ChromaDB non disponible, indexation ignorée pour {video_id}")
                else:
                    # Extraire le texte complet de la transcription (fallback)
                    full_text = " ".join([
                        word.get("w", "") 
                        for segment in out.get("segments", [])
                        for word in segment.get("words", [])
                    ])
                    
                    if full_text:
                        # Récupérer les métadonnées de la vidéo depuis Supabase
                        if supabase is not None:
                            from shared.db import VIDEOS_TABLE_NAME
                            video_data = supabase.table(VIDEOS_TABLE_NAME).select("*").eq("id", video_id).single().execute()
                            
                            if video_data.data:
                                metadata = {
                                    "title": video_data.data.get("title", ""),
                                    "url": video_data.data.get("url", ""),
                                    "duration": video_data.data.get("duration", 0),
                                    "timestamp": video_data.data.get("added_at", ""),
                                }
                                
                                # Indexer dans ChromaDB avec les segments directement depuis out
                                success = index_transcription(
                                    video_id=video_id,
                                    transcription_text=full_text,
                                    metadata=metadata,
                                    segments_data=out.get("segments", [])  # Passer les segments directement
                                )
                                
                                if success:
                                    chromadb_indexed = True
                                    logging.info(f"✅ Transcription indexée dans ChromaDB pour {video_id}")
                                else:
                                    logging.error(f"❌ Échec de l'indexation ChromaDB pour {video_id}")
                            else:
                                logging.warning(f"⚠️ Impossible de récupérer les métadonnées depuis Supabase pour {video_id}")
                        else:
                            logging.warning(f"⚠️ Supabase non disponible, impossible d'indexer dans ChromaDB pour {video_id}")
                    else:
                        logging.warning(f"⚠️ Texte vide, impossible d'indexer dans ChromaDB pour {video_id}")
            except Exception as e:
                logging.error(f"❌ Erreur lors de l'indexation ChromaDB: {e}")
                import traceback
                logging.error(traceback.format_exc())
        else:
            logging.warning(f"⚠️ Transcript non sauvegardé, indexation ChromaDB ignorée pour {video_id}")
        
        # Log final de confirmation
        if transcript_saved and chromadb_indexed:
            logging.info(f"🎉 Merge COMPLETE pour {video_id}: Transcript sauvegardé + ChromaDB indexé")
        elif transcript_saved:
            logging.warning(f"⚠️ Merge partiel pour {video_id}: Transcript sauvegardé mais ChromaDB non indexé")
        else:
            logging.error(f"❌ Merge incomplet pour {video_id}: Transcript non sauvegardé")
            # Si le transcript n'a pas été sauvegardé, on ne peut pas marquer comme COMPLETE
            merge_lock.release()
            return StepResult(False, error_code="MERGE_NO_TRANSCRIPT_SAVED", error_msg="Transcript non sauvegardé dans Supabase")

        if report: report(100, {"phase": "done"})
        _write_progress_json(video_id, 100, "done")
        
        # VÉRIFICATION CRITIQUE : S'assurer que le transcript a bien été sauvegardé avant de marquer comme COMPLETE
        if supabase is not None:
            from shared.db import VIDEOS_TABLE_NAME
            try:
                # Vérifier que le transcript est bien présent dans Supabase
                verify_result = supabase.table(VIDEOS_TABLE_NAME).select("transcript").eq("id", video_id).single().execute()
                if verify_result.data and verify_result.data.get("transcript"):
                    logging.info(f"✅ Transcript vérifié dans Supabase pour {video_id}")
                else:
                    logging.error(f"❌ Transcript non trouvé dans Supabase pour {video_id} - marquage comme ERROR")
                    # Si le transcript n'a pas été sauvegardé, on ne peut pas marquer comme COMPLETE
                    supabase.table(VIDEOS_TABLE_NAME).update({
                        "merge_status": "ERROR",
                        "global_status": "ERROR",
                        "last_error": "Transcript non sauvegardé dans Supabase"
                    }).eq("id", video_id).execute()
                    merge_lock.release()
                    return StepResult(False, error_code="MERGE_NO_TRANSCRIPT_SAVED", error_msg="Transcript non sauvegardé dans Supabase")
            except Exception as verify_error:
                logging.error(f"❌ Erreur lors de la vérification du transcript pour {video_id}: {verify_error}")
                # En cas d'erreur de vérification, on ne marque pas comme COMPLETE par sécurité
                supabase.table(VIDEOS_TABLE_NAME).update({
                    "merge_status": "ERROR",
                    "global_status": "ERROR",
                    "last_error": f"Erreur vérification transcript: {str(verify_error)}"
                }).eq("id", video_id).execute()
                merge_lock.release()
                return StepResult(False, error_code="MERGE_VERIFY_ERROR", error_msg=f"Erreur vérification: {str(verify_error)}")
        else:
            logging.warning(f"[MERGE] Supabase not available, cannot verify transcript for {video_id}")
            # Si Supabase n'est pas disponible, on ne peut pas vérifier le transcript
            # On marque comme ERROR pour éviter de marquer comme COMPLETE sans transcript
            update_supabase(video_id, status="ERROR")
            merge_lock.release()
            return StepResult(False, error_code="MERGE_NO_SUPABASE", error_msg="Supabase non disponible, impossible de sauvegarder le transcript")
        
        # Si on arrive ici, le transcript est vérifié, on peut marquer comme COMPLETE
        update_supabase(video_id, progress=100, status="COMPLETE")
        
        # Mettre à jour global_status et global_progress à COMPLETE/100
        if supabase is not None:
            from shared.db import VIDEOS_TABLE_NAME
            supabase.table(VIDEOS_TABLE_NAME).update({
                "global_status": "COMPLETE",
                "global_progress": 100,
                "merge_progress": 100
            }).eq("id", video_id).execute()
            logging.info(f"✅ Global status mis à COMPLETE pour {video_id}")
        else:
            logging.warning(f"[MERGE] Supabase not available, cannot update global status")
        
        # Libérer le lock
        merge_lock.release()
        return StepResult(True, path_out=out_path)

    # Update status to ERROR in case of exceptions
    except Exception as e:
        logging.exception(f"[MERGE] Error during merge: {e}")
        # Libérer le lock en cas d'erreur
        try:
            from shared.process_lock import ProcessLock
            merge_lock = ProcessLock(video_id, "merge")
            merge_lock.release()
        except:
            pass
        # Mettre à jour le statut avec l'erreur
        try:
            # Vérifier que supabase est disponible avant de l'utiliser
            if supabase is not None:
                from shared.db import VIDEOS_TABLE_NAME
                supabase.table(VIDEOS_TABLE_NAME).update({
                    "merge_status": "ERROR",
                    "global_status": "ERROR",
                    "last_error": str(e)
                }).eq("id", video_id).execute()
            else:
                # Si supabase n'est pas disponible, essayer update_supabase qui gère aussi ce cas
                try:
                    update_supabase(video_id, status="ERROR")
                except Exception:
                    logging.warning(f"[MERGE] Supabase not available, cannot update error status")
        except Exception as db_error:
            logging.error(f"[MERGE] Failed to update DB with error status: {db_error}")
            # Dernier recours : essayer update_supabase
            try:
                if supabase is not None:
                    update_supabase(video_id, status="ERROR")
            except Exception:
                logging.error(f"[MERGE] All update methods failed")
        return StepResult(False, error_code="MERGE_EXC", error_msg=str(e))

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Test the merge process.")
    parser.add_argument("video_id", help="The video ID to process.")
    parser.add_argument("--base_dir", default=".", help="Base directory for the data.")
    args = parser.parse_args()

    result = run(video_id=args.video_id, base_dir=args.base_dir)

    if result.ok:
        print(f"Merge completed successfully. Output path: {result.path_out}")
    else:
        print(f"Merge failed with error: {result.error_msg}")
