# Arlee Labs Image & Video Starter (`POST /v1/images/generations` & `/v1/videos/generations`)

Zero-dependency Python 3.10+ stdlib payload builder, exact `Decimal` USD cost estimator, and offline verifier for generating images (**Nano Banana 3** `gemini-nano-banana-3` and **Nano Banana 2** `gemini-3.1-flash-image`) and asynchronous videos (**Lancelot Video** `lancelot-video`) through **Arlee Labs** (`https://api.arleelabs.com/v1`).

## Canonical Links & Documentation

- **Website:** [https://arleelabs.com](https://arleelabs.com)
- **Nano Banana API Guide:** [https://arleelabs.com/nano-banana-api](https://arleelabs.com/nano-banana-api)
- **Nano Banana Pricing Comparison:** [https://arleelabs.com/compare/nano-banana-pricing](https://arleelabs.com/compare/nano-banana-pricing)
- **GPT Image Pricing Comparison:** [https://arleelabs.com/compare/gpt-image-pricing](https://arleelabs.com/compare/gpt-image-pricing)
- **Grok Image Pricing Comparison:** [https://arleelabs.com/compare/grok-image-pricing](https://arleelabs.com/compare/grok-image-pricing)
- **Live Model Catalog (138 models):** [https://arleelabs.com/models](https://arleelabs.com/models)
- **API Reference:** [https://arleelabs.com/docs/api-reference](https://arleelabs.com/docs/api-reference)
- **Public OpenAPI Specification:** [https://arleelabs.com/api/public/openapi.json](https://arleelabs.com/api/public/openapi.json)

---

## Verified Endpoints & Published USD Rates

### Image Generation (`POST https://api.arleelabs.com/v1/images/generations`)

| Model | Exact Model ID | `1K` | `2K` | `4K` | `8K` |
|---|---|---|---|---|---|
| **Nano Banana 3** | `gemini-nano-banana-3` | **$0.01008** | **$0.01512** | **$0.0339** | **$0.10206** |
| **Nano Banana 2** | `gemini-3.1-flash-image` | **$0.0201** | **$0.0303** | **$0.0453** | — |

### Video Generation (`POST https://api.arleelabs.com/v1/videos/generations`)

| Model | Exact Model ID | Format & Audio | Promo Rate (USD) | Post-Promo Rate (USD) |
|---|---|---|---|---|
| **Lancelot Video** | `lancelot-video` | 10s 720p (`16:9` or `9:16`) with native audio | **$0.01** / clip | **$0.02** / clip |

Poll asynchronous video jobs via `GET https://api.arleelabs.com/v1/videos/generations/{job_id}` using `Authorization: Bearer $ARLEE_API_KEY`.

> **Billing & Operator:** Customers pay by card in USD against one prepaid balance. Arlee Labs is operated by Arlee, LLC, 2810 N Church St, STE 91730, Wilmington, DE 19802, USA (`admin@arleelabs.com`).

---

## Quickstart (`curl`)

### 1. Nano Banana 3 Image Generation (`1K`)

```bash
curl -sS https://api.arleelabs.com/v1/images/generations \
  -H "Authorization: Bearer $ARLEE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gemini-nano-banana-3",
    "prompt": "Minimalist ceramic pour-over coffee dripper on pale oak, crisp daylight, product photography",
    "size": "1K",
    "n": 1
  }'
```

### 2. Lancelot Video Generation (`9:16` with native audio)

```bash
curl -sS https://api.arleelabs.com/v1/videos/generations \
  -H "Authorization: Bearer $ARLEE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "lancelot-video",
    "prompt": "Slow dolly shot of steam rising from fresh espresso, warm morning window light, gentle ambient sound",
    "aspect_ratio": "9:16"
  }'
```

---

## Offline Verifier, Cost Estimator & `--dry-run` CLI (`verify_arlee_media_pipeline.py`)

Run the zero-dependency Python 3.10+ stdlib tool to validate image and video payloads, check HTTPS media URLs, compute exact `Decimal` USD batch costs, and preview requests with `--dry-run` and **zero network calls**:

```bash
# Default offline self-check (0 network calls, prints JSON with "ok": true)
python3 -B verify_arlee_media_pipeline.py

# Dry-run Nano Banana 3 image request + exact USD cost estimate
python3 -B verify_arlee_media_pipeline.py --dry-run \
  --model gemini-nano-banana-3 \
  --tier 4K \
  --count 10 \
  --prompt "Architectural concrete pavilion at dusk, warm interior glow"

# Dry-run Lancelot Video request + promo/post-promo USD cost estimate
python3 -B verify_arlee_media_pipeline.py --dry-run \
  --model lancelot-video \
  --aspect-ratio 9:16 \
  --count 100 \
  --prompt "Vertical product showcase of running shoes on wet asphalt, crisp foley audio"
```
