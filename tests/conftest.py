import os
import sys

import cv2
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SHARPUP_HOME", str(tmp_path / "home"))


def texture(h=600, w=900, seed=1):
    """A picture with edges and fine detail at several sizes (so motion and sharpness mean something)."""
    rng = np.random.RandomState(seed)
    img = np.zeros((h, w, 3), np.float32)
    for sigma, amp in ((24, 90), (8, 60), (3, 40)):
        n = cv2.GaussianBlur(rng.randn(h, w, 3).astype(np.float32), (0, 0), sigma)
        img += n / (n.std() + 1e-6) * amp
    img += 128
    for _ in range(40):
        c = tuple(int(v) for v in rng.randint(30, 230, 3))
        p = (int(rng.randint(0, w)), int(rng.randint(0, h)))
        if rng.rand() < 0.5:
            cv2.rectangle(img, p, (p[0] + int(rng.randint(20, 90)), p[1] + int(rng.randint(20, 90))), c, -1)
        else:
            cv2.circle(img, p, int(rng.randint(10, 50)), c, -1)
    return np.clip(img, 0, 255).astype(np.uint8)


@pytest.fixture(scope="session")
def photo_file(tmp_path_factory):
    p = tmp_path_factory.mktemp("pic") / "p.png"
    cv2.imwrite(str(p), texture(60, 80, seed=3))
    return str(p)
