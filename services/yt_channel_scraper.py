#!/usr/bin/env python3
"""
Service de scraping de chaînes YouTube avec yt-dlp
- Utilise cookies.txt pour éviter les bans
- Rate limiting prudent
- Filtrage shorts/lives
"""

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

import subprocess
import json
import time
import re
from typing import List, Dict, Optional
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)

# Version: 2025-11-25 - Support amélioré pour handles @username avec playlist_channel_id

@dataclass
class VideoCandidate:
    """Candidat vidéo pour l'import"""
    video_id: str
    title: str
    url: str
    thumbnail_url: str
    duration: float  # en secondes
    published_at: Optional[str] = None
    view_count: Optional[int] = None
    channel_title: Optional[str] = None
    channel_id: Optional[str] = None
    is_short: bool = False
    is_live: bool = False

class YTChannelScraper:
    """Scraper de chaînes YouTube avec yt-dlp"""
    
    def __init__(self, cookies_path: Optional[str] = None, delay_between_requests: float = 2.0):
        """
        Args:
            cookies_path: Chemin vers cookies.txt (optionnel mais recommandé)
            delay_between_requests: Délai en secondes entre chaque requête (défaut: 2s)
        """
        self.cookies_path = cookies_path or self._find_cookies()
        self.delay = delay_between_requests
        self.project_root = Path(__file__).resolve().parent.parent
        
    def _find_cookies(self) -> Optional[str]:
        """Cherche cookies.txt dans le projet"""
        project_root = Path(__file__).resolve().parent.parent
        cookies_path = project_root / "cookies.txt"
        if cookies_path.exists():
            return str(cookies_path)
        return None
    
    def _run_ytdlp(self, args: List[str], timeout: int = 60) -> Dict:
        """Exécute yt-dlp avec gestion d'erreurs et rate limiting"""
        cmd = ["yt-dlp"] + args
        
        # Ajouter cookies si disponible
        if self.cookies_path and Path(self.cookies_path).exists():
            cmd.extend(["--cookies", self.cookies_path])
        
        # Options pour éviter les bans
        cmd.extend([
            "--sleep-interval", "2",  # Délai entre requêtes
            "--sleep-subtitles", "1",  # Délai pour sous-titres
            "--user-agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        ])
        
        try:
            logger.info(f"Exécution yt-dlp: {' '.join(cmd[:10])}...")
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=True
            )
            
            # Rate limiting : attendre avant la prochaine requête
            time.sleep(self.delay)
            
            return {"success": True, "stdout": result.stdout, "stderr": result.stderr}
        except subprocess.TimeoutExpired:
            logger.error(f"Timeout yt-dlp après {timeout}s")
            return {"success": False, "error": "Timeout"}
        except subprocess.CalledProcessError as e:
            logger.error(f"Erreur yt-dlp: {e.stderr}")
            return {"success": False, "error": e.stderr, "stdout": e.stdout}
        except Exception as e:
            logger.error(f"Exception yt-dlp: {e}")
            return {"success": False, "error": str(e)}
    
    def get_channel_id_from_url(self, channel_url: str) -> Optional[str]:
        """Extrait l'ID de chaîne depuis une URL"""
        try:
            # Formats supportés:
            # - https://www.youtube.com/@handle
            # - https://www.youtube.com/channel/UC...
            # - https://www.youtube.com/c/name
            # - https://www.youtube.com/user/name
            
            if "/channel/" in channel_url:
                channel_id = channel_url.split("/channel/")[1].split("?")[0].split("/")[0]
                logger.info(f"[SCRAPER] Channel ID extrait depuis URL: {channel_id}")
                return channel_id
            elif "/@" in channel_url or "/c/" in channel_url or "/user/" in channel_url:
                # Utiliser get_channel_info qui est plus robuste
                channel_info = self.get_channel_info(channel_url)
                if channel_info and channel_info.get("channel_id"):
                    return channel_info["channel_id"]
                
                # Fallback: Utiliser yt-dlp directement avec --print
                logger.info(f"[SCRAPER] Tentative extraction channel_id avec --print pour: {channel_url}")
                result = self._run_ytdlp([
                    "--flat-playlist",
                    "--print", "%(channel_id)s",
                    "--playlist-end", "1",  # Juste la première vidéo
                    channel_url
                ], timeout=30)
                
                if result["success"] and result["stdout"].strip():
                    # Prendre la première ligne (toutes les vidéos ont le même channel_id)
                    lines = result["stdout"].strip().split("\n")
                    for line in lines:
                        line = line.strip()
                        if line and line != "NA" and line.startswith("UC"):
                            logger.info(f"[SCRAPER] ✅ Channel ID trouvé: {line}")
                            return line
                
                logger.warning(f"[SCRAPER] ❌ Impossible d'extraire channel_id depuis: {channel_url}")
            return None
        except Exception as e:
            logger.error(f"[SCRAPER] Erreur extraction ID chaîne: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None
    
    def get_channel_info(self, channel_url: str) -> Optional[Dict]:
        """Récupère les infos d'une chaîne"""
        try:
            # Méthode 1: Essayer avec --dump-json directement sur l'URL de la chaîne
            # (fonctionne pour les handles @username)
            logger.info(f"[SCRAPER] Récupération infos chaîne pour: {channel_url}")
            result = self._run_ytdlp([
                "--dump-json",
                "--flat-playlist",
                "--playlist-end", "1",  # Juste la première vidéo pour obtenir les infos de chaîne
                channel_url
            ], timeout=30)
            
            if result["success"] and result["stdout"].strip():
                # Prendre la première ligne JSON
                lines = result["stdout"].strip().split("\n")
                for line in lines:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        # Essayer plusieurs champs pour trouver le channel_id
                        channel_id = (
                            data.get("channel_id") or 
                            data.get("playlist_channel_id") or  # Fallback important pour les handles @
                            data.get("channel")
                        )
                        if channel_id:
                            logger.info(f"[SCRAPER] ✅ Channel ID trouvé: {channel_id}")
                            return {
                                "channel_id": channel_id,
                                "channel": (
                                    data.get("channel") or 
                                    data.get("playlist_channel") or 
                                    data.get("playlist_uploader") or 
                                    data.get("uploader")
                                ),
                                "channel_url": data.get("channel_url") or data.get("playlist_webpage_url"),
                                "uploader": data.get("uploader") or data.get("playlist_uploader"),
                                "uploader_id": data.get("uploader_id") or data.get("playlist_uploader_id")
                            }
                    except json.JSONDecodeError:
                        continue
            
            # Méthode 2: Si ça échoue, essayer d'extraire juste le channel_id avec --print
            logger.info(f"[SCRAPER] Tentative alternative avec --print channel_id")
            result2 = self._run_ytdlp([
                "--flat-playlist",
                "--print", "%(channel_id)s",
                "--playlist-end", "1",
                channel_url
            ], timeout=30)
            
            if result2["success"] and result2["stdout"].strip():
                lines = result2["stdout"].strip().split("\n")
                for line in lines:
                    line = line.strip()
                    if line and line != "NA" and line.startswith("UC"):
                        logger.info(f"[SCRAPER] ✅ Channel ID trouvé via --print: {line}")
                        return {
                            "channel_id": line,
                            "channel": None,
                            "channel_url": channel_url,
                            "uploader": None,
                            "uploader_id": None
                        }
            
            logger.warning(f"[SCRAPER] ❌ Impossible de récupérer les infos de la chaîne: {channel_url}")
            return None
        except Exception as e:
            logger.error(f"[SCRAPER] Erreur récupération infos chaîne: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None
    
    def _parse_duration(self, duration_str: str) -> float:
        """Parse ISO 8601 duration (PT1M30S) en secondes"""
        try:
            match = re.match(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', duration_str)
            if not match:
                return 0.0
            
            hours = int(match.group(1) or 0)
            minutes = int(match.group(2) or 0)
            seconds = int(match.group(3) or 0)
            
            return hours * 3600 + minutes * 60 + seconds
        except:
            return 0.0
    
    def _is_short(self, duration: float) -> bool:
        """Détermine si une vidéo est un Short (< 60 secondes)"""
        return duration > 0 and duration < 60
    
    def _is_live(self, video_data: Dict) -> bool:
        """Détermine si une vidéo est un live"""
        # Vérifier les champs typiques des lives
        live_broadcast = video_data.get("live_status") in ["is_live", "was_live"]
        is_upcoming = video_data.get("availability") == "premium"
        return live_broadcast or is_upcoming
    
    def get_latest_videos(
        self,
        channel_url: str,
        max_videos: int = 50,
        exclude_shorts: bool = True,
        exclude_lives: bool = True
    ) -> List[VideoCandidate]:
        """
        Récupère les dernières vidéos d'une chaîne (par ordre chronologique)
        
        Note: --flat-playlist sur une chaîne YouTube récupère les vidéos
        dans l'ordre de la playlist "uploads", qui est chronologique
        (les plus récentes en premier).
        
        Args:
            channel_url: URL de la chaîne
            max_videos: Nombre max de dernières vidéos à récupérer
            exclude_shorts: Exclure les Shorts
            exclude_lives: Exclure les lives
        """
        videos = []
        
        try:
            # Étape 1: Lister les vidéos avec --flat-playlist (rapide)
            # L'ordre est chronologique : les plus récentes en premier
            logger.info(f"Listage des {max_videos} dernières vidéos de {channel_url}...")
            result = self._run_ytdlp([
                "--flat-playlist",
                "--print", "%(id)s|%(title)s|%(url)s|%(duration)s|%(view_count)s|%(upload_date)s",
                "--playlist-end", str(max_videos * 2),  # Récupérer plus pour filtrer (shorts/lives)
                channel_url
            ])
            
            if not result["success"]:
                logger.error(f"Erreur listage: {result.get('error')}")
                return []
            
            # Parser les résultats
            lines = [l.strip() for l in result["stdout"].strip().split("\n") if l.strip()]
            
            for line in lines[:max_videos * 2]:
                try:
                    parts = line.split("|")
                    if len(parts) < 3:
                        continue
                    
                    video_id = parts[0]
                    title = parts[1] if len(parts) > 1 else "Titre inconnu"
                    url = parts[2] if len(parts) > 2 else f"https://www.youtube.com/watch?v={video_id}"
                    
                    # Parser la durée (peut être "NA", un float en secondes, ou ISO 8601)
                    duration_str = parts[3] if len(parts) > 3 else "0"
                    if duration_str == "NA" or not duration_str:
                        duration = 0.0
                    else:
                        try:
                            # Essayer de parser comme float (secondes)
                            duration = float(duration_str)
                        except ValueError:
                            # Sinon, essayer ISO 8601
                            duration = self._parse_duration(duration_str)
                    
                    # Parser view_count (peut être "NA")
                    view_count_str = parts[4] if len(parts) > 4 else None
                    if view_count_str and view_count_str != "NA":
                        try:
                            view_count = int(view_count_str)
                        except ValueError:
                            view_count = None
                    else:
                        view_count = None
                    
                    # Parser upload_date (peut être "NA")
                    # Format yt-dlp: YYYYMMDD (ex: "20231225")
                    # On convertit en YYYY-MM-DD pour la base de données
                    upload_date_raw = parts[5] if len(parts) > 5 else None
                    upload_date = None
                    if upload_date_raw and upload_date_raw != "NA":
                        # Convertir YYYYMMDD en YYYY-MM-DD
                        if len(upload_date_raw) == 8 and upload_date_raw.isdigit():
                            upload_date = f"{upload_date_raw[:4]}-{upload_date_raw[4:6]}-{upload_date_raw[6:8]}"
                        else:
                            # Si déjà au format YYYY-MM-DD ou autre format, garder tel quel
                            upload_date = upload_date_raw
                    
                    # Détecter les shorts : via URL (contient /shorts/) ou durée < 60s
                    is_short = "/shorts/" in url or (duration > 0 and duration < 60)
                    
                    # Filtrer shorts si demandé
                    if exclude_shorts and is_short:
                        continue
                    
                    # Pour les lives, on doit récupérer plus d'infos
                    # On va faire un dump-json pour chaque vidéo suspecte (mais c'est lent)
                    # Pour l'instant, on skip si la durée est 0 (souvent un live)
                    if exclude_lives and duration == 0:
                        continue
                    
                    videos.append(VideoCandidate(
                        video_id=video_id,
                        title=title,
                        url=url,
                        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                        duration=duration,
                        published_at=upload_date,
                        view_count=view_count,
                        is_short=is_short,
                        is_live=False  # On ne peut pas le savoir sans dump-json complet
                    ))
                    
                    if len(videos) >= max_videos:
                        break
                    
                except Exception as e:
                    logger.warning(f"Erreur parsing ligne: {e}")
                    continue
            
            # Optionnel: Vérifier les lives avec dump-json (plus lent mais plus précis)
            if exclude_lives and videos:
                logger.info("Vérification des lives (peut être lent)...")
                filtered = []
                for video in videos:
                    if video.duration == 0:  # Suspect, vérifier
                        result = self._run_ytdlp([
                            "--dump-json",
                            video.url
                        ], timeout=30)
                        
                        if result["success"]:
                            try:
                                data = json.loads(result["stdout"])
                                if self._is_live(data):
                                    continue  # Skip ce live
                            except:
                                pass
                    
                    filtered.append(video)
                videos = filtered[:max_videos]
            
            logger.info(f"✅ {len(videos)} vidéos trouvées après filtrage")
            return videos[:max_videos]
            
        except Exception as e:
            logger.error(f"Erreur récupération vidéos: {e}")
            return []
    
    def analyze_channel(
        self,
        channel_url: str,
        max_videos: int = 50,
        exclude_shorts: bool = True,
        exclude_lives: bool = True
    ) -> Dict:
        """
        Analyse une chaîne et retourne les vidéos trouvées
        
        Returns:
            {
                "channel_id": str,
                "channel_title": str,
                "total_videos_found": int,
                "videos": List[VideoCandidate]
            }
        """
        try:
            # Récupérer les infos de la chaîne (plus fiable que get_channel_id_from_url)
            channel_info = self.get_channel_info(channel_url)
            if channel_info:
                channel_id = channel_info.get("channel_id")
                channel_title = channel_info.get("channel") or channel_info.get("uploader") or "Chaîne inconnue"
            else:
                # Fallback : essayer d'extraire l'ID depuis l'URL
                channel_id = self.get_channel_id_from_url(channel_url)
                if not channel_id:
                    return {
                        "error": "Impossible de récupérer l'ID de la chaîne",
                        "channel_id": None,
                        "channel_title": None,
                        "total_videos_found": 0,
                        "videos": []
                    }
                channel_title = "Chaîne inconnue"
            
            # Récupérer les vidéos
            videos = self.get_latest_videos(
                channel_url,
                max_videos=max_videos,
                exclude_shorts=exclude_shorts,
                exclude_lives=exclude_lives
            )
            
            # Remplir channel_id et channel_title pour chaque vidéo
            for video in videos:
                video.channel_id = channel_id
                video.channel_title = channel_title
            
            return {
                "channel_id": channel_id,
                "channel_title": channel_title,
                "total_videos_found": len(videos),
                "videos": videos
            }
            
        except Exception as e:
            logger.error(f"Erreur analyse chaîne: {e}")
            return {
                "error": str(e),
                "channel_id": None,
                "channel_title": None,
                "total_videos_found": 0,
                "videos": []
            }

