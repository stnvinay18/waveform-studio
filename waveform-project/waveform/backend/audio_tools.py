"""Audio editing actions. Everything runs through ffmpeg, plus optional Demucs and Whisper."""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


class EditError(Exception):
    """An error that is safe to show to the user."""


FORMATS = {"mp3": ("mp3", "libmp3lame"), "wav": ("wav", "pcm_s16le"), "aac": ("m4a", "aac")}


def _run(cmd, timeout=900):
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise EditError("That took too long. Try a shorter clip.")
    except subprocess.CalledProcessError as e:
        raise RuntimeError((e.stderr or "")[-500:])


def ff(*args):
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *map(str, args)])


def duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise EditError("Couldn't read that audio file.")


def to_format(src, dst, fmt, bitrate=192):
    _, codec = FORMATS[fmt]
    args = ["-i", src, "-vn", "-c:a", codec]
    if fmt != "wav":
        args += ["-b:a", f"{int(bitrate)}k"]
    ff(*args, dst)


def encode(src, dst):
    ext = Path(dst).suffix.lower()
    if ext == ".mp3":
        ff("-i", src, "-c:a", "libmp3lame", "-q:a", 2, dst)
    elif ext in (".m4a", ".aac"):
        ff("-i", src, "-c:a", "aac", "-b:a", "192k", dst)
    elif ext == ".wav":
        ff("-i", src, "-c:a", "pcm_s16le", dst)
    else:
        ff("-i", src, dst)


# ---- individual actions: handler(current_file, output_wav, params) ----
def _trim(cur, dst, p):
    d = duration(cur)
    start, end = p.get("start", 0.0), p.get("end")
    if "keep_last" in p:
        start = max(0.0, d - p["keep_last"])
    if "cut_end" in p:
        end = d - p["cut_end"]
    if end is None or end > d:
        end = d
    if start >= end:
        raise EditError("That would remove the whole clip. Try a shorter section.")
    ff("-i", cur, "-ss", start, "-t", end - start, dst)


def _silence(cur, dst, p):
    th, m = p["threshold_db"], p["min_seconds"]
    ff("-i", cur, "-af",
       f"silenceremove=start_periods=1:start_threshold={th}dB:stop_periods=-1:stop_duration={m}:stop_threshold={th}dB", dst)


def _filter(af):
    return lambda cur, dst, p: ff("-i", cur, "-af", af, dst)


def _fade(cur, dst, p):
    d, fi, fo = duration(cur), p.get("fade_in", 0), p.get("fade_out", 0)
    parts = []
    if fi:
        parts.append(f"afade=t=in:d={fi}")
    if fo:
        parts.append(f"afade=t=out:st={max(0.0, d - fo)}:d={fo}")
    ff("-i", cur, "-af", ",".join(parts), dst)


def _speed(cur, dst, p):
    ff("-i", cur, "-af", f"atempo={p['factor']}", dst)


def _separate(keep_vocals):
    def run(cur, dst, p):
        if not importlib.util.find_spec("demucs"):
            raise EditError("Vocal separation needs Demucs on the server. Install requirements-ai.txt.")
        with tempfile.TemporaryDirectory() as t:
            _run([sys.executable, "-m", "demucs", "--two-stems=vocals", "-o", t, str(cur)], timeout=1800)
            stem = next(Path(t).rglob("vocals.wav" if keep_vocals else "no_vocals.wav"), None)
            if not stem:
                raise RuntimeError("Demucs produced no output")
            shutil.copy(stem, dst)
    return run


def _remove_words(cur, dst, p):
    if not importlib.util.find_spec("faster_whisper"):
        raise EditError("Word removal needs Whisper on the server. Install requirements-ai.txt.")
    from faster_whisper import WhisperModel
    model = WhisperModel(os.getenv("WHISPER_MODEL", "base"), compute_type="int8")
    segments, _ = model.transcribe(str(cur), word_timestamps=True)
    targets = {w.lower().strip(" .,!?'\"") for w in p["words"]}
    cuts = [(w.start, w.end) for s in segments for w in (s.words or [])
            if w.word.lower().strip(" .,!?'\"") in targets][:200]
    if not cuts:
        raise EditError("I couldn't find those words in the audio.")
    expr = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in cuts)
    ff("-i", cur, "-af", f"aselect='not({expr})',asetpts=N/SR/TB", dst)


HANDLERS = {
    "trim": _trim,
    "remove_silence": _silence,
    "remove_vocals": _separate(False),
    "keep_vocals": _separate(True),
    "reduce_noise": _filter("highpass=f=80,afftdn=nf=-25"),
    "normalize": _filter("loudnorm=I=-16:TP=-1.5:LRA=11"),
    "fade": _fade,
    "speed": _speed,
    "remove_words": _remove_words,
}

LABELS = {
    "trim": "Trimmed!", "remove_silence": "Silences cut!", "remove_vocals": "Vocals gone!",
    "keep_vocals": "Music removed!", "reduce_noise": "Noise reduced!", "normalize": "Volume evened out!",
    "fade": "Fade added!", "speed": "Speed changed!", "remove_words": "Words cut!",
}


def run_actions(src, dst, actions):
    with tempfile.TemporaryDirectory() as t:
        cur = Path(src)
        for i, a in enumerate(actions):
            nxt = Path(t) / f"step{i}.wav"
            HANDLERS[a["action"]](cur, nxt, a)
            cur = nxt
        encode(cur, dst)


# ---- validation: the planner (LLM or rules) is untrusted, so every parameter is clamped ----
def _num(v, lo, hi, default=None):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, x))


def clean_actions(raw):
    out = []
    for a in (raw or [])[:5]:
        if not isinstance(a, dict):
            continue
        n = a.get("action")
        if n == "trim":
            p = {"action": n}
            for k in ("start", "end", "keep_last", "cut_end"):
                v = _num(a.get(k), 0, 36000)
                if v is not None:
                    p[k] = v
            if len(p) > 1:
                out.append(p)
        elif n == "remove_silence":
            out.append({"action": n, "threshold_db": _num(a.get("threshold_db"), -60, -20, -40),
                        "min_seconds": _num(a.get("min_seconds"), 0.2, 3, 0.5)})
        elif n in ("remove_vocals", "keep_vocals", "reduce_noise", "normalize"):
            out.append({"action": n})
        elif n == "fade":
            fi, fo = _num(a.get("fade_in"), 0, 10, 0), _num(a.get("fade_out"), 0, 10, 0)
            if fi or fo:
                out.append({"action": n, "fade_in": fi, "fade_out": fo})
        elif n == "speed":
            f = _num(a.get("factor"), 0.5, 2)
            if f:
                out.append({"action": n, "factor": f})
        elif n == "remove_words":
            words = [str(w)[:30] for w in (a.get("words") or [])[:10] if str(w).strip()]
            if words:
                out.append({"action": n, "words": words})
    return out


def describe(actions):
    d = {
        "trim": "Trimmed the clip.",
        "remove_vocals": "Separated the voice from the music and kept the instrumental.",
        "keep_vocals": "Kept the voice and removed the music.",
        "reduce_noise": "Lowered steady hiss and hum.",
        "normalize": "Evened out the loudness.",
        "fade": "Added a fade.",
    }
    out = []
    for a in actions:
        n = a["action"]
        if n == "remove_silence":
            out.append(f"Cut silent gaps longer than {a['min_seconds']:g} seconds.")
        elif n == "speed":
            out.append(f"Changed the speed to {a['factor']:g}×.")
        elif n == "remove_words":
            out.append("Cut the words: " + ", ".join(a["words"]) + ".")
        else:
            out.append(d[n])
    return " ".join(out)


def title_for(actions):
    return LABELS[actions[0]["action"]] if len(actions) == 1 else f"{len(actions)} edits applied!"
