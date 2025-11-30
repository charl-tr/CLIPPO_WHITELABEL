"""
Endpoints YouTube avec API Key (plus simple que OAuth)
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
from services.youtube_channel_service import YouTubeChannelService
import logging
import os

logger = logging.getLogger(__name__)

router = APIRouter()

class ChannelAnalyzeRequest(BaseModel):
    """Requête pour analyser une chaîne avec OAuth"""
    channel_handle: str  # @ArnaudLabossiere
    max_videos: int = 10
    exclude_shorts: bool = True
    exclude_lives: bool = True

class ChannelAnalysisResponse(BaseModel):
    """Réponse d'analyse de chaîne"""
    channel_id: str
    channel_title: str
    total_videos_found: int
    filtered_videos_count: int
    videos: List[dict]
    success: bool
    message: str

@router.post("/analyze-oauth", response_model=ChannelAnalysisResponse)
async def analyze_channel_oauth(request: ChannelAnalyzeRequest):
    """
    Analyse une chaîne YouTube avec API Key (plus simple et instantané)
    """
    try:
        # Récupérer l'API key
        api_key = os.getenv('YOUTUBE_API_KEY')
        if not api_key:
            raise HTTPException(status_code=500, detail="YOUTUBE_API_KEY non configurée")
        
        # Créer le service avec API key
        service = YouTubeChannelService(api_key)
        
        # Construire l'URL de la chaîne depuis le handle
        if request.channel_handle.startswith('@'):
            channel_url = f"https://www.youtube.com/{request.channel_handle}"
        elif request.channel_handle.startswith('http'):
            channel_url = request.channel_handle
        else:
            channel_url = f"https://www.youtube.com/@{request.channel_handle}"
        
        # Analyser la chaîne
        analysis = service.analyze_channel(
            channel_url=channel_url,
            max_videos=request.max_videos,
            exclude_shorts=request.exclude_shorts,
            exclude_lives=request.exclude_lives
        )
        
        if analysis.errors:
            raise HTTPException(status_code=500, detail=f"Erreurs: {', '.join(analysis.errors)}")
        
        # Convertir les vidéos en format dict
        videos_dict = []
        for video in analysis.new_videos:
            videos_dict.append({
                'video_id': video.video_id,
                'title': video.title,
                'url': video.url,
                'thumbnail_url': video.thumbnail_url,
                'published_at': video.published_at,
                'duration': video.duration,
                'view_count': video.view_count,
                'channel_title': video.channel_title,
                'channel_id': video.channel_id
            })
        
        return ChannelAnalysisResponse(
            channel_id=analysis.channel_id,
            channel_title=analysis.channel_title,
            total_videos_found=analysis.total_videos_found,
            filtered_videos_count=len(videos_dict),
            videos=videos_dict,
            success=True,
            message=f"Analyse réussie pour {analysis.channel_title}"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur analyse chaîne: {e}")
        raise HTTPException(status_code=500, detail=f"Erreur interne: {str(e)}")

@router.get("/channel-info-oauth/{channel_handle}")
async def get_channel_info_oauth(channel_handle: str):
    """
    Récupère les informations d'une chaîne avec API Key
    """
    try:
        api_key = os.getenv('YOUTUBE_API_KEY')
        if not api_key:
            raise HTTPException(status_code=500, detail="YOUTUBE_API_KEY non configurée")
        
        service = YouTubeChannelService(api_key)
        
        # Construire l'URL de la chaîne
        if channel_handle.startswith('@'):
            channel_url = f"https://www.youtube.com/{channel_handle}"
        elif channel_handle.startswith('http'):
            channel_url = channel_handle
        else:
            channel_url = f"https://www.youtube.com/@{channel_handle}"
        
        channel_id = service.get_channel_id_from_url(channel_url)
        if not channel_id:
            raise HTTPException(status_code=404, detail=f"Chaîne {channel_handle} non trouvée")
        
        channel_info = service.get_channel_info(channel_id)
        if not channel_info:
            raise HTTPException(status_code=500, detail="Impossible de récupérer les infos de la chaîne")
        
        return {
            "channel_id": channel_id,
            "title": channel_info['snippet']['title'],
            "description": channel_info['snippet']['description'],
            "subscriber_count": channel_info['statistics'].get('subscriberCount', 0),
            "video_count": channel_info['statistics'].get('videoCount', 0),
            "view_count": channel_info['statistics'].get('viewCount', 0),
            "thumbnail_url": channel_info['snippet']['thumbnails']['high']['url']
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur infos chaîne: {e}")
        raise HTTPException(status_code=500, detail=f"Erreur interne: {str(e)}")

@router.get("/latest-videos-oauth/{channel_handle}")
async def get_latest_videos_oauth(
    channel_handle: str, 
    max_results: int = 10,
    exclude_shorts: bool = True,
    exclude_lives: bool = True
):
    """
    Récupère les dernières vidéos d'une chaîne avec API Key
    """
    try:
        api_key = os.getenv('YOUTUBE_API_KEY')
        if not api_key:
            raise HTTPException(status_code=500, detail="YOUTUBE_API_KEY non configurée")
        
        service = YouTubeChannelService(api_key)
        
        # Construire l'URL de la chaîne
        if channel_handle.startswith('@'):
            channel_url = f"https://www.youtube.com/{channel_handle}"
        elif channel_handle.startswith('http'):
            channel_url = channel_handle
        else:
            channel_url = f"https://www.youtube.com/@{channel_handle}"
        
        channel_id = service.get_channel_id_from_url(channel_url)
        if not channel_id:
            raise HTTPException(status_code=404, detail=f"Chaîne {channel_handle} non trouvée")
        
        videos = service.get_latest_videos(
            channel_id=channel_id,
            max_results=max_results,
            exclude_shorts=exclude_shorts,
            exclude_lives=exclude_lives
        )
        
        # Convertir en format dict
        videos_dict = []
        for video in videos:
            videos_dict.append({
                'video_id': video.video_id,
                'title': video.title,
                'url': video.url,
                'thumbnail_url': video.thumbnail_url,
                'published_at': video.published_at,
                'duration': video.duration,
                'view_count': video.view_count,
                'channel_title': video.channel_title,
                'channel_id': video.channel_id
            })
        
        return {
            "channel_handle": channel_handle,
            "channel_id": channel_id,
            "videos_count": len(videos_dict),
            "videos": videos_dict
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur vidéos: {e}")
        raise HTTPException(status_code=500, detail=f"Erreur interne: {str(e)}")
