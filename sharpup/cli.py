"""Command line.
  python -m sharpup photo a.jpg b.png -o out_folder --scale 2 --model general
  python -m sharpup video clip.mp4 -o clip_big.mp4 --scale 2 --smooth 2 --seconds 3
"""
import argparse
import os
import sys

import av

from . import enlarge, models, video

MODEL_KEYS = [m.key for m in models.ENLARGERS]


def photo_name(src, outdir, scale, fmt):
    base = os.path.splitext(os.path.basename(src))[0]
    tag = f"{scale:g}x"
    p = os.path.join(outdir, f"{base}_{tag}.{fmt}")
    n = 2
    while os.path.exists(p):
        p = os.path.join(outdir, f"{base}_{tag}_{n}.{fmt}")
        n += 1
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sharpup", description="Make pictures and videos bigger and sharper, and videos smoother.")
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("photo")
    p.add_argument("files", nargs="+")
    p.add_argument("-o", "--outdir", default=".")
    p.add_argument("--scale", type=float, default=4)
    p.add_argument("--model", default="general", choices=MODEL_KEYS)
    p.add_argument("--format", default="png", choices=["png", "jpg", "webp"])
    v = sub.add_parser("video")
    v.add_argument("file")
    v.add_argument("-o", "--output", default=None)
    v.add_argument("--scale", type=float, default=1, help="1 = keep the size")
    v.add_argument("--model", default="general", choices=MODEL_KEYS)
    v.add_argument("--smooth", type=int, default=1, choices=[1, 2, 3, 4], help="1 = keep the frame rate; 2/3/4 = that many times more frames")
    v.add_argument("--seconds", type=float, default=None, help="only do the first N seconds (to try the settings)")
    v.add_argument("--quality", type=int, default=18, help="x264 CRF: lower is better and bigger (default 18)")
    a = ap.parse_args(argv)
    try:
        if a.what == "photo":
            os.makedirs(a.outdir, exist_ok=True)
            for f in a.files:
                bgr, alpha = enlarge.load_picture(f)
                big, al = enlarge.enlarge_with_alpha(bgr, alpha, a.scale, a.model)
                out = photo_name(f, a.outdir, a.scale, a.format)
                enlarge.save_picture(out, big, al)
                print(f"{os.path.basename(f)} -> {out}  ({big.shape[1]} x {big.shape[0]})", flush=True)
        else:
            if not os.path.exists(a.file):
                print("Not found:", a.file, file=sys.stderr)
                return 2
            out = a.output or os.path.splitext(a.file)[0] + "_sharpup.mp4"
            n = video.process(a.file, out, a.scale, a.model, a.smooth, a.quality, a.seconds,
                              lambda d, t, eta: print(f"\r{d}/{t} frames" + (f", about {eta / 60:.1f} min left" if eta else ""), end="", flush=True))
            print(f"\nSaved {out} ({n} frames)")
    except (enlarge.TooBig, ValueError, FileNotFoundError, av.error.FFmpegError) as e:
        print("Error:", e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
