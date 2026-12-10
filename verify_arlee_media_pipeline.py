#!/usr/bin/env python3
"""Offline payload builder, Decimal cost estimator, and verifier for Arlee Labs media APIs.

Covers:
1. POST https://api.arleelabs.com/v1/images/generations
   - gemini-nano-banana-3 (Nano Banana 3): 1K $0.01008, 2K $0.01512, 4K $0.0339, 8K $0.10206
   - gemini-3.1-flash-image (Nano Banana 2): 1K $0.0201, 2K $0.0303, 4K $0.0453
2. POST https://api.arleelabs.com/v1/videos/generations
   - lancelot-video (Lancelot Video): $0.01 promo / $0.02 post-promo per 10s 720p clip
   - Polling contract: GET https://api.arleelabs.com/v1/videos/generations/{job_id}
3. Strict HTTPS / data:image URL validation, --dry-run payload preview, exact Decimal
   batch cost math, and deterministic offline self-check (0 network calls).
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from email.utils import parsedate_to_datetime
import json
import re
import sys
from typing import Any
from urllib.parse import quote, urlsplit

CANONICAL_API_ORIGIN = "https://api.arleelabs.com"
IMAGES_ENDPOINT = f"{CANONICAL_API_ORIGIN}/v1/images/generations"
VIDEOS_ENDPOINT = f"{CANONICAL_API_ORIGIN}/v1/videos/generations"

IMAGE_RATES_USD: dict[str, dict[str, Decimal]] = {
    "gemini-nano-banana-3": {
        "1K": Decimal("0.01008"),
        "2K": Decimal("0.01512"),
        "4K": Decimal("0.0339"),
        "8K": Decimal("0.10206"),
    },
    "gemini-3.1-flash-image": {
        "1K": Decimal("0.0201"),
        "2K": Decimal("0.0303"),
        "4K": Decimal("0.0453"),
    },
}

VIDEO_MODEL_ID = "lancelot-video"
VIDEO_PROMO_RATE_USD = Decimal("0.01")
VIDEO_POST_PROMO_RATE_USD = Decimal("0.02")
VALID_VIDEO_ASPECT_RATIOS: frozenset[str] = frozenset({"16:9", "9:16"})
MAX_VIDEO_REFERENCE_IMAGES = 10

_CONTROL_OR_SPACE_RE = re.compile(r"[\s\x00-\x1f\x7f]")
_DATA_IMAGE_RE = re.compile(r"^data:image/[A-Za-z0-9.+-]+;base64,[A-Za-z0-9+/=]+$")
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")


@dataclass(frozen=True)
class ImageCostEstimate:
    model: str
    tier: str
    count: int
    unit_usd: Decimal
    total_usd: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "tier": self.tier,
            "count": self.count,
            "unit_usd": str(self.unit_usd),
            "total_usd": str(self.total_usd),
        }


@dataclass(frozen=True)
class VideoCostEstimate:
    model: str
    clip_count: int
    promo_unit_usd: Decimal
    post_promo_unit_usd: Decimal
    promo_total_usd: Decimal
    post_promo_total_usd: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "clip_count": self.clip_count,
            "promo_unit_usd": str(self.promo_unit_usd),
            "post_promo_unit_usd": str(self.post_promo_unit_usd),
            "promo_total_usd": str(self.promo_total_usd),
            "post_promo_total_usd": str(self.post_promo_total_usd),
        }


def validate_media_url(raw_url: str, *, field_name: str = "url") -> str:
    """Validate that a frame or reference URL is a safe https:// URL or base64 image data URI."""
    if not isinstance(raw_url, str):
        raise ValueError(f"{field_name} must be a string.")
    cleaned = raw_url.strip()
    if not cleaned or cleaned != raw_url or _CONTROL_OR_SPACE_RE.search(cleaned):
        raise ValueError(f"{field_name} must be a non-empty URL without whitespace or control chars.")

    if cleaned.startswith("data:"):
        if not _DATA_IMAGE_RE.fullmatch(cleaned):
            raise ValueError(f"{field_name} data URI must be a valid base64 image data URI.")
        return cleaned

    parsed = urlsplit(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"{field_name} must use https:// with a valid hostname.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{field_name} must not embed credentials.")
    return cleaned


def build_video_poll_url(job_id: str) -> str:
    """Build and validate the GET /v1/videos/generations/{job_id} polling URL."""
    if not isinstance(job_id, str) or not _JOB_ID_RE.fullmatch(job_id):
        raise ValueError("job_id must be 1..200 characters matching [A-Za-z0-9_.:-].")
    return f"{VIDEOS_ENDPOINT}/{quote(job_id, safe='')}"


def build_image_payload(
    *,
    model: str,
    prompt: str,
    tier: str = "1K",
    n: int = 1,
) -> dict[str, Any]:
    """Build and validate a POST /v1/images/generations payload."""
    if model not in IMAGE_RATES_USD:
        supported = ", ".join(sorted(IMAGE_RATES_USD))
        raise ValueError(f"Unsupported image model '{model}'. Supported: {supported}.")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string.")
    normalized_tier = str(tier).strip().upper()
    if normalized_tier not in IMAGE_RATES_USD[model]:
        allowed = ", ".join(IMAGE_RATES_USD[model].keys())
        raise ValueError(
            f"Unsupported tier '{tier}' for model '{model}'. Allowed: {allowed}."
        )
    if isinstance(n, bool) or not isinstance(n, int) or n < 1 or n > 10:
        raise ValueError("n must be an integer between 1 and 10.")

    return {
        "model": model,
        "prompt": prompt.strip(),
        "size": normalized_tier,
        "n": n,
    }


def build_video_payload(
    *,
    prompt: str,
    aspect_ratio: str = "9:16",
    image_url: str | None = None,
    last_frame_url: str | None = None,
    reference_images: Sequence[str] | None = None,
    model: str = VIDEO_MODEL_ID,
) -> dict[str, Any]:
    """Build and validate a POST /v1/videos/generations payload for lancelot-video."""
    if model != VIDEO_MODEL_ID:
        raise ValueError(f"Unsupported video model '{model}'. Expected '{VIDEO_MODEL_ID}'.")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string.")
    if aspect_ratio not in VALID_VIDEO_ASPECT_RATIOS:
        allowed = ", ".join(sorted(VALID_VIDEO_ASPECT_RATIOS))
        raise ValueError(f"Invalid aspect_ratio '{aspect_ratio}'. Supported: {allowed}.")

    payload: dict[str, Any] = {
        "model": VIDEO_MODEL_ID,
        "prompt": prompt.strip(),
        "aspect_ratio": aspect_ratio,
    }
    if image_url is not None:
        payload["image_url"] = validate_media_url(image_url, field_name="image_url")
    if last_frame_url is not None:
        payload["last_frame_url"] = validate_media_url(last_frame_url, field_name="last_frame_url")
    if reference_images is not None:
        if isinstance(reference_images, (str, bytes)) or not isinstance(reference_images, Sequence):
            raise ValueError("reference_images must be a sequence of HTTPS image URLs.")
        if len(reference_images) > MAX_VIDEO_REFERENCE_IMAGES:
            raise ValueError(
                f"reference_images accepts at most {MAX_VIDEO_REFERENCE_IMAGES} images."
            )
        validated_refs = [
            validate_media_url(ref, field_name=f"reference_images[{idx}]")
            for idx, ref in enumerate(reference_images)
        ]
        if validated_refs:
            payload["reference_images"] = validated_refs
    return payload


def estimate_image_cost_usd(model: str, tier: str, count: int) -> ImageCostEstimate:
    """Calculate exact Decimal USD cost for Nano Banana 3 or Nano Banana 2 images."""
    if model not in IMAGE_RATES_USD:
        raise KeyError(f"Unknown image model: {model}")
    normalized_tier = str(tier).strip().upper()
    if normalized_tier not in IMAGE_RATES_USD[model]:
        raise KeyError(f"Unknown tier '{tier}' for {model}")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError("count must be a non-negative integer.")

    unit = IMAGE_RATES_USD[model][normalized_tier]
    total = (unit * Decimal(count)).normalize()
    # Keep at least 2 decimal places for clean USD display while preserving exact precision.
    if total == total.to_integral():
        total = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return ImageCostEstimate(
        model=model,
        tier=normalized_tier,
        count=count,
        unit_usd=unit,
        total_usd=total,
    )


def estimate_video_cost_usd(clip_count: int) -> VideoCostEstimate:
    """Calculate exact Decimal USD cost for Lancelot Video promo and post-promo clips."""
    if isinstance(clip_count, bool) or not isinstance(clip_count, int) or clip_count < 0:
        raise ValueError("clip_count must be a non-negative integer.")
    count_dec = Decimal(clip_count)
    promo_total = (count_dec * VIDEO_PROMO_RATE_USD).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    post_total = (count_dec * VIDEO_POST_PROMO_RATE_USD).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return VideoCostEstimate(
        model=VIDEO_MODEL_ID,
        clip_count=clip_count,
        promo_unit_usd=VIDEO_PROMO_RATE_USD,
        post_promo_unit_usd=VIDEO_POST_PROMO_RATE_USD,
        promo_total_usd=promo_total,
        post_promo_total_usd=post_total,
    )


def parse_retry_after_seconds(
    header_value: str | None,
    now_utc: datetime | None = None,
) -> float:
    """Parse HTTP Retry-After header (delta-seconds or HTTP-date) into non-negative seconds."""
    if header_value is None:
        return 0.0
    cleaned = header_value.strip()
    if not cleaned:
        return 0.0
    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return max(0.0, float(cleaned))
    try:
        target_dt = parsedate_to_datetime(cleaned)
    except (TypeError, ValueError):
        return 0.0
    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(tzinfo=timezone.utc)
    ref_now = now_utc or datetime.now(timezone.utc)
    return max(0.0, float((target_dt - ref_now).total_seconds()))


def build_dry_run_plan(
    *,
    model: str,
    prompt: str,
    tier: str = "1K",
    aspect_ratio: str = "9:16",
    count: int = 1,
    image_url: str | None = None,
    last_frame_url: str | None = None,
    reference_images: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Produce a validated --dry-run request plan and USD cost estimate with 0 network calls."""
    if model == VIDEO_MODEL_ID:
        payload = build_video_payload(
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            image_url=image_url,
            last_frame_url=last_frame_url,
            reference_images=reference_images,
        )
        estimate = estimate_video_cost_usd(count)
        return {
            "ok": True,
            "dry_run": True,
            "endpoint": VIDEOS_ENDPOINT,
            "poll_endpoint_template": f"{VIDEOS_ENDPOINT}/{{job_id}}",
            "auth_header": "Authorization: Bearer ${ARLEE_API_KEY}",
            "payload": payload,
            "cost_estimate": estimate.to_dict(),
            "network_calls": 0,
        }

    payload = build_image_payload(model=model, prompt=prompt, tier=tier, n=min(max(count, 1), 10))
    estimate = estimate_image_cost_usd(model, tier, count)
    return {
        "ok": True,
        "dry_run": True,
        "endpoint": IMAGES_ENDPOINT,
        "auth_header": "Authorization: Bearer ${ARLEE_API_KEY}",
        "payload": payload,
        "cost_estimate": estimate.to_dict(),
        "network_calls": 0,
    }


def run_offline_self_check() -> dict[str, Any]:
    """Run deterministic offline checks across image and video builders with 0 network calls."""
    # 1. Nano Banana 3 (1K/2K/4K/8K) and Nano Banana 2 (1K/2K/4K) payloads & exact rates
    nb3_1k = build_image_payload(
        model="gemini-nano-banana-3",
        prompt="Minimalist ceramic mug on pale oak, crisp daylight",
        tier="1K",
    )
    nb3_8k = build_image_payload(
        model="gemini-nano-banana-3",
        prompt="Wide architectural photograph of a timber bridge at sunrise",
        tier="8K",
    )
    nb2_4k = build_image_payload(
        model="gemini-3.1-flash-image",
        prompt="Editorial flat-lay of espresso tools on slate",
        tier="4K",
    )
    assert nb3_1k["model"] == "gemini-nano-banana-3" and nb3_1k["size"] == "1K"
    assert nb3_8k["size"] == "8K"
    assert nb2_4k["model"] == "gemini-3.1-flash-image" and nb2_4k["size"] == "4K"

    # Reject invalid tier (8K on Nano Banana 2)
    rejected_nb2_8k = False
    try:
        build_image_payload(model="gemini-3.1-flash-image", prompt="Test", tier="8K")
    except ValueError:
        rejected_nb2_8k = True
    assert rejected_nb2_8k

    # Verify exact Decimal image rates
    assert estimate_image_cost_usd("gemini-nano-banana-3", "1K", 1).unit_usd == Decimal("0.01008")
    assert estimate_image_cost_usd("gemini-nano-banana-3", "2K", 1).unit_usd == Decimal("0.01512")
    assert estimate_image_cost_usd("gemini-nano-banana-3", "4K", 1).unit_usd == Decimal("0.0339")
    assert estimate_image_cost_usd("gemini-nano-banana-3", "8K", 1).unit_usd == Decimal("0.10206")
    assert estimate_image_cost_usd("gemini-3.1-flash-image", "1K", 1).unit_usd == Decimal("0.0201")
    assert estimate_image_cost_usd("gemini-3.1-flash-image", "2K", 1).unit_usd == Decimal("0.0303")
    assert estimate_image_cost_usd("gemini-3.1-flash-image", "4K", 1).unit_usd == Decimal("0.0453")
    assert estimate_image_cost_usd("gemini-nano-banana-3", "1K", 100).total_usd == Decimal("1.008")

    # 2. Lancelot Video payloads, poll URL, and negative guards
    vid_payload = build_video_payload(
        prompt="Slow pan over sunlit coastal cliffs, natural ocean breeze audio",
        aspect_ratio="16:9",
        image_url="https://cdn.example.invalid/frames/start.png",
        last_frame_url="https://cdn.example.invalid/frames/end.png",
    )
    assert vid_payload["model"] == "lancelot-video"
    assert build_video_poll_url("vid_arlee_001") == "https://api.arleelabs.com/v1/videos/generations/vid_arlee_001"

    rejected_bad_aspect = False
    try:
        build_video_payload(prompt="Test clip", aspect_ratio="4:3")
    except ValueError:
        rejected_bad_aspect = True
    assert rejected_bad_aspect

    rejected_http_frame = False
    try:
        build_video_payload(
            prompt="Unsafe URL",
            aspect_ratio="9:16",
            image_url="http://insecure.example.invalid/start.png",
        )
    except ValueError:
        rejected_http_frame = True
    assert rejected_http_frame

    # 3. Video batch cost math (100 clips -> $1.00 promo / $2.00 post-promo)
    vid_cost_100 = estimate_video_cost_usd(100)
    assert vid_cost_100.promo_total_usd == Decimal("1.00")
    assert vid_cost_100.post_promo_total_usd == Decimal("2.00")

    # 4. Dry-run verification and Retry-After parsing
    dry_plan = build_dry_run_plan(
        model="gemini-nano-banana-3",
        prompt="Clean product hero shot with softbox lighting",
        tier="2K",
        count=10,
    )
    assert dry_plan["endpoint"] == IMAGES_ENDPOINT
    assert dry_plan["network_calls"] == 0
    assert dry_plan["cost_estimate"]["total_usd"] == "0.1512"

    fixed_now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
    assert parse_retry_after_seconds("5", fixed_now) == 5.0
    assert parse_retry_after_seconds("Thu, 10 Dec 2026 12:00:20 GMT", fixed_now) == 20.0

    return {
        "ok": True,
        "images_endpoint": IMAGES_ENDPOINT,
        "videos_endpoint": VIDEOS_ENDPOINT,
        "rates_verified": {
            "gemini_nano_banana_3_1k_usd": "0.01008",
            "gemini_nano_banana_3_2k_usd": "0.01512",
            "gemini_nano_banana_3_4k_usd": "0.0339",
            "gemini_nano_banana_3_8k_usd": "0.10206",
            "gemini_3_1_flash_image_1k_usd": "0.0201",
            "gemini_3_1_flash_image_2k_usd": "0.0303",
            "gemini_3_1_flash_image_4k_usd": "0.0453",
            "lancelot_video_promo_100_clips_usd": str(vid_cost_100.promo_total_usd),
            "lancelot_video_post_promo_100_clips_usd": str(vid_cost_100.post_promo_total_usd),
        },
        "rejected_nb2_8k": rejected_nb2_8k,
        "rejected_bad_aspect": rejected_bad_aspect,
        "rejected_http_frame": rejected_http_frame,
        "dry_run_verified": True,
        "network_calls": 0,
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline payload builder, cost estimator, and verifier for Arlee Labs media APIs."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate inputs, build the API payload, and estimate USD cost without network calls.",
    )
    parser.add_argument(
        "--model",
        choices=("gemini-nano-banana-3", "gemini-3.1-flash-image", "lancelot-video"),
        default="gemini-nano-banana-3",
        help="Target media model ID for --dry-run.",
    )
    parser.add_argument(
        "--prompt",
        default="Minimalist ceramic pour-over coffee dripper on pale oak, crisp daylight",
        help="Generation prompt for --dry-run.",
    )
    parser.add_argument(
        "--tier",
        default="1K",
        help="Resolution tier for image models (1K, 2K, 4K, and 8K for gemini-nano-banana-3).",
    )
    parser.add_argument(
        "--aspect-ratio",
        default="9:16",
        choices=("16:9", "9:16"),
        help="Aspect ratio for lancelot-video.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=1,
        help="Number of images or video clips for cost estimation.",
    )
    parser.add_argument("--image-url", default=None, help="Optional HTTPS start frame URL for lancelot-video.")
    parser.add_argument("--last-frame-url", default=None, help="Optional HTTPS end frame URL for lancelot-video.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.dry_run:
        plan = build_dry_run_plan(
            model=args.model,
            prompt=args.prompt,
            tier=args.tier,
            aspect_ratio=args.aspect_ratio,
            count=args.count,
            image_url=args.image_url,
            last_frame_url=args.last_frame_url,
        )
        print(json.dumps(plan, indent=2, sort_keys=True))
        return 0

    summary = run_offline_self_check()
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
