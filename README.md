# timelapse-autoedit

**Hours of raw process footage → a clean, upload-ready short video. One command, no manual editing.**

Built for artists, makers and creators who film their work from a fixed camera: painting,
crafts, cooking, building, repairs. Editing such footage by hand means scrubbing through hours
of video to cut out every moment where your hand, head or body blocks the view. This tool does
that automatically.

| Raw frame vs. what the tool keeps | The finished video (sped up 2× here) |
|---|---|
| ![before and after](demo/before_after.jpg) | ![preview](demo/preview.gif) |

Full-quality preview: [`demo/result_540p.mp4`](demo/result_540p.mp4)

## Real result

> **2 recording sessions, 61 minutes of phone footage → 39-second vertical video for TikTok / Reels / Shorts.**
> 57 % of the recorded seconds were dropped as blocked; the brush and fingertips may still
> pass along the edges, which keeps the process visible. Idle stretches removed,
> colour corrected, finished-painting end card added. About 10 minutes on an ordinary laptop, zero manual cuts.

See [`demo/report.json`](demo/report.json) for the numbers from that run.

## What it does

1. **Analyses** every recording at one frame per second (on tiny 64×64 copies — fast).
2. **Detects obstruction**: each second is compared with the median of the surrounding
   minute. A hand, a brush or a person passing by is short-lived, so it stands out from the
   median; seconds where more than 2 % of the frame is covered are dropped.
   Brightness is normalised first, so changing daylight is not mistaken for an obstruction.
3. **Removes idle stretches** (near-identical frames) with ffmpeg's `mpdecimate`.
4. **Fits the length exactly**: the remaining footage is sped up to the duration you ask for.
5. **Assembles** an optional title card, the timelapse and a finished-result end card
   with a slow push-in and crossfades.
6. **Audio**: your music track, faded and loudness-normalised (−16 LUFS), or a silent track
   if you add music in the app.
7. **Renders** 9:16, 16:9 or 1:1, H.264 + AAC, `faststart` — ready for any platform.

## Usage

```bash
pip install numpy scipy        # plus ffmpeg on PATH
python autoedit.py session1.mp4 session2.mp4 -o result.mp4 \
    --finished finished_photo.jpg --length 36 --format 9x16
```

| option | meaning |
|---|---|
| `--length 36` | timelapse length, seconds |
| `--format 9x16 \| 16x9 \| 1x1` | output aspect |
| `--finished photo.jpg` | end card with the finished work |
| `--intro image.jpg --title "Autumn bouquet"` | opening card with a title |
| `--music track.mp3` | background music (otherwise silent) |
| `--min-visible 0.98` | how unobstructed a second must be to keep it (lower = keep more hands) |
| `--grade "eq=saturation=1.1"` | any ffmpeg colour filter |
| `--keyframes-only` | fast mode for phones that write a keyframe every second |
| `--report report.json` | save statistics of what was kept |

## Can this be adapted for you?

The same approach — analyse the footage numerically, keep what matters, assemble with ffmpeg —
works for many batch video jobs:

- product videos from hundreds of photos, with price and logo;
- reformatting a whole library to 9:16 with subtitles and a watermark;
- daily compilations from security or webcam recordings;
- cutting long streams or lessons into highlights.

Written in Python + ffmpeg. I work in writing and on fixed-price projects.
**Hire me:** [siftcut on Fiverr](https://www.fiverr.com/siftcut) — batch video automation, shorts with captions, photo slideshows.
Or open an issue in this repository.

## License

MIT
