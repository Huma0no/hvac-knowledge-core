# AGENTS.md — HVAC Knowledge & Diagnostic Engine

## 1. Project Identity & Scope
- **Purpose:** Standalone local-first HVAC knowledge extraction, consolidation, and deterministic query engine feeding FieldOps, Dispatch, Live Schematic, and Simulation modules.
- **Language Policy:** ALL code, SQL schemas, JSON keys, filenames, git commits, comments, and technical documentation MUST be written in **English**.
- **Architecture:** Decoupled 2-stage system:
  1. **Offline Ingestion Pipeline (Python):** Extracts, normalizes, and consolidates multi-source HVAC data (YouTube transcripts/frames, OEM PDFs) into canonical JSON.
  2. **Deterministic Core & API (SQLite + Node.js/Express):** Stores verified data and serves fast, offline-capable queries.

## 2. Strict Coding Constraints (Anti-Bloat Rules)
- **Minimalist Code:** Write the smallest possible amount of clean, readable code to solve the immediate requirement. No premature optimization.
- **No Over-Engineering:** Do NOT introduce heavy frameworks, ORMs (no Prisma, Sequelize, or SQLAlchemy), message brokers, or cloud dependencies. Use native SQL (`better-sqlite3` in Node.js, `sqlite3` in Python).
- **No Edge-Case Speculation:** Do NOT write defensive code for hypothetical future features or unrequested edge cases. Implement strictly the current MVP task.
- **Strict Scope Isolation:** Keep `canonical_core.db` (verified production data) strictly separated from `external_staging.db` (unverified external lookups). Never auto-promote staging data into production.

## 3. Domain & Data Integrity Rules
- - **Zero Unmarked Invention:** Never invent HVAC thresholds, electrical values, or OEM error codes. When standard industry nomenclature (ASHRAE/ACCA/NEC/OEM) is insufficient for software modeling, you may define a custom operational term, MUST tag it explicitly with `[CUSTOM-OPERATIONAL-TERM]` in comments/docs, and justify why standard terms fall short.
- **Mandatory Traceability:** Every diagnostic step, physical relation, or learning node MUST retain its exact source reference (`source_id`, `page_number`, or `timestamp`).
- **Canonical Naming:** Normalize all component references to canonical PascalCase identifiers (e.g., `ContactorCoil`, `EvaporatorCoil`, `TXV`, `IntegratedControlModule`, `HighPressureSwitch`).
- **Visual Blind Spots:** Ambiguous deictic references in video transcripts (e.g., "this part", "right here") without image confirmation must be logged in `visual_inspection_queue` rather than guessed.

## 4. Code Hygiene & Structure
- **Flat & Modular:** Prefer flat directory structures (`pipeline/`, `db/`, `api/`, `schemas/`) with single-responsibility files under 200 lines.
- **Fail Fast:** Validate JSON payloads against strict schemas before database insertion. Raise explicit errors on schema mismatch.
- **No Mock Data in Core:** Never leave dummy HVAC data or placeholder thresholds inside production scripts.