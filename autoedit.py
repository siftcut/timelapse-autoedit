"""Turn hours of raw process footage into a short, clean timelapse - automatically.

    python autoedit.py session1.mp4 session2.mp4 -o out.mp4 --finished photo.jpg

What it does, with no manual editing:
  1. samples every recording at 1 frame per second (tiny 64x64 copies, for analysis only);
  2. finds the seconds where something covers the work - a hand, a brush, a person
     walking past - by comparing each second with the temporal median of its neighbours;
  3. keeps only the clean seconds, drops near-identical frames (idle stretches);
  4. speeds the result up to exactly the length you ask for;
  5. adds an optional title card and a "finished result" end card with a slow push-in,
     crossfades, and either music (faded, loudness-normalised) or a silent track;
  6. renders 9:16, 16:9 or 1:1, ready to upload.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.ndimage import median_filter

SIZES = {"9x16": (1080, 1920), "16x9": (1920, 1080), "1x1": (1080, 1080)}
A = 64              # analysis frame size (A x A)
FPS = 30


def run(args, quiet=True):
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-y"] + (["-v", "error"] if quiet else ["-v", "warning", "-stats"])
    subprocess.run(cmd + [str(a) for a in args], check=True)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return float(out)


def sample(path, keyframes_only):
    """One small RGB frame per second of the recording, shape (seconds, A, A, 3)."""
    pre = ["-skip_frame", "nokey"] if keyframes_only else []
    vf = f"scale={A}:{A}" if keyframes_only else f"fps=1,scale={A}:{A}"
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *pre, "-i", str(path), "-an", "-vf", vf,
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, A, A, 3).astype(np.float32)


def visibility(frames, window=41, tolerance=40):
    """Share of the frame that matches the 'clean plate' around each second (1.0 = unobstructed).

    Brightness is normalised first so exposure drift is not mistaken for an obstruction.
    A hand or tool is short-lived, so it disappears from the temporal median; whatever
    differs strongly from that median is treated as covering the work.
    """
    f = frames / frames.mean(axis=(1, 2, 3), keepdims=True) * 128
    win = min(window, len(f) - (len(f) + 1) % 2) if len(f) > 2 else 1
    plate = median_filter(f, size=(max(win, 1), 1, 1, 1), mode="nearest")
    return 1 - (np.abs(f - plate).max(-1) > tolerance).mean(axis=(1, 2))


def runs(mask):
    """[(first, last)] index ranges where mask is True."""
    out, start = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i - 1))
            start = None
    return out


def cover(w, h):
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"


def push_in(w, h):
    """Slow zoom on a still image (rendered at 2x first so the motion is smooth)."""
    return (f"{cover(2 * w, 2 * h)},zoompan=z='1+0.0012*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d=1:s={w}x{h}:fps={FPS},setsar=1")


def clean_segments(src, keep, prefix, w, h, keyframes_only, grade, batch=40):
    """Render only the clean seconds of one recording, one frame per second, idle frames dropped.

    ffmpeg's expression parser gives up on very long select expressions, so the clean
    ranges are rendered in batches; each batch seeks straight to its own stretch.
    """
    out = []
    all_runs = runs(keep)
    for k in range(0, len(all_runs), batch):
        part = all_runs[k:k + batch]
        start, end = part[0][0], part[-1][1] + 1
        sel = "+".join(f"between(t,{a - start - 0.5},{b - start + 0.5})" for a, b in part)
        pre = ["-skip_frame", "nokey"] if keyframes_only else []
        chain = ([] if keyframes_only else ["fps=1"]) + [f"select='{sel}'", cover(w, h)]
        chain += [grade] if grade else []
        chain += ["mpdecimate=hi=64*24:lo=64*8:frac=0.5", f"setpts=N/{FPS}/TB"]
        seg = Path(f"{prefix}_{k // batch:03d}.mp4")
        run([*pre, "-ss", start, "-t", end - start + 1, "-i", src, "-an", "-vf", ",".join(chain),
             "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
             "-pix_fmt", "yuv420p", seg])
        if seg.exists() and seg.stat().st_size > 1000:
            out.append(seg)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sessions", nargs="+", type=Path, help="raw recordings, in shooting order")
    p.add_argument("-o", "--output", type=Path, required=True)
    p.add_argument("--length", type=float, default=36, help="timelapse length in seconds (default 36)")
    p.add_argument("--format", choices=SIZES, default="9x16")
    p.add_argument("--finished", type=Path, help="photo of the finished work, shown at the end")
    p.add_argument("--intro", type=Path, help="image for an opening card (e.g. the reference)")
    p.add_argument("--title", help="text drawn on the opening card")
    p.add_argument("--font", default="C:/Windows/Fonts/georgia.ttf", help="TTF font for the title")
    p.add_argument("--music", type=Path, help="music file; without it the video gets a silent track")
    p.add_argument("--min-visible", type=float, default=0.98,
                   help="keep a second only if at least this share of the frame is unobstructed")
    p.add_argument("--grade", default="", help="extra ffmpeg filter for colour, e.g. eq=saturation=1.1")
    p.add_argument("--keyframes-only", action="store_true",
                   help="fast mode for phones that write a keyframe every second")
    p.add_argument("--report", type=Path, help="write a JSON report of what was kept")
    a = p.parse_args()

    w, h = SIZES[a.format]
    tmp = Path(tempfile.mkdtemp(prefix="autoedit_"))
    report = {"sessions": []}
    try:
        segments = []
        for i, src in enumerate(a.sessions):
            print(f"[{i + 1}/{len(a.sessions)}] analysing {src.name} ...", flush=True)
            vis = visibility(sample(src, a.keyframes_only))
            keep = vis >= a.min_visible
            segs = clean_segments(src, keep, tmp / f"s{i:02d}", w, h, a.keyframes_only, a.grade) if keep.any() else []
            segments += segs
            row = {"file": src.name, "seconds": int(len(vis)), "clean_seconds": int(keep.sum()),
                   "timelapse_seconds": round(sum(duration(s) for s in segs), 1)}
            report["sessions"].append(row)
            print(f"      {row['seconds']} s recorded, {row['clean_seconds']} s unobstructed", flush=True)
        if not segments:
            sys.exit("no unobstructed footage found - try a lower --min-visible")

        raw = sum(duration(s) for s in segments)
        if raw < a.length:      # never slow footage down: a shorter video beats a stuttering one
            print(f"only {raw:.1f} s of clean timelapse - using that instead of {a.length} s")
            a.length = raw
        speed = raw / a.length
        report.update(raw_timelapse_seconds=round(raw, 1), speedup=round(speed, 2))

        inputs, parts, lengths = [], [], []
        for s in segments:
            inputs += ["-i", s]
        n = len(segments)
        graph = [f"{''.join(f'[{k}:v]' for k in range(n))}concat=n={n}:v=1:a=0,"
                 f"setpts=PTS/{speed:.5f},fps={FPS},format=yuv420p,settb=AVTB[tl]"]
        idx = n
        if a.intro:
            title = ""
            if a.title:
                font = a.font.replace(":", "\\:")
                text = a.title.replace("'", "\u2019").replace(":", "\\:")
                title = (f",drawtext=fontfile='{font}':text='{text}':fontsize={w // 11}:fontcolor=white"
                         f":borderw=3:bordercolor=black@0.4:x=(w-tw)/2:y=h*0.12")
            inputs += ["-loop", "1", "-framerate", FPS, "-t", 3, "-i", a.intro]
            graph.append(f"[{idx}:v]{push_in(w, h)}{title},format=yuv420p,settb=AVTB[intro]")
            parts.append("[intro]"); lengths.append(3.0); idx += 1
        parts.append("[tl]"); lengths.append(a.length)
        if a.finished:
            inputs += ["-loop", "1", "-framerate", FPS, "-t", 3.5, "-i", a.finished]
            graph.append(f"[{idx}:v]{push_in(w, h)},format=yuv420p,settb=AVTB[end]")
            parts.append("[end]"); lengths.append(3.5); idx += 1

        xf = 0.5
        cur, offset = parts[0], lengths[0]
        for k in range(1, len(parts)):
            out = "[v]" if k == len(parts) - 1 else f"[x{k}]"
            graph.append(f"{cur}{parts[k]}xfade=transition=fade:duration={xf}:offset={offset - xf:.3f}{out}")
            cur, offset = out, offset - xf + lengths[k]
        total = offset
        if len(parts) == 1:
            graph[-1] = graph[-1].replace("[tl]", "[v]")

        if a.music:
            inputs += ["-stream_loop", "-1", "-i", a.music]
            graph.append(f"[{idx}:a]atrim=0:{total:.3f},afade=t=in:d=0.5,"
                         f"afade=t=out:st={max(total - 3, 0):.3f}:d=3,loudnorm=I=-16:TP=-1.5,aresample=48000[a]")
        else:
            inputs += ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            graph.append(f"[{idx}:a]anull[a]")

        print(f"rendering {total:.1f} s video (timelapse x{speed:.1f} after cleanup) ...", flush=True)
        run([*inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
             "-t", f"{total:.3f}", "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "19",
             "-pix_fmt", "yuv420p", "-r", FPS, "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
             a.output], quiet=False)

        recorded = sum(r["seconds"] for r in report["sessions"])
        report.update(output=a.output.name, output_seconds=round(duration(a.output), 1),
                      recorded_seconds=recorded)
        print(f"done: {recorded / 60:.0f} min of footage -> {report['output_seconds']} s  ({a.output})")
        if a.report:
            a.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
