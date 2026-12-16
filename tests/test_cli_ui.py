import os
import time

import cv2
import numpy as np
import pytest
from PIL import Image

pytest.importorskip("PySide6")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from sharpup import cli, theme, ui


def test_cli_photo_and_names(tmp_path, photo_file):
    assert cli.main(["photo", photo_file, "-o", str(tmp_path), "--scale", "2", "--model", "anime-fast"]) == 0
    assert cli.main(["photo", photo_file, "-o", str(tmp_path), "--scale", "2", "--model", "anime-fast"]) == 0     # does not overwrite
    names = sorted(os.listdir(tmp_path))
    assert names == ["p_2x.png", "p_2x_2.png"] and Image.open(tmp_path / names[0]).size == (160, 120)


def test_cli_video_and_errors(tmp_path, pan_video, capsys):
    out = str(tmp_path / "o.mp4")
    assert cli.main(["video", pan_video, "-o", out, "--smooth", "2", "--seconds", "0.3"]) == 0
    assert os.path.exists(out)
    assert cli.main(["video", "/no/such.mp4"]) == 2
    assert cli.main(["photo", str(tmp_path / "nothing.png"), "-o", str(tmp_path)]) == 2


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    theme.init(QSettings("SUTest", "SUTest"))
    return a


def spin(app, cond, t=120):
    end = time.time() + t
    while not cond() and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    assert cond(), "timed out"


def test_photo_tab_preview_and_save(app, tmp_path, photo_file, monkeypatch):
    w = ui.MainWindow()
    w.settings = QSettings("SUTestX", "SUTestX")
    w.show()
    pt = w.photos
    pt.add([photo_file, str(tmp_path / "notes.txt")])
    assert pt.files.count() == 1                                     # the text file is ignored
    spin(app, lambda: pt.cmp.after is not None)
    assert "80 x 60" in pt.size_note.text()
    monkeypatch.setattr(ui.QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(tmp_path)))
    monkeypatch.setattr(ui.QMessageBox, "information", staticmethod(lambda *a, **k: None))
    pt.model.setCurrentIndex(pt.model.findData("anime-fast"))
    pt.start()
    spin(app, lambda: pt.worker is None)
    assert Image.open(tmp_path / "p_4x.png").size == (320, 240)
    w.close()


def test_video_tab_trial_run(app, tmp_path, pan_video, monkeypatch):
    w = ui.MainWindow()
    w.settings = QSettings("SUTestY", "SUTestY")
    w.show()
    vt = w.videos
    vt.load(pan_video)
    assert vt.info.width == 160 and vt.smooth.count() == 4
    assert vt.b_go.isEnabled()
    vt.smooth.setCurrentIndex(1)
    out = str(tmp_path / "ui.mp4")
    monkeypatch.setattr(ui.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (out, "")))
    monkeypatch.setattr(ui.QMessageBox, "information", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(ui.QDesktopServices, "openUrl", staticmethod(lambda *a, **k: True))
    vt.start()
    spin(app, lambda: vt.worker is None)
    assert os.path.exists(out)
    w.close()


def test_video_tab_refuses_overwriting_source(app, pan_video, monkeypatch):
    w = ui.MainWindow()
    w.settings = QSettings("SUTestZ", "SUTestZ")
    vt = w.videos
    vt.load(pan_video)
    vt.smooth.setCurrentIndex(1)
    shown = []
    monkeypatch.setattr(ui.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (pan_video, "")))
    monkeypatch.setattr(ui.QMessageBox, "warning", staticmethod(lambda *a, **k: shown.append(1)))
    vt.start()
    assert shown and vt.worker is None
