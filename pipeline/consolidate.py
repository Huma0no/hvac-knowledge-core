# pipeline/consolidate.py
# Local LLM consolidation script using Ollama and Python stdlib only.
# Strictly adheres to AGENTS.md (< 200 lines, fail-fast validation, English-only).

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROMPT_PATH = BASE_DIR / "pipeline" / "prompts" / "extractor_system_prompt.txt"
ARTIFACTS_DIR = BASE_DIR / "pipeline" / "artifacts"
_RAW_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
OLLAMA_URL = f"{_RAW_HOST if _RAW_HOST.startswith(('http://', 'https://')) else f'http://{_RAW_HOST}'}/api/generate"

_STR = {"type": "string"}
_STR_ARR = {"type": "array", "items": _STR}
_OBJ_ARR = {"type": "array", "items": {"type": "object"}}
FACET_TAGS = ["ANATOMY", "PHYSICS_BEHAVIOR", "SPECS_TOLERANCE", "FAILURE_MODES", "DIAGNOSTIC_TEST"]
OUTPUT_SCHEMA = {
    "type": "object",
    "required": [
        "primary_symptom", "applicability", "component_facets", "troubleshooting_tree",
        "physical_relations_schematic", "learning_nodes",
        "requires_visual_inspection", "detected_conflicts",
    ],
    "properties": {
        "primary_symptom": {
            "type": "object",
            "required": ["canonical_name", "clinical_description", "oem_alarm_code"],
            "properties": {"canonical_name": _STR, "clinical_description": _STR, "oem_alarm_code": {"type": ["object", "string", "null"]}},
        },
        "applicability": {
            "type": "object",
            "required": ["system_types", "control_voltage", "refrigerant"],
            "properties": {"system_types": _STR_ARR, "control_voltage": {"type": ["string", "null"]}, "refrigerant": {"type": ["string", "null"]}},
        },
        "component_facets": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["canonical_name", "facet_tag", "fact_key", "fact_value", "traceability"],
                "properties": {
                    "canonical_name": _STR,
                    "facet_tag": {"type": "string", "enum": FACET_TAGS},
                    "fact_key": _STR,
                    "fact_value": _STR,
                    "traceability": _STR_ARR,
                },
            },
        },
        "troubleshooting_tree": _OBJ_ARR,
        "physical_relations_schematic": _OBJ_ARR,
        "learning_nodes": _OBJ_ARR,
        "requires_visual_inspection": _OBJ_ARR,
        "detected_conflicts": _OBJ_ARR,
    },
}

sys.path.insert(0, str(BASE_DIR / "pipeline"))
from ingest_json import ingest_to_staging, validate_payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Consolidate raw extractions into canonical HVAC JSON via local Ollama.")
    parser.add_argument("batch_id", help="Batch/source identifier (e.g., YT_BATCH_02)")
    parser.add_argument("raw_files", nargs="+", help="Paths to raw_extraction.json files")
    parser.add_argument("--model", default="qwen3:4b", help="Ollama model name (default: qwen3:4b)")
    parser.add_argument("--stage", action="store_true", help="Stage validated output into external_staging.db")
    return parser.parse_args()


def load_extractions(paths: list[str]) -> tuple[list[dict], list[dict]]:
    merged_transcript, merged_triggers = [], []
    for raw_path in paths:
        p = Path(raw_path)
        if not p.is_file():
            raise FileNotFoundError(f"Input file not found: {raw_path}")
        data = json.loads(p.read_text(encoding="utf-8"))
        video_id = data.get("video_id") or p.parent.name

        for seg in data.get("full_transcript", []):
            merged_transcript.append({
                "video_id": video_id,
                "start": seg.get("start", "[00:00:00]"),
                "end": seg.get("end", "[00:00:00]"),
                "text": seg.get("text", "").strip(),
            })

        for trig in data.get("visual_triggers", []):
            ts = str(trig.get("timestamp", "00:00:00")).strip("[]")
            frame = trig.get("frame_path", "")
            reason = f"Deictic trigger in transcript: '{trig.get('text', '').strip()}'"
            if frame:
                reason = f"{reason} (frame: {frame})"
            merged_triggers.append({"source": video_id, "timestamp": ts, "reason": reason})

    return merged_transcript, merged_triggers


def call_ollama(model: str, system_prompt: str, user_prompt: str) -> dict:
    req_payload = {
        "model": model,
        "system": system_prompt,
        "prompt": user_prompt,
        "stream": True,
        "format": OUTPUT_SCHEMA,
        "options": {"temperature": 0},
    }
    if "qwen3" in model.lower():
        req_payload["think"] = False

    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(req_payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    chunks = []
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            for raw_line in resp:
                if not raw_line.strip():
                    continue
                part = json.loads(raw_line.decode("utf-8"))
                chunks.append(part.get("response", ""))
                if part.get("done"):
                    break
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Ollama is unreachable at {OLLAMA_URL} ({exc}). Start it with: ollama serve") from exc

    raw_response = "".join(chunks).strip()
    if not raw_response:
        raise ValueError("Ollama returned an empty response payload.")
    return json.loads(raw_response)


def merge_visual_queue(payload: dict, input_triggers: list[dict]) -> None:
    existing = payload.get("requires_visual_inspection")
    existing = existing if isinstance(existing, list) else []
    normalized, seen = [], set()
    for item in existing:
        if isinstance(item, dict) and item.get("source") and item.get("timestamp") and item.get("reason"):
            ts = str(item["timestamp"]).strip("[]")
            key = (str(item["source"]), ts)
            if key not in seen:
                seen.add(key)
                normalized.append({"source": str(item["source"]), "timestamp": ts, "reason": str(item["reason"])})
    for trig in input_triggers:
        key = (trig["source"], trig["timestamp"])
        if key not in seen:
            seen.add(key)
            normalized.append(trig)
    payload["requires_visual_inspection"] = normalized


def main() -> None:
    args = parse_args()
    if not PROMPT_PATH.is_file():
        raise FileNotFoundError(f"System prompt not found: {PROMPT_PATH}")

    system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
    transcript, input_triggers = load_extractions(args.raw_files)
    payload_json = json.dumps(
        {"batch_id": args.batch_id, "transcript_segments": transcript, "visual_triggers": input_triggers},
        ensure_ascii=False, separators=(",", ":"),
    )
    user_prompt = (
        "Consolidate the following HVAC transcript data into the REQUIRED JSON SCHEMA "
        "(top-level keys: primary_symptom, applicability, component_facets, troubleshooting_tree, "
        "physical_relations_schematic, learning_nodes, requires_visual_inspection, detected_conflicts). "
        f"Do NOT echo transcript_segments or batch_id.\n\n{payload_json}"
    )

    consolidated = call_ollama(args.model, system_prompt, user_prompt)
    merge_visual_queue(consolidated, input_triggers)
    validate_payload(consolidated)

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = ARTIFACTS_DIR / f"consolidated_{args.batch_id}.json"
    out_path.write_text(json.dumps(consolidated, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Consolidated JSON saved: {out_path}")

    if args.stage:
        staging_id = ingest_to_staging(consolidated, args.batch_id)
        print(f"Staged successfully. staging_id={staging_id}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
