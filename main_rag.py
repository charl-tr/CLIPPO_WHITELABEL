"""
Main RAG - Version simplifiée pour tester uniquement le RAG
Sans dépendances Supabase
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import logging

# Routes RAG uniquement
from app.routes import chat as chat_new, diagnostics, test_endpoints, debug_chat

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Créer l'app FastAPI
app = FastAPI(
    title="RAG Chat API",
    description="API de chat avec RAG pour expert SEO (mode test)",
    version="1.0.0"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routes RAG uniquement
app.include_router(chat_new.router, prefix="/api", tags=["Chat"])
app.include_router(diagnostics.router, prefix="/api", tags=["Diagnostics"])
app.include_router(test_endpoints.router, prefix="/api", tags=["Test RAG"])
app.include_router(debug_chat.router, prefix="/api", tags=["Debug Chat"])

# Servir les interfaces HTML
@app.get("/")
async def root():
    return FileResponse("test_rag.html", media_type="text/html")

@app.get("/test-rag")
async def test_rag():
    """Interface de test RAG"""
    return FileResponse("test_rag.html", media_type="text/html")

@app.get("/chat.html")
async def chat():
    """Interface de chat"""
    return FileResponse("chat.html", media_type="text/html")

@app.get("/health")
async def health():
    """Health check"""
    return {
        "status": "ok",
        "mode": "RAG only",
        "openai_available": True,  # Vérifier réellement si besoin
        "chromadb_available": True
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)

