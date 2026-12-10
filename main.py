"""The Pancham v5 — Anti-AI-Slop Shield (Visual/Voice Rotation + Gemini Vision) + 30-Day Anti-Repetition Psychological Horror Factory."""

from __future__ import annotations

import argparse
import json
import os
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.anti_repetition import (
    build_strict_ban_prompt,
    check_repetition,
    format_ceo_directives_prompt,
    load_ceo_directives,
    sanitize_title,
    validate_title_clean,
)
from src.anti_slop_engine import inspect_rendered_video_with_vision, pick_horror_creative_package
from src.generate_art import generate_horror_frames
from src.generate_script import generate_horror_story, strip_robotic_outro
from src.generate_voice import generate_horror_voiceover
from src.notify_telegram import _post_telegram, send_failure_alert
from src.render_video import render_horror_video
from src.reply_comments import auto_reply_recent_comments
from src.upload_youtube import get_authenticated_service, upload_short
from src.utils import atomic_write_json, get_logger, safe_read_json
from src.viral_growth_agent import optimize_viral_triggers

logger = get_logger("main")
REPO_ROOT = Path(__file__).resolve().parent


def build_zero_gap_scenes(
    scenes: list[dict[str, Any]],
    img_paths: list[str],
    timings: list[dict[str, float]],
    total_duration: float,
) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for idx, s in enumerate(scenes):
        t_seg = timings[idx + 1] if (idx + 1) < len(timings) else {"start": idx * 5.5, "end": (idx + 1) * 5.5}
        payload.append({"img": img_paths[idx], "caption": s.get("caption") or s["narration"][:60], "start": float(t_seg["start"]), "end": float(t_seg["end"])})
    if payload:
        payload[0]["start"] = 0.0
        for i in range(len(payload) - 1):
            payload[i]["end"] = payload[i + 1]["start"]
        payload[-1]["end"] = float(total_duration)
    return payload


def build_synced_caption_chunks(segments: list[str], timings: list[dict[str, float]], words_per_chunk: int = 4) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    last_idx = len(segments) - 1
    for i, text in enumerate(segments):
        if i >= len(timings):
            break
        words = [w for w in str(text or "").split() if w]
        if not words:
            continue
        seg_start = float(timings[i]["start"])
        seg_dur = max(0.6, float(timings[i]["duration"]))
        groups = [" ".join(words[k : k + words_per_chunk]) for k in range(0, len(words), words_per_chunk)]
        total_chars = max(1, sum(len(g) for g in groups))
        cursor = seg_start
        for g_idx, g in enumerate(groups):
            share = seg_dur * (len(g) / total_chars)
            end_t = seg_start + seg_dur if g_idx == len(groups) - 1 else cursor + share
            chunks.append({"text": g, "start": round(cursor, 2), "end": round(end_t, 2), "isTwist": i == last_idx})
            cursor = end_t
    return chunks


def _refresh_history_views(history: list[dict[str, Any]]) -> None:
    ids = [str(h.get("video_id", "")).strip() for h in history[-20:] if h.get("video_id")]
    if not ids:
        return
    try:
        yt = get_authenticated_service()
        resp = yt.videos().list(part="statistics", id=",".join(ids)).execute()
        stats = {item["id"]: int((item.get("statistics") or {}).get("viewCount", 0)) for item in resp.get("items", [])}
        for h in history:
            if h.get("video_id") in stats:
                h["views"] = stats[h["video_id"]]
    except Exception as exc:
        logger.warning("View stats sync skipped: %s", exc)


def _post_first_engagement_comment(video_id: str, comment_text: str) -> None:
    if not video_id or not comment_text.strip():
        return
    try:
        yt = get_authenticated_service()
        yt.commentThreads().insert(
            part="snippet",
            body={"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": comment_text.strip()}}}},
        ).execute()
        logger.info("Posted eerie first comment on %s", video_id)
    except Exception as exc:
        logger.warning("First comment skipped: %s", exc)


def run_pipeline(dry_run: bool = False) -> None:
    cfg = json.loads((REPO_ROOT / "config.json").read_text(encoding="utf-8"))
    used_topics = safe_read_json(REPO_ROOT / "used_topics.json", default=[])
    if not isinstance(used_topics, list):
        used_topics = []
    history = safe_read_json(REPO_ROOT / "video_history.json", default=[])
    if not isinstance(history, list):
        history = []

    stage = "analytics_and_comments"
    try:
        if not dry_run and history:
            _refresh_history_views(history)
            try:
                auto_reply_recent_comments(history, REPO_ROOT / "replied_comments.json", max_replies_per_run=6, enabled=True)
            except Exception as c_exc:
                logger.warning("Comment auto-reply skipped: %s", c_exc)

        # Load Master Empire CEO Directives + Anti-AI-Slop Creative Package + 30-Day Ban Lock
        ceo_directives = load_ceo_directives(REPO_ROOT / "config" / "ceo_directives.json")
        ceo_block = format_ceo_directives_prompt(ceo_directives)
        ban_block = build_strict_ban_prompt(used_topics, history, ceo_directives)
        creative_pkg = pick_horror_creative_package(history)
        ep_style = creative_pkg["visual_style"]
        ep_voice = creative_pkg["voice_profile"]

        stage = "script"
        story = None
        retry_note = ""
        for s_try in range(1, 4):
            cand = generate_horror_story(
                used_topics=used_topics,
                history=history,
                ceo_directives_block=ceo_block,
                banned_stories_block=ban_block,
                retry_note=retry_note,
            )
            slug = str(cand.get("topic_slug") or cand.get("title") or "")
            is_dup, dup_reason = check_repetition(slug, str(cand.get("title", "")), used_topics, history, ceo_directives)
            title_ok, title_reason = validate_title_clean(str(cand.get("title", "")))
            if not is_dup and title_ok:
                story = cand
                break
            logger.warning(
                "Pre-render Horror Guard REJECTED try %d/3: dup=%s (%s) | title_ok=%s (%s) | title='%s'",
                s_try,
                is_dup,
                dup_reason,
                title_ok,
                title_reason,
                cand.get("title", ""),
            )
            retry_note = (
                f"HARD REJECTION ({dup_reason if is_dup else title_reason}): "
                f"NEVER reuse '{cand.get('title')}' or any doorbell/3:12 AM trope! Write a 100% BRAND-NEW horror concept."
            )
            time.sleep(2.5)

        if story is None:
            raise RuntimeError(f"All 3 horror script drafts failed anti-repetition check: {retry_note}")

        story["title"] = sanitize_title(str(story.get("title", "")))
        scenes = story["scenes"]

        stage = "viral_growth_audit"
        growth = optimize_viral_triggers(
            niche="horror",
            title=story["title"],
            hook=story["hook"],
            script_summary=" ".join(s["narration"] for s in scenes),
            ending_line=story.get("twist_line", ""),
        )
        hook_text = growth.get("upgraded_hook") or story["hook"]
        twist_line = strip_robotic_outro(story.get("twist_line", ""))
        pinned_comment = story.get("pinned_comment") or growth.get("pinned_comment", "")

        stage = "voiceover"
        segments = [hook_text] + [s["narration"] for s in scenes] + ([twist_line] if twist_line else [])
        audio_out = REPO_ROOT / "output" / "narration.mp3"
        voice_meta = generate_horror_voiceover(
            segments=segments,
            mp3_path=audio_out,
            voice=ep_voice["voice"],
            rate=ep_voice["rate"],
            pitch=ep_voice["pitch"],
        )

        stage = "horror_art"
        art_dir = REPO_ROOT / "remotion" / "public" / "art"
        img_paths = generate_horror_frames([s["image_prompt"] for s in scenes], art_dir, visual_style=ep_style)

        timings = voice_meta["timings"]
        scenes_payload = build_zero_gap_scenes(scenes, img_paths, timings, voice_meta["durationSec"])
        captions_payload = build_synced_caption_chunks(segments, timings, words_per_chunk=4)

        stage = "render"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        output_mp4 = REPO_ROOT / "output" / f"horror_short_{stamp}.mp4"
        render_horror_video(
            audio_path=audio_out,
            duration_sec=voice_meta["durationSec"],
            twist_start_sec=voice_meta["twistStartSec"],
            hook_text=hook_text,
            twist_line=twist_line,
            scenes_payload=scenes_payload,
            captions_payload=captions_payload,
            brand_tag=cfg.get("brand_tag", "@ThePancham"),
            output_mp4=output_mp4,
            bgm_volume=float(cfg.get("bgm_volume", 0.20)),
        )

        stage = "vision_inspector"
        vision = inspect_rendered_video_with_vision(output_mp4, title=story["title"], topic=str(story.get("topic_slug", "")))
        if not vision["vision_ok"] and not dry_run:
            raise RuntimeError(f"Gemini Vision Anti-Slop Inspector blocked upload (risk={vision['slop_risk']}): {vision['issues']}")

        if dry_run:
            logger.info("DRY RUN complete: %s | Style=%s | Voice=%s | Vision=%s", output_mp4, ep_style["id"], ep_voice["id"], vision["slop_risk"])
            _post_telegram(
                f"🧪 The Pancham v5 (Anti-Slop) DRY-RUN Ready!\n"
                f"Title: {story['title']}\n"
                f"Pillar: {story.get('pillar')} | Style: {ep_style['id']} | Voice: {ep_voice['id']}\n"
                f"Growth: {growth['viral_score']}/100 | Vision: {vision['slop_risk']} ({vision['score']}/10) | {voice_meta['durationSec']}s"
            )
            return

        stage = "upload"
        wait_min = int(os.environ.get("UNLISTED_WAIT_MINUTES", str(cfg.get("unlisted_wait_minutes", 10))))
        slug = story.get("topic_slug") or story["title"]
        res = upload_short(
            video_path=output_mp4,
            title=story["title"],
            description=story["description"],
            tags=story.get("tags", ["psychological horror", "scary stories", "horror shorts"]),
            privacy_status="public",
            category_id="24",
            made_for_kids=False,
            unlisted_wait_minutes=wait_min,
            schedule_ist_hour=None,
            history=history,
            topic=slug,
            contains_synthetic_media=bool(cfg.get("contains_synthetic_media", False)),
        )
        video_id = res.get("video_id", "")
        video_url = res.get("url") or (f"https://www.youtube.com/shorts/{video_id}" if video_id else "")
        _post_first_engagement_comment(video_id, pinned_comment)

        used_topics.append(slug)
        history.append(
            {
                "video_id": video_id,
                "title": story["title"],
                "pillar": story.get("pillar"),
                "topic": slug,
                "visual_style": ep_style["id"],
                "voice_profile": ep_voice["id"],
                "vision_slop_risk": vision.get("slop_risk", "skipped"),
                "views": 0,
                "published_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        atomic_write_json(REPO_ROOT / "used_topics.json", used_topics[-200:], create_backup=False)
        atomic_write_json(REPO_ROOT / "video_history.json", history[-200:], create_backup=False)

        _post_telegram(
            f"🩸 The Pancham v5 LIVE!\n"
            f"Title: {story['title']}\n"
            f"Pillar: {story.get('pillar')} | Style: {ep_style['id']} | Vision: {vision['slop_risk']}\n"
            f"Score: {growth['viral_score']}/100\nLink: {video_url}"
        )
    except Exception as exc:
        logger.error("Pipeline failed at '%s': %s", stage, exc)
        logger.debug(traceback.format_exc())
        send_failure_alert(stage, str(exc))
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    run_pipeline(dry_run=args.dry_run)
