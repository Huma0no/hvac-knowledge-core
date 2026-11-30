# pipeline/extract_video.py
# Local YouTube audio transcription and selective deictic frame extractor.
# Minimalist pipeline script adhering to AGENTS.md (< 180 lines, English-only).

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from faster_whisper import WhisperModel

BASE_DIR = Path(__file__).resolve().parent.parent
ARTIFACTS_ROOT = BASE_DIR / "pipeline" / "artifacts"
MEDIA_EXTS = {".mp4", ".m4a", ".webm", ".wav", ".mkv", ".opus", ".ogg", ".part"}
DEICTIC_TRIGGERS = (
    "this part",
    "right here",
    "this wire",
    "this switch",
    "look at this",
    "esta parte",
    "aquí",
)


def resolve_bin(name: str) -> str:
    found = shutil.which(name) or shutil.which(name, path=str(Path(sys.executable).parent))
    if found:
        return found
    if name == "ffmpeg":
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    raise RuntimeError(f"Required CLI binary not found: {name}")


def extract_video_id(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
        if vid:
            return vid
    if "youtube.com" in host:
        qs_vid = parse_qs(parsed.query).get("v", [None])[0]
        if qs_vid:
            return qs_vid
        match = re.search(r"/(?:shorts|embed|live)/([A-Za-z0-9_-]{6,})", parsed.path)
        if match:
            return match.group(1)
    raise ValueError(f"Could not parse YouTube video ID from URL: {url}")


def fmt_ts(seconds: float) -> str:
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"[{h:02d}:{m:02d}:{s:02d}]"


def run_cmd(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def yt_dlp_download(yt_dlp_bin: str, ffmpeg_bin: str, fmt: str, out_tpl: str, url: str) -> None:
    base = [yt_dlp_bin, "-f", fmt, "--no-playlist", "--ffmpeg-location", ffmpeg_bin, "-o", out_tpl]
    try:
        run_cmd([*base, url])
    except subprocess.CalledProcessError:
        run_cmd([*base, "--extractor-args", "youtube:player_client=android_vr", url])


def find_downloaded_file(artifact_dir: Path, stem: str) -> Path:
    matches = sorted(p for p in artifact_dir.glob(f"{stem}.*") if p.suffix.lower() in MEDIA_EXTS)
    if not matches:
        raise FileNotFoundError(f"Expected downloaded media with prefix '{stem}.*' in {artifact_dir}")
    return matches[0]


def cleanup_media(artifact_dir: Path) -> None:
    for p in artifact_dir.iterdir():
        if p.is_file() and p.suffix.lower() in MEDIA_EXTS:
            p.unlink(missing_ok=True)


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python3 pipeline/extract_video.py <youtube_url>")
        sys.exit(1)

    source_url = sys.argv[1].strip()
    video_id = extract_video_id(source_url)
    artifact_dir = ARTIFACTS_ROOT / video_id
    artifact_dir.mkdir(parents=True, exist_ok=True)

    yt_dlp_bin = resolve_bin("yt-dlp")
    ffmpeg_bin = resolve_bin("ffmpeg")

    full_transcript = []
    triggered = []

    try:
        audio_tpl = str(artifact_dir / "temp_audio.%(ext)s")
        yt_dlp_download(yt_dlp_bin, ffmpeg_bin, "bestaudio/best", audio_tpl, source_url)
        audio_path = find_downloaded_file(artifact_dir, "temp_audio")

        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(audio_path))

        for seg in segments:
            text = seg.text.strip()
            ts = fmt_ts(seg.start)
            full_transcript.append({"start": ts, "end": fmt_ts(seg.end), "text": text})
            lower_text = text.lower()
            if any(trigger in lower_text for trigger in DEICTIC_TRIGGERS):
                triggered.append({"sec": int(seg.start), "timestamp": ts, "text": text})

        visual_triggers = []
        if triggered:
            video_tpl = str(artifact_dir / "temp_video.%(ext)s")
            yt_dlp_download(
                yt_dlp_bin, ffmpeg_bin,
                "bestvideo[height<=720][ext=mp4]/best[ext=mp4]/best", video_tpl, source_url,
            )
            video_path = find_downloaded_file(artifact_dir, "temp_video")

            for item in triggered:
                frame_name = f"frame_{item['sec']}.jpg"
                frame_path = artifact_dir / frame_name
                run_cmd([
                    ffmpeg_bin, "-y", "-loglevel", "error",
                    "-ss", str(item["sec"]), "-i", str(video_path),
                    "-frames:v", "1", "-q:v", "2", str(frame_path),
                ])
                visual_triggers.append({
                    "timestamp": item["timestamp"],
                    "text": item["text"],
                    "frame_path": str(frame_path.relative_to(BASE_DIR)),
                })
    finally:
        cleanup_media(artifact_dir)

    out_path = artifact_dir / "raw_extraction.json"
    payload = {
        "video_id": video_id,
        "source_url": source_url,
        "full_transcript": full_transcript,
        "visual_triggers": visual_triggers,
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Extraction saved: {out_path} ({len(full_transcript)} segments, {len(visual_triggers)} visual triggers)")


if __name__ == "__main__":
    main()
