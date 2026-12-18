"""Waveform API: download from a link, convert video to audio, edit audio with a prompt."""
import ipaddress
import logging
import os
import re
import socket
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT.parent / ".env")

import yt_dlp  # noqa: E402
from fastapi import FastAPI, File, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import audio_tools as at  # noqa: E402
from planner import plan_edit  # noqa: E402

log = logging.getLogger("waveform")
STORAGE = Path(os.getenv("STORAGE_DIR", ROOT / "storage"))
STORAGE.mkdir(parents=True, exist_ok=True)
MAX_MIN = int(os.getenv("MAX_MINUTES", "60"))
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "200")) * 1024 * 1024
TTL = int(os.getenv("FILE_TTL_MINUTES", "120")) * 60
VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov"}
UPLOAD_EXT = VIDEO_EXT | {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
ID_RE = re.compile(r"^[a-f0-9]{32}$")
heavy = threading.Semaphore(int(os.getenv("MAX_HEAVY_JOBS", "2")))
YDL = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 20}

app = FastAPI(title="Waveform")


def _cleanup_loop():
    while True:
        time.sleep(600)
        for p in STORAGE.iterdir():
            try:
                if time.time() - p.stat().st_mtime > TTL:
                    p.unlink()
            except OSError:
                pass


threading.Thread(target=_cleanup_loop, daemon=True).start()


def find(fid):
    if not ID_RE.match(fid):
        raise HTTPException(400, "Invalid file id.")
    for p in STORAGE.glob(fid + ".*"):
        return p
    raise HTTPException(404, "File not found. It may have expired.")


def kind(p):
    return "video" if p.suffix.lower() in VIDEO_EXT else "audio"


def check_url(url):
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise HTTPException(400, "Enter a full link starting with https://")
    try:
        infos = socket.getaddrinfo(u.hostname, None)
    except socket.gaierror:
        raise HTTPException(400, "Couldn’t reach that address.")
    if not all(ipaddress.ip_address(i[4][0]).is_global for i in infos):
        raise HTTPException(400, "That address isn’t allowed.")


class UrlIn(BaseModel):
    url: str = Field(max_length=2000)


class DownloadIn(UrlIn):
    quality: int = 720


class ConvertIn(BaseModel):
    id: str
    format: str = "mp3"
    bitrate: int = 192


class EditIn(BaseModel):
    id: str
    prompt: str = Field(min_length=1, max_length=300)


@app.post("/api/info")
def info(b: UrlIn):
    check_url(b.url)
    try:
        with yt_dlp.YoutubeDL(YDL) as y:
            d = y.extract_info(b.url, download=False)
    except Exception:
        raise HTTPException(422, "Couldn’t read that link. It may be private, removed or unsupported.")
    if (d.get("duration") or 0) > MAX_MIN * 60:
        raise HTTPException(413, f"Clips longer than {MAX_MIN} minutes aren’t supported.")
    return {"title": d.get("title") or "Untitled", "duration": d.get("duration"),
            "thumbnail": d.get("thumbnail"), "platform": d.get("extractor_key") or "Web video"}


@app.post("/api/download")
def download(b: DownloadIn):
    check_url(b.url)
    h = b.quality if b.quality in (480, 720, 1080) else 720
    fid = uuid.uuid4().hex
    opts = {**YDL, "outtmpl": str(STORAGE / f"{fid}.%(ext)s"), "merge_output_format": "mp4",
            "format": f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best",
            "match_filter": yt_dlp.utils.match_filter_func(f"duration <? {MAX_MIN * 60}"),
            "max_filesize": MAX_UPLOAD * 2}
    with heavy:
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                y.extract_info(b.url, download=True)
        except Exception:
            log.exception("download failed")
            raise HTTPException(422, "Couldn’t download that clip. It may be private, too long or unsupported.")
    p = find(fid)
    return {"id": fid, "kind": kind(p)}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in UPLOAD_EXT:
        raise HTTPException(400, "Upload a video or audio file (mp4, mkv, webm, mov, mp3, wav, m4a, aac, ogg, flac).")
    fid, size = uuid.uuid4().hex, 0
    dst = STORAGE / f"{fid}{ext}"
    with open(dst, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD:
                f.close()
                dst.unlink(missing_ok=True)
                raise HTTPException(413, f"Files over {MAX_UPLOAD // 1024 // 1024} MB aren’t supported.")
            f.write(chunk)
    return {"id": fid, "kind": kind(dst), "name": Path(file.filename).name}


@app.post("/api/convert")
def convert(b: ConvertIn):
    src, fmt = find(b.id), b.format.lower()
    if fmt not in at.FORMATS:
        raise HTTPException(400, "Choose MP3, WAV or AAC.")
    fid = uuid.uuid4().hex
    with heavy:
        try:
            at.to_format(src, STORAGE / f"{fid}.{at.FORMATS[fmt][0]}", fmt, min(max(b.bitrate, 64), 320))
        except at.EditError as e:
            raise HTTPException(422, str(e))
        except Exception:
            log.exception("convert failed")
            raise HTTPException(422, "Couldn’t convert that file. It may not contain audio.")
    return {"id": fid}


@app.post("/api/edit")
def edit(b: EditIn):
    src = find(b.id)
    if kind(src) == "video":
        raise HTTPException(400, "Convert the video to audio first.")
    plan = plan_edit(b.prompt)
    if not plan["actions"]:
        raise HTTPException(422, "I couldn’t turn that into an edit. Try “remove the vocals” or “trim the first 20 seconds”.")
    fid = uuid.uuid4().hex
    with heavy:
        try:
            at.run_actions(src, STORAGE / f"{fid}{src.suffix}", plan["actions"])
        except at.EditError as e:
            raise HTTPException(422, str(e))
        except Exception:
            log.exception("edit failed")
            raise HTTPException(500, "The edit failed. Try a different instruction or a shorter clip.")
    return {"id": fid, "title": plan["title"], "description": at.describe(plan["actions"])}


@app.get("/api/files/{fid}")
def get_file(fid: str, download: int = 0):
    p = find(fid)
    return FileResponse(p, filename=f"waveform-{fid[:8]}{p.suffix}" if download else None)


app.mount("/", StaticFiles(directory=ROOT.parent / "frontend", html=True), name="web")
