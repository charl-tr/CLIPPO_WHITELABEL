-- Migration pour ajouter published_at et améliorer duration
-- À exécuter dans Supabase SQL Editor

-- 1. Ajouter la colonne published_at si elle n'existe pas
DO $$ 
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'videos_Ovirank' AND column_name = 'published_at'
    ) THEN
        ALTER TABLE videos_Ovirank ADD COLUMN published_at TIMESTAMP;
        COMMENT ON COLUMN videos_Ovirank.published_at IS 'Date de publication de la vidéo YouTube (ISO 8601)';
    END IF;
END $$;

-- 2. Modifier duration pour supporter les décimales (secondes avec précision)
-- Si duration existe déjà en INTEGER, on le convertit en NUMERIC
DO $$ 
BEGIN
    -- Vérifier le type actuel de duration
    IF EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'videos_Ovirank' 
        AND column_name = 'duration'
        AND data_type = 'integer'
    ) THEN
        -- Convertir INTEGER vers NUMERIC pour supporter les décimales
        ALTER TABLE videos_Ovirank 
        ALTER COLUMN duration TYPE NUMERIC(10, 2) USING duration::NUMERIC(10, 2);
        
        COMMENT ON COLUMN videos_Ovirank.duration IS 'Durée de la vidéo en secondes (avec décimales)';
    ELSIF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'videos_Ovirank' AND column_name = 'duration'
    ) THEN
        -- Créer la colonne si elle n'existe pas
        ALTER TABLE videos_Ovirank ADD COLUMN duration NUMERIC(10, 2);
        COMMENT ON COLUMN videos_Ovirank.duration IS 'Durée de la vidéo en secondes (avec décimales)';
    END IF;
END $$;

-- 3. Créer un index sur published_at pour les requêtes de tri
CREATE INDEX IF NOT EXISTS idx_videos_published_at ON videos_Ovirank(published_at DESC NULLS LAST);

-- 4. Créer un index sur duration pour les filtres
CREATE INDEX IF NOT EXISTS idx_videos_duration ON videos_Ovirank(duration);

-- Note: 
-- - duration est stocké en SECONDES (ex: 1234.56 pour 20 minutes 34.56 secondes)
-- - published_at est un TIMESTAMP ISO 8601 (ex: '2024-01-15T14:30:00Z')
-- - Pour afficher en minutes: duration / 60
-- - Pour afficher format HH:MM:SS: utiliser une fonction de formatage côté frontend

