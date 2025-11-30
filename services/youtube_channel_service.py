#!/usr/bin/env python3
"""
Service de gestion des chaînes YouTube
- Récupère les dernières vidéos d'une chaîne
- Compare avec la base de données existante
- Ajoute automatiquement les nouvelles vidéos
"""

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

import requests
import json
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime
import logging

from shared.db import supabase
from services.video_service import process_video_request

# Import yt-dlp pour fallback (optionnel)
try:
    import yt_dlp
    YT_DLP_AVAILABLE = True
except ImportError:
    YT_DLP_AVAILABLE = False

logger = logging.getLogger(__name__)

@dataclass
class YouTubeVideo:
    """Représente une vidéo YouTube"""
    video_id: str
    title: str
    url: str
    thumbnail_url: str
    published_at: str
    duration: str
    view_count: int
    channel_title: str
    channel_id: str

@dataclass
class ChannelAnalysis:
    """Résultat de l'analyse d'une chaîne"""
    channel_id: str
    channel_title: str
    total_videos_found: int
    new_videos: List[YouTubeVideo]
    existing_videos: List[str]  # video_ids
    videos_to_add: List[YouTubeVideo]
    errors: List[str]

class YouTubeChannelService:
    """Service pour gérer les chaînes YouTube"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://www.googleapis.com/youtube/v3"
    
    def get_channel_id_from_url(self, channel_url: str) -> Optional[str]:
        """Extrait l'ID de chaîne depuis une URL YouTube"""
        try:
            if "youtube.com/channel/" in channel_url:
                return channel_url.split("youtube.com/channel/")[1].split("?")[0]
            elif "youtube.com/c/" in channel_url:
                # Pour les chaînes avec nom personnalisé, on doit faire une requête
                channel_name = channel_url.split("youtube.com/c/")[1].split("?")[0]
                return self._get_channel_id_by_name(channel_name)
            elif "youtube.com/@" in channel_url:
                # Pour les nouveaux handles @
                handle = channel_url.split("youtube.com/@")[1].split("?")[0]
                return self._get_channel_id_by_handle(handle)
            else:
                logger.error(f"Format d'URL non reconnu: {channel_url}")
                return None
        except Exception as e:
            logger.error(f"Erreur lors de l'extraction de l'ID de chaîne: {e}")
            return None
    
    def _get_channel_id_by_name(self, channel_name: str) -> Optional[str]:
        """Récupère l'ID de chaîne par nom"""
        try:
            url = f"{self.base_url}/channels"
            params = {
                'part': 'id',
                'forUsername': channel_name,
                'key': self.api_key
            }
            response = requests.get(url, params=params)
            data = response.json()
            
            if 'items' in data and data['items']:
                return data['items'][0]['id']
            return None
        except Exception as e:
            logger.error(f"Erreur lors de la récupération de l'ID par nom: {e}")
            return None
    
    def _get_channel_id_by_handle(self, handle: str) -> Optional[str]:
        """Récupère l'ID de chaîne par handle @"""
        try:
            # Nettoyer le handle (enlever le @ si présent)
            clean_handle = handle.lstrip('@')
            channel_url = f"https://www.youtube.com/@{clean_handle}"
            
            # PRIORITÉ 1: Utiliser yt-dlp (plus fiable pour les handles @username)
            if YT_DLP_AVAILABLE:
                try:
                    logger.info(f"[CHANNEL] Tentative extraction channel_id avec yt-dlp pour: {channel_url}")
                    ydl_opts = {
                        'quiet': True,
                        'no_warnings': True,
                        'extract_flat': True,
                    }
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        info = ydl.extract_info(channel_url, download=False)
                        if info:
                            channel_id = info.get('channel_id') or info.get('channel')
                            if channel_id:
                                logger.info(f"[CHANNEL] ✅ Channel ID trouvé via yt-dlp: {channel_id}")
                                return channel_id
                except Exception as yt_error:
                    logger.warning(f"[CHANNEL] yt-dlp failed: {yt_error}")
            
            # PRIORITÉ 2: Utiliser l'endpoint search avec le handle
            try:
                logger.info(f"[CHANNEL] Tentative extraction channel_id avec API Search pour: @{clean_handle}")
                url = f"{self.base_url}/search"
                params = {
                    'part': 'snippet',
                    'q': f"@{clean_handle}",
                    'type': 'channel',
                    'maxResults': 1,
                    'key': self.api_key
                }
                response = requests.get(url, params=params)
                data = response.json()
                
                if 'items' in data and data['items']:
                    channel_id = data['items'][0]['snippet']['channelId']
                    logger.info(f"[CHANNEL] ✅ Channel ID trouvé via API Search: {channel_id}")
                    return channel_id
            except Exception as search_error:
                logger.warning(f"[CHANNEL] API Search failed: {search_error}")
            
            # PRIORITÉ 3: Essayer avec l'endpoint channels et forHandle
            try:
                logger.info(f"[CHANNEL] Tentative extraction channel_id avec forHandle pour: {clean_handle}")
                url = f"{self.base_url}/channels"
                params = {
                    'part': 'id',
                    'forHandle': clean_handle,  # Sans le @
                    'key': self.api_key
                }
                response = requests.get(url, params=params)
                data = response.json()
                
                if 'items' in data and data['items']:
                    channel_id = data['items'][0]['id']
                    logger.info(f"[CHANNEL] ✅ Channel ID trouvé via forHandle: {channel_id}")
                    return channel_id
            except Exception as handle_error:
                logger.warning(f"[CHANNEL] forHandle failed: {handle_error}")
            
            logger.error(f"[CHANNEL] ❌ Toutes les méthodes ont échoué pour: {channel_url}")
            return None
        except Exception as e:
            logger.error(f"[CHANNEL] Erreur lors de la récupération de l'ID par handle: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None
    
    def get_channel_info(self, channel_id: str) -> Optional[Dict]:
        """Récupère les informations d'une chaîne"""
        try:
            url = f"{self.base_url}/channels"
            params = {
                'part': 'snippet,statistics,contentDetails',
                'id': channel_id,
                'key': self.api_key
            }
            response = requests.get(url, params=params)
            data = response.json()
            
            if 'items' in data and data['items']:
                return data['items'][0]
            return None
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des infos de chaîne: {e}")
            return None
    
    def get_latest_videos(self, channel_id: str, max_results: int = 50, exclude_shorts: bool = True, exclude_lives: bool = True) -> List[YouTubeVideo]:
        """Récupère les dernières vidéos d'une chaîne"""
        try:
            # Récupérer l'ID de la playlist "uploads" de la chaîne
            channel_info = self.get_channel_info(channel_id)
            if not channel_info:
                return []
            
            uploads_playlist_id = channel_info['contentDetails']['relatedPlaylists']['uploads']
            
            # Récupérer les vidéos de la playlist
            url = f"{self.base_url}/playlistItems"
            params = {
                'part': 'snippet,contentDetails',
                'playlistId': uploads_playlist_id,
                'maxResults': max_results,
                'key': self.api_key
            }
            
            all_videos = []
            next_page_token = None
            
            while len(all_videos) < max_results:
                if next_page_token:
                    params['pageToken'] = next_page_token
                
                response = requests.get(url, params=params)
                data = response.json()
                
                if 'items' not in data:
                    break
                
                # Récupérer les détails des vidéos
                video_ids = [item['contentDetails']['videoId'] for item in data['items']]
                video_details = self._get_video_details(video_ids)
                
                for item in data['items']:
                    video_id = item['contentDetails']['videoId']
                    snippet = item['snippet']
                    
                    # Trouver les détails de la vidéo
                    video_detail = next((v for v in video_details if v['id'] == video_id), None)
                    if not video_detail:
                        continue
                    
                    # Filtrer les Shorts et Lives si demandé
                    duration = video_detail['contentDetails']['duration']
                    is_short = self._is_short_video(duration)
                    is_live = self._is_live_video(video_detail)
                    
                    if exclude_shorts and is_short:
                        continue
                    if exclude_lives and is_live:
                        continue
                    
                    video = YouTubeVideo(
                        video_id=video_id,
                        title=snippet['title'],
                        url=f"https://www.youtube.com/watch?v={video_id}",
                        thumbnail_url=snippet['thumbnails']['high']['url'],
                        published_at=snippet['publishedAt'],
                        duration=duration,
                        view_count=int(video_detail['statistics'].get('viewCount', 0)),
                        channel_title=snippet['channelTitle'],
                        channel_id=channel_id
                    )
                    all_videos.append(video)
                
                if 'nextPageToken' not in data:
                    break
                next_page_token = data['nextPageToken']
            
            return all_videos[:max_results]
            
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des vidéos: {e}")
            return []
    
    def _get_video_details(self, video_ids: List[str]) -> List[Dict]:
        """Récupère les détails de plusieurs vidéos"""
        try:
            url = f"{self.base_url}/videos"
            params = {
                'part': 'contentDetails,statistics',
                'id': ','.join(video_ids),
                'key': self.api_key
            }
            response = requests.get(url, params=params)
            data = response.json()
            
            return data.get('items', [])
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des détails: {e}")
            return []
    
    def _is_short_video(self, duration: str) -> bool:
        """Détermine si une vidéo est un Short (durée < 60 secondes)"""
        try:
            # Parse ISO 8601 duration (PT1M30S = 1 minute 30 secondes)
            import re
            match = re.match(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', duration)
            if not match:
                return False
            
            hours = int(match.group(1) or 0)
            minutes = int(match.group(2) or 0)
            seconds = int(match.group(3) or 0)
            
            total_seconds = hours * 3600 + minutes * 60 + seconds
            return total_seconds < 60  # Shorts sont < 60 secondes
        except:
            return False
    
    def _is_live_video(self, video_detail: dict) -> bool:
        """Détermine si une vidéo est un live ou un replay de live"""
        try:
            # Vérifier si c'est un live ou un replay
            live_broadcast_content = video_detail.get('snippet', {}).get('liveBroadcastContent', 'none')
            return live_broadcast_content in ['live', 'upcoming']
        except:
            return False
    
    def get_existing_videos(self) -> List[str]:
        """Récupère la liste des IDs de vidéos existantes dans la base"""
        try:
            from shared.db import VIDEOS_TABLE_NAME
            response = supabase.table(VIDEOS_TABLE_NAME).select("id").execute()
            return [video['id'] for video in response.data] if response.data else []
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des vidéos existantes: {e}")
            return []
    
    def analyze_channel(self, channel_url: str, max_videos: int = 50, exclude_shorts: bool = True, exclude_lives: bool = True) -> ChannelAnalysis:
        """Analyse une chaîne et compare avec la base de données"""
        errors = []
        
        # 1. Récupérer l'ID de la chaîne
        channel_id = self.get_channel_id_from_url(channel_url)
        if not channel_id:
            errors.append(f"Impossible de récupérer l'ID de la chaîne depuis: {channel_url}")
            return ChannelAnalysis(
                channel_id="",
                channel_title="",
                total_videos_found=0,
                new_videos=[],
                existing_videos=[],
                videos_to_add=[],
                errors=errors
            )
        
        # 2. Récupérer les infos de la chaîne
        channel_info = self.get_channel_info(channel_id)
        channel_title = channel_info['snippet']['title'] if channel_info else "Chaîne inconnue"
        
        # 3. Récupérer les dernières vidéos
        latest_videos = self.get_latest_videos(channel_id, max_videos, exclude_shorts, exclude_lives)
        if not latest_videos:
            errors.append("Aucune vidéo trouvée sur cette chaîne")
        
        # 4. Récupérer les vidéos existantes
        existing_video_ids = self.get_existing_videos()
        
        # 5. Comparer et identifier les nouvelles vidéos
        new_videos = []
        existing_videos = []
        
        for video in latest_videos:
            if video.video_id in existing_video_ids:
                existing_videos.append(video.video_id)
            else:
                new_videos.append(video)
        
        return ChannelAnalysis(
            channel_id=channel_id,
            channel_title=channel_title,
            total_videos_found=len(latest_videos),
            new_videos=new_videos,
            existing_videos=existing_videos,
            videos_to_add=new_videos,  # Pour l'instant, on ajoute toutes les nouvelles
            errors=errors
        )
    
    def add_videos_to_database(self, videos: List[YouTubeVideo]) -> Dict[str, any]:
        """Ajoute des vidéos à la base de données"""
        results = {
            'success': [],
            'errors': [],
            'total_processed': len(videos)
        }
        
        for video in videos:
            try:
                # Utiliser le service existant pour ajouter la vidéo
                result = process_video_request(video.url)
                
                if result.get('success'):
                    results['success'].append({
                        'video_id': video.video_id,
                        'title': video.title,
                        'url': video.url
                    })
                    logger.info(f"✅ Vidéo ajoutée: {video.title}")
                else:
                    results['errors'].append({
                        'video_id': video.video_id,
                        'title': video.title,
                        'error': result.get('error', 'Erreur inconnue')
                    })
                    logger.error(f"❌ Erreur pour {video.title}: {result.get('error')}")
                    
            except Exception as e:
                error_msg = f"Exception lors de l'ajout de {video.title}: {str(e)}"
                results['errors'].append({
                    'video_id': video.video_id,
                    'title': video.title,
                    'error': error_msg
                })
                logger.error(error_msg)
        
        return results

def main():
    """Fonction de test"""
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    api_key = os.getenv('YOUTUBE_API_KEY')
    
    if not api_key:
        print("❌ YOUTUBE_API_KEY non trouvée dans .env")
        return
    
    service = YouTubeChannelService(api_key)
    
    # Test avec une chaîne
    channel_url = "https://www.youtube.com/@ArnaudLabossiere"
    print(f"🔍 Analyse de la chaîne: {channel_url}")
    
    analysis = service.analyze_channel(channel_url, max_videos=10)
    
    print(f"\n📊 Résultats:")
    print(f"  Chaîne: {analysis.channel_title}")
    print(f"  Vidéos trouvées: {analysis.total_videos_found}")
    print(f"  Nouvelles vidéos: {len(analysis.new_videos)}")
    print(f"  Vidéos existantes: {len(analysis.existing_videos)}")
    
    if analysis.errors:
        print(f"\n❌ Erreurs:")
        for error in analysis.errors:
            print(f"  - {error}")
    
    if analysis.new_videos:
        print(f"\n🆕 Nouvelles vidéos à ajouter:")
        for video in analysis.new_videos[:5]:  # Afficher les 5 premières
            print(f"  - {video.title} ({video.video_id})")
        
        if len(analysis.new_videos) > 5:
            print(f"  ... et {len(analysis.new_videos) - 5} autres")

if __name__ == "__main__":
    main()
