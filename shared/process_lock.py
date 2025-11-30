"""
Système de verrouillage pour éviter les doubles lancements de processus
Utilise des lock files avec heartbeat pour détecter les processus morts
"""
import os
import time
import fcntl
from pathlib import Path
from typing import Optional
from contextlib import contextmanager

# Dossier pour les lock files
LOCK_DIR = Path("dataOvirank/locks")
LOCK_DIR.mkdir(parents=True, exist_ok=True)

# Timeout par défaut (5 minutes)
DEFAULT_TIMEOUT = 300  # 5 minutes
HEARTBEAT_INTERVAL = 30  # Mettre à jour le heartbeat toutes les 30 secondes


class ProcessLock:
    """Lock pour un processus de traitement vidéo"""
    
    def __init__(self, video_id: str, step: str, timeout: int = DEFAULT_TIMEOUT):
        self.video_id = video_id
        self.step = step
        self.timeout = timeout
        self.lock_file = LOCK_DIR / f"{video_id}_{step}.lock"
        self.heartbeat_file = LOCK_DIR / f"{video_id}_{step}.heartbeat"
        self.lock_fd = None
        self.pid = os.getpid()
        
    def acquire(self) -> bool:
        """
        Essaie d'acquérir le lock.
        Retourne True si le lock est acquis, False sinon.
        """
        try:
            # Créer le fichier de lock s'il n'existe pas
            self.lock_file.parent.mkdir(parents=True, exist_ok=True)
            
            # Ouvrir le fichier en mode append
            self.lock_fd = open(self.lock_file, 'a+')
            
            # Essayer d'acquérir le lock exclusif (non-bloquant)
            try:
                fcntl.flock(self.lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                # Lock déjà pris, vérifier si le processus est toujours actif
                self.lock_fd.close()
                self.lock_fd = None
                
                if self._is_stale():
                    # Le lock est stale (processus mort), le prendre de force
                    print(f"[LOCK] Stale lock detected for {self.video_id}:{self.step}, taking over")
                    self._force_acquire()
                    return True
                else:
                    # Le processus est toujours actif
                    return False
            
            # Lock acquis avec succès
            # Écrire le PID et le timestamp
            self.lock_fd.seek(0)
            self.lock_fd.truncate()
            self.lock_fd.write(f"{self.pid}\n{time.time()}\n")
            self.lock_fd.flush()
            
            # Créer le fichier heartbeat
            self._update_heartbeat()
            
            return True
            
        except Exception as e:
            print(f"[LOCK] Error acquiring lock: {e}")
            if self.lock_fd:
                try:
                    self.lock_fd.close()
                except:
                    pass
                self.lock_fd = None
            return False
    
    def release(self):
        """Libère le lock"""
        if self.lock_fd:
            try:
                fcntl.flock(self.lock_fd.fileno(), fcntl.LOCK_UN)
                self.lock_fd.close()
            except:
                pass
            self.lock_fd = None
        
        # Supprimer les fichiers
        try:
            if self.lock_file.exists():
                self.lock_file.unlink()
            if self.heartbeat_file.exists():
                self.heartbeat_file.unlink()
        except:
            pass
    
    def _is_stale(self) -> bool:
        """Vérifie si le lock est stale (processus mort)"""
        try:
            # Lire le PID du lock
            if not self.lock_file.exists():
                return True
            
            with open(self.lock_file, 'r') as f:
                lines = f.readlines()
                if len(lines) < 1:
                    return True
                
                lock_pid = int(lines[0].strip())
            
            # Vérifier si le processus existe encore
            try:
                os.kill(lock_pid, 0)  # Signal 0 ne tue pas, juste vérifie
            except ProcessLookupError:
                # Processus n'existe plus
                return True
            except PermissionError:
                # Processus existe mais pas de permission (normal sur certains systèmes)
                # Vérifier le heartbeat à la place
                pass
            
            # Vérifier le heartbeat
            if self.heartbeat_file.exists():
                heartbeat_time = self.heartbeat_file.stat().st_mtime
                time_since_heartbeat = time.time() - heartbeat_time
                
                if time_since_heartbeat > self.timeout:
                    # Pas de heartbeat depuis trop longtemps
                    return True
            
            # Vérifier aussi l'âge du lock file
            lock_time = self.lock_file.stat().st_mtime
            time_since_lock = time.time() - lock_time
            
            if time_since_lock > self.timeout:
                # Lock trop ancien
                return True
            
            return False
            
        except Exception as e:
            print(f"[LOCK] Error checking if stale: {e}")
            # En cas d'erreur, considérer comme stale pour être sûr
            return True
    
    def _force_acquire(self):
        """Prend le lock de force (après avoir détecté qu'il est stale)"""
        try:
            # Supprimer les anciens fichiers
            if self.lock_file.exists():
                self.lock_file.unlink()
            if self.heartbeat_file.exists():
                self.heartbeat_file.unlink()
            
            # Réessayer d'acquérir le lock
            self.lock_fd = open(self.lock_file, 'a+')
            fcntl.flock(self.lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            
            self.lock_fd.seek(0)
            self.lock_fd.truncate()
            self.lock_fd.write(f"{self.pid}\n{time.time()}\n")
            self.lock_fd.flush()
            
            self._update_heartbeat()
            
        except Exception as e:
            print(f"[LOCK] Error force acquiring lock: {e}")
            if self.lock_fd:
                try:
                    self.lock_fd.close()
                except:
                    pass
                self.lock_fd = None
            raise
    
    def _update_heartbeat(self):
        """Met à jour le fichier heartbeat"""
        try:
            self.heartbeat_file.touch()
        except:
            pass
    
    def update_heartbeat(self):
        """Met à jour le heartbeat (à appeler régulièrement pendant le traitement)"""
        if self.lock_fd:
            self._update_heartbeat()
    
    def is_locked(self) -> bool:
        """Vérifie si le lock est actuellement pris"""
        if not self.lock_file.exists():
            return False
        
        try:
            # Essayer d'ouvrir le fichier en mode read
            with open(self.lock_file, 'r') as f:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    # On a réussi à prendre le lock, donc il n'était pas pris
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)
                    return False
                except BlockingIOError:
                    # Lock est pris
                    return True
        except:
            return False
    
    @contextmanager
    def lock(self):
        """Context manager pour utiliser le lock"""
        acquired = self.acquire()
        if not acquired:
            raise RuntimeError(f"Could not acquire lock for {self.video_id}:{self.step}")
        
        try:
            yield self
        finally:
            self.release()


def is_step_locked(video_id: str, step: str) -> bool:
    """Vérifie si un step est actuellement verrouillé"""
    lock = ProcessLock(video_id, step)
    return lock.is_locked()


def cleanup_stale_locks():
    """Nettoie tous les locks stale"""
    if not LOCK_DIR.exists():
        return
    
    cleaned = 0
    for lock_file in LOCK_DIR.glob("*.lock"):
        try:
            video_step = lock_file.stem.replace(".lock", "")
            parts = video_step.rsplit("_", 1)
            if len(parts) == 2:
                video_id, step = parts
                lock = ProcessLock(video_id, step)
                if lock._is_stale():
                    lock_file.unlink()
                    heartbeat_file = LOCK_DIR / f"{video_id}_{step}.heartbeat"
                    if heartbeat_file.exists():
                        heartbeat_file.unlink()
                    cleaned += 1
        except Exception as e:
            print(f"[LOCK] Error cleaning up lock {lock_file}: {e}")
    
    if cleaned > 0:
        print(f"[LOCK] Cleaned up {cleaned} stale locks")

