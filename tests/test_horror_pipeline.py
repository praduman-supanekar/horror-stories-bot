"""Unit tests for The Pancham Horror Shorts Factory v5 (Anti-Repetition + Anti-AI-Slop + Pillar Rotation)."""

import os
import tempfile
import unittest
from pathlib import Path

from main import build_synced_caption_chunks, build_zero_gap_scenes
from src.anti_repetition import check_repetition, sanitize_title, validate_title_clean
from src.anti_slop_engine import inspect_rendered_video_with_vision, pick_horror_creative_package
from src.generate_art import _clean_prompt, _get_cf_accounts
from src.generate_script import HORROR_PILLARS, choose_pillar_rotated
from src.generate_voice import _clean_tts_text
from src.render_video import build_eerie_horror_drone, pick_bgm_track


class TestHorrorFactoryV5(unittest.TestCase):
    def test_five_horror_pillars_configured(self) -> None:
        self.assertEqual(len(HORROR_PILLARS), 5)

    def test_zero_gap_scene_boundaries_prevent_flashing(self) -> None:
        scenes = [{"narration": f"Scene {i}"} for i in range(6)]
        imgs = [f"art/scene_{i+1}.jpg" for i in range(6)]
        timings = [{"start": i * 5.0, "end": i * 5.0 + 4.6, "duration": 4.6} for i in range(8)]
        payload = build_zero_gap_scenes(scenes, imgs, timings, 42.0)
        self.assertEqual(payload[0]["start"], 0.0)
        self.assertEqual(payload[-1]["end"], 42.0)
        for i in range(len(payload) - 1):
            self.assertEqual(payload[i]["end"], payload[i + 1]["start"])

    def test_live_caption_chunker_marks_final_twist(self) -> None:
        segs = ["My baby monitor clicked at 2 AM.", "Someone whispered from inside the closet."]
        timings = [{"start": 0.0, "end": 3.0, "duration": 3.0}, {"start": 3.5, "end": 7.0, "duration": 3.5}]
        chunks = build_synced_caption_chunks(segs, timings, words_per_chunk=4)
        self.assertGreaterEqual(len(chunks), 4)
        self.assertFalse(chunks[0]["isTwist"])
        self.assertTrue(chunks[-1]["isTwist"])

    def test_bgm_picker_and_drone_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bgm = Path(td) / "bgm"
            bgm.mkdir()
            self.assertIsNone(pick_bgm_track(bgm))
            track = bgm / "the_awakening.mp3"
            track.write_bytes(b"ID3" + b"\x00" * 10000)
            self.assertEqual(pick_bgm_track(bgm), track)
            wav_out = Path(td) / "drone.wav"
            build_eerie_horror_drone(12.0, 9.0, wav_out)
            self.assertGreater(wav_out.stat().st_size, 50_000)

    def test_prompt_and_tts_sanitization(self) -> None:
        self.assertGreater(len(_clean_prompt("")), 20)
        self.assertEqual(_clean_tts_text("Don\u2019t look back\u2014run!"), "Don't look back, run!")

    def test_doorbell_and_312_am_hard_blocked(self) -> None:
        is_dup, reason = check_repetition(
            "312-am-doorbell-alert",
            "The 3:12 AM Doorbell Alert That Wasn't a Visitor 😱 #Shorts",
            used_topics=[],
            history=[],
        )
        self.assertTrue(is_dup)
        self.assertIn("hard_cooldown_trope", reason)

        is_dup2, _ = check_repetition(
            "empty-14th-floor-elevator",
            "The Hotel Elevator Stopped on Floor 14 at 2:19 AM 😨 #Shorts",
            used_topics=[],
            history=[],
        )
        self.assertFalse(is_dup2)

    def test_pillar_rotation_never_repeats_smart_home_dread_twice_in_a_row(self) -> None:
        hist = [{"pillar": "smart_home_dread", "views": 9999}]
        for _ in range(25):
            self.assertNotEqual(choose_pillar_rotated(hist), "smart_home_dread")

    def test_horror_creative_package_rotates_styles_and_voices(self) -> None:
        hist = [
            {"visual_style": "cinematic_noir_35mm", "voice_profile": "christopher_dread"},
            {"visual_style": "analog_cctv_dread", "voice_profile": "brian_quiet"},
        ]
        pkg = pick_horror_creative_package(hist)
        self.assertNotIn(pkg["visual_style"]["id"], {"cinematic_noir_35mm", "analog_cctv_dread"})
        self.assertEqual(pkg["voice_profile"]["id"], "andrew_noir")

    def test_title_sanitizer_and_three_cf_accounts(self) -> None:
        self.assertFalse(validate_title_clean("smart_home_dread Alert #Shorts")[0])
        clean = sanitize_title("smart_home_dread Alert")
        self.assertNotIn("_", clean)
        self.assertTrue(clean.endswith("#Shorts"))

        backup = {k: os.environ.get(k) for k in (
            "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
            "CLOUDFLARE_ACCOUNT_ID_2", "CLOUDFLARE_API_TOKEN_2",
            "CLOUDFLARE_ACCOUNT_ID_3", "CLOUDFLARE_API_TOKEN_3",
        )}
        try:
            for suf in ("", "_2", "_3"):
                os.environ[f"CLOUDFLARE_ACCOUNT_ID{suf}"] = f"a{suf}"
                os.environ[f"CLOUDFLARE_API_TOKEN{suf}"] = f"t{suf}"
            self.assertEqual(len(_get_cf_accounts()), 3)
        finally:
            for k, v in backup.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_vision_inspector_skips_cleanly_offline(self) -> None:
        old_g = os.environ.pop("GEMINI_API_KEY", None)
        try:
            res = inspect_rendered_video_with_vision(Path("/nonexistent/h.mp4"), "Test #Shorts", "test-slug")
            self.assertTrue(res["vision_ok"])
            self.assertEqual(res["slop_risk"], "skipped")
        finally:
            if old_g is not None:
                os.environ["GEMINI_API_KEY"] = old_g


    def test_v51_seamless_loop_strips_yes_or_no_subscribe_outro(self):
        from src.generate_script import strip_robotic_outro
        dirty = "Then the baby monitor clicked again, from inside my closet. Would you have opened that door? Comment YES or NO and subscribe!"
        cleaned = strip_robotic_outro(dirty)
        self.assertIn("inside my closet", cleaned)
        self.assertNotIn("subscribe", cleaned.lower())
        self.assertNotIn("yes or no", cleaned.lower())


if __name__ == "__main__":
    unittest.main()
