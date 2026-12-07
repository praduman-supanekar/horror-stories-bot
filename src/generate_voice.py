"""Ultra-natural human-like horror storytelling narration (BrianMultilingualNeural + smart breath pacing + studio EQ)."""

from __future__ import annotations

import asyncio
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from src.utils import get_logger

logger = get_logger("horror_voice")

NATURAL_HORROR_VOICES = [
    ("en-US-ChristopherNeural", "-12%", "-10Hz"),
    ("en-US-AndrewMultilingualNeural", "-11%", "-9Hz"),
    ("en-US-DavisNeural", "-11%", "-8Hz"),
    ("en-US-GuyNeural", "-11%", "-9Hz"),
]


def _clean_tts_text(text: str) -> str:
    txt = str(text or "")
    # Preserve natural dramatic pauses while removing weird unicode that trips TTS
    txt = txt.replace("\u2014", ", ").replace("\u2013", ", ").replace("\u2018", "'").replace("\u2019", "'")
    txt = txt.replace("\u201c", '"').replace("\u201d", '"')
    txt = re.sub(r"\.{3,}", "...", txt)
    txt = re.sub(r"[^\x20-\x7E]", " ", txt)
    txt = re.sub(r"\s{2,}", " ", txt).strip()
    return txt or "Listen closely before the lights go out."


def _probe_duration(path: Path) -> float:
    return max(
        0.8,
        float(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(path),
                ],
                text=True,
            ).strip()
        ),
    )


async def _synth_once(text: str, voice: str, rate: str, pitch: str, out_mp3: Path) -> None:
    import edge_tts

    await edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch).save(str(out_mp3))


def _synth_with_retry(text: str, out_mp3: Path, pref_voice: str = "", pref_rate: str = "", pref_pitch: str = "") -> str:
    clean = _clean_tts_text(text)
    last_err: Exception | None = None
    candidates = list(NATURAL_HORROR_VOICES)
    if pref_voice and pref_rate and pref_pitch:
        candidates.insert(0, (pref_voice, pref_rate, pref_pitch))
    for idx, (v, r, p) in enumerate(candidates, start=1):
        try:
            if idx > 1:
                time.sleep(1.2)
            asyncio.run(_synth_once(clean, v, r, p, out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                if idx > 1:
                    logger.info("Horror TTS succeeded on fallback #%d (%s)", idx, v)
                return v
        except Exception as exc:
            last_err = exc
            logger.warning("Edge-TTS attempt #%d (%s) failed: %s", idx, v, exc)
    raise RuntimeError(f"Edge-TTS failed across all natural horror voices: {last_err}")


def _make_silence(dur_sec: float, out_wav: Path) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{dur_sec:.2f}", str(out_wav)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out_wav


def _choose_pause_sec(seg_idx: int, total_segs: int, text: str) -> float:
    """Context-aware human storytelling pause: tight flow mid-story, dramatic beats on hook & twist."""
    if seg_idx == total_segs - 1:
        return 0.0
    if seg_idx == total_segs - 2:
        # Suspenseful beat right before the final plot twist
        return 0.72
    if seg_idx == 0:
        # Hook sink-in pause
        return 0.42
    stripped = text.strip()
    if stripped.endswith("?") or stripped.endswith("...") or stripped.endswith("!"):
        return 0.28
    # Seamless natural human breath between connected story beats
    return 0.12


def generate_horror_voiceover(
    segments: list[str],
    mp3_path: Path,
    voice: str = "en-US-ChristopherNeural",
    rate: str = "-5%",
    pitch: str = "+0Hz",
) -> dict[str, Any]:
    """Synthesize natural human-paced horror narration with trimmed dead air, smart pauses, and warm studio EQ."""
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    timings: list[dict[str, float]] = []
    with tempfile.TemporaryDirectory(prefix="horror_tts_") as td:
        tmp = Path(td)
        concat_lines: list[str] = []
        cursor = 0.0
        used_voice = voice

        for i, seg_text in enumerate(segments):
            p_mp3 = tmp / f"s_{i}.mp3"
            p_wav = tmp / f"s_{i}.wav"
            used_voice = _synth_with_retry(seg_text, p_mp3, voice, rate, pitch)

            # Trim awkward leading/trailing dead silence from TTS clip so pauses are 100% intentional
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(p_mp3),
                    "-af",
                    "silenceremove=start_periods=1:start_silence=0.04:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_silence=0.06:start_threshold=-45dB,areverse",
                    "-ar",
                    "24000",
                    "-ac",
                    "1",
                    str(p_wav),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            dur = _probe_duration(p_wav)
            timings.append({"start": round(cursor, 2), "end": round(cursor + dur, 2), "duration": round(dur, 2)})
            concat_lines.append(f"file '{p_wav.as_posix()}'")
            cursor += dur

            pause = _choose_pause_sec(i, len(segments), seg_text)
            if pause > 0.0:
                g_wav = _make_silence(pause, tmp / f"gap_{i}.wav")
                concat_lines.append(f"file '{g_wav.as_posix()}'")
                cursor += pause

        concat = tmp / "concat.txt"
        concat.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
        raw_wav = tmp / "raw_narration.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c:a", "pcm_s16le", str(raw_wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Warm late-night podcast studio EQ + gentle compression (removes tinny TTS edge)
        studio_af = "highpass=f=55,lowshelf=g=5:f=150,equalizer=f=110:t=q:w=1.2:g=3,acompressor=threshold=-19dB:ratio=2.4:attack=12:release=180,aecho=0.8:0.85:16:0.09,loudnorm=I=-15:TP=-1.5:LRA=9"
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_wav), "-af", studio_af, "-c:a", "libmp3lame", "-b:a", "192k", str(mp3_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    total_sec = round(cursor + 1.1, 2)
    twist_start = timings[-1]["start"] if timings else max(1.0, total_sec - 5.0)
    logger.info(
        "Synthesized natural horror narration (%s): %.1fs total (%d segments, twist at %.1fs)",
        used_voice,
        total_sec,
        len(segments),
        twist_start,
    )
    return {"durationSec": total_sec, "twistStartSec": twist_start, "timings": timings}
