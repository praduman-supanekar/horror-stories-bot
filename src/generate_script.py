"""Generate 9-Skill + Kallaway Storytelling 40-46s Psychological Horror Shorts for @ThePancham (v5 Pillar Rotation + Anti-Repetition)."""

from __future__ import annotations

import random
import re
from typing import Any

from src.anti_repetition import sanitize_title
from src.llm_router import call_llm_json
from src.utils import get_logger

logger = get_logger("horror_script")

OUTRO_BAN_RE = re.compile(
    r"\b(subscribe|yes or no|comment below|comment yes|follow for more|thanks for watching)\b",
    re.IGNORECASE,
)


def strip_robotic_outro(text: str) -> str:
    """Strip any robotic 'yes or no / subscribe / comment' outro so the horror twist loops cleanly."""
    clean = str(text or "").strip()
    if not clean:
        return ""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean) if s.strip()]
    kept = [s for s in sentences if not OUTRO_BAN_RE.search(s)]
    return " ".join(kept).strip()

HORROR_PILLARS: dict[str, str] = {
    "smart_home_dread": "Everyday modern tech revealing an intruder or uncanny anomaly (baby monitor whisper, AirDrop photo from inside a locked room, smart thermostat dropping to 52°F, car dashcam recording an empty passenger seat).",
    "perception_glitch": "Scientific/sensory psychological horror grounded in real life (40ms saccade blind spot, tinnitus masking a voice, noise-canceling headphone latency, mirror reflection blinking 0.3s late).",
    "midnight_rules": "Concrete eerie late-night rules left by a landlord, night-shift nurse, lighthouse keeper, or motel clerk — where Rule 3 reveals a chilling truth.",
    "liminal_encounters": "Realistic late-night encounter in a quiet everyday place (last subway car, 24-hour laundromat, 14th floor of an empty hotel, foggy rest stop, closed grocery aisle) with one impossible detail.",
    "found_audio_logs": "Chilling voicemail, flight-recorder snippet, baby-cam log, or room-tone audio recording where replaying the last 3 seconds exposes a terrifying realization.",
}

SYSTEM_PROMPT = """You are an elite USA psychological horror YouTube Shorts scriptwriter for @ThePancham.
Follow the EXACT Short-Form Storytelling Framework (zero poetic fluff, concrete timestamps/objects, simple everyday words):

CRITICAL STYLE & ANTI-AI-SLOP RULES:
- BAN vague dreamy cliches (NEVER write "walls whispered my name", "door of my own mind", "endless void").
- BAN overused doorbell tropes (NEVER write about smart doorbells or "3:12 AM" alerts).
- Give the narrator a sharp, grounded human voice with one hyper-specific sensory detail that proves real creative authorship.
- Strictly 100% advertiser-friendly (NO graphic gore, NO blood, NO self-harm, NO children in danger).
- Total spoken script: 100-122 words (~40-46 seconds).

MANDATORY 6-SCENE STRUCTURE:
- "hook" (Four S's: Subject in line 1, clear Stakes, Simple words, Superclear): 8-13 words with a concrete time or object.
- Scene 1 (LOCK-IN ZONE): Double down on the eerie proof or contrast so the viewer thinks "I have to hear what happened."
- Scene 2 & Scene 3 (BODY BLOCK 1 — Dread Hit #1): First chilling, concrete discovery.
- Scene 4 (20-25s REHOOK — Attention Reset): 1 clean contrast pivot to reset attention.
- Scene 5 & Scene 6 (BODY BLOCK 2 — Dread Hit #2): Escalate tension right to the edge of the reveal.
- "twist_line" (SEAMLESS LOOP TWIST — ZERO OUTRO): Jaw-dropping 1-sentence twist (10-16 words) that recontextualizes "hook" so viewers instantly rewatch past 100% APV. NEVER say "subscribe", "yes or no", "comment below", or "follow for more"!

CAPTIONS THAT CONVERT:
- "description": Add 1 chilling bonus clue/detail not spoken in the video + 5 horror hashtags.
- "pinned_comment": 1 short, eerie question comment with 1 emoji to post immediately after upload.

Output STRICT JSON with these exact keys:
{
  "title": "Chilling US curiosity-question horror title under 56 chars (e.g. Why Did the Baby Monitor Whisper My Name?) + 1 subtle emoji + #Shorts",
  "hook": "Four S's 2-second concrete horror hook (8-13 words)",
  "scenes": [
    {
      "role": "lock_in | body_1 | rehook | body_2",
      "narration": "1-2 crisp, concrete spoken sentences (12-17 words)",
      "image_prompt": "Dark atmospheric horror cinema scene matching the exact object/place (NO gore, NO blood, NO children, NO text)"
    }
  ],
  "twist_line": "Chilling seamless-loop final twist (10-16 words, ZERO subscribe/yes-or-no/comment CTA)",
  "description": "Bonus chilling clue + 5 horror hashtags",
  "pinned_comment": "Short eerie 1-line comment with 1 emoji",
  "tags": ["psychological horror", "scary stories", "horror shorts", "true scary story", "creepy"],
  "topic_slug": "short-unique-kebab-slug"
}

Provide EXACTLY 6 scenes in "scenes".
"""


def choose_pillar_rotated(history: list[dict[str, Any]] | None = None, preferred_pillar: str | None = None) -> str:
    """Anti-repetition pillar selector: NEVER picks the same horror pillar 2 runs in a row."""
    if preferred_pillar in HORROR_PILLARS:
        return preferred_pillar

    keys = list(HORROR_PILLARS.keys())
    recent_pillars = [str(h.get("pillar", "")) for h in (history or [])[-6:] if h.get("pillar") in HORROR_PILLARS]
    last_pillar = recent_pillars[-1] if recent_pillars else None
    last_two = set(recent_pillars[-2:])

    eligible = [k for k in keys if k != last_pillar] or keys
    fresh_pool = [k for k in eligible if k not in last_two] or eligible

    if history and random.random() < 0.55:
        scores: dict[str, list[float]] = {}
        for item in history:
            p = item.get("pillar")
            v = item.get("views")
            if p in eligible and isinstance(v, (int, float)) and v > 0:
                scores.setdefault(p, []).append(float(v))
        if scores:
            best = max(scores.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))[0]
            logger.info("Rotated Analytics selected fresh winning horror pillar: %s (excluded last=%s)", best, last_pillar)
            return best
    picked = random.choice(fresh_pool)
    logger.info("Rotated Explorer selected fresh horror pillar: %s (excluded last=%s)", picked, last_pillar)
    return picked


# Backward-compatible alias
choose_pillar_80_20 = choose_pillar_rotated


def generate_horror_story(
    used_topics: list[str],
    preferred_pillar: str | None = None,
    history: list[dict[str, Any]] | None = None,
    ceo_directives_block: str = "",
    banned_stories_block: str = "",
    retry_note: str = "",
) -> dict[str, Any]:
    pillar = choose_pillar_rotated(history, preferred_pillar)
    avoid_block = banned_stories_block.strip() or (
        "Already used topics (DO NOT repeat): " + (", ".join(used_topics[-25:]) if used_topics else "none yet")
    )
    human_pillar = pillar.replace("_", " ").title()
    parts = [
        f"Pillar: {human_pillar} — {HORROR_PILLARS[pillar]}",
        avoid_block,
    ]
    if ceo_directives_block.strip():
        parts.append(ceo_directives_block.strip())
    if retry_note.strip():
        parts.append(retry_note.strip())
    parts.append("Apply Four S's Hook -> Lock-In Zone -> Body Block 1 -> 20s Rehook -> Body Block 2 -> Twist + Direct CTA.")

    data = call_llm_json(SYSTEM_PROMPT, "\n\n".join(parts), temperature=0.85, max_tokens=2600, tag="horror_script")
    scenes = data.get("scenes") or []
    if len(scenes) < 6:
        raise ValueError(f"Expected 6 horror scenes, got {len(scenes)}")
    data["scenes"] = scenes[:6]
    data["pillar"] = pillar
    data["title"] = sanitize_title(str(data.get("title", "")))
    data["twist_line"] = strip_robotic_outro(str(data.get("twist_line", "")))
    logger.info("Generated 9-skill horror story [%s]: %s", pillar, data["title"])
    return data
