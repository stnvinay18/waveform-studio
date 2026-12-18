# Waveform

A comic-styled web app with three tools in one flow:

1. **Download**: paste a public video link (YouTube, Instagram, X, TikTok, Facebook, Reddit and more) and download it (powered by yt-dlp). You can also upload a file.
2. **Convert**: turn a video into MP3, WAV or AAC (ffmpeg).
3. **AI Studio**: edit the audio by typing what you want, such as "remove the vocals", "cut the silences" or "trim the first 20 seconds". Every edit is saved as a version you can undo.

## Project structure

```
waveform/
├── backend/
│   ├── main.py          FastAPI app and API routes, also serves the frontend
│   ├── audio_tools.py   ffmpeg actions, Demucs and Whisper (optional), input validation
│   └── planner.py       prompt to actions (Claude API, or built-in keyword rules)
├── frontend/
│   ├── index.html       page structure
│   ├── style.css        comic theme (light and dark)
│   └── app.js           talks to the API, draws the waveform
├── requirements.txt     core dependencies
├── requirements-ai.txt  optional: Demucs (vocals) and Whisper (word removal)
├── .env.example         settings
└── Dockerfile
```

## Run it

You need **Python 3.10+** and **ffmpeg** (`sudo apt install ffmpeg`, `brew install ffmpeg`, or `winget install ffmpeg`).

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # optional
cd backend
uvicorn main:app --reload
```

Open http://127.0.0.1:8000

### What works without extra installs
Download, upload, convert, trim, remove silence, reduce noise, normalize, fade and speed.

### Turn on the heavy AI features (optional)
```bash
pip install -r requirements-ai.txt
```
- **Remove vocals / keep only the voice** uses Demucs. It is slow on a CPU (a few minutes per song). A GPU is much faster.
- **Remove spoken words** uses Whisper (`faster-whisper`). Set `WHISPER_MODEL` in `.env` (`base` is the lightest).

### Smarter prompts (optional)
Add `ANTHROPIC_API_KEY` to `.env`. Claude then turns free-form requests into editing actions, for example "cut the silences and make it louder". Without a key, a built-in keyword planner handles common phrases. In both cases every value is clamped and checked before ffmpeg runs, so a prompt can never run arbitrary commands.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/info` | `{url}` returns title, duration, thumbnail |
| POST | `/api/download` | `{url, quality}` downloads the video |
| POST | `/api/upload` | multipart `file` |
| POST | `/api/convert` | `{id, format, bitrate}` returns a new audio id |
| POST | `/api/edit` | `{id, prompt}` returns a new id, title and description |
| GET | `/api/files/{id}?download=1` | stream or download a file |

Interactive docs: http://127.0.0.1:8000/docs

## Settings (`.env`)
`MAX_MINUTES` (clip length limit), `MAX_UPLOAD_MB`, `FILE_TTL_MINUTES` (files are deleted after this), `MAX_HEAVY_JOBS` (parallel downloads and edits).

## Docker
```bash
docker build -t waveform .                      # add --build-arg WITH_AI=1 for Demucs and Whisper
docker run -p 8000:8000 --env-file .env waveform
```

## Before you put it online
- **Legal:** downloading from social platforms usually breaks their terms of service, and the content is often copyrighted. Use it for your own content, Creative Commons or public-domain material, and personal or learning projects. A public downloader can get blocked or attract takedown notices.
- Add **rate limiting** and, ideally, a login. Downloads and Demucs are CPU heavy.
- Put it behind HTTPS (Nginx, Caddy or your host).
- Keep `yt-dlp` updated (`pip install -U yt-dlp`), since sites change often.
- Files are stored on local disk and cleaned up automatically. Use object storage if you scale to several servers.
