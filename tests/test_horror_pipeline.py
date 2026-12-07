"""Unit tests for The Pancham Horror Shorts Factory v2."""

import tempfile
import unittest
from pathlib import Path

from main import build_synced_caption_chunks, build_zero_gap_scenes
from src.generate_art import _clean_prompt
from src.generate_script import HORROR_PILLARS
from src.generate_voice import _clean_tts_text
from src.render_video import build_eerie_horror_drone, pick_bgm_track


class TestHorrorFactoryV2(unittest.TestCase):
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
        segs = ["My smart doorbell rang at 3 AM.", "Someone walked out of my front door."]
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



    def test_sanitize_no_yes_or_no_blocks_robotic_cta(self):
        from src.viral_growth_agent import sanitize_no_yes_or_no
        self.assertEqual(sanitize_no_yes_or_no("Comment yes or no and subscribe!", "Which clue gave it away?"), "Which clue gave it away?")
        self.assertEqual(sanitize_no_yes_or_no("Would you open it? Yes or no?", "fallback"), "Would you open it?")


if __name__ == "__main__":
    unittest.main()
