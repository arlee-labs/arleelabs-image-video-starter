# Arlee Labs — Image, Video & Voice Media Pipeline Starter

## Try it offline

Run the media planner tests before building a batch.

```sh
python3 -B -m unittest discover -s .
```

![Excerpt from the offline run](offline-preview.png)

[Compare plan limits](https://arleelabs.com/pricing?utm_source=github&utm_medium=readme&utm_campaign=arleelabs-image-video-starter&utm_content=quickstart)

Zero-dependency Python 3.10+ media pipeline builder, payload validator, and hourly-quota batch planner for **Arlee Labs** (`https://api.arleelabs.com`).

Built for high-volume creative automation on a flat monthly subscription with clear hourly image/voice quotas, monthly video credits, and explicit parallel job caps.

## Quick Verification (Offline by Default)

`verify_arlee_media_pipeline.py` defaults to `--dry-run` (zero network requests, zero API keys needed):

```bash
python3 verify_arlee_media_pipeline.py
python3 verify_arlee_media_pipeline.py --plan pro --images 1200 --videos 45 --speech-chars 400000 --speech-model eleven_v4
python3 -m unittest discover -s . -p "test_*.py" -v
```

## Included Media Models (Live Catalog)

| Modality | Endpoint | Live Model IDs |
| --- | --- | --- |
| **Images (6)** | `POST /v1/images/generations` | `nano-banana-3`, `nano-banana-2.1`, `nano-banana-pro`, `nano-banana-2-lite`, `chatgpt-image-2.6-fast`, `chatgpt-image-2.6-thinking` |
| **Video (2)** | `POST /v1/videos/generations` + `GET /v1/videos/generations/{id}` | `gemini-omni-1.2-flash`, `veo-3.1-lite` |
| **Voice (3)** | `POST /v1/audio/speech` | `eleven_v4`, `eleven_v4_turbo`, `gemini-3.8-flash-tts` |

## Plan Quotas & Concurrency Caps

- **Trial:** 3 days for `$5` · **Beta seats:** up to 10 beta seats at a time (beta price locked while subscribed) · Card via Stripe in USD.
- **Resets:** hourly image and voice quotas reset at the top of every hour (UTC). Video credits renew monthly on your billing date and do not roll over.

| Plan | Beta | Regular | Images / hr | Voice chars / hr | ElevenLabs / mo | Gemini TTS / day | Video credits / mo | Parallel jobs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Creator** | `$39/mo` | `$79/mo` | `125` | `200,000` | `1,500,000` | `500,000` | `60` | `5` |
| **Pro** | `$119/mo` | `$239/mo` | `500` | `500,000` | `3,500,000` | `1,000,000` | `150` | `15` |
| **Business** | `$199/mo` | `$399/mo` | `1,000` | `1,000,000` | `7,000,000` | `2,000,000` | `600` | `25` |

## Async Video Job Lifecycle & Safe Retries

1. Start a job with `POST https://api.arleelabs.com/v1/videos/generations` and a unique `Idempotency-Key` (`^[A-Za-z0-9_.:-]{1,128}$`). The API answers `202 Accepted` with `{ "id": "...", "status": "queued" }`.
2. Poll `GET https://api.arleelabs.com/v1/videos/generations/{id}` until `status` reaches a terminal state:
   - `succeeded`: retrieve the output URL from `data[0].url` (or `url`).
   - `failed`: safe to start a new job with a new `Idempotency-Key`.
   - `ambiguous`: outcome could not be confirmed; contact `admin@arleelabs.com` before retrying so credits are not double-spent.
3. On HTTP `429`, read `Retry-After` (seconds) and `error.resets_at` (ISO-8601 UTC) before starting the next wave.

## Links

- [Pricing & Limits](https://arleelabs.com/pricing?utm_source=github&utm_medium=readme&utm_campaign=arleelabs-image-video-starter&utm_content=guide)
- [API Reference](https://arleelabs.com/docs/api-reference?utm_source=github&utm_medium=readme&utm_campaign=arleelabs-image-video-starter&utm_content=guide)
- [Public OpenAPI 3.1](https://arleelabs.com/api/public/openapi.json?utm_source=github&utm_medium=readme&utm_campaign=arleelabs-image-video-starter&utm_content=guide)
- [MCP Guide](https://arleelabs.com/docs/mcp?utm_source=github&utm_medium=readme&utm_campaign=arleelabs-image-video-starter&utm_content=guide)
- [FAQ](https://arleelabs.com/faq?utm_source=github&utm_medium=readme&utm_campaign=arleelabs-image-video-starter&utm_content=guide) · [Contact](https://arleelabs.com/contact?utm_source=github&utm_medium=readme&utm_campaign=arleelabs-image-video-starter&utm_content=guide)

Operated by **Arlee, LLC**, 2810 N Church St, STE 91730, Wilmington, DE 19802, USA (`admin@arleelabs.com`).
