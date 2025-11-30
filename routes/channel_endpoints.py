#!/usr/bin/env python3
"""
Endpoints pour la gestion des chaînes YouTube
"""

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import List, Optional
import logging
import os
from dotenv import load_dotenv

from services.youtube_channel_service import YouTubeChannelService, ChannelAnalysis

load_dotenv()

router = APIRouter()
logger = logging.getLogger(__name__)

class ChannelRequest(BaseModel):
    """Requête pour analyser une chaîne"""
    channel_url: str
    max_videos: int = 50
    auto_add: bool = False  # Si True, ajoute automatiquement les nouvelles vidéos
    exclude_shorts: bool = True  # Exclure les Shorts YouTube
    exclude_lives: bool = True   # Exclure les Lives et replays

class ChannelAnalysisResponse(BaseModel):
    """Réponse d'analyse de chaîne"""
    channel_id: str
    channel_title: str
    total_videos_found: int
    new_videos_count: int
    existing_videos_count: int
    new_videos: List[dict]
    existing_videos: List[str]
    errors: List[str]

class AddVideosRequest(BaseModel):
    """Requête pour ajouter des vidéos"""
    video_ids: List[str]

@router.post("/channels/analyze")
async def analyze_channel(request: ChannelRequest) -> ChannelAnalysisResponse:
    """
    Analyse une chaîne YouTube et compare avec la base de données
    """
    try:
        api_key = os.getenv('YOUTUBE_API_KEY')
        if not api_key:
            raise HTTPException(status_code=500, detail="YOUTUBE_API_KEY non configurée")
        
        service = YouTubeChannelService(api_key)
        analysis = service.analyze_channel(
            request.channel_url, 
            request.max_videos,
            exclude_shorts=request.exclude_shorts,
            exclude_lives=request.exclude_lives
        )
        
        # Convertir les vidéos en dictionnaires pour la réponse
        new_videos_data = []
        for video in analysis.new_videos:
            new_videos_data.append({
                'video_id': video.video_id,
                'title': video.title,
                'url': video.url,
                'thumbnail_url': video.thumbnail_url,
                'published_at': video.published_at,
                'duration': video.duration,
                'view_count': video.view_count
            })
        
        response = ChannelAnalysisResponse(
            channel_id=analysis.channel_id,
            channel_title=analysis.channel_title,
            total_videos_found=analysis.total_videos_found,
            new_videos_count=len(analysis.new_videos),
            existing_videos_count=len(analysis.existing_videos),
            new_videos=new_videos_data,
            existing_videos=analysis.existing_videos,
            errors=analysis.errors
        )
        
        # Si auto_add est activé, ajouter les vidéos automatiquement
        if request.auto_add and analysis.new_videos:
            logger.info(f"Ajout automatique de {len(analysis.new_videos)} vidéos")
            add_results = service.add_videos_to_database(analysis.new_videos)
            response.errors.extend([f"Erreur ajout {v['title']}: {v['error']}" for v in add_results['errors']])
        
        return response
        
    except Exception as e:
        logger.error(f"Erreur lors de l'analyse de la chaîne: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/channels/add-videos")
async def add_videos_from_analysis(request: AddVideosRequest, background_tasks: BackgroundTasks):
    """
    Ajoute des vidéos spécifiques à la base de données
    """
    try:
        api_key = os.getenv('YOUTUBE_API_KEY')
        if not api_key:
            raise HTTPException(status_code=500, detail="YOUTUBE_API_KEY non configurée")
        
        service = YouTubeChannelService(api_key)
        
        # Récupérer les détails des vidéos à ajouter
        video_details = service._get_video_details(request.video_ids)
        
        videos_to_add = []
        for detail in video_details:
            from services.youtube_channel_service import YouTubeVideo
            
            video = YouTubeVideo(
                video_id=detail['id'],
                title=detail['snippet']['title'],
                url=f"https://www.youtube.com/watch?v={detail['id']}",
                thumbnail_url=detail['snippet']['thumbnails']['high']['url'],
                published_at=detail['snippet']['publishedAt'],
                duration=detail['contentDetails']['duration'],
                view_count=int(detail['statistics'].get('viewCount', 0)),
                channel_title=detail['snippet']['channelTitle'],
                channel_id=detail['snippet']['channelId']
            )
            videos_to_add.append(video)
        
        # Ajouter les vidéos en arrière-plan
        def add_videos_task():
            return service.add_videos_to_database(videos_to_add)
        
        background_tasks.add_task(add_videos_task)
        
        return {
            "message": f"Tâche d'ajout lancée pour {len(videos_to_add)} vidéos",
            "video_count": len(videos_to_add)
        }
        
    except Exception as e:
        logger.error(f"Erreur lors de l'ajout des vidéos: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/channels/info/{channel_id}")
async def get_channel_info(channel_id: str):
    """
    Récupère les informations d'une chaîne
    """
    try:
        api_key = os.getenv('YOUTUBE_API_KEY')
        if not api_key:
            raise HTTPException(status_code=500, detail="YOUTUBE_API_KEY non configurée")
        
        service = YouTubeChannelService(api_key)
        channel_info = service.get_channel_info(channel_id)
        
        if not channel_info:
            raise HTTPException(status_code=404, detail="Chaîne non trouvée")
        
        return {
            "channel_id": channel_id,
            "title": channel_info['snippet']['title'],
            "description": channel_info['snippet']['description'],
            "subscriber_count": channel_info['statistics'].get('subscriberCount', 0),
            "video_count": channel_info['statistics'].get('videoCount', 0),
            "view_count": channel_info['statistics'].get('viewCount', 0),
            "thumbnail_url": channel_info['snippet']['thumbnails']['high']['url']
        }
        
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des infos de chaîne: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/channels/latest/{channel_id}")
async def get_latest_videos(channel_id: str, max_results: int = 10):
    """
    Récupère les dernières vidéos d'une chaîne
    """
    try:
        api_key = os.getenv('YOUTUBE_API_KEY')
        if not api_key:
            raise HTTPException(status_code=500, detail="YOUTUBE_API_KEY non configurée")
        
        service = YouTubeChannelService(api_key)
        videos = service.get_latest_videos(channel_id, max_results)
        
        videos_data = []
        for video in videos:
            videos_data.append({
                'video_id': video.video_id,
                'title': video.title,
                'url': video.url,
                'thumbnail_url': video.thumbnail_url,
                'published_at': video.published_at,
                'duration': video.duration,
                'view_count': video.view_count
            })
        
        return {
            "channel_id": channel_id,
            "videos": videos_data,
            "count": len(videos_data)
        }
        
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des vidéos: {e}")
        raise HTTPException(status_code=500, detail=str(e))
