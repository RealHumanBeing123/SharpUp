import os

import av
import cv2
import numpy as np
import pytest

from conftest import has_ffmpeg, texture, write_video
from sharpup import enlarge, video


def read(path):
    with av.open(path) as c:
        return [f.to_ndarray(format="bgr24") for f in c.decode(video=0)]


def psnr(a, b):
    return 10 * np.log10(255 ** 2 / ((a.astype(float) - b.astype(float)) ** 2).mean())


def test_probe(pan_video):
    i = video.probe(pan_video)
    assert (i.width, i.height) == (160, 120) and abs(i.fps - 30) < 0.01 and i.frames == 20


def test_interpolation_beats_blending(pan_frames):
    f = pan_frames
    rife, blend = [], []
    for i in range(1, 18, 2):
        t = f[i]
        rife.append(psnr(video.interpolate(f[i - 1], f[i + 1], 0.5), t))
        blend.append(psnr(((f[i - 1].astype(float) + f[i + 1]) / 2).astype(np.uint8), t))
    assert np.mean(rife) > np.mean(blend) + 4


def test_interpolate_handles_odd_sizes():
    a, b = texture(101, 77, 1), texture(101, 77, 2)
    assert video.interpolate(a, b, 0.3).shape == a.shape


def test_cut_detection(pan_frames):
    f = pan_frames
    assert not any(video.is_cut(a, b) for a, b in zip(f, f[1:]))
    other = texture(120, 160, seed=99)
    assert video.is_cut(f[5], other)
    black = np.zeros_like(f[0])
    assert video.is_cut(f[0], np.full_like(f[0], 255)) and not video.is_cut(black, black)


def test_smooth_doubles_frames_keeps_length_and_sound(tmp_path, pan_video):
    out = str(tmp_path / "o.mp4")
    n = video.process(pan_video, out, smooth=2)
    assert n == 40
    with av.open(out) as c:
        v = c.streams.video[0]
        assert float(v.average_rate) == 60 and v.width == 160
        assert abs(float(c.duration / av.time_base) - 20 / 30) < 0.05
        if has_ffmpeg():
            assert len(c.streams.audio) == 1
    assert not os.path.exists(out + ".part.mp4")


def test_enlarge_video_even_size(tmp_path):
    frames = [texture(48, 64, seed=i)[:, :] for i in range(4)]
    src = str(tmp_path / "s.mp4")
    write_video(src, frames)
    out = str(tmp_path / "o.mp4")
    video.process(src, out, scale=2.5, model="anime-fast")
    f = read(out)
    assert len(f) == 4 and f[0].shape[1] % 2 == 0 and f[0].shape[:2] == (120, 160)


def test_scene_cut_is_held_not_morphed(tmp_path, pan_frames):
    shot2 = [texture(120, 160, seed=50 + i // 6) for i in range(8)]
    frames = pan_frames[:6] + shot2[:6]
    src = str(tmp_path / "c.mp4")
    write_video(src, frames)
    out = str(tmp_path / "o.mp4")
    video.process(src, out, smooth=2)
    got = read(out)
    assert len(got) == 24
    mid = got[11]                                   # the made-up picture that sits right at the cut (between source 5 and 6)
    assert psnr(mid, got[10]) > 35                  # it repeats the last picture of shot one


@pytest.mark.skipif(not has_ffmpeg(), reason="needs ffmpeg to make a rotated clip")
def test_phone_rotation_flag_is_respected(tmp_path, pan_frames):
    src = str(tmp_path / "rot.mp4")
    write_video(src, pan_frames[:6], rotation=90)
    i = video.probe(src)
    assert (i.width, i.height) == (120, 160)
    out = str(tmp_path / "o.mp4")
    video.process(src, out, smooth=1, scale=1.0)
    with av.open(out) as c:
        assert (c.streams.video[0].width, c.streams.video[0].height) == (120, 160)
        assert (getattr(next(c.decode(video=0)), "rotation", 0) or 0) == 0


@pytest.mark.skipif(not has_ffmpeg(), reason="needs ffmpeg")
def test_opus_sound_is_converted_to_aac(tmp_path, pan_frames):
    src = str(tmp_path / "o.webm")
    import subprocess
    mp = str(tmp_path / "a.mp4")
    write_video(mp, pan_frames, audio="aac")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", mp, "-c:v", "libvpx-vp9", "-b:v", "1M", "-c:a", "libopus", src], check=True)
    out = str(tmp_path / "x.mp4")
    video.process(src, out, smooth=1, scale=1.0)
    with av.open(out) as c:
        assert [a.codec_context.name for a in c.streams.audio] == ["aac"]
        assert sum(1 for _ in c.decode(audio=0)) > 5


def test_first_seconds_only(tmp_path, pan_video):
    out = str(tmp_path / "o.mp4")
    n = video.process(pan_video, out, smooth=1, scale=1.0, limit_seconds=0.3)
    assert 8 <= n <= 10


def test_cancel_leaves_nothing(tmp_path, pan_video):
    out = str(tmp_path / "o.mp4")
    k = {"n": 0}

    def cancel():
        k["n"] += 1
        return k["n"] > 3
    with pytest.raises(enlarge.Cancelled):
        video.process(pan_video, out, smooth=2, cancel=cancel)
    assert os.listdir(tmp_path) == [] or all(not f.startswith("o.mp4") for f in os.listdir(tmp_path))


def test_too_many_frames_per_second(tmp_path):
    frames = [texture(48, 64, seed=i) for i in range(3)]
    src = str(tmp_path / "s.mp4")
    write_video(src, frames, fps=50)
    with pytest.raises(ValueError):
        video.process(src, str(tmp_path / "o.mp4"), smooth=3)          # 150 fps


@pytest.mark.skipif(not has_ffmpeg(), reason="needs ffmpeg")
@pytest.mark.parametrize("tag", ["bt709", "bt470bg"])
def test_colours_do_not_shift(tmp_path, tag):
    import subprocess
    src = str(tmp_path / "bars.mp4")
    matrix = "bt709" if tag == "bt709" else "bt601"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=0.5",
                    "-vf", f"scale=out_color_matrix={matrix}:out_range=tv,format=yuv420p", "-c:v", "libx264", "-crf", "10", "-colorspace", tag,
                    "-color_primaries", "bt709" if tag == "bt709" else "bt470bg", "-color_trc", "bt709" if tag == "bt709" else "gamma28", src], check=True)
    out = str(tmp_path / "o.mp4")
    video.process(src, out, smooth=1, scale=1.0, crf=10)

    def planes(p):
        with av.open(p) as c:
            f = next(c.decode(video=0))
            return f.to_ndarray(format="yuv420p").astype(float), int(f.colorspace)
    (a, ca), (b, cb) = planes(src), planes(out)
    assert np.abs(a[:240] - b[:240]).mean() < 2.0 and np.abs(a[240:] - b[240:]).mean() < 1.5
    assert (ca == 1) == (cb == 1)                      # 709 stays 709; 601 stays a 601 flavour
