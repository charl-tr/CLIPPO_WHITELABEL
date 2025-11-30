-- Create the jobs table to track job progress
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    step TEXT NOT NULL, -- 'download', 'asr', 'diar', etc.
    status TEXT NOT NULL, -- 'in_progress', 'completed', 'failed'
    progress INTEGER DEFAULT 0, -- Progress percentage (0-100)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);