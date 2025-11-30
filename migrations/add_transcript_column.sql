-- Migration pour ajouter la colonne transcript (jsonb) à la table videos_Ovirank
-- À exécuter dans Supabase SQL Editor

-- 1. Ajouter la colonne transcript si elle n'existe pas
DO $$ 
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'videos_Ovirank' AND column_name = 'transcript'
    ) THEN
        ALTER TABLE videos_Ovirank ADD COLUMN transcript JSONB;
        COMMENT ON COLUMN videos_Ovirank.transcript IS 'Transcription complète au format JSON (final.json) avec segments et timestamps';
    END IF;
END $$;

-- 2. Créer un index GIN sur transcript pour les requêtes JSONB efficaces
CREATE INDEX IF NOT EXISTS idx_videos_transcript_gin ON videos_Ovirank USING GIN (transcript);

-- 3. Créer un index partiel pour les vidéos avec transcript (pour requêtes rapides)
CREATE INDEX IF NOT EXISTS idx_videos_has_transcript ON videos_Ovirank(id) 
WHERE transcript IS NOT NULL;

-- Note: 
-- - transcript contient le JSON complet du fichier final.json
-- - Format: {"meta": {...}, "segments": [...]}
-- - L'index GIN permet des requêtes JSONB rapides

