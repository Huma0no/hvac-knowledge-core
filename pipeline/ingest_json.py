# pipeline/ingest_json.py
# Minimalist ingestion & promotion engine for consolidated HVAC JSON payloads.
# Strictly adheres to AGENTS.md: zero external dependencies, fail-fast validation, English-only codebase.

import json
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_DIR = BASE_DIR / "db"
CORE_DB_PATH = DB_DIR / "canonical_core.db"
STAGING_DB_PATH = DB_DIR / "external_staging.db"
CORE_SCHEMA_PATH = DB_DIR / "schema_core.sql"
STAGING_SCHEMA_PATH = DB_DIR / "schema_staging.sql"

REQUIRED_TOP_KEYS = {
    "primary_symptom", "applicability", "troubleshooting_tree",
    "physical_relations_schematic", "learning_nodes", "requires_visual_inspection",
}


def init_db(db_path: Path, schema_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(schema_path.read_text(encoding="utf-8"))
    return conn


def validate_payload(data: dict) -> None:
    missing = REQUIRED_TOP_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"Schema validation failed. Missing required keys: {sorted(missing)}")
    if not data["primary_symptom"].get("canonical_name"):
        raise ValueError("Schema validation failed: 'primary_symptom.canonical_name' is required.")


def normalize_rule_type(raw_type: str) -> str:
    return "ConditionalBranch" if "conditional" in raw_type.lower() else "ConsensusPrimary"


def ingest_to_staging(payload: dict, source_id: str, source_type: str = "YouTube") -> int:
    validate_payload(payload)
    symptom_code = payload["primary_symptom"]["canonical_name"]

    with init_db(STAGING_DB_PATH, STAGING_SCHEMA_PATH) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO external_staging (source_type, source_identifier, target_symptom_code, raw_payload_json, status)
            VALUES (?, ?, ?, ?, 'PENDING_REVIEW')
            """,
            (source_type, source_id, symptom_code, json.dumps(payload)),
        )
        staging_id = cur.lastrowid

        for item in payload.get("requires_visual_inspection", []):
            cur.execute(
                "INSERT INTO visual_inspection_queue (staging_id, source_identifier, timestamp_sec, deictic_reason) VALUES (?, ?, ?, ?)",
                (staging_id, item["source"], item["timestamp"], item["reason"]),
            )
        conn.commit()
    return staging_id


def promote_to_core(staging_id: int) -> None:
    with init_db(STAGING_DB_PATH, STAGING_SCHEMA_PATH) as stg_conn:
        stg_conn.row_factory = sqlite3.Row
        row = stg_conn.execute("SELECT * FROM external_staging WHERE id = ?", (staging_id,)).fetchone()
        if not row:
            raise ValueError(f"Staging ID {staging_id} not found.")
        if row["status"] == "PROMOTED":
            raise ValueError(f"Staging ID {staging_id} is already promoted.")

        payload = json.loads(row["raw_payload_json"])
        validate_payload(payload)

    sym = payload["primary_symptom"]
    app = payload["applicability"]
    alarm = sym.get("oem_alarm_code") or {}

    with init_db(CORE_DB_PATH, CORE_SCHEMA_PATH) as core_conn:
        cur = core_conn.cursor()
        cur.execute(
            """
            INSERT INTO symptoms (
                canonical_code, clinical_description, oem_alarm_code,
                system_types_json, control_voltage, refrigerant
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(canonical_code) DO UPDATE SET
                clinical_description = excluded.clinical_description,
                oem_alarm_code = excluded.oem_alarm_code
            """,
            (
                sym["canonical_name"],
                sym["clinical_description"],
                alarm.get("code"),
                json.dumps(app.get("system_types", [])),
                app.get("control_voltage"),
                app.get("refrigerant"),
            ),
        )
        symptom_id = cur.execute(
            "SELECT id FROM symptoms WHERE canonical_code = ?", (sym["canonical_name"],)
        ).fetchone()[0]

        cur.execute("DELETE FROM diagnostic_steps WHERE symptom_id = ?", (symptom_id,))
        for step in payload.get("troubleshooting_tree", []):
            cur.execute(
                """
                INSERT INTO diagnostic_steps (
                    symptom_id, step_order, rule_type, target_component,
                    test_procedure, expected_threshold, failure_action, traceability_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    symptom_id,
                    step["step"],
                    normalize_rule_type(step["rule_type"]),
                    step["target_component"],
                    step["test_procedure"],
                    step["expected_threshold"],
                    step["failure_action"],
                    json.dumps(step["traceability"]),
                ),
            )

        for rel in payload.get("physical_relations_schematic", []):
            cur.execute(
                """
                INSERT INTO physical_relations (
                    relation_code, symptom_id, origin_component,
                    physical_event, system_effect, traceability_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(relation_code) DO UPDATE SET
                    physical_event = excluded.physical_event,
                    system_effect = excluded.system_effect
                """,
                (
                    rel["relation_id"],
                    symptom_id,
                    rel["origin"],
                    rel["physical_event"],
                    rel["system_effect"],
                    json.dumps(rel["traceability"]),
                ),
            )

        for node in payload.get("learning_nodes", []):
            cur.execute(
                """
                INSERT INTO learning_nodes (
                    symptom_id, concept_title, technical_explanation, exact_quote, source_reference
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    symptom_id,
                    node["concept"],
                    node["technical_explanation"],
                    node["exact_quote"],
                    node["source_timestamp"],
                ),
            )

        cur.execute("DELETE FROM core_search_fts WHERE canonical_key = ?", (sym["canonical_name"],))
        cur.execute(
            "INSERT INTO core_search_fts (entity_type, canonical_key, content) VALUES (?, ?, ?)",
            ("symptom", sym["canonical_name"], f"{sym['canonical_name']} {sym['clinical_description']}"),
        )
        core_conn.commit()

    with init_db(STAGING_DB_PATH, STAGING_SCHEMA_PATH) as stg_conn:
        stg_conn.execute(
            "UPDATE external_staging SET status = 'PROMOTED', reviewer_notes = 'Promoted via CLI' WHERE id = ?",
            (staging_id,),
        )
        stg_conn.commit()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage:\n  python pipeline/ingest_json.py stage <file.json> <source_id>\n  python pipeline/ingest_json.py promote <staging_id>")
        sys.exit(1)

    command = sys.argv[1]
    if command == "stage":
        data = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        new_id = ingest_to_staging(data, sys.argv[3])
        print(f"Staged successfully. staging_id={new_id}")
    elif command == "promote":
        promote_to_core(int(sys.argv[2]))
        print(f"Promoted staging_id={sys.argv[2]} to canonical_core.db")
    else:
        print(f"Unknown command: {command}")
        sys.exit(1)