-- db/schema_core.sql
-- Verified HVAC Knowledge Core (Deterministic Production Database)
PRAGMA foreign_keys = ON;

-- 1. Symptoms & System Applicability
-- [CUSTOM-OPERATIONAL-TERM]: canonical_code groups OEM fault codes and field symptoms under one unique software key.
CREATE TABLE IF NOT EXISTS symptoms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_code TEXT NOT NULL UNIQUE,      -- e.g., LowVoltageFuseBlown_24VAC_ShortCircuit
    clinical_description TEXT NOT NULL,
    oem_alarm_code TEXT,                      -- e.g., EE5
    system_types_json TEXT NOT NULL,          -- JSON array: ["GasFurnace_SplitAC", "HeatPump_SplitSystem"]
    control_voltage TEXT,                     -- e.g., 24VAC
    refrigerant TEXT,                         -- NULL if electrical-only
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 2. Diagnostic Decision Tree Steps
-- [CUSTOM-OPERATIONAL-TERM]: rule_type distinguishes multi-source consensus ('ConsensusPrimary') from single-source edge cases ('ConditionalBranch').
CREATE TABLE IF NOT EXISTS diagnostic_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symptom_id INTEGER NOT NULL,
    step_order INTEGER NOT NULL,
    rule_type TEXT NOT NULL CHECK (rule_type IN ('ConsensusPrimary', 'ConditionalBranch')),
    target_component TEXT NOT NULL,           -- Canonical PascalCase: e.g., ContactorCoil, ThermostatWiring
    test_procedure TEXT NOT NULL,
    expected_threshold TEXT NOT NULL,         -- e.g., "10 - 21 Ohms", "OL"
    failure_action TEXT NOT NULL,
    traceability_json TEXT NOT NULL,          -- JSON array of sources/timestamps: ["YT_4e4wsruGS0s [00:24:00]"]
    FOREIGN KEY (symptom_id) REFERENCES symptoms(id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_diagnostic_steps_unique
    ON diagnostic_steps(symptom_id, target_component, step_order);

-- 3. Causal Physical Relations (For Live Schematic & Simulation)
-- [CUSTOM-OPERATIONAL-TERM]: Models computable cause-effect physics absent in static OEM ladder diagrams.
CREATE TABLE IF NOT EXISTS physical_relations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    relation_code TEXT NOT NULL UNIQUE,       -- e.g., REL_01
    symptom_id INTEGER,
    origin_component TEXT NOT NULL,           -- Canonical PascalCase
    physical_event TEXT NOT NULL,
    system_effect TEXT NOT NULL,
    traceability_json TEXT NOT NULL,
    FOREIGN KEY (symptom_id) REFERENCES symptoms(id) ON DELETE SET NULL
);

-- 4. Microlearning & Reference Nodes
CREATE TABLE IF NOT EXISTS learning_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symptom_id INTEGER,
    concept_title TEXT NOT NULL,
    technical_explanation TEXT NOT NULL,
    exact_quote TEXT NOT NULL,
    source_reference TEXT NOT NULL,           -- e.g., "YT_9Hvqmf0idyE [00:02:02]" or "PDF_GR9S80_GD9S80 (p. 4)"
    FOREIGN KEY (symptom_id) REFERENCES symptoms(id) ON DELETE SET NULL
);

-- 5. Canonical Component Knowledge Graph & Facets
CREATE TABLE IF NOT EXISTS components (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_name TEXT NOT NULL UNIQUE,      -- Canonical PascalCase: e.g., Contactor, TXV, EvaporatorCoil
    category TEXT,
    summary TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS component_facets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id INTEGER NOT NULL,
    facet_tag TEXT NOT NULL CHECK (facet_tag IN (
        'ANATOMY', 'SPECS_TOLERANCE', 'PHYSICS_BEHAVIOR', 'FAILURE_MODES', 'DIAGNOSTIC_TEST'
    )),
    fact_key TEXT NOT NULL,
    fact_value TEXT NOT NULL,
    traceability_json TEXT NOT NULL,
    UNIQUE(component_id, facet_tag, fact_key),
    FOREIGN KEY (component_id) REFERENCES components(id) ON DELETE CASCADE
);

-- 6. Fast Full-Text Search Index (Offline Field Lookup)
CREATE VIRTUAL TABLE IF NOT EXISTS core_search_fts USING fts5(
    entity_type,
    canonical_key,
    content
);