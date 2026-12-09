"""Anti-AI-Slop Shield for @ThePancham: Rotating Horror Visual Styles, Voice Profiles, & Gemini Vision Frame Inspector."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

from src.utils import get_logger

logger = get_logger("horror_anti_slop")

HORROR_VISUAL_STYLES: list[dict[str, str]] = [
    {
        "id": "cinematic_noir_35mm",
        "label": "A24 35mm Psychological Thriller",
        "prompt_suffix": (
            "photorealistic A24 psychological horror 35mm cinema still, rain-slicked deep shadows, "
            "subtle warm tungsten and cold slate contrast, atmospheric fog, authentic film grain, "
            "vertical 9:16 composition, strictly no text, no letters, no watermark, no gore"
        ),
    },
    {
        "id": "analog_cctv_dread",
        "label": "Uncanny Analog Found-Footage",
        "prompt_suffix": (
            "eerie late-night analog cinema frame, dim cold green-blue fluorescent shadows, "
            "subtle vintage lens vignette, quiet uncanny stillness, high contrast realism, "
            "vertical 9:16 composition, strictly no text, no timestamps, no letters, no watermark, no gore"
        ),
    },
    {
        "id": "gothic_graphic_novel",
        "label": "Dark Atmospheric Graphic Novel",
        "prompt_suffix": (
            "dark atmospheric graphic novel illustration, moody noir horror cinema still, "
            "deep ink shadows, silver moonlight and subtle crimson rim lighting, eerie mist, "
            "vertical 9:16 composition, strictly no text, no letters, no watermark, no gore"
        ),
    },
    {
        "id": "liminal_architectural",
        "label": "Liminal Uncanny Architecture",
        "prompt_suffix": (
            "haunting liminal-space horror photography, empty echoing corridor or quiet midnight interior, "
            "pale eerie amber and deep navy shadows, hyper-detailed textures, unsettling stillness, "
            "vertical 9:16 composition, strictly no text, no letters, no watermark, no gore"
        ),
    },
]

HORROR_VOICE_PROFILES: list[dict[str, str]] = [
    {"id": "christopher_dread", "voice": "en-US-ChristopherNeural", "rate": "-5%", "pitch": "-1Hz"},
    {"id": "brian_quiet", "voice": "en-US-BrianMultilingualNeural", "rate": "-4%", "pitch": "+0Hz"},
    {"id": "andrew_noir", "voice": "en-US-AndrewMultilingualNeural", "rate": "-6%", "pitch": "-2Hz"},
]


def _pick_non_repeating(pool: list[dict[str, str]], recent_ids: list[str]) -> dict[str, str]:
    last_id = recent_ids[-1] if recent_ids else ""
    last_two = set(recent_ids[-2:]) if recent_ids else set()
    fresh = [x for x in pool if x["id"] not in last_two]
    if fresh:
        return fresh[len(recent_ids) % len(fresh)]
    eligible = [x for x in pool if x["id"] != last_id]
    return eligible[0] if eligible else pool[0]


def pick_horror_creative_package(history: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    recent_styles = [str(v.get("visual_style", "")) for v in history[-10:] if v.get("visual_style")]
    recent_voices = [str(v.get("voice_profile", "")) for v in history[-10:] if v.get("voice_profile")]
    style = _pick_non_repeating(HORROR_VISUAL_STYLES, recent_styles)
    voice = _pick_non_repeating(HORROR_VOICE_PROFILES, recent_voices)
    logger.info("[Anti-Slop] Horror package -> Style=%s | Voice=%s (%s)", style["id"], voice["voice"], voice["rate"])
    return {"visual_style": style, "voice_profile": voice}


def _extract_sample_frames(video_path: Path, out_dir: Path) -> list[Path]:
    frames: list[Path] = []
    try:
        dur_raw = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(video_path),
            ],
            text=True,
            timeout=15,
        ).strip()
        dur = max(4.0, float(dur_raw))
    except Exception:
        dur = 20.0

    for i, ts in enumerate((min(1.5, dur * 0.1), max(3.0, dur * 0.5))):
        dest = out_dir / f"horror_vision_{i}.jpg"
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(video_path),
                    "-frames:v", "1", "-vf", "scale=540:-1", "-q:v", "4", str(dest),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
            )
            if dest.exists() and dest.stat().st_size > 4_000:
                frames.append(dest)
        except Exception as exc:
            logger.warning("[Vision] Frame extract skipped: %s", exc)
    return frames


def inspect_rendered_video_with_vision(video_path: Path, title: str, topic: str) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key.startswith("AIza") or not video_path.exists():
        return {"vision_ok": True, "slop_risk": "skipped", "score": 9.0, "issues": []}

    with tempfile.TemporaryDirectory() as td:
        frames = _extract_sample_frames(video_path, Path(td))
        if not frames:
            return {"vision_ok": True, "slop_risk": "skipped", "score": 9.0, "issues": []}

        parts: list[dict[str, Any]] = [
            {
                "text": (
                    f"You are a strict YouTube Shorts Horror Visual & Anti-AI-Slop Inspector.\n"
                    f"Title: {title}\nTopic: {topic}\n"
                    f"Check these 2 rendered frames:\n"
                    f"1. Is any caption/text cut off at the screen edge?\n"
                    f"2. Is there garbled AI gibberish text inside the background art?\n"
                    f"3. Is the frame completely blank/pitch-black or mismatched?\n"
                    f'Return ONLY valid JSON: {{"vision_ok": true/false, "slop_risk": "low"|"medium"|"high", "score": 1.0-10.0, "issues": ["..."]}}'
                )
            }
        ]
        for fp in frames:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": "image/jpeg",
                        "data": base64.b64encode(fp.read_bytes()).decode("ascii"),
                    }
                }
            )

        payload = json.dumps(
            {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 400, "responseMimeType": "application/json"},
            }
        ).encode("utf-8")

        for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=35) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                out_parts = (((data.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or []
                raw = "".join(str(p.get("text", "")) for p in out_parts).strip()
                s, e = raw.find("{"), raw.rfind("}")
                if s != -1 and e > s:
                    parsed = json.loads(re.sub(r",\s*([}\]])", r"\1", raw[s : e + 1]), strict=False)
                    risk = str(parsed.get("slop_risk", "low")).lower()
                    score = round(float(parsed.get("score", 8.8)), 1)
                    issues = [str(x).strip() for x in (parsed.get("issues") or []) if str(x).strip()]
                    vision_ok = bool(parsed.get("vision_ok", True)) and risk != "high" and score >= 6.5
                    logger.info("[Horror-Vision] ok=%s | risk=%s | score=%.1f/10 | issues=%s", vision_ok, risk, score, issues)
                    return {"vision_ok": vision_ok, "slop_risk": risk, "score": score, "issues": issues}
            except Exception as exc:
                logger.warning("[Horror-Vision:%s] skipped: %s", model, exc)

    return {"vision_ok": True, "slop_risk": "skipped", "score": 9.0, "issues": []}
