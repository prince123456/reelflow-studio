# ReelFlow Studio

Turn one topic into a narrated, captioned, watermarked video (9:16 or 16:9) and publish it to YouTube, Instagram and a Facebook Page.

## Run with Docker

```bash
cp .env.example .env      # optional
docker compose up --build
```

Open <http://localhost:8000>, go to **Settings**, and add your keys.

If ComfyUI runs on the same machine, use `http://host.docker.internal:8188` and start ComfyUI with `--listen`. On Linux, check your firewall keeps port 8188 off the public network.

## Run locally

Needs Python 3.11+, Node 22+, and `ffmpeg`/`ffprobe` (with libass) on your PATH.

```bash
# backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --port 8000

# frontend (second terminal)
cd frontend && npm ci && npm run dev
```

Open <http://localhost:5173>. After `npm run build`, the backend also serves the UI on port 8000.

The first render downloads the Whisper model. If that fails, captions fall back to the voiceover's own word timings and the job shows a warning.

## Tests

```bash
pip install -r backend/requirements-dev.txt
cd backend && pytest
```

The tests render real videos with FFmpeg but fake the LLM, voiceover, stock video, Instagram and Facebook. They do not prove your credentials work.

## Credentials

Start with **Generate Preview Only**. It needs just an LLM key and a Pexels key (or ComfyUI).

| Service | What you need |
| --- | --- |
| LLM | Free to start: OpenRouter (`openrouter/free`), Groq (`openai/gpt-oss-120b`) or Gemini (`gemini-flash-latest`). Paid: OpenAI (`gpt-6-luna`) or Claude (`claude-opus-5-6`). Or any OpenAI-compatible service, with its base URL. Models and free limits change often. |
| Pexels | Free API key from pexels.com/api |
| ComfyUI | Server URL. Set `ckpt_name` in the workflow to a checkpoint you have. |
| Cloudflare R2 | Bucket, S3 API token (object read and write), and a public domain on the bucket |
| Instagram | Professional account ID and a token with `instagram_basic` and `instagram_content_publish` |
| Facebook | Page ID and a Page token with `pages_manage_posts`, `pages_read_engagement`, `pages_show_list` |
| YouTube | Desktop OAuth client, YouTube Data API v3 enabled, then `python scripts/get_youtube_refresh_token.py` |

**R2:** add a lifecycle rule that deletes objects under `reelflow/` after one day. The app deletes uploads after publishing, but keeps them if Meta may still be processing.

**Meta tokens:** a Page token made from a long-lived user token lasts much longer than a user token (which expires after about 60 days). Publishing for accounts other than your own needs Meta App Review.

**YouTube:** uploads from an unaudited API project are locked to **private** until Google audits it. While the OAuth consent screen is in "Testing", refresh tokens expire after 7 days.

## Platform behaviour

- 9:16 to YouTube: `#Shorts` is added. 16:9: a normal video.
- 9:16 to Facebook: a Reel if 3-90 seconds, otherwise a Page video.
- 16:9 to Instagram: centre-cropped to 9:16 with vertical captions, or skipped. Cropping cuts the left and right of the picture.
- Target duration is approximate; the real length follows the narration.
- A job never re-posts to a platform it already published to. If a publish fails with a timeout, check the page before retrying, since the post may have gone through.

## Push to GitHub

Create an empty repository on GitHub, then:

```bash
git init
git add .
git commit -m "Initial commit: ReelFlow Studio"
git branch -M main
git remote add origin https://github.com/<you>/reelflow-studio.git
git push -u origin main
```

## Deploying

Use a host with persistent disk and enough CPU and RAM for FFmpeg and Whisper (2 vCPU / 4 GB is a sensible start).

- Set `APP_PASSWORD` (login user is `admin`) and `ALLOWED_HOSTS=your.domain`.
- Terminate HTTPS in a reverse proxy that preserves the `Host` header. Basic auth over plain HTTP is not safe.
- Change the compose port mapping if the proxy is not on the same machine.
- Run a single instance: the job queue is in-process.

### Render free plan

The free plan has 512 MB RAM and 0.1 CPU, sleeps after 15 minutes without traffic, and wipes its disk on every sleep, restart and deploy. To fit:

- Set `LITE_MODE=1`: 720p at 24 fps, one FFmpeg thread, captions from voiceover timings instead of Whisper.
- Set `APP_PASSWORD` (required on Render; the app refuses to start without it).
- Enter keys on the Settings page and tick **Remember keys in this browser**: the browser sends them back after a wipe. They are stored unencrypted there, so do this only on your own device.
- Or put keys in the service's **Environment** tab, which survives a wipe for every browser. Any setting works as `REELFLOW_<NAME>`: `REELFLOW_LLM_PROVIDER`, `REELFLOW_LLM_API_KEY`, `REELFLOW_PEXELS_API_KEY`, `REELFLOW_IG_USER_ID`, `REELFLOW_YT_REFRESH_TOKEN` and so on (names are in `backend/app/settings_store.py`).
- Keep the browser tab open while a video renders, and download it when it is done. Videos, history and the uploaded logo are lost when the service sleeps.

**Secrets** are stored unencrypted in `storage/reelflow.db`. Protect and back up that folder accordingly.

## Layout

```
backend/app/        API, job worker, pipeline, publisher
backend/app/services/  LLM, TTS, visuals, captions, FFmpeg, R2, Meta, YouTube
backend/tests/
frontend/src/       Generator and Settings pages
scripts/            YouTube token helper
storage/            logo, renders, database (git-ignored)
```
