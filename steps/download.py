import sys
from pathlib import Path

# Ajouter le chemin de la racine du projet au sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT_DIR))

from distutils import cmd
from pathlib import Path
import os
import subprocess
import time
from steps.base import supabase
from shared.db import VIDEOS_TABLE_NAME

def _ffmpeg_bin() -> str:
    env = os.environ.get("FFMPEG_BIN")
    if env and Path(env).exists():
        return env
    hb = Path("/opt/homebrew/bin/ffmpeg")
    if hb.exists():
        return str(hb)
    return "ffmpeg"

def update_progress(video_id: str, d):
    # Mettre à jour seulement audio_progress, pas global_progress
    # Le global_progress sera calculé automatiquement par refresh-status
    if d.get("status") == "downloading":
        progress_str = d.get("_percent_str", "0%").strip().replace("%", "")
        try:
            progress = int(float(progress_str))
            supabase.table(VIDEOS_TABLE_NAME).update({"audio_progress": progress}).eq("id", video_id).execute()
            
            # Mettre à jour le heartbeat pendant le téléchargement
            try:
                from shared.process_lock import ProcessLock
                lock = ProcessLock(video_id, "download")
                lock.update_heartbeat()
            except:
                pass
        except:
            pass

def run(video_id: str, url: str, tmp_dir: Path) -> Path:
    print(f"[DEBUG] Starting download for video_id: {video_id}, url: {url}, tmp_dir: {tmp_dir}")
    
    # Initialiser le lock et heartbeat
    from shared.process_lock import ProcessLock
    lock = ProcessLock(video_id, "download")
    lock.acquire()  # Le lock devrait déjà être acquis, mais on s'assure
    
    try:
        # Vérifier si cancellation demandée
        from shared.cancellation import is_cancelled, clear_cancellation
        if is_cancelled(video_id, "download"):
            print(f"[DEBUG] Download cancelled for {video_id} before start")
            clear_cancellation(video_id, "download")
            supabase.table(VIDEOS_TABLE_NAME).update({
                "audio_status": "NEW",
                "global_status": "NEW"
            }).eq("id", video_id).execute()
            raise InterruptedError("Download cancelled by user")

        # Update database to indicate download start
        supabase.table(VIDEOS_TABLE_NAME).update({
            "global_status": "RUNNING",
            "audio_status": "RUNNING",
            "global_progress": 0,
            "audio_progress": 0
        }).eq("id", video_id).execute()
        
        # Mettre à jour le heartbeat
        lock.update_heartbeat()

        # Vérification et création du dossier temporaire
        if not tmp_dir.exists():
            print(f"[DEBUG] Creating temporary directory: {tmp_dir}")
            tmp_dir.mkdir(parents=True, exist_ok=True)

        if not url:
            raise ValueError("L'URL de la vidéo est manquante ou incorrecte.")
        if not tmp_dir.exists():
            tmp_dir.mkdir(parents=True, exist_ok=True)

        out_wav = tmp_dir / "audio.wav"
        if out_wav.exists():
            print(f"[DEBUG] audio.wav already exists: {out_wav}")
            # Vérifier que le fichier est valide
            file_size = out_wav.stat().st_size
            if file_size > 0:
                # Mettre à jour la DB pour indiquer que le download est COMPLETE
                try:
                    supabase.table(VIDEOS_TABLE_NAME).update({
                        "audio_status": "COMPLETE",
                        "audio_progress": 100,
                    }).eq("id", video_id).execute()
                    print(f"[DEBUG] ✅ Database updated for existing audio.wav: {video_id} - audio_status = COMPLETE")
                except Exception as e:
                    print(f"[WARNING] Failed to update database for existing file: {e}")
            lock.release()
            return out_wav

        ffmpeg = _ffmpeg_bin()

        # Template de sortie : créer directement audio.wav
        outtmpl = str(out_wav.resolve())

        cmd = [
            "yt-dlp", "-f", "bestaudio/best", "-x",
            "--audio-format", "wav", "--audio-quality", "0",
            # "--cookies", "/Users/charlesterrier/yt/OLD/CLIPPO/cookies.txt",  # Temporairement désactivé
            "--sleep-interval", "10",
            "-o", outtmpl,
            url,
        ]
        
        # N'ajoute --ffmpeg-location que si FFMPEG_BIN est explicitement défini
        env_ffmpeg = os.environ.get("FFMPEG_BIN")
        if env_ffmpeg and Path(env_ffmpeg).exists():
            cmd.extend(["--ffmpeg-location", env_ffmpeg])

        MAX_RETRIES = 3
        RETRY_DELAY = 30

        for attempt in range(MAX_RETRIES):
            try:
                print(f"[DEBUG] yt-dlp command: {' '.join(cmd)}")
                print("CMD DEBUG:", cmd)
                for i, arg in enumerate(cmd):
                    print(f"  arg[{i}]: {repr(arg)} (type: {type(arg)})")
                subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                time.sleep(10)
                break
            except subprocess.CalledProcessError as e:
                print(f"[WARNING] yt-dlp failed on attempt {attempt + 1}: {e.stderr.decode('utf-8', errors='ignore')}")
                if attempt < MAX_RETRIES - 1:
                    print(f"[DEBUG] Retrying in {RETRY_DELAY} seconds...")
                    time.sleep(RETRY_DELAY)
                else:
                    raise RuntimeError(f"[ERROR] yt-dlp failed after {MAX_RETRIES} attempts: {e.stderr.decode('utf-8', errors='ignore')}") from e

        # Vérifier que le fichier audio.wav a bien été créé
        if not out_wav.exists():
            raise RuntimeError(f"[ERROR] audio.wav not found after yt-dlp download: {out_wav}")
        
        # Vérifier la taille du fichier (doit être > 0)
        file_size = out_wav.stat().st_size
        if file_size == 0:
            raise RuntimeError(f"[ERROR] audio.wav is empty (0 bytes): {out_wav}")
        
        print(f"[DEBUG] audio.wav created successfully: {out_wav} ({file_size} bytes)")
        
        # Normaliser le fichier audio.wav directement (mono, 16kHz)
        try:
            print(f"[DEBUG] Normalizing audio.wav with ffmpeg: {out_wav}")
            # Créer un fichier temporaire pour la normalisation
            temp_wav = tmp_dir / "audio_temp.wav"
            subprocess.run(
                [ffmpeg, "-y", "-i", str(out_wav), "-ac", "1", "-ar", "16000", str(temp_wav)],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            
            # Vérifier que le fichier normalisé a été créé et n'est pas vide
            if not temp_wav.exists():
                raise RuntimeError("[ERROR] Normalized audio file was not created")
            normalized_size = temp_wav.stat().st_size
            if normalized_size == 0:
                raise RuntimeError("[ERROR] Normalized audio file is empty")
            
            # Remplacer le fichier original par le normalisé
            temp_wav.replace(out_wav)
            print(f"[DEBUG] Audio normalized successfully: {out_wav} ({normalized_size} bytes)")
        except subprocess.CalledProcessError as e:
            print(f"[WARNING] ffmpeg normalization failed, keeping original file: {e.stderr.decode('utf-8', errors='ignore')}")
            # Ne pas faire échouer le download si la normalisation échoue
            if temp_wav.exists():
                temp_wav.unlink()
        
        # Vérification finale : s'assurer que audio.wav existe et est valide
        if not out_wav.exists():
            raise RuntimeError(f"[ERROR] audio.wav does not exist after processing: {out_wav}")
        
        final_size = out_wav.stat().st_size
        if final_size == 0:
            raise RuntimeError(f"[ERROR] audio.wav is empty after processing: {out_wav}")
        
        print(f"[DEBUG] ✅ audio.wav created successfully: {out_wav} ({final_size} bytes)")
        
        # Vérifier que le fichier est un WAV valide avec ffprobe (optionnel, ne bloque pas)
        duration_validated = False
        try:
            ffprobe_cmd = [ffmpeg.replace("ffmpeg", "ffprobe") if "/" in ffmpeg else "ffprobe"]
            if not ffprobe_cmd[0] or not Path(ffprobe_cmd[0]).exists():
                # Essayer de trouver ffprobe
                env_ffmpeg = os.environ.get("FFMPEG_BIN")
                if env_ffmpeg:
                    ffprobe_path = Path(env_ffmpeg).parent / "ffprobe"
                    if ffprobe_path.exists():
                        ffprobe_cmd = [str(ffprobe_path)]
                    else:
                        ffprobe_cmd = ["ffprobe"]
                else:
                    ffprobe_cmd = ["ffprobe"]
            
            probe_result = subprocess.run(
                ffprobe_cmd + ["-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_wav)],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10
            )
            duration = float(probe_result.stdout.decode().strip())
            if duration > 0:
                duration_validated = True
                print(f"[DEBUG] ✅ audio.wav validated with ffprobe: {final_size} bytes, {duration:.2f} seconds")
            else:
                print(f"[WARNING] ⚠️ Invalid audio duration from ffprobe: {duration} seconds")
        except (subprocess.CalledProcessError, ValueError, FileNotFoundError) as e:
            print(f"[WARNING] Could not validate audio file with ffprobe: {e}")
            # Ne pas faire échouer le download si la validation échoue
        
        # Update database to indicate download completion
        # IMPORTANT: Cette mise à jour se fait IMMÉDIATEMENT après la création de audio.wav
        # Ne pas mettre global_status à COMPLETE ici, seulement audio_status
        # Le global_status sera calculé par la fonction refresh-status ou smart-run
        
        print(f"[DEBUG] Updating database IMMEDIATELY for video_id: {video_id} - audio_status = COMPLETE")
        try:
            result = supabase.table(VIDEOS_TABLE_NAME).update({
                "audio_status": "COMPLETE",
                "audio_progress": 100,
                # Ne pas toucher à global_status ni global_progress ici
                # Ils seront recalculés automatiquement
            }).eq("id", video_id).execute()
            
            # Vérifier que la mise à jour a bien été effectuée
            verify_response = supabase.table(VIDEOS_TABLE_NAME).select("audio_status, audio_progress").eq("id", video_id).single().execute()
            if verify_response.data:
                verified_status = verify_response.data.get("audio_status")
                verified_progress = verify_response.data.get("audio_progress")
                if verified_status == "COMPLETE" and verified_progress == 100:
                    print(f"[DEBUG] ✅ Database updated and verified successfully for video_id: {video_id} - audio_status = COMPLETE, audio_progress = 100")
                else:
                    print(f"[ERROR] ❌ Database update FAILED. Expected COMPLETE/100, got {verified_status}/{verified_progress}")
                    # Réessayer une fois
                    print(f"[DEBUG] Retrying database update...")
                    supabase.table(VIDEOS_TABLE_NAME).update({
                        "audio_status": "COMPLETE",
                        "audio_progress": 100,
                    }).eq("id", video_id).execute()
                    print(f"[DEBUG] Retry completed")
            else:
                print(f"[ERROR] ❌ Could not verify database update for video_id: {video_id}")
        except Exception as e:
            print(f"[ERROR] ❌ Failed to update database for video_id: {video_id}: {str(e)}")
            # Réessayer une fois en cas d'erreur
            try:
                print(f"[DEBUG] Retrying database update after error...")
                supabase.table(VIDEOS_TABLE_NAME).update({
                    "audio_status": "COMPLETE",
                    "audio_progress": 100,
                }).eq("id", video_id).execute()
                print(f"[DEBUG] Retry after error completed")
            except Exception as e2:
                print(f"[ERROR] ❌ Retry also failed: {e2}")
                # Ne pas faire échouer le download, le refresh pourra corriger
            
            # Enchaînement automatique : lancer ASR après download COMPLETE
            print(f"[DEBUG] Download complete, checking if ASR should be launched automatically for {video_id}")
            try:
                # Vérifier l'état actuel de l'ASR
                video_response = supabase.table(VIDEOS_TABLE_NAME).select("asr_status, diar_needed").eq("id", video_id).single().execute()
                if video_response.data:
                    asr_status = video_response.data.get("asr_status", "NEW")
                    # Si ASR n'est pas déjà COMPLETE ou RUNNING, le lancer automatiquement
                    if asr_status not in ["COMPLETE", "RUNNING"]:
                        print(f"[DEBUG] Auto-launching ASR for {video_id} after download completion")
                        # Importer ici pour éviter les imports circulaires
                        from fastapi import BackgroundTasks
                        from routes.video_endpoints import launch_asr
                        # Créer un BackgroundTasks vide (les tâches sont déjà en background)
                        background_tasks = BackgroundTasks()
                        # Lancer ASR avec le modèle par défaut (medium)
                        launch_asr(video_id, background_tasks, model_name="medium")
                        print(f"[DEBUG] ASR auto-launched for {video_id}")
                    else:
                        print(f"[DEBUG] ASR already in state {asr_status} for {video_id}, skipping auto-launch")
            except Exception as e:
                print(f"[WARNING] Failed to auto-launch ASR for {video_id}: {str(e)}")
                # Ne pas faire échouer le download si l'auto-launch échoue
        except Exception as e:
            print(f"[ERROR] Failed to update database for video_id: {video_id}: {str(e)}")
            # Ne pas faire échouer le download si la mise à jour DB échoue
            # Le refresh-status pourra corriger ça plus tard
        
        # Toujours libérer le lock et retourner le fichier après les validations
        print(f"[DEBUG] Download and normalization complete: {out_wav}")
        
        # Libérer le lock à la fin
        lock.release()
        
        return out_wav

    except Exception as e:
        # Libérer le lock en cas d'erreur
        try:
            lock.release()
        except:
            pass
        
        # Update database in case of error
        supabase.table(VIDEOS_TABLE_NAME).update({
            "global_status": "ERROR",
            "audio_status": "ERROR",
            "last_error": str(e)
        }).eq("id", video_id).execute()
        raise


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 4:
        print("Usage: python download.py <video_id> <url> <tmp_dir>")
        sys.exit(1)
    video_id = sys.argv[1]
    url = sys.argv[2]
    tmp_dir = Path(sys.argv[3])
    out = run(video_id, url, tmp_dir)
    print("WAV généré :", out)