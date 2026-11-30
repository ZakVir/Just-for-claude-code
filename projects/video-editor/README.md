# video-editor

> Local, no-MCP video editing for Claude Code: add text, captions and effects with one small
> Python CLI on top of ffmpeg. Nothing is uploaded anywhere.

## What it is

`vedit.py` wraps ffmpeg (already the best free video engine) behind simple commands so Claude
— or you — can edit videos without writing filtergraphs by hand. Python stdlib only; the one
system requirement is `ffmpeg`/`ffprobe` (with the `drawtext` and `subtitles` filters, which
standard builds include). A Claude Code skill at
[`.claude/skills/video-editor`](../../.claude/skills/video-editor/SKILL.md) teaches Claude when
and how to use it, so you can just say "add a title to clip.mp4 and make it look vintage".

## How to run

```bash
# one-time: ffmpeg (Linux: apt install ffmpeg · macOS: brew install ffmpeg)
python3 projects/video-editor/vedit.py sample /tmp/test.mp4            # make a test clip

# text overlay (timed, fades in/out, optional box/outline/shadow)
python3 projects/video-editor/vedit.py text in.mp4 out.mp4 \
    --text "Big Title\nsubtitle" --start 1 --end 4 --position center --box

# effects — chain any number, applied left to right
python3 projects/video-editor/vedit.py effects                          # list them
python3 projects/video-editor/vedit.py effect in.mp4 out.mp4 sepia vignette zoomin fadeout=1

# captions from an .srt, trim, join, inspect
python3 projects/video-editor/vedit.py captions in.mp4 out.mp4 --srt subs.srt
python3 projects/video-editor/vedit.py trim in.mp4 out.mp4 --start 2 --end 8
python3 projects/video-editor/vedit.py concat out.mp4 a.mp4 b.mp4
python3 projects/video-editor/vedit.py info in.mp4
```

Effects: grayscale, sepia, invert, blur, sharpen, vignette, brighten, contrast, warm, cool,
noise, pixelate, mirror, flip, fadein, fadeout, zoomin, shake, speed, reverse.
Text positions: center, top, bottom, top-left, top-right, bottom-left, bottom-right, lower-third.

## Notes

- Output is H.264/AAC MP4 (`yuv420p`, `+faststart`) so it plays everywhere.
- Text is passed to ffmpeg via a temp file, so quotes, colons and `\n` line breaks just work.
- `reverse` buffers the whole clip in memory — keep it for short clips.
- Outputs are always new files; the input is never modified.
- Tested here with ffmpeg 6.1: text, captions, effect chains, trim, concat and sample all pass.
- Out of scope (use a real NLE): multi-track timelines, keyframed motion graphics.
