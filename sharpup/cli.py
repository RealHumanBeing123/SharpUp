"""Command line.
  python -m sharpup photo a.jpg b.png -o out_folder --scale 2 --model general
"""
import argparse
import os
import sys

from . import enlarge, models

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
    ap = argparse.ArgumentParser(prog="sharpup", description="Make pictures bigger and sharper.")
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("photo")
    p.add_argument("files", nargs="+")
    p.add_argument("-o", "--outdir", default=".")
    p.add_argument("--scale", type=float, default=4)
    p.add_argument("--model", default="general", choices=MODEL_KEYS)
    p.add_argument("--format", default="png", choices=["png", "jpg", "webp"])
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
    except (enlarge.TooBig, ValueError, FileNotFoundError) as e:
        print("Error:", e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
