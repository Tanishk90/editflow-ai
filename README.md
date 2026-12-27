# EditFlow AI

Full-stack AI video editing SaaS built with **Next.js (TypeScript + Tailwind CSS)**, **FastAPI (Python)**, **PostgreSQL**, **Redis + Python Worker**, **FFmpeg**, **Private S3-compatible Storage**, and **Razorpay Subscriptions**.

Users upload MP4, MOV, or WebM videos up to 20 minutes long, describe edits in natural language, review and edit a validated JSON plan with exact minute-cost disclosure, approve rendering in a background Redis worker, compare before/after video previews, and download the finished MP4 via time-limited signed URLs.

---

## Architecture & Key Safeguards

- **Validated JSON Editing Plan (Zero Model Shell Execution):** The configurable AI planner (`openai`, `anthropic`, `gemini`, or `local` deterministic fallback) outputs a strict Pydantic `EditPlan` schema. `ffmpeg_renderer.py` deterministically constructs parameterized FFmpeg commands using `subprocess.run([...])` with list arguments. Unsupported requests (e.g., deepfakes, 3D CGI, object removal) are flagged with explanations and supported alternatives.
- **Supported Editing Features:**
  1. Trim start/end and cut selected timestamp sections
  2. Detect and remove long pauses (`silencedetect`)
  3. Generate timed subtitles (OpenAI Whisper or local speech-activity captions) with editable font size and position (`libass`)
  4. Titles, timed text overlays, and user-uploaded logo overlays
  5. Aspect ratio cropping (`9:16`, `16:9`, `1:1`) with focus selection
  6. Volume control, FFT noise reduction (`afftdn`), and loudness normalization (`loudnorm`)
  7. User-uploaded background music mixing with independent volume controls
  8. Cut transitions (`crossfade`, `fade_black`, `dissolve` via `xfade` / `acrossfade`)
- **Minute Accounting & Concurrency:**
  - Minutes are counted from source video duration for each render.
  - Approval uses an `idempotency_key` to prevent duplicate charges.
  - Minutes are atomically **reserved** (`SELECT ... FOR UPDATE`), **deducted** once on completion (enforced by a PostgreSQL partial unique index on `minute_ledger`), and **released** if rendering fails.
  - Failed jobs can be retried without double-charging.
- **Subscriptions & Webhooks:**
  - Launch plans in INR (`free_trial` ₹0 / 1 watermarked preview up to 2 min, `starter` ₹499 / 60 min, `creator` ₹999 / 150 min, `pro` ₹1,999 / 400 min), editable from the Admin Console.
  - Razorpay HMAC-SHA256 signature verification, webhook event deduplication (`webhook_events.event_id`), and strict separation between `test` and `live` payment modes.
- **Privacy & Retention:** Private S3 storage with time-limited presigned URLs, strict per-user project ownership checks, instant project deletion, configurable auto-deletion retention (`retention_days`), and zero training on customer videos.

---

## Local Setup

### 1. Prerequisites
- **Node.js 20+** and **npm**
- **Python 3.11+** (or `uv`)
- **PostgreSQL 15+**
- **Redis 7+**
- **FFmpeg** built with `libass` and `libfreetype` (on macOS: `brew install ffmpeg-full redis`)

### 2. Environment Variables

Copy `.env.example` to `.env` at the repository root and `frontend/.env.example` to `frontend/.env.local`:

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env.local
```

| Variable | Description | Test/Dev Default |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string | `postgresql+psycopg://editflow:editflow@localhost:5433/editflow` |
| `REDIS_URL` | Redis connection URL | `redis://localhost:6379/0` |
| `SECRET_KEY` | JWT & local signed storage HMAC secret | Required in prod |
| `FFMPEG_BIN` / `FFPROBE_BIN` | Paths to FFmpeg/FFprobe binaries | `ffmpeg` / `ffprobe` (or `/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg` on macOS) |
| `S3_MODE` | `local` (built-in signed local object store) or `s3` | `local` |
| `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | Private S3 / Cloudflare R2 / MinIO credentials | Required when `S3_MODE=s3` |
| `AI_PROVIDER` | `auto`, `openai`, `anthropic`, `gemini`, or `local` | `auto` (uses `local` NLP parser if no API key supplied) |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | Optional LLM / Whisper API keys (kept server-side) | Optional in dev |
| `STT_PROVIDER` | `auto`, `openai`, or `local` | `auto` |
| `RAZORPAY_MODE` | `test` or `live` | `test` |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | Razorpay credentials | Optional in `RAZORPAY_MODE=test` (uses test-mode checkout simulator) |
| `ADMIN_EMAIL` | Email promoted to `admin` on signup | `admin@editflow.ai` |

> **Credentials Note:** If you have not supplied external **OpenAI/Anthropic/Gemini**, **AWS S3/R2**, or **Razorpay** keys yet, the app automatically runs in local test mode (`S3_MODE=local`, `AI_PROVIDER=local`, `STT_PROVIDER=local`, and `RAZORPAY_MODE=test` simulator) so you can run the entire workflow locally end-to-end.

### 3. Database Migrations & Backend Start

```bash
cd backend
uv venv .venv && source .venv/bin/activate
uv pip install -e .
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 4. Start the Redis Python Worker (new terminal)

```bash
cd backend
source .venv/bin/activate
python -m app.worker
```

### 5. Start the Next.js Frontend (new terminal)

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). Sign up with `admin@editflow.ai` to access `/admin`, or any email for a creator account.

---

## Running Tests

Ensure PostgreSQL and Redis are running and `.env` is configured, then run:

```bash
cd backend
.venv/bin/pytest -v
```

The end-to-end test suite (`tests/test_e2e_flow.py`) verifies:
1. Full end-to-end flow: signup -> test checkout -> upload MP4 + logo + music -> AI plan -> approve -> FFmpeg render -> signed MP4 download (9:16 verification) -> ownership isolation -> project delete.
2. 20-minute (1200s) video upload acceptance and >20-minute (1215s) server-side rejection & storage cleanup.
3. Unsupported editing request explanation + supported alternative suggestions.
4. Failed render minute release, retry without double-charging (`MinuteLedger` single `deduct` assertion), and exhausted-allowance `402` rejection.
5. Razorpay HMAC webhook signature verification and duplicate webhook deduplication.

---

## Deployment (₹0 Free Stack: Vercel + Render + Neon + Cloudflare R2)

This architecture launches with **₹0/month infrastructure spend** and no paid Redis or separate worker service:

| Layer | Free Service | Configuration |
|---|---|---|
| **Frontend** | **Vercel Hobby** (`₹0`) | Root Directory `frontend`, `NEXT_PUBLIC_API_URL=https://<your-render-app>.onrender.com` |
| **Backend + Worker** | **Render Free Web Service** (`₹0`) | `render.yaml` (`plan: free`, `RUN_EMBEDDED_WORKER=true`, `LOW_MEMORY_MODE=true`, `FFMPEG_THREADS=1`) |
| **Database + Job Queue** | **Neon Free PostgreSQL** (`₹0`) | `DATABASE_URL` (`sslmode=require`), `QUEUE_BACKEND=postgres` (zero Redis required) |
| **Media Storage** | **Cloudflare R2 Free Tier** (`₹0`) | `S3_MODE=s3`, `S3_REGION=auto`, `S3_ENDPOINT_URL=https://<account_id>.r2.cloudflarestorage.com` |
| **AI & STT** | **Built-in Local / Optional Free Gemini** (`₹0`) | `AI_PROVIDER=auto`, `STT_PROVIDER=auto`, `ALLOW_LOCAL_WHISPER=false` |
| **Payments** | **Razorpay Test Mode** (`₹0`) | `RAZORPAY_MODE=test` (built-in simulator when keys omitted) |

### 1. Neon PostgreSQL (Free)
1. Create a free project on [neon.tech](https://neon.tech) and copy the pooled connection string (`postgresql://...?sslmode=require`).

### 2. Cloudflare R2 (Free 10 GB Storage, 0 Egress)
1. Create a private R2 bucket (e.g., `editflow-private-media`) and an R2 API Token (Object Read & Write).
2. Add a CORS policy on the R2 bucket so browser direct uploads from Vercel work:
```json
[
  {
    "AllowedOrigins": ["https://your-app.vercel.app", "http://localhost:3000"],
    "AllowedMethods": ["GET", "PUT", "HEAD"],
    "AllowedHeaders": ["Content-Type", "Content-Length"],
    "MaxAgeSeconds": 3600
  }
]
```

### 3. Render Backend + Embedded Worker (Free)
1. In Render, create a **Blueprint** from `render.yaml` (provisions only `editflow-api` on `plan: free`).
2. Fill in the prompted `sync: false` environment variables:
   - `DATABASE_URL` (from Neon)
   - `FRONTEND_URL` (e.g. `https://your-app.vercel.app`)
   - `BACKEND_URL` (e.g. `https://editflow-api.onrender.com`)
   - `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` (from Cloudflare R2)
3. Deploy. Render automatically runs `alembic upgrade head` and starts Uvicorn (`--workers 1`) with the embedded PostgreSQL-backed background worker.

### 4. Vercel Frontend (Free)
1. Import the repository in Vercel and set **Root Directory** to `frontend`.
2. Add `NEXT_PUBLIC_API_URL=https://editflow-api.onrender.com`.
3. Deploy. The frontend includes automatic cold-start wake-up pings and retry handling for Render free-tier sleep.
