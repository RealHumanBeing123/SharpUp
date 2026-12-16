import cv2
import numpy as np
import pytest
from PIL import Image

from conftest import texture
from sharpup import enlarge, models


def test_every_model_file_is_there_and_gives_4x():
    assert len(models.present_enlargers()) == len(models.ENLARGERS) and models.rife_present()
    for m in models.ENLARGERS:
        out = models.run_enlarger(m.key, np.random.rand(3, 24, 32).astype(np.float32))
        assert out.shape == (3, 96, 128), m.key
    assert models.rife_session() is not None


@pytest.mark.parametrize("scale", [1.5, 2, 3, 4])
def test_output_size(scale):
    img = texture(50, 70)
    out = enlarge.enlarge(img, scale, "anime-fast")
    assert out.shape[:2] == (round(50 * scale), round(70 * scale)) and out.dtype == np.uint8


def test_tiles_leave_no_seams():
    img = texture(330, 400, seed=5)                   # bigger than one piece
    tiled = enlarge.enlarge(img, 4, "anime-fast")
    rgb = np.ascontiguousarray(img[:, :, ::-1]).astype(np.float32) / 255
    whole = models.run_enlarger("anime-fast", np.ascontiguousarray(rgb.transpose(2, 0, 1)))
    whole = (np.clip(whole.transpose(1, 2, 0)[:, :, ::-1], 0, 1) * 255 + .5).astype(np.uint8)
    d = np.abs(tiled.astype(int) - whole.astype(int)).max(axis=2)
    m = 64
    assert d[m:-m, m:-m].max() <= 8


def test_sharper_than_ordinary_enlarging():
    hi = texture(240, 320, seed=7)
    lo = cv2.resize(hi, (80, 60), interpolation=cv2.INTER_AREA)
    ok, enc = cv2.imencode(".jpg", lo, [cv2.IMWRITE_JPEG_QUALITY, 60])
    lo = cv2.imdecode(enc, 1)
    ai = enlarge.enlarge(lo, 4, "general")
    bic = cv2.resize(lo, (320, 240), interpolation=cv2.INTER_CUBIC)

    def edge(x):
        g = cv2.cvtColor(x, cv2.COLOR_BGR2GRAY).astype(np.float32)
        return float(np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)).mean())
    assert edge(ai) > edge(bic) * 1.15


def test_cancel_and_size_limit():
    img = texture(300, 300)
    with pytest.raises(enlarge.Cancelled):
        enlarge.enlarge(img, 4, "general", cancel=lambda: True)
    with pytest.raises(enlarge.TooBig):
        enlarge.enlarge(np.zeros((6000, 6000, 3), np.uint8), 4, "general")


def test_alpha_is_kept(tmp_path):
    rgba = np.dstack([texture(40, 50)[:, :, ::-1], np.tile(np.linspace(0, 255, 50).astype(np.uint8), (40, 1))])
    f = tmp_path / "a.png"
    Image.fromarray(rgba, "RGBA").save(f)
    bgr, a = enlarge.load_picture(str(f))
    big, al = enlarge.enlarge_with_alpha(bgr, a, 2, "anime-fast")
    out = tmp_path / "o.png"
    enlarge.save_picture(str(out), big, al)
    back = Image.open(out)
    assert back.mode == "RGBA" and back.size == (100, 80)
    assert back.getchannel("A").getpixel((99, 10)) > 240 and back.getchannel("A").getpixel((0, 10)) < 15
    with pytest.raises(ValueError):
        enlarge.save_picture(str(tmp_path / "x.jpg"), big, al)


def test_odd_picture_kinds_load(tmp_path):
    Image.fromarray((np.random.rand(30, 20) * 65535).astype(np.uint16)).save(tmp_path / "g16.png")     # 16-bit grey
    Image.new("P", (20, 30)).save(tmp_path / "pal.png")
    Image.new("L", (20, 30), 90).save(tmp_path / "grey.jpg")
    for n in ("g16.png", "pal.png", "grey.jpg"):
        bgr, a = enlarge.load_picture(str(tmp_path / n))
        assert bgr.shape == (30, 20, 3) and bgr.dtype == np.uint8


def test_exif_turn_is_applied(tmp_path):
    im = Image.new("RGB", (200, 100), (255, 0, 0))
    ex = im.getexif()
    ex[274] = 6
    im.save(tmp_path / "r.jpg", exif=ex)
    assert enlarge.load_picture(str(tmp_path / "r.jpg"))[0].shape[:2] == (200, 100)


@pytest.mark.parametrize("ext", ["png", "jpg", "webp"])
def test_save_formats(tmp_path, ext):
    img = texture(30, 40)
    f = str(tmp_path / f"x.{ext}")
    enlarge.save_picture(f, img)
    assert Image.open(f).size == (40, 30)


def test_missing_model_gives_a_helpful_message(monkeypatch, tmp_path):
    monkeypatch.setattr(models, "DATA", tmp_path)
    models._cache.clear()
    assert models.present_enlargers() == [] and not models.rife_present()
    with pytest.raises(FileNotFoundError, match="SharpUp_extra_smoother.zip"):
        models.rife_session()
    with pytest.raises(FileNotFoundError, match="SharpUp_extra_cartoon_best.zip"):
        models.enlarger_session("anime-best")
    models._cache.clear()
