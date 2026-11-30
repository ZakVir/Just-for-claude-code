---
name: video-editor
description: Edit local video files with ffmpeg — add text overlays, titles, lower thirds, burned-in captions/subtitles, and effects (sepia, grayscale, blur, vignette, zoom, fade, speed, reverse, film grain, pixelate, shake), plus trim and concatenate clips. Use when the user wants to edit, caption, title, color-grade or add effects to a video file (.mp4/.mov/.webm), or make a quick test clip. Runs locally; no MCP or upload.
---

# video-editor

Local video editing via `projects/video-editor/vedit.py` (Python stdlib + ffmpeg).
Run it from the repo root. Every command writes a **new** output file — never overwrite the input.

## Workflow

1. `python3 projects/video-editor/vedit.py info IN.mp4` — check duration, resolution, audio.
2. Run the edit (below). Chain effects in one `effect` call rather than re-encoding repeatedly.
3. **Verify** — grab a frame inside the edited window and look at it:
   `ffmpeg -y -loglevel error -ss 2 -i OUT.mp4 -frames:v 1 /tmp/check.png` then Read the PNG.
   Check text is legible, not clipped, and timed correctly.
4. Tell the user the output path. Put outputs next to the input or in the user's folder, not in the repo, unless asked.

## Commands

```bash
V=projects/video-editor/vedit.py

# Text / titles — \n makes a line break; --fade 0 for hard cuts
python3 $V text IN OUT --text "Title\nSubtitle" --start 1 --end 4 --position center \
    --size 72 --color white --box            # also: --outline 3 --shadow --font /path.ttf
# positions: center top bottom top-left top-right bottom-left bottom-right lower-third

# Effects — chain freely, applied in order. EFFECT or EFFECT=ARG
python3 $V effects                            # full list with default args
python3 $V effect IN OUT sepia vignette noise=20 zoomin=0.3 fadein=0.5 fadeout=1
python3 $V effect IN OUT speed=0.5            # slow-mo (audio follows); speed=2 = 2x

# Captions from SRT, trim, join
python3 $V captions IN OUT --srt subs.srt
python3 $V trim IN OUT --start 2 --end 8
python3 $V concat OUT a.mp4 b.mp4 c.mp4       # mixed sizes ok (letterboxed to the first clip)

# Test clip when the user has no video yet
python3 $V sample /tmp/test.mp4 --seconds 5
```

## Tips

- Multiple text overlays: run `text` repeatedly, feeding each output into the next (each pass is one re-encode; fine for a few).
- Different timed overlays on the same clip: use different `--start/--end` windows.
- Captions from speech: no transcription is built in. If the user has an SRT use `captions`; otherwise write one by hand from a transcript, or use the `watch` skill's transcript output.
- Vertical/social formats (9:16): text size defaults to 7% of height, so it scales automatically.
- If ffmpeg is missing: `apt install ffmpeg` (Linux) / `brew install ffmpeg` (macOS). Needs the `drawtext`
  and `subtitles` filters (`ffmpeg -filters | grep -E 'drawtext|subtitles'`).
- `reverse` loads the whole clip into memory — only for short clips.
- Unsupported here (say so rather than faking it): multi-track timelines, keyframed animation, AI generation.
