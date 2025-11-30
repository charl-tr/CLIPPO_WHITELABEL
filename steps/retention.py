from pathlib import Path
import os

def cleanup(tmp_dir: Path, keep_rttm: bool, keep_raw: bool = False, keep_wav: bool = False):
    """
    Supprime les artefacts temporaires après MERGE.
    - WAV supprimé sauf si keep_wav=True
    - RAW supprimé sauf si keep_raw=True
    - RTTM conservé seulement si keep_rttm=True
    """
    # compat: on accepte aussi les envs (facultatif)
    keep_wav = keep_wav or (os.getenv("CLIPPO_KEEP_WAV") == "1")
    keep_raw = keep_raw or (os.getenv("CLIPPO_KEEP_RAW") == "1")

    wav = tmp_dir / "audio.wav"
    raw = tmp_dir / "raw.json"
    rttm = tmp_dir / "diar.rttm"

    if wav.exists() and not keep_wav:
        try: wav.unlink()
        except: pass

    if raw.exists() and not keep_raw:
        try: raw.unlink()
        except: pass

    if rttm.exists() and not keep_rttm:
        try: rttm.unlink()
        except: pass

    try:
        if tmp_dir.exists() and not any(tmp_dir.iterdir()):
            tmp_dir.rmdir()
    except:
        pass
