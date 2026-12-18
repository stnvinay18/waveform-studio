# 🎧 Waveform

A comic-book styled web app that takes you from a video link to an edited audio file in three steps.

**1. Download.** Paste a public link (YouTube, Instagram, X, TikTok, Facebook, Reddit and more), or upload a file.
**2. Convert.** Turn the video into MP3, WAV or AAC.
**3. AI Studio.** Describe the edit in plain words and watch the waveform update:

- "Remove the vocals" or "keep only the music"
- "Cut the silences"
- "Trim the first 20 seconds"
- "Reduce background noise"
- "Cut the silences and make it louder"

Every edit is saved as a version, so you can undo it.

## Features
- Link downloader powered by yt-dlp, with a preview card and quality options
- Video-to-audio conversion with ffmpeg
- Prompt-based audio editing: trim, silence removal, noise reduction, loudness normalization, fades, speed change
- Vocal separation with Demucs, and spoken-word removal with Whisper (optional)
- Prompts are understood by Claude, or by a built-in keyword planner if you have no API key
- Live waveform, undo history, light and dark themes, mobile friendly

## Tech stack
**Backend:** Python, FastAPI, yt-dlp, ffmpeg, Demucs, faster-whisper
**Frontend:** HTML, CSS, JavaScript (no framework), Web Audio API
**AI:** Claude API (optional) for turning prompts into editing actions

## How the AI editing works
The prompt goes to a planner that returns a list of editing actions as JSON. The server checks and limits every value before running it, so a prompt can never execute arbitrary commands.

## Disclaimer
Only download or edit content you own or have permission to use. Downloading from social media platforms may violate their terms of service and copyright law. This project is for learning and personal use.
