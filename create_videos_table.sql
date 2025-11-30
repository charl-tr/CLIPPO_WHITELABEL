-- Table principale pour les vidéos CLIPO
-- À exécuter dans Supabase SQL Editor

CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT,
    thumbnail_url TEXT,
    
    -- Statuts globaux
    global_status TEXT DEFAULT 'NEW',
    global_progress INTEGER DEFAULT 0,
    current_stage TEXT,
    
    -- Statut Audio (Download)
    audio_status TEXT DEFAULT 'NEW',
    audio_progress INTEGER DEFAULT 0,
    
    -- Statut ASR (Transcription)
    asr_status TEXT DEFAULT 'NEW',
    asr_progress INTEGER DEFAULT 0,
    
    -- Statut Diarisation
    diar_status TEXT DEFAULT 'NEW',
    diar_progress INTEGER DEFAULT 0,
    diar_needed BOOLEAN DEFAULT false,
    
    -- Statut Merge
    merge_status TEXT DEFAULT 'NEW',
    merge_progress INTEGER DEFAULT 0,
    
    -- Métadonnées
    last_error TEXT,
    duration INTEGER,
    upload_date TIMESTAMP,
    channel_id TEXT,
    
    -- Timestamps
    added_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Index pour améliorer les performances
CREATE INDEX IF NOT EXISTS idx_videos_global_status ON videos(global_status);
CREATE INDEX IF NOT EXISTS idx_videos_updated_at ON videos(updated_at);
CREATE INDEX IF NOT EXISTS idx_videos_asr_status ON videos(asr_status);
CREATE INDEX IF NOT EXISTS idx_videos_merge_status ON videos(merge_status);

-- Fonction pour mettre à jour updated_at automatiquement
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Trigger pour updated_at
DROP TRIGGER IF EXISTS update_videos_updated_at ON videos;
CREATE TRIGGER update_videos_updated_at 
    BEFORE UPDATE ON videos 
    FOR EACH ROW 
    EXECUTE FUNCTION update_updated_at_column();

-- Commentaires pour documentation
COMMENT ON TABLE videos IS 'Table principale pour le tracking des vidéos YouTube et leur traitement';
COMMENT ON COLUMN videos.global_status IS 'Statut global: NEW, RUNNING, COMPLETE, ERROR';
COMMENT ON COLUMN videos.audio_status IS 'Statut téléchargement audio: NEW, RUNNING, COMPLETE, ERROR';
COMMENT ON COLUMN videos.asr_status IS 'Statut transcription ASR: NEW, RUNNING, COMPLETE, ERROR';
COMMENT ON COLUMN videos.diar_status IS 'Statut diarisation: NEW, RUNNING, COMPLETE, ERROR, SKIPPED';
COMMENT ON COLUMN videos.merge_status IS 'Statut fusion: NEW, RUNNING, COMPLETE, ERROR';


