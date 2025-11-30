-- Table pour stocker l'historique des conversations
-- À exécuter dans Supabase SQL Editor
-- 
-- 📋 INSTRUCTIONS:
-- 1. Va sur https://supabase.com/dashboard/project/ktqxbfrpawufhiwfczjn/editor
-- 2. Clique sur "SQL Editor" dans le menu de gauche
-- 3. Colle ce script et clique sur "Run"
-- 4. La table sera créée automatiquement

CREATE TABLE IF NOT EXISTS chat_history (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT,  -- NULL pour l'instant, sera utilisé pour le multi-tenant
    session_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    -- Index pour les requêtes par session_id
    CONSTRAINT fk_session UNIQUE (session_id, created_at)
);

-- Index pour les requêtes fréquentes
CREATE INDEX IF NOT EXISTS idx_chat_history_session_id ON chat_history(session_id);
CREATE INDEX IF NOT EXISTS idx_chat_history_created_at ON chat_history(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_history_user_id ON chat_history(user_id) WHERE user_id IS NOT NULL;

-- Index composite pour les requêtes de récupération d'historique
CREATE INDEX IF NOT EXISTS idx_chat_history_session_created ON chat_history(session_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_history_user_session ON chat_history(user_id, session_id, created_at DESC) WHERE user_id IS NOT NULL;

-- Commentaires
COMMENT ON TABLE chat_history IS 'Historique des conversations pour le chat RAG';
COMMENT ON COLUMN chat_history.user_id IS 'ID utilisateur (pour multi-tenant) - NULL = mode anonyme';
COMMENT ON COLUMN chat_history.session_id IS 'ID de session (UUID) pour grouper les messages';
COMMENT ON COLUMN chat_history.role IS 'Rôle du message: user ou assistant';
COMMENT ON COLUMN chat_history.content IS 'Contenu du message';

-- Row Level Security (RLS) pour le multi-tenant (à activer plus tard)
-- ALTER TABLE chat_history ENABLE ROW LEVEL SECURITY;
-- 
-- CREATE POLICY "Users can only see their own messages" ON chat_history
--     FOR SELECT USING (auth.uid()::text = user_id);
-- 
-- CREATE POLICY "Users can only insert their own messages" ON chat_history
--     FOR INSERT WITH CHECK (auth.uid()::text = user_id);
