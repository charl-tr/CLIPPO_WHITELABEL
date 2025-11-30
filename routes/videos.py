from fastapi import APIRouter
from pydantic import BaseModel
from shared.db import supabase  # client initialisé
from services.video_service import process_video_request
import logging

router = APIRouter()
logger = logging.getLogger("app")

class VideoRequest(BaseModel):
    url: str

@router.post("/videos")
def create_video(req: VideoRequest):
    return process_video_request(req.url, supabase, logger)
