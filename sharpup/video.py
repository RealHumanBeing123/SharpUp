"""Video: make it bigger and sharper, and/or add in-between frames so motion looks smoother. Sound is kept."""
import os
import time
from dataclasses import dataclass
from fractions import Fraction

import av
import cv2
from av.video.reformatter import ColorRange, Colorspace
import numpy as np

from . import enlarge, models
from .enlarge import Cancelled

COPY_AUDIO_OK = {"aac", "mp3", "ac3", "eac3", "alac"}        # these can go into an .mp4 untouched; anything else is converted to AAC
CUT_CORR = 0.6                                                # how alike two shots' tiny pictures must be (1 = identical)
CUT_LEVEL = 0.22                                               # average brightness jump (0..1) between frames that counts as a scene cut
MAX_FPS = 120


@dataclass
class Info:
    width: int
    height: int
    fps: float
    duration: float          # seconds (0 when unknown)
    frames: int              # estimated
    has_audio: bool
    codec: str
    rotation: int


def matrix_of(frame, height=None):
    """Which YUV->RGB matrix the video uses: HD is BT.709, SD is BT.601 (the file's own tag wins, otherwise guess by size)."""
    try:
        tag = int(frame.colorspace)
    except Exception:
        tag = 2
    if tag in (1, 9):                     # BT.709 (BT.2020 is treated like it; HDR is not tone-mapped)
        return Colorspace.ITU709
    if tag in (4, 5, 6, 7):
        return Colorspace.ITU601
    return Colorspace.ITU709 if (height or frame.height) >= 720 else Colorspace.ITU601


def range_of(frame):
    return ColorRange.JPEG if int(getattr(frame, "color_range", 0) or 0) == 2 else ColorRange.MPEG


def to_bgr(frame):
    """A decoded frame as a BGR picture, using the video's own colour matrix and range (otherwise colours shift)."""
    m, r = matrix_of(frame), range_of(frame)
    return frame.reformat(format="bgr24", src_colorspace=m, src_color_range=r).to_ndarray(), m, r


def _rotate(img, rotation):
    r = int(rotation or 0) % 360
    if r == 90:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    if r == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if r == 270:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    return img


def _fps(vs):
    r = vs.average_rate or vs.guessed_rate or vs.base_rate
    return Fraction(r).limit_denominator(100000) if r else Fraction(30)


def probe(path):
    with av.open(str(path)) as c:
        if not c.streams.video:
            raise ValueError("This file has no picture track.")
        vs = c.streams.video[0]
        fr = next(c.decode(vs), None)
        if fr is None:
            raise ValueError("Could not read any picture from this file.")
        rot = getattr(fr, "rotation", 0) or 0
        w, h = fr.width, fr.height
        if int(rot) % 180:
            w, h = h, w
        fps = _fps(vs)
        dur = float(c.duration / av.time_base) if c.duration else (float(vs.duration * vs.time_base) if vs.duration else 0.0)
        frames = vs.frames or int(round(dur * float(fps)))
        return Info(w, h, float(fps), dur, frames, bool(c.streams.audio), vs.codec_context.name, int(rot))


def even(v):
    return int(v) - int(v) % 2


def output_size(w, h, scale):
    return even(round(w * scale)), even(round(h * scale))


def _tiny(x):
    return cv2.GaussianBlur(cv2.cvtColor(cv2.resize(x, (64, 36), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 1.0)


def is_cut(a, b):
    """True when b is a different shot than a: the little pictures stop looking alike (or the brightness jumps)."""
    ga, gb = _tiny(a), _tiny(b)
    if float(np.abs(ga - gb).mean()) / 255.0 > CUT_LEVEL:
        return True
    za, zb = ga - ga.mean(), gb - gb.mean()
    den = float(np.sqrt((za * za).sum() * (zb * zb).sum()))
    if den < 1e-3:                                   # one of them is flat (black frame): only the brightness test applies
        return False
    return float((za * zb).sum() / den) < CUT_CORR


def interpolate(a, b, t):
    """The picture a fraction t of the way from frame a to frame b (both BGR uint8, same size)."""
    h, w = a.shape[:2]
    H, W = (h + 63) // 64 * 64, (w + 63) // 64 * 64
    def prep(x):
        x = np.ascontiguousarray(x[:, :, ::-1]).astype(np.float32) / 255.0
        if (H, W) != (h, w):
            x = np.pad(x, ((0, H - h), (0, W - w), (0, 0)), mode="edge")
        return np.ascontiguousarray(x.transpose(2, 0, 1))
    o = models.run_rife(prep(a), prep(b), float(t))
    o = np.clip(o.transpose(1, 2, 0)[:h, :w, ::-1], 0, 1)
    return (o * 255 + 0.5).astype(np.uint8)


def process(src, dst, scale=1.0, model="general", smooth=1, crf=18, limit_seconds=None, progress=None, cancel=None):
    """Writes `dst` (.mp4). smooth: 1 = keep the frame rate, 2/3/4 = that many times more frames.
    progress(done_frames, total_frames, seconds_left_or_None). Returns the number of frames written."""
    smooth = int(smooth)
    info = probe(src)
    if info.fps * smooth > MAX_FPS + 1e-6:
        raise ValueError(f"{info.fps:.0f} fps x {smooth} would be above {MAX_FPS} frames per second.")
    ow, oh = output_size(info.width, info.height, scale)
    if ow * oh > 8300 * 4700:
        raise enlarge.TooBig(f"{ow} x {oh} is bigger than 8K.")
    out_fps = Fraction(_fps_of(src)) * smooth
    in_frames = info.frames if not limit_seconds else int(min(info.frames or 10**9, limit_seconds * info.fps))
    total = max(1, in_frames * smooth)
    tmp = str(dst) + ".part.mp4"
    inp = av.open(str(src))
    out = av.open(tmp, "w", format="mp4")
    state = {"n": 0, "t0": time.time(), "last_ui": 0.0}
    try:
        vs = inp.streams.video[0]
        vs.thread_type = "AUTO"
        ain = inp.streams.audio[0] if inp.streams.audio else None
        aout = resampler = None
        if ain is not None:
            if ain.codec_context.name in COPY_AUDIO_OK:
                aout = out.add_stream_from_template(ain)
            else:
                aout = out.add_stream("aac", rate=ain.codec_context.sample_rate or 44100)
                resampler = av.AudioResampler(format="fltp", layout=ain.codec_context.layout.name if ain.codec_context.layout else "stereo", rate=aout.codec_context.sample_rate)
        venc = out.add_stream("libx264", rate=out_fps)
        venc.width, venc.height, venc.pix_fmt = ow, oh, "yuv420p"
        venc.options = {"crf": str(int(crf)), "preset": "veryfast"}

        def write(img):
            if cancel and cancel():
                raise Cancelled()
            if scale != 1.0:
                img = enlarge.enlarge(img, scale, model, None, cancel)
            if img.shape[1] != ow or img.shape[0] != oh:
                img = cv2.resize(img, (ow, oh), interpolation=cv2.INTER_AREA if img.shape[1] > ow else cv2.INTER_CUBIC)
            m, r = state.get("matrix", Colorspace.ITU709), state.get("range", ColorRange.MPEG)
            if not state.get("tagged"):                         # tell players which matrix the new video uses
                cc = venc.codec_context
                cc.colorspace = 1 if m == Colorspace.ITU709 else 6
                cc.color_range = 2 if r == ColorRange.JPEG else 1
                state["tagged"] = True
            f = av.VideoFrame.from_ndarray(np.ascontiguousarray(img), format="bgr24").reformat(format="yuv420p", dst_colorspace=m, dst_color_range=r)
            f.pts = state["n"]
            f.time_base = 1 / out_fps
            for p in venc.encode(f):
                out.mux(p)
            state["n"] += 1
            if progress:
                done = state["n"]
                el = time.time() - state["t0"]
                eta = el / done * (total - done) if done >= 2 else None
                progress(min(done, total), total, eta)

        prev = None
        limit_t = limit_seconds
        stop = False
        for packet in inp.demux(*([vs] + ([ain] if ain is not None else []))):
            if packet.stream is not vs and packet.dts is None:
                continue
            if packet.stream is vs:
                for fr in packet.decode():
                    if limit_t and fr.pts is not None and float(fr.pts * vs.time_base) >= limit_t:
                        stop = True
                        break
                    arr, state["matrix"], state["range"] = to_bgr(fr)
                    cur = _rotate(arr, getattr(fr, "rotation", 0))
                    if prev is not None:
                        cut = smooth > 1 and is_cut(prev, cur)
                        for k in range(1, smooth):
                            write(prev if cut else interpolate(prev, cur, k / smooth))
                    write(cur)
                    prev = cur
                if stop:
                    break
            elif aout is not None:
                if limit_t and packet.pts is not None and float(packet.pts * ain.time_base) >= limit_t:
                    continue
                if resampler is None:
                    packet.stream = aout
                    out.mux(packet)
                else:
                    for af in packet.decode():
                        af.pts = None
                        for rf in resampler.resample(af):
                            for p in aout.encode(rf):
                                out.mux(p)
        for _ in range(smooth - 1):          # keep the video as long as the sound
            if prev is not None:
                write(prev)
        for p in venc.encode():
            out.mux(p)
        if resampler is not None:
            for rf in resampler.resample(None) or []:
                for p in aout.encode(rf):
                    out.mux(p)
            for p in aout.encode():
                out.mux(p)
        out.close()
        inp.close()
        os.replace(tmp, dst)
        return state["n"]
    except BaseException:
        try:
            out.close()
        except Exception:
            pass
        try:
            inp.close()
        except Exception:
            pass
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _fps_of(src):
    with av.open(str(src)) as c:
        return _fps(c.streams.video[0])


def sample_frame(src, seconds=0.0):
    """One picture from the video (BGR), for the before/after preview."""
    with av.open(str(src)) as c:
        vs = c.streams.video[0]
        if seconds > 0:
            try:
                c.seek(int(seconds / vs.time_base), stream=vs)
            except Exception:
                pass
        for fr in c.decode(vs):
            return _rotate(to_bgr(fr)[0], getattr(fr, "rotation", 0))
    raise ValueError("Could not read a picture from this file.")
