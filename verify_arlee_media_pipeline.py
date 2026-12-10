#!/usr/bin/env python3
"""Zero-dependency Python 3.10+ media pipeline & hourly-quota batch planner for Arlee Labs.

Defaults to --dry-run (0 network calls). Covers:
- Batch wave planning for Creator / Pro / Business hourly image quotas (125/500/1000),
  monthly video credits (60/150/600), parallel caps (5/15/25), ElevenLabs monthly
  caps (1.5M/3.5M/7M), and Gemini TTS daily caps (500K/1M/2M)
- Validated request builders with Idempotency-Key for:
  - POST /v1/images/generations (Nano Banana 3 / 2.1 / Pro / 2 Lite, ChatGPT Image 2.6)
  - POST /v1/videos/generations + GET /v1/videos/generations/{id} (Gemini Omni 1.2 Flash, Veo 3.1 Lite)
  - POST /v1/audio/speech (ElevenLabs v4, ElevenLabs v4 Turbo, Gemini TTS 3.8 Flash)
- Video job status state machine (queued, running, succeeded, failed, ambiguous)
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
import re
from typing import Any
import uuid

API_ORIGIN = "https://api.arleelabs.com"
IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")

IMAGE_MODELS: tuple[str, ...] = (
    "nano-banana-3",
    "nano-banana-2.1",
    "nano-banana-pro",
    "nano-banana-2-lite",
    "chatgpt-image-2.6-fast",
    "chatgpt-image-2.6-thinking",
)

VIDEO_MODELS: tuple[str, ...] = (
    "gemini-omni-1.2-flash",
    "veo-3.1-lite",
)

SPEECH_MODELS: tuple[str, ...] = (
    "eleven_v4",
    "eleven_v4_turbo",
    "gemini-3.8-flash-tts",
)

VIDEO_TERMINAL_STATES = frozenset({"succeeded", "failed", "ambiguous"})
VIDEO_ACTIVE_STATES = frozenset({"queued", "running"})


@dataclass(frozen=True)
class MediaPlan:
    id: str
    name: str
    beta_price_usd: int
    regular_price_usd: int
    images_per_hour: int
    voice_chars_per_hour: int
    video_credits_per_month: int
    elevenlabs_chars_per_month: int
    gemini_tts_chars_per_day: int
    parallel_jobs: int


MEDIA_PLANS: dict[str, MediaPlan] = {
    "creator": MediaPlan(
        id="creator",
        name="Creator",
        beta_price_usd=39,
        regular_price_usd=79,
        images_per_hour=125,
        voice_chars_per_hour=200_000,
        video_credits_per_month=60,
        elevenlabs_chars_per_month=1_500_000,
        gemini_tts_chars_per_day=500_000,
        parallel_jobs=5,
    ),
    "pro": MediaPlan(
        id="pro",
        name="Pro",
        beta_price_usd=119,
        regular_price_usd=239,
        images_per_hour=500,
        voice_chars_per_hour=500_000,
        video_credits_per_month=150,
        elevenlabs_chars_per_month=3_500_000,
        gemini_tts_chars_per_day=1_000_000,
        parallel_jobs=15,
    ),
    "business": MediaPlan(
        id="business",
        name="Business",
        beta_price_usd=199,
        regular_price_usd=399,
        images_per_hour=1_000,
        voice_chars_per_hour=1_000_000,
        video_credits_per_month=600,
        elevenlabs_chars_per_month=7_000_000,
        gemini_tts_chars_per_day=2_000_000,
        parallel_jobs=25,
    ),
}


def make_idempotency_key(prefix: str = "media") -> str:
    candidate = f"{prefix}-{uuid.uuid4()}"
    if not IDEMPOTENCY_PATTERN.match(candidate):
        raise ValueError(f"Invalid idempotency key prefix: {prefix!r}")
    return candidate


def validate_idempotency_key(key: str) -> str:
    if not IDEMPOTENCY_PATTERN.match(key):
        raise ValueError("Idempotency-Key must match ^[A-Za-z0-9_.:-]{1,128}$")
    return key


def build_image_request(
    model: str,
    prompt: str,
    *,
    size: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    if model not in IMAGE_MODELS:
        raise ValueError(f"Unsupported image model {model!r}; expected one of {IMAGE_MODELS}")
    if not prompt.strip():
        raise ValueError("Image prompt must be non-empty")
    idem = validate_idempotency_key(idempotency_key) if idempotency_key else make_idempotency_key("img")
    body: dict[str, Any] = {"model": model, "prompt": prompt.strip()}
    if size:
        body["size"] = size
    return {
        "method": "POST",
        "url": f"{API_ORIGIN}/v1/images/generations",
        "headers": {
            "Authorization": "Bearer ${ARLEE_API_KEY}",
            "Content-Type": "application/json",
            "Idempotency-Key": idem,
        },
        "body": body,
    }


def build_video_start_request(
    model: str,
    prompt: str,
    *,
    duration_seconds: int | None = None,
    resolution: str | None = None,
    aspect_ratio: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    if model not in VIDEO_MODELS:
        raise ValueError(f"Unsupported video model {model!r}; expected one of {VIDEO_MODELS}")
    if not prompt.strip():
        raise ValueError("Video prompt must be non-empty")
    if duration_seconds is not None and duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")
    idem = validate_idempotency_key(idempotency_key) if idempotency_key else make_idempotency_key("vid")
    body: dict[str, Any] = {"model": model, "prompt": prompt.strip()}
    if duration_seconds is not None:
        body["duration_seconds"] = duration_seconds
    if resolution:
        body["resolution"] = resolution
    if aspect_ratio:
        body["aspect_ratio"] = aspect_ratio
    return {
        "method": "POST",
        "url": f"{API_ORIGIN}/v1/videos/generations",
        "headers": {
            "Authorization": "Bearer ${ARLEE_API_KEY}",
            "Content-Type": "application/json",
            "Idempotency-Key": idem,
        },
        "body": body,
    }


def build_video_poll_request(job_id: str) -> dict[str, Any]:
    cleaned = job_id.strip()
    if not cleaned:
        raise ValueError("job_id must be non-empty")
    return {
        "method": "GET",
        "url": f"{API_ORIGIN}/v1/videos/generations/{cleaned}",
        "headers": {
            "Authorization": "Bearer ${ARLEE_API_KEY}",
            "Accept": "application/json",
        },
    }


def evaluate_video_job(job: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a GET /v1/videos/generations/{id} response."""
    status = job.get("status")
    job_id = job.get("id")
    if not job_id or status not in (VIDEO_ACTIVE_STATES | VIDEO_TERMINAL_STATES):
        raise ValueError(f"Invalid video job payload: {job!r}")

    output_url: str | None = None
    data = job.get("data")
    if isinstance(data, list) and data and isinstance(data[0], dict):
        output_url = data[0].get("url")
    if not output_url and isinstance(job.get("url"), str):
        output_url = job["url"]

    if status == "succeeded":
        if not output_url:
            raise ValueError("Succeeded video job is missing data[0].url / url")
        action = "download"
    elif status == "failed":
        action = "retry_with_new_idempotency_key"
    elif status == "ambiguous":
        action = "halt_and_contact_support"
    else:
        action = "continue_polling"

    return {
        "id": job_id,
        "status": status,
        "terminal": status in VIDEO_TERMINAL_STATES,
        "action": action,
        "output_url": output_url,
    }


def build_speech_request(
    model: str,
    text_input: str,
    *,
    voice: str | None = None,
    response_format: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    if model not in SPEECH_MODELS:
        raise ValueError(f"Unsupported speech model {model!r}; expected one of {SPEECH_MODELS}")
    if not text_input.strip():
        raise ValueError("Speech input text must be non-empty")
    if model == "eleven_v4" and len(text_input) > 200_000:
        raise ValueError("eleven_v4 accepts up to 200,000 characters per request")
    idem = validate_idempotency_key(idempotency_key) if idempotency_key else make_idempotency_key("tts")
    body: dict[str, Any] = {"model": model, "input": text_input}
    if voice:
        body["voice"] = voice
    if response_format:
        body["response_format"] = response_format
    return {
        "method": "POST",
        "url": f"{API_ORIGIN}/v1/audio/speech",
        "headers": {
            "Authorization": "Bearer ${ARLEE_API_KEY}",
            "Content-Type": "application/json",
            "Idempotency-Key": idem,
        },
        "body": body,
    }


def plan_media_batch(
    plan_id: str,
    *,
    images: int = 0,
    videos: int = 0,
    speech_chars: int = 0,
    speech_model: str = "eleven_v4",
) -> dict[str, Any]:
    """Build an hourly wave schedule respecting plan quotas, parallel caps, and service caps."""
    key = plan_id.lower()
    if key not in MEDIA_PLANS:
        raise ValueError(f"Unknown plan {plan_id!r}; choose from {sorted(MEDIA_PLANS)}")
    if min(images, videos, speech_chars) < 0:
        raise ValueError("Batch counts must be non-negative")
    if speech_model not in SPEECH_MODELS:
        raise ValueError(f"Unsupported speech model {speech_model!r}")

    plan = MEDIA_PLANS[key]
    image_hours = math.ceil(images / plan.images_per_hour) if images else 0
    image_waves_per_full_hour = math.ceil(plan.images_per_hour / plan.parallel_jobs)
    image_schedule = []
    remaining_images = images
    for hour_idx in range(1, image_hours + 1):
        batch_size = min(remaining_images, plan.images_per_hour)
        remaining_images -= batch_size
        image_schedule.append(
            {
                "utc_hour_slot": hour_idx,
                "images_in_hour": batch_size,
                "max_concurrent": min(plan.parallel_jobs, batch_size),
                "parallel_waves": math.ceil(batch_size / plan.parallel_jobs),
            }
        )

    speech_hours = math.ceil(speech_chars / plan.voice_chars_per_hour) if speech_chars else 0
    is_elevenlabs = speech_model.startswith("eleven_")
    if is_elevenlabs:
        service_cap_window = "month"
        service_cap_limit = plan.elevenlabs_chars_per_month
    else:
        service_cap_window = "day"
        service_cap_limit = plan.gemini_tts_chars_per_day

    return {
        "plan": plan.name,
        "beta_price_usd": plan.beta_price_usd,
        "regular_price_usd": plan.regular_price_usd,
        "parallel_jobs_cap": plan.parallel_jobs,
        "images": {
            "total": images,
            "hourly_quota": plan.images_per_hour,
            "utc_hours_required": image_hours,
            "waves_per_full_hour": image_waves_per_full_hour,
            "hourly_schedule": image_schedule,
        },
        "video": {
            "requested_credits": videos,
            "monthly_credits_cap": plan.video_credits_per_month,
            "remaining_credits_after_batch": plan.video_credits_per_month - videos,
            "fits_monthly_allowance": videos <= plan.video_credits_per_month,
            "max_concurrent_jobs": min(plan.parallel_jobs, videos) if videos else 0,
        },
        "speech": {
            "model": speech_model,
            "requested_chars": speech_chars,
            "hourly_voice_quota": plan.voice_chars_per_hour,
            "utc_hours_required": speech_hours,
            "service_cap_window": service_cap_window,
            "service_cap_limit": service_cap_limit,
            "fits_service_cap": speech_chars <= service_cap_limit,
        },
    }


def run_dry_run(args: argparse.Namespace) -> dict[str, Any]:
    schedule = plan_media_batch(
        args.plan,
        images=args.images,
        videos=args.videos,
        speech_chars=args.speech_chars,
        speech_model=args.speech_model,
    )
    sample_requests = {
        "image_nano_banana_3": build_image_request(
            "nano-banana-3",
            "Editorial studio still life of brushed aluminum headphones on travertine",
            size="1024x1024",
        ),
        "video_start_gemini_omni": build_video_start_request(
            "gemini-omni-1.2-flash",
            "Paper boat drifting down a rain-slicked cobblestone street at dusk",
            duration_seconds=8,
            resolution="720p",
        ),
        "video_poll": build_video_poll_request("vid_job_demo_001"),
        "speech_eleven_v4": build_speech_request(
            args.speech_model,
            "Welcome to Arlee Labs. Hourly quotas reset at the top of every hour UTC.",
            response_format="mp3",
        ),
    }
    sample_poll_states = {
        "running": evaluate_video_job({"id": "vid_job_demo_001", "status": "running"}),
        "succeeded": evaluate_video_job(
            {
                "id": "vid_job_demo_001",
                "status": "succeeded",
                "data": [{"url": "https://api.arleelabs.com/files/demo.mp4"}],
            }
        ),
        "ambiguous": evaluate_video_job({"id": "vid_job_demo_002", "status": "ambiguous"}),
    }

    return {
        "mode": "dry-run",
        "network_calls": 0,
        "batch_plan": schedule,
        "sample_requests": sample_requests,
        "sample_video_poll_states": sample_poll_states,
        "status": "ok",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Plan Arlee Labs image/video/speech batches and verify request payloads offline."
    )
    parser.add_argument("--plan", default="pro", choices=sorted(MEDIA_PLANS), help="Subscription plan")
    parser.add_argument("--images", type=int, default=650, help="Images to generate across UTC hours")
    parser.add_argument("--videos", type=int, default=30, help="Monthly video credits to schedule")
    parser.add_argument("--speech-chars", type=int, default=300_000, help="Voice characters to synthesize")
    parser.add_argument("--speech-model", default="eleven_v4", choices=SPEECH_MODELS, help="Speech model ID")
    parser.add_argument("--dry-run", action="store_true", default=True, help="Offline validation (default, 0 network calls)")
    args = parser.parse_args(argv)

    print(json.dumps(run_dry_run(args), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
