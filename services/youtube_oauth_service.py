"""
Service YouTube avec authentification OAuth
"""

import os
import json
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from typing import List, Optional, Dict
import logging

logger = logging.getLogger(__name__)

class YouTubeOAuthService:
    """Service YouTube avec authentification OAuth"""
    
    def __init__(self, oauth_config: Dict):
        self.oauth_config = oauth_config
        self.scopes = ['https://www.googleapis.com/auth/youtube.readonly']
        self.credentials = None
        self.youtube_service = None
    
    def authenticate(self):
        """Authentification OAuth"""
        try:
            creds = None
            token_file = 'youtube_token.json'
            
            # Charger les tokens existants
            if os.path.exists(token_file):
                creds = Credentials.from_authorized_user_file(token_file, self.scopes)
            
            # Si pas de tokens valides, faire le flow OAuth
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    logger.info("Rafraîchissement du token OAuth...")
                    creds.refresh(Request())
                else:
                    logger.info("Démarrage du flow OAuth...")
                    flow = InstalledAppFlow.from_client_config(self.oauth_config, self.scopes)
                    creds = flow.run_local_server(port=0)
                
                # Sauvegarder les tokens
                with open(token_file, 'w') as token:
                    token.write(creds.to_json())
            
            self.credentials = creds
            self.youtube_service = build('youtube', 'v3', credentials=creds)
            logger.info("Authentification OAuth réussie!")
            return True
            
        except Exception as e:
            logger.error(f"Erreur d'authentification OAuth: {e}")
            return False
    
    def get_channel_id_from_handle(self, handle: str) -> Optional[str]:
        """Récupère l'ID de chaîne depuis un handle @"""
        try:
            if not self.youtube_service:
                if not self.authenticate():
                    return None
            
            request = self.youtube_service.channels().list(
                part='id',
                forHandle=handle
            )
            response = request.execute()
            
            if response['items']:
                return response['items'][0]['id']
            return None
            
        except Exception as e:
            logger.error(f"Erreur récupération ID chaîne: {e}")
            return None
    
    def get_channel_info(self, channel_id: str) -> Optional[Dict]:
        """Récupère les informations d'une chaîne"""
        try:
            if not self.youtube_service:
                if not self.authenticate():
                    return None
            
            request = self.youtube_service.channels().list(
                part='snippet,statistics',
                id=channel_id
            )
            response = request.execute()
            
            if response['items']:
                return response['items'][0]
            return None
            
        except Exception as e:
            logger.error(f"Erreur récupération infos chaîne: {e}")
            return None
    
    def get_latest_videos(self, channel_id: str, max_results: int = 50, exclude_shorts: bool = True, exclude_lives: bool = True) -> List[Dict]:
        """Récupère les dernières vidéos d'une chaîne"""
        try:
            if not self.youtube_service:
                if not self.authenticate():
                    return []
            
            # Récupérer les vidéos
            search_request = self.youtube_service.search().list(
                part='snippet',
                channelId=channel_id,
                order='date',
                type='video',
                maxResults=min(max_results * 2, 50)  # Récupérer plus pour filtrer
            )
            search_response = search_request.execute()
            
            if not search_response['items']:
                return []
            
            # Récupérer les détails des vidéos
            video_ids = [item['id']['videoId'] for item in search_response['items']]
            
            videos_request = self.youtube_service.videos().list(
                part='snippet,contentDetails,statistics',
                id=','.join(video_ids)
            )
            videos_response = videos_request.execute()
            
            # Filtrer les vidéos
            filtered_videos = []
            for video in videos_response['items']:
                duration = video['contentDetails']['duration']
                is_short = self._is_short_video(duration)
                is_live = self._is_live_video(video)
                
                if exclude_shorts and is_short:
                    continue
                if exclude_lives and is_live:
                    continue
                
                filtered_videos.append({
                    'video_id': video['id'],
                    'title': video['snippet']['title'],
                    'url': f"https://www.youtube.com/watch?v={video['id']}",
                    'thumbnail_url': video['snippet']['thumbnails']['high']['url'],
                    'published_at': video['snippet']['publishedAt'],
                    'duration': duration,
                    'view_count': int(video['statistics'].get('viewCount', 0)),
                    'channel_title': video['snippet']['channelTitle'],
                    'channel_id': channel_id
                })
                
                if len(filtered_videos) >= max_results:
                    break
            
            return filtered_videos
            
        except Exception as e:
            logger.error(f"Erreur récupération vidéos: {e}")
            return []
    
    def _is_short_video(self, duration: str) -> bool:
        """Détermine si une vidéo est un Short (durée < 60 secondes)"""
        try:
            import re
            match = re.match(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', duration)
            if not match:
                return False
            
            hours = int(match.group(1) or 0)
            minutes = int(match.group(2) or 0)
            seconds = int(match.group(3) or 0)
            
            total_seconds = hours * 3600 + minutes * 60 + seconds
            return total_seconds < 60
        except:
            return False
    
    def _is_live_video(self, video: dict) -> bool:
        """Détermine si une vidéo est un live"""
        try:
            live_broadcast_content = video.get('snippet', {}).get('liveBroadcastContent', 'none')
            return live_broadcast_content in ['live', 'upcoming']
        except:
            return False
