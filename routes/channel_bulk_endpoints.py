"""
Endpoints pour l'ajout en masse de vidéos de chaînes (preview + import)
Utilise yt-dlp avec cookies pour éviter les bans
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Optional
import logging
import os
from pathlib import Path

from services.yt_channel_scraper import YTChannelScraper, VideoCandidate as ScraperVideoCandidate
from services.video_service import process_video_request
from shared.db import supabase, VIDEOS_TABLE_NAME

logger = logging.getLogger(__name__)

router = APIRouter()


class ChannelBulkPreviewRequest(BaseModel):
    channel_url: str  # Peut être un handle @, une URL /channel/, /c/, etc.
    max_videos: int = 30
    exclude_shorts: bool = True
    exclude_lives: bool = True


class VideoCandidate(BaseModel):
    video_id: str
    title: str
    url: str
    thumbnail_url: Optional[str] = None
    duration: Optional[float] = None  # en secondes
    view_count: Optional[int] = None
    published_at: Optional[str] = None
    channel_title: Optional[str] = None
    channel_id: Optional[str] = None
    is_short: Optional[bool] = False
    is_live: Optional[bool] = False


class ChannelBulkPreviewResponse(BaseModel):
    channel_id: str
    channel_title: str
    summary: str
    total_candidates: int
    new_videos_count: int
    existing_videos_count: int
    new_videos: List[VideoCandidate]
    already_in_db: List[VideoCandidate]


class ChannelBulkImportRequest(BaseModel):
    videos: List[VideoCandidate]
    diar_needed: bool = False


class VideoImportResult(BaseModel):
    video_id: str
    title: str
    status: str
    reason: Optional[str] = None


class ChannelBulkImportResponse(BaseModel):
    added: List[VideoImportResult]
    skipped: List[VideoImportResult]
    summary: str


def _get_scraper() -> YTChannelScraper:
    """Crée un scraper yt-dlp avec cookies si disponible"""
    project_root = Path(__file__).resolve().parent.parent
    cookies_path = project_root / "cookies.txt"
    
    # Délai prudent entre requêtes (2 secondes par défaut)
    delay = float(os.getenv("YTDLP_DELAY", "2.0"))
    
    return YTChannelScraper(
        cookies_path=str(cookies_path) if cookies_path.exists() else None,
        delay_between_requests=delay
    )


def _serialize_video(video: ScraperVideoCandidate) -> Dict:
    """Convertit un VideoCandidate du scraper en dict pour l'API"""
    return {
        "video_id": video.video_id,
        "title": video.title,
        "url": video.url,
        "thumbnail_url": video.thumbnail_url,
        "duration": video.duration,
        "view_count": video.view_count,
        "published_at": video.published_at,
        "channel_title": video.channel_title,
        "channel_id": video.channel_id,
        "is_short": video.is_short,
        "is_live": video.is_live,
    }


def _fetch_existing_ids(video_ids: List[str]) -> Dict[str, Dict]:
    if not video_ids:
        return {}
    response = (
        supabase.table(VIDEOS_TABLE_NAME)
        .select("id,title,url,thumbnail_url,upload_date,channel_id")
        .in_("id", video_ids)
        .execute()
    )
    if not response.data:
        return {}
    return {row["id"]: row for row in response.data}


@router.post("/preview", response_model=ChannelBulkPreviewResponse)
async def preview_channel_bulk(request: ChannelBulkPreviewRequest):
    """
    Analyse une chaîne avec yt-dlp, filtre les Shorts / Lives si demandé
    et retourne un aperçu des vidéos qui pourraient être ajoutées dans la pipeline.
    """
    scraper = _get_scraper()
    
    try:
        analysis = scraper.analyze_channel(
            channel_url=request.channel_url,
            max_videos=request.max_videos,
            exclude_shorts=request.exclude_shorts,
            exclude_lives=request.exclude_lives,
        )
        
        if analysis.get("error"):
            raise HTTPException(
                status_code=400,
                detail=analysis["error"],
            )
        
        if not analysis.get("channel_id"):
            raise HTTPException(
                status_code=400,
                detail="Impossible de récupérer l'ID de la chaîne",
            )
        
        # Récupérer les IDs existants
        video_ids = [v.video_id for v in analysis["videos"]]
        existing_meta = _fetch_existing_ids(video_ids)
        existing_ids = set(existing_meta.keys())
        
        # Séparer nouvelles vs existantes
        new_videos: List[VideoCandidate] = []
        existing_videos: List[VideoCandidate] = []
        
        for video in analysis["videos"]:
            # video est un ScraperVideoCandidate (dataclass)
            if video.video_id in existing_ids:
                meta = existing_meta.get(video.video_id)
                existing_videos.append(
                    VideoCandidate(
                        video_id=video.video_id,
                        title=meta.get("title") or "Vidéo déjà importée",
                        url=meta.get("url") or video.url,
                        thumbnail_url=meta.get("thumbnail_url") or video.thumbnail_url,
                        published_at=meta.get("upload_date") or video.published_at,
                        channel_id=meta.get("channel_id") or video.channel_id,
                    )
                )
            else:
                # Convertir le dataclass en dict puis en VideoCandidate
                video_dict = _serialize_video(video)
                new_videos.append(VideoCandidate(**video_dict))
        
        summary = (
            f"{len(new_videos)} vidéo(s) prête(s) à être ajoutée(s) sur "
            f"{analysis['total_videos_found']} analysées."
        )
        
        return ChannelBulkPreviewResponse(
            channel_id=analysis["channel_id"],
            channel_title=analysis["channel_title"],
            summary=summary,
            total_candidates=analysis["total_videos_found"],
            new_videos_count=len(new_videos),
            existing_videos_count=len(existing_videos),
            new_videos=new_videos,
            already_in_db=existing_videos,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur preview chaîne: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Erreur lors de l'analyse de la chaîne: {str(e)}",
        )


@router.post("/import", response_model=ChannelBulkImportResponse)
async def import_channel_videos(request: ChannelBulkImportRequest):
    """
    Ajoute les vidéos transmises (issues d'un preview) dans la pipeline.
    """
    if not request.videos:
        raise HTTPException(status_code=400, detail="Aucune vidéo à importer.")

    logger.info(f"[BULK IMPORT] Début import de {len(request.videos)} vidéo(s)")
    
    video_ids = [video.video_id for video in request.videos]
    already_present = set(_fetch_existing_ids(video_ids).keys())
    
    logger.info(f"[BULK IMPORT] {len(already_present)} vidéo(s) déjà présente(s) dans la base")

    added: List[VideoImportResult] = []
    skipped: List[VideoImportResult] = []

    for video in request.videos:
        if video.video_id in already_present:
            logger.debug(f"[BULK IMPORT] Vidéo {video.video_id} ({video.title}) déjà présente, ignorée")
            skipped.append(
                VideoImportResult(
                    video_id=video.video_id,
                    title=video.title,
                    status="ignored",
                    reason="Déjà présente dans la base",
                )
            )
            continue

        # Convertir published_at (ISO format) en YYYY-MM-DD pour upload_date
        # La table n'a pas published_at, seulement upload_date (type date)
        published_at = video.published_at
        upload_date = published_at
        if upload_date and "T" in str(upload_date):
            upload_date = str(upload_date).split("T")[0]  # Extraire juste la date YYYY-MM-DD
        
        metadata = {
            "title": video.title,
            "thumbnail_url": video.thumbnail_url,
            "upload_date": upload_date,  # Format YYYY-MM-DD pour upload_date (type date)
            "id_channel": video.channel_id,
            "duration": video.duration,  # Ajouter duration si disponible (type numeric)
        }

        try:
            logger.info(f"[BULK IMPORT] Ajout vidéo {video.video_id}: {video.title}")
            logger.debug(f"[BULK IMPORT] Métadonnées: {metadata}")
            
            result = process_video_request(
                url=video.url,
                supabase=supabase,
                logger=logger,
                metadata=metadata,
            )
            logger.info(f"[BULK IMPORT] ✅ Vidéo {video.video_id} ajoutée avec succès: {result}")

            if request.diar_needed:
                supabase.table(VIDEOS_TABLE_NAME).update({"diar_needed": True}).eq(
                    "id", video.video_id
                ).execute()
                logger.debug(f"[BULK IMPORT] Diarization activée pour {video.video_id}")

            added.append(
                VideoImportResult(
                    video_id=video.video_id,
                    title=video.title,
                    status="added",
                )
            )
        except HTTPException as e:
            error_msg = e.detail if hasattr(e, 'detail') else str(e) or "Erreur HTTP inconnue"
            logger.error(f"[BULK IMPORT] ❌ Erreur HTTP ajout vidéo {video.video_id} ({video.title}): {error_msg}", exc_info=True)
            skipped.append(
                VideoImportResult(
                    video_id=video.video_id,
                    title=video.title,
                    status="error",
                    reason=f"Erreur HTTP: {error_msg}",
                )
            )
        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e) if str(e) else f"Exception de type {error_type}"
            logger.error(f"[BULK IMPORT] ❌ Erreur ajout vidéo {video.video_id} ({video.title}): {error_type} - {error_msg}", exc_info=True)
            skipped.append(
                VideoImportResult(
                    video_id=video.video_id,
                    title=video.title,
                    status="error",
                    reason=f"{error_type}: {error_msg}",
                )
            )

    summary = f"{len(added)} vidéo(s) ajoutée(s), {len(skipped)} ignorée(s)."
    logger.info(f"[BULK IMPORT] Résumé: {summary}")

    return ChannelBulkImportResponse(
        added=added,
        skipped=skipped,
        summary=summary,
    )
