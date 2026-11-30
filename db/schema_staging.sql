-- db/schema_staging.sql
-- Quarantine & Visual Inspection Queue (Unverified External Data)
PRAGMA foreign_keys = ON;

-- 1. Quarantined Extractions & External Search Results
-- [CUSTOM-OPERATIONAL-TERM]: Holds unverified data tagged as external until human/rule promotion to canonical_core.db.
CREATE TABLE IF NOT EXISTS external_staging (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type TEXT NOT NULL CHECK (source_type IN ('YouTube', 'OEM_PDF', 'External_Lookup')),
    source_identifier TEXT NOT NULL,          -- Video ID, PDF filename, or URL
    target_symptom_code TEXT,
    raw_payload_json TEXT NOT NULL,           -- Consolidated JSON pending review
    status TEXT NOT NULL DEFAULT 'PENDING_REVIEW' CHECK (status IN ('PENDING_REVIEW', 'PROMOTED', 'REJECTED')),
    reviewer_notes TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 2. Visual Blind Spot Queue (Deictic Triggers in Video Transcripts)
-- [CUSTOM-OPERATIONAL-TERM]: Logs timestamps requiring frame extraction/vision check when speaker says "this part" without naming it.
CREATE TABLE IF NOT EXISTS visual_inspection_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    staging_id INTEGER NOT NULL,
    source_identifier TEXT NOT NULL,
    timestamp_sec TEXT NOT NULL,              -- e.g., "00:08:33"
    deictic_reason TEXT NOT NULL,
    frame_image_path TEXT,                    -- Local path once extracted by ffmpeg
    resolved_component TEXT,                  -- Canonical PascalCase once verified
    status TEXT NOT NULL DEFAULT 'UNRESOLVED' CHECK (status IN ('UNRESOLVED', 'RESOLVED', 'IGNORED')),
    FOREIGN KEY (staging_id) REFERENCES external_staging(id) ON DELETE CASCADE
);