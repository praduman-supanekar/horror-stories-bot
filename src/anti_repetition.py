"""30-Day Hard Anti-Repetition, Horror Trope Cooldown, Title Sanitizer & CEO Directives Bridge for @ThePancham."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from src.utils import get_logger, safe_read_json

logger = get_logger("horror_anti_rep")

RAW_PILLAR_SLUGS = {
    "smart_home_dread",
    "perception_glitch",
    "midnight_rules",
    "liminal_encounters",
    "found_audio_logs",
}

# Overused horror tropes from YT Studio audit (9x 3:12 AM Doorbell loop) — kept on hard 30-day cooldown
HARD_COOLDOWN_ENTITIES = {
    "doorbell",
    "3:12",
    "312",
    "kramatorsk",
}

STOPWORDS = {
    "about", "after", "again", "against", "alert", "almost", "alone", "already", "always",
    "another", "around", "because", "before", "behind", "being", "believe", "below", "between",
    "beyond", "could", "creepy", "dark", "detail", "door", "every", "everything", "exact",
    "found", "from", "glitch", "happened", "heard", "hidden", "horror", "house", "impossible",
    "inside", "into", "just", "known", "last", "later", "listener", "midnight", "never",
    "night", "nothing", "once", "only", "other", "outside", "over", "people", "playing",
    "really", "reveals", "room", "scary", "second", "seconds", "secret", "shadow", "shadows",
    "short", "shorts", "should", "shows", "silent", "single", "smart", "someone", "something",
    "sound", "still", "stop", "stories", "story", "that", "their", "them", "then", "there",
    "these", "they", "thing", "think", "this", "those", "three", "through", "time", "tonight",
    "true", "truth", "under", "until", "very", "video", "visitor", "voice", "warning", "wasnt",
    "what", "when", "where", "which", "while", "whisper", "will", "with", "without", "wont",
    "would", "your",
}

SNAKE_CASE_RE = re.compile(r"\b[a-z]{2,}_[a-z0-9_]{2,}\b")


def validate_title_clean(title: str) -> tuple[bool, str]:
    t = (title or "").strip()
    if len(t) < 10:
        return False, "title_too_short"
    if any(slug in t.lower() for slug in RAW_PILLAR_SLUGS):
        return False, "raw_pillar_slug_in_title"
    if SNAKE_CASE_RE.search(t):
        return False, "snake_case_in_title"
    return True, "ok"


def sanitize_title(title: str, fallback: str = "The Late-Night Warning Nobody Heard") -> str:
    raw = (title or "").strip().strip('"').strip("'")
    raw = SNAKE_CASE_RE.sub(lambda m: m.group(0).replace("_", " ").title(), raw)
    raw = re.sub(r"\s+", " ", raw).strip()
    if len(raw) < 10:
        raw = fallback
    if "#shorts" not in raw.lower():
        raw = f"{raw[:86].strip()} #Shorts"
    return raw[:100].strip()


def extract_entities(text: str) -> set[str]:
    clean = re.sub(r"#\w+", " ", (text or "").lower())
    clean = SNAKE_CASE_RE.sub(" ", clean)
    tokens = set(re.findall(r"[a-z]{4,}|\b3:12\b|\b312\b", clean))
    return {tok for tok in tokens if tok not in STOPWORDS and tok not in RAW_PILLAR_SLUGS}


def load_ceo_directives(directives_path: Path) -> dict[str, Any]:
    data = safe_read_json(directives_path, {})
    return data if isinstance(data, dict) else {}


def format_ceo_directives_prompt(directives: dict[str, Any]) -> str:
    if not directives:
        return ""
    lines = ["MASTER EMPIRE CEO DIRECTIVES (FOLLOW STRICTLY):"]
    banned = [str(x).strip() for x in (directives.get("banned_topics") or []) if str(x).strip()]
    if banned:
        lines.append("  - CEO BANNED TOPICS: " + ", ".join(banned[:20]))
    avoid = [str(x).strip() for x in (directives.get("avoid_lessons") or []) if str(x).strip()]
    if avoid:
        lines.append("  - AVOID LESSONS: " + " | ".join(avoid[:5]))
    winners = [str(x).strip() for x in (directives.get("winner_hooks") or []) if str(x).strip()]
    if winners:
        lines.append("  - WINNING HOOKS: " + " | ".join(winners[:5]))
    radar = str(directives.get("radar_hint") or directives.get("opportunity_radar_hint") or "").strip()
    if radar:
        lines.append(f"  - OPPORTUNITY RADAR HINT: {radar[:240]}")
    return "\n".join(lines) if len(lines) > 1 else ""


def collect_recent_items(
    used_topics: list[str],
    history: list[dict[str, Any]],
    ceo_directives: dict[str, Any] | None = None,
    lookback_videos: int = 30,
) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()

    def _add(val: str) -> None:
        v = str(val or "").strip()
        if not v or v.lower() in RAW_PILLAR_SLUGS:
            return
        k = v.lower()
        if k not in seen:
            seen.add(k)
            items.append(v)

    for v in history[-lookback_videos:]:
        _add(str(v.get("title", "")))
        _add(str(v.get("topic", "")))
    for t in used_topics[-60:]:
        _add(str(t))
    if ceo_directives:
        for b in ceo_directives.get("banned_topics") or []:
            _add(str(b))
    return items


def check_repetition(
    candidate_slug: str,
    candidate_title: str,
    used_topics: list[str],
    history: list[dict[str, Any]],
    ceo_directives: dict[str, Any] | None = None,
    lookback_videos: int = 30,
) -> tuple[bool, str]:
    cand_combo = f"{candidate_slug.replace('-', ' ')} {candidate_title}".strip()
    cand_low = cand_combo.lower()
    cand_entities = extract_entities(cand_combo)

    # 1. Hard cooldown burned tropes (e.g., doorbell, 3:12)
    for burned in HARD_COOLDOWN_ENTITIES:
        if burned in cand_low or burned in cand_entities:
            return True, f"hard_cooldown_trope({burned})"

    # 2. CEO explicit banned topics
    if ceo_directives:
        for b in ceo_directives.get("banned_topics") or []:
            b_str = str(b).strip().lower()
            if b_str and len(b_str) >= 4 and b_str in cand_low:
                return True, f"ceo_banned_topic('{b_str}')"

    # 3. Compare against last 30 videos + used_topics
    recent_items = collect_recent_items(used_topics, history, ceo_directives=None, lookback_videos=lookback_videos)
    cand_title_low = (candidate_title or "").strip().lower()
    cand_slug_low = (candidate_slug or "").strip().lower()

    for past in recent_items:
        past_low = past.lower()
        if cand_title_low and cand_title_low == past_low:
            return True, f"exact_title_match('{past[:55]}')"
        if cand_slug_low and cand_slug_low == past_low:
            return True, f"exact_slug_match('{past[:55]}')"

        past_entities = extract_entities(past.replace("-", " "))
        if not cand_entities or not past_entities:
            continue

        shared = cand_entities & past_entities
        if len(shared) >= 2:
            return True, f"entity_overlap({', '.join(sorted(shared))})_with('{past[:50]}')"

        union = cand_entities | past_entities
        jaccard = len(shared) / float(len(union)) if union else 0.0
        if jaccard >= 0.42 and len(shared) >= 1:
            return True, f"high_similarity({jaccard:.2f})_with('{past[:50]}')"

    return False, "fresh"


def build_strict_ban_prompt(
    used_topics: list[str],
    history: list[dict[str, Any]],
    ceo_directives: dict[str, Any] | None = None,
) -> str:
    recent_items = collect_recent_items(used_topics, history, ceo_directives=ceo_directives, lookback_videos=30)
    banned_words = set(HARD_COOLDOWN_ENTITIES)
    for item in recent_items[-18:]:
        banned_words.update(extract_entities(item.replace("-", " ")))

    lines = [
        "STRICT 30-DAY HORROR ANTI-REPETITION LOCK (VIOLATION = AUTOMATIC REJECTION):",
        "- BANNED TROPES & WORDS (NEVER USE): doorbell, 3:12 AM, smart doorbell, " + ", ".join(sorted(banned_words)[:30]),
    ]
    if recent_items:
        lines.append("- Recent stories already published (DO NOT remix or repeat ANY of these):")
        for item in recent_items[-16:]:
            lines.append(f"  * {item}")
    lines.append("- Invent a 100% FRESH setting, object, and psychological twist!")
    return "\n".join(lines)
