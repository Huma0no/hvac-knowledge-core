#!/usr/bin/env bash
set -u

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

FAILURES=0
SERVER_PID=""

cleanup() {
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  rm -rf /tmp/test_manual.pdf "$ROOT_DIR/pipeline/artifacts/test_manual"
}
trap cleanup EXIT

check_lines() {
  local file="$1"
  local max_lines="$2"
  local lines
  lines=$(wc -l < "$file" | tr -d ' ')
  if [ "$lines" -lt "$max_lines" ]; then
    echo "PASS: $file has $lines lines (< $max_lines)"
  else
    echo "FAIL: $file has $lines lines (>= $max_lines)"
    FAILURES=$((FAILURES + 1))
  fi
}

check_http() {
  local label="$1"
  local url="$2"
  local expected_codes="$3"
  local expected_substr="${4:-}"

  local tmp_body
  tmp_body=$(mktemp)
  local code
  code=$(curl -sS -o "$tmp_body" -w "%{http_code}" "$url" || true)
  local body
  body=$(cat "$tmp_body")
  rm -f "$tmp_body"

  if [[ ! " $expected_codes " =~ " $code " ]]; then
    echo "FAIL: $label -> HTTP $code (expected: $expected_codes) | body: $body"
    FAILURES=$((FAILURES + 1))
    return
  fi

  if [ -n "$expected_substr" ] && ! echo "$body" | grep -q "$expected_substr"; then
    echo "FAIL: $label -> HTTP $code missing '$expected_substr' | body: $body"
    FAILURES=$((FAILURES + 1))
    return
  fi

  echo "PASS: $label -> HTTP $code"
}

echo "=== 1. Line Count Checks ==="
check_lines "pipeline/ingest_json.py" 200
check_lines "pipeline/extract_video.py" 180
check_lines "pipeline/extract_pdf.py" 160
check_lines "pipeline/consolidate.py" 180
check_lines "api/server.js" 150

if python3 pipeline/consolidate.py --help >/dev/null 2>&1; then
  echo "PASS: pipeline/consolidate.py --help exits 0"
else
  echo "FAIL: pipeline/consolidate.py --help failed"
  FAILURES=$((FAILURES + 1))
fi

echo "=== 1b. PDF Extractor Smoke Check ==="
if .venv/bin/python3 - <<'PY' && .venv/bin/python3 pipeline/extract_pdf.py /tmp/test_manual.pdf >/dev/null && .venv/bin/python3 - <<'PY'; then
from pathlib import Path
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

writer = PdfWriter()
p1 = writer.add_blank_page(width=612, height=792)
font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
p1[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
stream = DecodedStreamObject()
stream.set_data(b'BT /F1 12 Tf 72 720 Td (24VAC ContactorCoil test procedure and resistance check.) Tj ET')
p1[NameObject('/Contents')] = writer._add_object(stream)
writer.add_blank_page(width=612, height=792)
with Path('/tmp/test_manual.pdf').open('wb') as f:
    writer.write(f)
PY
import json
from pathlib import Path

data = json.loads(Path('pipeline/artifacts/test_manual/raw_extraction.json').read_text(encoding='utf-8'))
assert data['video_id'] == 'test_manual'
assert data['source_url'] == 'test_manual.pdf'
assert len(data['full_transcript']) == 1 and data['full_transcript'][0]['start'] == 'p. 1'
assert len(data['visual_triggers']) == 1 and data['visual_triggers'][0]['timestamp'] == 'p. 2'
assert data['visual_triggers'][0]['frame_path'] is None
PY
  echo "PASS: pipeline/extract_pdf.py generated valid raw_extraction.json (1 transcript, 1 visual trigger)"
else
  echo "FAIL: pipeline/extract_pdf.py QA check failed"
  FAILURES=$((FAILURES + 1))
fi
rm -rf /tmp/test_manual.pdf "$ROOT_DIR/pipeline/artifacts/test_manual"

echo "=== 2. Starting API Server on Port 3001 ==="
PORT=3001 node api/server.js >/tmp/hvac_qa_server.log 2>&1 &
SERVER_PID=$!

for _ in $(seq 1 20); do
  if curl -sS http://127.0.0.1:3001/health >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

echo "=== 3. Endpoint Assertions ==="
check_http "GET /health" "http://127.0.0.1:3001/health" "200" '"core_db":true'
check_http "GET /symptoms/LowVoltageFuseBlown_24VAC_ShortCircuit" "http://127.0.0.1:3001/symptoms/LowVoltageFuseBlown_24VAC_ShortCircuit" "200" "LowVoltageFuseBlown_24VAC_ShortCircuit"
check_http "GET /symptoms/InvalidCode" "http://127.0.0.1:3001/symptoms/InvalidCode" "404" "Symptom not found"
check_http "GET /components/Unknown" "http://127.0.0.1:3001/components/Unknown" "404" "Component not found"
check_http "GET /search?q=LowVoltage" "http://127.0.0.1:3001/search?q=LowVoltage" "200" "LowVoltageFuseBlown_24VAC_ShortCircuit"
check_http "GET /search?q=24V-AC" "http://127.0.0.1:3001/search?q=24V-AC" "200 400"
check_http "GET /search?q= (empty)" "http://127.0.0.1:3001/search?q=" "400"
check_http "GET /search?q=quote-star" "http://127.0.0.1:3001/search?q=%22*" "200 400"
check_http "GET /staging/visual-queue" "http://127.0.0.1:3001/staging/visual-queue" "200" "UNRESOLVED"

echo "=== 4. Summary ==="
if [ "$FAILURES" -ne 0 ]; then
  echo "QA FAILED ($FAILURES check(s) failed)"
  exit 1
fi

echo "ALL QA CHECKS PASSED"
exit 0
