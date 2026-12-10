#!/usr/bin/env python3
"""Offline unit tests for verify_arlee_media_pipeline.py (0 network calls)."""

from io import StringIO
import json
import unittest
from unittest.mock import patch

import verify_arlee_media_pipeline as mod


class TestArleeMediaPipeline(unittest.TestCase):
    def test_plan_wave_math_creator_pro_business(self) -> None:
        creator = mod.plan_media_batch("creator", images=300, videos=60, speech_chars=400_000, speech_model="eleven_v4")
        self.assertEqual(creator["images"]["utc_hours_required"], 3)
        self.assertEqual([h["images_in_hour"] for h in creator["images"]["hourly_schedule"]], [125, 125, 50])
        self.assertEqual(creator["images"]["hourly_schedule"][0]["parallel_waves"], 25)
        self.assertTrue(creator["video"]["fits_monthly_allowance"])
        self.assertEqual(creator["speech"]["service_cap_window"], "month")
        self.assertEqual(creator["speech"]["service_cap_limit"], 1_500_000)
        self.assertTrue(creator["speech"]["fits_service_cap"])

        pro = mod.plan_media_batch("pro", images=500, videos=151, speech_chars=1_200_000, speech_model="gemini-3.8-flash-tts")
        self.assertEqual(pro["images"]["utc_hours_required"], 1)
        self.assertFalse(pro["video"]["fits_monthly_allowance"])
        self.assertEqual(pro["speech"]["service_cap_window"], "day")
        self.assertEqual(pro["speech"]["service_cap_limit"], 1_000_000)
        self.assertFalse(pro["speech"]["fits_service_cap"])

        biz = mod.plan_media_batch("business", images=2_000, videos=600, speech_chars=7_000_000, speech_model="eleven_v4_turbo")
        self.assertEqual(biz["images"]["utc_hours_required"], 2)
        self.assertEqual(biz["parallel_jobs_cap"], 25)
        self.assertTrue(biz["video"]["fits_monthly_allowance"])
        self.assertTrue(biz["speech"]["fits_service_cap"])

    def test_request_builders_and_idempotency(self) -> None:
        img = mod.build_image_request("nano-banana-2.1", "Sunset lighthouse", idempotency_key="img-batch-1")
        self.assertEqual(img["url"], "https://api.arleelabs.com/v1/images/generations")
        self.assertEqual(img["headers"]["Idempotency-Key"], "img-batch-1")

        vid = mod.build_video_start_request("veo-3.1-lite", "Drone flight over alpine lake", duration_seconds=6)
        self.assertEqual(vid["url"], "https://api.arleelabs.com/v1/videos/generations")
        self.assertIn("Idempotency-Key", vid["headers"])

        poll = mod.build_video_poll_request("vid_999")
        self.assertEqual(poll["method"], "GET")
        self.assertEqual(poll["url"], "https://api.arleelabs.com/v1/videos/generations/vid_999")

        tts = mod.build_speech_request("gemini-3.8-flash-tts", "Hello world")
        self.assertEqual(tts["url"], "https://api.arleelabs.com/v1/audio/speech")

        with self.assertRaises(ValueError):
            mod.build_image_request("veo-3.1-lite", "wrong kind")
        with self.assertRaises(ValueError):
            mod.build_video_start_request("nano-banana-3", "wrong kind")
        with self.assertRaises(ValueError):
            mod.build_speech_request("eleven_v4", "x" * 200_001)

    def test_video_job_state_machine(self) -> None:
        self.assertEqual(mod.evaluate_video_job({"id": "1", "status": "queued"})["action"], "continue_polling")
        self.assertEqual(mod.evaluate_video_job({"id": "1", "status": "failed"})["action"], "retry_with_new_idempotency_key")
        self.assertEqual(mod.evaluate_video_job({"id": "1", "status": "ambiguous"})["action"], "halt_and_contact_support")
        done = mod.evaluate_video_job({"id": "1", "status": "succeeded", "data": [{"url": "https://cdn.example/v.mp4"}]})
        self.assertTrue(done["terminal"])
        self.assertEqual(done["action"], "download")
        self.assertEqual(done["output_url"], "https://cdn.example/v.mp4")

        with self.assertRaises(ValueError):
            mod.evaluate_video_job({"id": "1", "status": "succeeded"})

    def test_dry_run_cli(self) -> None:
        buf = StringIO()
        with patch("sys.stdout", buf):
            code = mod.main(["--plan", "creator", "--images", "250", "--videos", "20"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["mode"], "dry-run")
        self.assertEqual(data["network_calls"], 0)
        self.assertEqual(data["status"], "ok")


if __name__ == "__main__":
    unittest.main()
