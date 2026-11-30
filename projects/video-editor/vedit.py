#!/usr/bin/env python3
"""vedit — tiny local video editor on top of ffmpeg. Python stdlib only, no MCP.

Commands:
  info     FILE                         show duration / size / fps / audio
  text     IN OUT --text "Hi" ...       burn a text overlay (timed, styled, animated fade)
  captions IN OUT --srt subs.srt        burn subtitles from an .srt file
  effect   IN OUT NAME[=ARG] [...]      apply one or more effects (see `effects`)
  effects                               list available effects
  trim     IN OUT --start 2 --end 8     cut a section
  concat   OUT IN1 IN2 [...]            join clips (re-encodes to a common format)
  sample   OUT [--seconds 5]            generate a test clip (no input needed)
"""
import argparse, json, os, shutil, subprocess, sys, tempfile

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "C:/Windows/Fonts/arialbd.ttf",
]


def die(msg):
    sys.exit(f"vedit: {msg}")


def need(tool):
    if not shutil.which(tool):
        die(f"{tool} not found — install ffmpeg (apt install ffmpeg / brew install ffmpeg)")


def probe(path):
    need("ffprobe")
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
        capture_output=True, text=True)
    if out.returncode:
        die(f"cannot read {path}: {out.stderr.strip()}")
    data = json.loads(out.stdout)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    if not v:
        die(f"{path} has no video stream")
    num, den = (v.get("r_frame_rate") or "30/1").split("/")
    return {
        "duration": float(data["format"].get("duration", 0)),
        "width": int(v["width"]), "height": int(v["height"]),
        "fps": float(num) / float(den or 1), "audio": a is not None,
    }


def run(cmd):
    need("ffmpeg")
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        die("ffmpeg failed:\n" + "\n".join(p.stderr.strip().splitlines()[-12:]))


def encode(inp, out, vf=None, af=None, extra_in=(), extra_out=()):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *extra_in, "-i", inp]
    if vf:
        cmd += ["-vf", vf]
    if af:
        cmd += ["-af", af]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-movflags", "+faststart", *extra_out, out]
    run(cmd)
    print(f"wrote {out}")


def find_font(requested):
    if requested:
        if not os.path.exists(requested):
            die(f"font not found: {requested}")
        return requested
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            return f
    if shutil.which("fc-match"):
        r = subprocess.run(["fc-match", "-f", "%{file}", "sans:bold"], capture_output=True, text=True)
        if r.stdout and os.path.exists(r.stdout):
            return r.stdout
    die("no font found — pass --font /path/to/font.ttf")


def fq(path):  # quote a path for use inside an ffmpeg filter option
    return path.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


# ---------------------------------------------------------------- text
POSITIONS = {
    "center": ("(w-text_w)/2", "(h-text_h)/2"),
    "top": ("(w-text_w)/2", "h*0.08"),
    "bottom": ("(w-text_w)/2", "h-text_h-h*0.08"),
    "top-left": ("w*0.05", "h*0.08"),
    "top-right": ("w-text_w-w*0.05", "h*0.08"),
    "bottom-left": ("w*0.05", "h-text_h-h*0.08"),
    "bottom-right": ("w-text_w-w*0.05", "h-text_h-h*0.08"),
    "lower-third": ("w*0.06", "h*0.78"),
}


def text_filter(a, textfile, info):
    x, y = POSITIONS[a.position]
    end = a.end if a.end is not None else info["duration"]
    size = a.size or max(24, round(info["height"] * 0.07))
    f = [f"fontfile='{fq(find_font(a.font))}'", f"textfile='{fq(textfile)}'",
         f"fontsize={size}", f"x={x}", f"y={y}"]
    f.append(f"fontcolor={a.color}")
    if a.fade > 0:  # fade in at start, fade out at end of the window
        f.append(f"alpha='if(lt(t,{a.start}+{a.fade}),(t-{a.start})/{a.fade},"
                 f"if(gt(t,{end}-{a.fade}),({end}-t)/{a.fade},1))'")
    if a.box:
        f += ["box=1", f"boxcolor={a.box_color}", f"boxborderw={max(8, size // 3)}"]
    if a.outline:
        f += [f"borderw={a.outline}", f"bordercolor={a.outline_color}"]
    if a.shadow:
        f += ["shadowx=3", "shadowy=3", "shadowcolor=black@0.6"]
    f.append(f"enable='between(t,{a.start},{end})'")
    return "drawtext=" + ":".join(f)


def cmd_text(a):
    info = probe(a.input)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(a.text.replace("\\n", "\n"))
    try:
        encode(a.input, a.output, vf=text_filter(a, tf.name, info))
    finally:
        os.unlink(tf.name)


def cmd_captions(a):
    if not os.path.exists(a.srt):
        die(f"srt not found: {a.srt}")
    style = (f"FontName=DejaVu Sans,Bold=1,FontSize={a.size},PrimaryColour=&H00FFFFFF,"
             "OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=40,Alignment=2")
    encode(a.input, a.output, vf=f"subtitles='{fq(a.srt)}':force_style='{style}'")


# -------------------------------------------------------------- effects
def _num(arg, default):
    try:
        return float(arg) if arg not in (None, "") else default
    except ValueError:
        die(f"bad numeric argument: {arg!r}")


def build_effect(name, arg, info, state):
    """Return (video_filter or None, audio_filter or None)."""
    d = info["duration"]
    if name == "grayscale":
        return "hue=s=0", None
    if name == "sepia":
        return "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131", None
    if name == "invert":
        return "negate", None
    if name == "blur":
        return f"gblur=sigma={_num(arg, 8)}", None
    if name == "sharpen":
        return "unsharp=5:5:1.2", None
    if name == "vignette":
        return "vignette=PI/4", None
    if name == "brighten":
        return f"eq=brightness={_num(arg, 0.1)}", None
    if name == "contrast":
        return f"eq=contrast={_num(arg, 1.3)}:saturation=1.15", None
    if name == "warm":
        return "colorbalance=rs=.12:bs=-.12:rm=.08:bm=-.08", None
    if name == "cool":
        return "colorbalance=rs=-.1:bs=.15:rm=-.06:bm=.1", None
    if name == "noise":  # film grain
        return f"noise=alls={int(_num(arg, 18))}:allf=t+u", None
    if name == "pixelate":
        n = int(_num(arg, 12))
        return f"scale=iw/{n}:ih/{n}:flags=neighbor,scale={info['width']}:{info['height']}:flags=neighbor", None
    if name == "mirror":
        return "hflip", None
    if name == "flip":
        return "vflip", None
    if name == "fadein":
        s = _num(arg, 1)
        return f"fade=t=in:st=0:d={s}", f"afade=t=in:st=0:d={s}"
    if name == "fadeout":
        s = _num(arg, 1)
        st = max(0, d - s)
        return f"fade=t=out:st={st}:d={s}", f"afade=t=out:st={st}:d={s}"
    if name == "zoomin":  # slow centered push-in to 1+arg (default 1.25x) over the clip
        z = _num(arg, 0.25)
        w, h = info["width"], info["height"]
        k = f"(1+{z}*t/{max(d, 0.1):.3f})"
        return (f"scale=w='trunc({w}*{k}/2)*2':h='trunc({h}*{k}/2)*2':eval=frame,"
                f"crop={w}:{h}"), None
    if name == "shake":
        a = int(_num(arg, 12))
        return (f"crop=iw-{a*2}:ih-{a*2}:'{a}+{a}*sin(t*40)':'{a}+{a}*cos(t*37)',"
                f"scale={info['width']}:{info['height']}"), None
    if name == "speed":
        s = _num(arg, 2)
        if s <= 0:
            die("speed must be > 0")
        chain, rem = [], s
        while rem > 2.0:
            chain.append("atempo=2.0"); rem /= 2.0
        while rem < 0.5:
            chain.append("atempo=0.5"); rem /= 0.5
        chain.append(f"atempo={rem:.4f}")
        state["duration_scale"] = 1 / s
        return f"setpts=PTS/{s}", ",".join(chain)
    if name == "reverse":
        return "reverse", "areverse"
    die(f"unknown effect '{name}' — run `vedit.py effects`")


EFFECTS = {
    "grayscale": "black & white", "sepia": "warm vintage tone", "invert": "negative",
    "blur[=sigma 8]": "gaussian blur", "sharpen": "crisp detail", "vignette": "dark edges",
    "brighten[=0.1]": "brightness (-1..1)", "contrast[=1.3]": "contrast + saturation boost",
    "warm": "orange grade", "cool": "teal/blue grade", "noise[=18]": "film grain",
    "pixelate[=12]": "mosaic", "mirror": "horizontal flip", "flip": "vertical flip",
    "fadein[=1]": "fade from black (+audio)", "fadeout[=1]": "fade to black (+audio)",
    "zoomin[=0.25]": "slow push-in (0.25 = 25%)", "shake[=12]": "handheld shake (px)",
    "speed[=2]": "speed up/slow down (0.5 = half speed)", "reverse": "play backwards (clips <~30s)",
}


def cmd_effect(a):
    info = probe(a.input)
    state, vf, af = {}, [], []
    for spec in a.effects:
        name, _, arg = spec.partition("=")
        v, au = build_effect(name.strip().lower(), arg or None, info, state)
        if v:
            vf.append(v)
        if au and info["audio"]:
            af.append(au)
        if state.get("duration_scale"):  # later duration-dependent effects see the new length
            info = {**info, "duration": info["duration"] * state.pop("duration_scale")}
    encode(a.input, a.output, vf=",".join(vf) or None, af=",".join(af) or None)


def cmd_effects(_):
    for k, v in EFFECTS.items():
        print(f"  {k:<16} {v}")
    print("\nChain with spaces, applied in order:  vedit.py effect in.mp4 out.mp4 sepia vignette fadeout=1.5")


# ---------------------------------------------------- trim/concat/sample
def cmd_trim(a):
    info = probe(a.input)
    end = a.end if a.end is not None else info["duration"]
    if end <= a.start:
        die("--end must be greater than --start")
    encode(a.input, a.output, extra_in=["-ss", str(a.start), "-to", str(end)])


def cmd_concat(a):
    infos = [probe(p) for p in a.inputs]
    w, h = infos[0]["width"], infos[0]["height"]
    fps = round(infos[0]["fps"]) or 30
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for p in a.inputs:
        cmd += ["-i", p]
    parts, labels = [], ""
    for i, inf in enumerate(infos):
        parts.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                     f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}[v{i}]")
        if inf["audio"]:
            parts.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo[a{i}]")
        else:
            parts.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{inf['duration']}[a{i}]")
        labels += f"[v{i}][a{i}]"
    parts.append(f"{labels}concat=n={len(infos)}:v=1:a=1[v][a]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac",
            "-movflags", "+faststart", a.output]
    run(cmd)
    print(f"wrote {a.output}")


def cmd_sample(a):
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={a.seconds}",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={a.seconds}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", a.output])
    print(f"wrote {a.output}")


def main():
    p = argparse.ArgumentParser(prog="vedit", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("info"); s.add_argument("input")
    s.set_defaults(fn=lambda a: print(json.dumps(probe(a.input), indent=2)))

    s = sub.add_parser("text"); s.add_argument("input"); s.add_argument("output")
    s.add_argument("--text", required=True, help=r"text to show; use \n for a line break")
    s.add_argument("--start", type=float, default=0); s.add_argument("--end", type=float)
    s.add_argument("--position", choices=POSITIONS, default="bottom")
    s.add_argument("--size", type=int, help="font size px (default 7%% of height)")
    s.add_argument("--color", default="white"); s.add_argument("--font")
    s.add_argument("--fade", type=float, default=0.4, help="fade in/out seconds (0 = hard cut)")
    s.add_argument("--box", action="store_true", help="draw a background box")
    s.add_argument("--box-color", default="black@0.55")
    s.add_argument("--outline", type=int, default=0); s.add_argument("--outline-color", default="black")
    s.add_argument("--shadow", action="store_true")
    s.set_defaults(fn=cmd_text)

    s = sub.add_parser("captions"); s.add_argument("input"); s.add_argument("output")
    s.add_argument("--srt", required=True); s.add_argument("--size", type=int, default=22)
    s.set_defaults(fn=cmd_captions)

    s = sub.add_parser("effect"); s.add_argument("input"); s.add_argument("output")
    s.add_argument("effects", nargs="+", metavar="EFFECT[=ARG]")
    s.set_defaults(fn=cmd_effect)

    s = sub.add_parser("effects"); s.set_defaults(fn=cmd_effects)

    s = sub.add_parser("trim"); s.add_argument("input"); s.add_argument("output")
    s.add_argument("--start", type=float, default=0); s.add_argument("--end", type=float)
    s.set_defaults(fn=cmd_trim)

    s = sub.add_parser("concat"); s.add_argument("output"); s.add_argument("inputs", nargs="+")
    s.set_defaults(fn=cmd_concat)

    s = sub.add_parser("sample"); s.add_argument("output")
    s.add_argument("--seconds", type=int, default=5)
    s.set_defaults(fn=cmd_sample)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
