"""The Pancham v3 — 9-Skill + Kallaway Storytelling Psychological Horror Shorts Factory."""

from __future__ import annotations

import argparse
import json
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.generate_art import generate_horror_frames
from src.generate_script import generate_horror_story
from src.generate_voice import generate_horror_voiceover
from src.hybrid_video_engine import upgrade_hero_scenes_to_video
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

        stage = "script"
        story = generate_horror_story(used_topics, history=history)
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
        twist_line = story.get("twist_line", "")
        pinned_comment = story.get("pinned_comment") or growth.get("pinned_comment", "")

        stage = "voiceover"
        segments = [hook_text] + [s["narration"] for s in scenes] + [twist_line]
        audio_out = REPO_ROOT / "output" / "narration.mp3"
        voice_meta = generate_horror_voiceover(
            segments=segments,
            mp3_path=audio_out,
            voice=cfg.get("voice", "en-US-ChristopherNeural"),
            rate=cfg.get("voice_rate", "-12%"),
            pitch=cfg.get("voice_pitch", "-10Hz"),
        )

        stage = "horror_art"
        art_dir = REPO_ROOT / "remotion" / "public" / "art"
        img_paths = generate_horror_frames([s["image_prompt"] for s in scenes], art_dir)

        timings = voice_meta["timings"]
        scenes_payload = build_zero_gap_scenes(scenes, img_paths, timings, voice_meta["durationSec"])
        captions_payload = build_synced_caption_chunks(segments, timings, words_per_chunk=4)

        stage = "hybrid_ai_video"
        hybrid_meta = upgrade_hero_scenes_to_video(
            scenes_payload=scenes_payload,
            scenes_meta=scenes,
            public_dir=REPO_ROOT / "remotion" / "public",
            max_hero=2,
            repo_root=REPO_ROOT,
        )
        logger.info("Hybrid Video Engine result: %s", hybrid_meta)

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

        if dry_run:
            logger.info("DRY RUN complete: %s", output_mp4)
            _post_telegram(
                f"🧪 The Pancham v3 (9-Skill) DRY-RUN Ready!\n"
                f"Title: {story['title']}\n"
                f"Growth Score: {growth['viral_score']}/100 | Duration: {voice_meta['durationSec']}s"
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
        history.append({"video_id": video_id, "title": story["title"], "pillar": story.get("pillar"), "topic": slug, "views": 0, "published_at": datetime.now(timezone.utc).isoformat()})
        atomic_write_json(REPO_ROOT / "used_topics.json", used_topics[-200:], create_backup=False)
        atomic_write_json(REPO_ROOT / "video_history.json", history[-200:], create_backup=False)

        _post_telegram(f"🩸 The Pancham (9-Skill) LIVE!\nTitle: {story['title']}\nScore: {growth['viral_score']}/100\nLink: {video_url}")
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
