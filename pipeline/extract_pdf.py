# pipeline/extract_pdf.py
# Local OEM PDF manual text & low-text diagram page extractor.
# Produces the raw_extraction.json contract consumed by pipeline/consolidate.py (< 160 lines).
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader

BASE_DIR = Path(__file__).resolve().parent.parent
ARTIFACTS_ROOT = BASE_DIR / "pipeline" / "artifacts"


def clean_source_id(stem: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
    return cleaned or "PDF_DOCUMENT"


def extract_pdf(pdf_path: Path) -> Path:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    source_id = clean_source_id(pdf_path.stem)
    artifact_dir = ARTIFACTS_ROOT / source_id
    artifact_dir.mkdir(parents=True, exist_ok=True)

    reader = PdfReader(str(pdf_path))
    full_transcript = []
    visual_triggers = []

    for page_num, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        cleaned_text = re.sub(r"\s+", " ", raw_text).strip()
        page_label = f"p. {page_num}"

        if len(cleaned_text) >= 20:
            full_transcript.append({
                "start": page_label,
                "end": page_label,
                "text": cleaned_text,
            })
        else:
            visual_triggers.append({
                "timestamp": page_label,
                "text": "Low-text page (possible schematic/diagram image)",
                "frame_path": None,
            })

    out_path = artifact_dir / "raw_extraction.json"
    payload = {
        "video_id": source_id,
        "source_url": pdf_path.name,
        "full_transcript": full_transcript,
        "visual_triggers": visual_triggers,
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Extraction saved: {out_path} ({len(full_transcript)} text pages, {len(visual_triggers)} visual triggers)")
    return out_path


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python3 pipeline/extract_pdf.py <path_to_pdf>")
        sys.exit(1)
    extract_pdf(Path(sys.argv[1]).expanduser().resolve())


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
