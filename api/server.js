// api/server.js
// Minimalist read-only query API for HVAC Knowledge Core.
// Uses Express and native better-sqlite3 in readonly mode per AGENTS.md.

const path = require("path");
const express = require("express");
const Database = require("better-sqlite3");

const PORT = Number(process.env.PORT) || 3001;
const CORE_DB_PATH = path.resolve(__dirname, "..", "db", "canonical_core.db");
const STAGING_DB_PATH = path.resolve(__dirname, "..", "db", "external_staging.db");

const coreDb = new Database(CORE_DB_PATH, { readonly: true });
const stagingDb = new Database(STAGING_DB_PATH, { readonly: true });

const app = express();

app.get("/health", (_req, res) => {
  const row = coreDb.prepare("SELECT 1 AS ok").get();
  res.json({ status: "ok", core_db: Boolean(row && row.ok === 1) });
});

app.get("/symptoms/:canonical_code", (req, res) => {
  const symptom = coreDb
    .prepare(
      `SELECT id, canonical_code, clinical_description, oem_alarm_code,
              system_types_json, control_voltage, refrigerant, created_at
       FROM symptoms WHERE canonical_code = ?`
    )
    .get(req.params.canonical_code);

  if (!symptom) return res.status(404).json({ error: "Symptom not found" });

  const diagnostic_steps = coreDb
    .prepare(
      `SELECT id, step_order, rule_type, target_component, test_procedure,
              expected_threshold, failure_action, traceability_json
       FROM diagnostic_steps WHERE symptom_id = ? ORDER BY step_order ASC`
    )
    .all(symptom.id);

  const physical_relations = coreDb
    .prepare(
      `SELECT id, relation_code, origin_component, physical_event, system_effect, traceability_json
       FROM physical_relations WHERE symptom_id = ? ORDER BY id ASC`
    )
    .all(symptom.id);

  const learning_nodes = coreDb
    .prepare(
      `SELECT id, concept_title, technical_explanation, exact_quote, source_reference
       FROM learning_nodes WHERE symptom_id = ? ORDER BY id ASC`
    )
    .all(symptom.id);

  return res.json({ symptom, diagnostic_steps, physical_relations, learning_nodes });
});

app.get("/components/:canonical_name", (req, res) => {
  const component = coreDb
    .prepare("SELECT id, canonical_name, category, summary, created_at FROM components WHERE canonical_name = ?")
    .get(req.params.canonical_name);

  if (!component) return res.status(404).json({ error: "Component not found" });

  const facetRows = coreDb
    .prepare(
      `SELECT id, facet_tag, fact_key, fact_value, traceability_json
       FROM component_facets WHERE component_id = ? ORDER BY facet_tag ASC, id ASC`
    )
    .all(component.id);

  const component_facets = {};
  for (const row of facetRows) {
    if (!component_facets[row.facet_tag]) component_facets[row.facet_tag] = [];
    component_facets[row.facet_tag].push(row);
  }

  return res.json({ component, component_facets });
});

app.get("/search", (req, res) => {
  const rawQuery = String(req.query.q || "").trim();
  const terms = rawQuery
    .split(/\s+/)
    .map((term) => term.replace(/\*/g, "").replace(/"/g, '""'))
    .filter(Boolean);

  if (!terms.length) return res.status(400).json({ error: "Missing or invalid query parameter 'q'" });

  const ftsQuery = terms.map((term) => `"${term}"*`).join(" ");
  try {
    const results = coreDb
      .prepare("SELECT entity_type, canonical_key, content FROM core_search_fts WHERE core_search_fts MATCH ?")
      .all(ftsQuery);
    return res.json({ query: rawQuery, results });
  } catch {
    return res.status(400).json({ error: "Invalid search query" });
  }
});

app.get("/staging/visual-queue", (_req, res) => {
  const items = stagingDb
    .prepare(
      `SELECT id, staging_id, source_identifier, timestamp_sec,
              deictic_reason, frame_image_path, resolved_component, status
       FROM visual_inspection_queue WHERE status = 'UNRESOLVED' ORDER BY id ASC`
    )
    .all();
  return res.json({ items });
});

const server = app.listen(PORT, () => {
  console.log(`HVAC Knowledge Core API listening on port ${PORT}`);
});

function shutdown() {
  server.close(() => {
    coreDb.close();
    stagingDb.close();
    process.exit(0);
  });
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
