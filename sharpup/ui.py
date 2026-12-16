"""The SharpUp window: a Photos tab and a Video tab."""
import os
import sys
import threading
import time
import traceback

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QProgressBar,
                               QPushButton, QTabWidget, QVBoxLayout, QWidget)

from . import __version__, cli, enlarge, models, paths, theme, video

ORG = "SharpUp"
PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp")
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".ts")
SCALES = [("2 times bigger", 2.0), ("3 times bigger", 3.0), ("4 times bigger", 4.0)]


def to_qimage(img):
    img = np.ascontiguousarray(img)
    h, w = img.shape[:2]
    rgb = np.ascontiguousarray(img[:, :, ::-1])
    return QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()


def fmt_time(sec):
    if sec is None:
        return "working it out…"
    sec = int(sec)
    if sec >= 3600:
        return f"{sec // 3600} h {(sec % 3600) // 60} min"
    if sec >= 60:
        return f"{sec // 60} min {sec % 60} s"
    return f"{sec} s"


class CompareView(QWidget):
    """Before / after: drag the divider. 'Before' is stretched to the same size so you compare like with like."""

    def __init__(self):
        super().__init__()
        self.before = self.after = None
        self.pos = 0.5
        self.setMinimumSize(320, 260)

    def set_images(self, before, after):
        self.before = QPixmap.fromImage(to_qimage(before)) if before is not None else None
        self.after = QPixmap.fromImage(to_qimage(after)) if after is not None else None
        self.update()

    def _rect(self):
        pm = self.after or self.before
        if not pm:
            return 0, 0, 1, 1
        s = min((self.width() - 12) / pm.width(), (self.height() - 12) / pm.height())
        w, h = pm.width() * s, pm.height() * s
        return (self.width() - w) / 2, (self.height() - h) / 2, w, h

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.fillRect(self.rect(), self.palette().alternateBase())
        if not (self.before or self.after):
            p.setPen(self.palette().text().color())
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Pick a picture to see before and after here")
            return
        x, y, w, h = self._rect()
        cut = x + w * self.pos
        if self.before:
            p.setClipRect(int(x), int(y), int(cut - x), int(h) + 1)
            p.drawPixmap(int(x), int(y), int(w), int(h), self.before)
        if self.after:
            p.setClipRect(int(cut), int(y), int(x + w - cut) + 1, int(h) + 1)
            p.drawPixmap(int(x), int(y), int(w), int(h), self.after)
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255), 2))
        p.drawLine(int(cut), int(y), int(cut), int(y + h))
        p.setPen(QColor(255, 255, 255))
        p.fillRect(int(x) + 4, int(y) + 4, 60, 20, QColor(0, 0, 0, 150))
        p.drawText(int(x) + 10, int(y) + 19, "Before")
        p.fillRect(int(x + w) - 56, int(y) + 4, 52, 20, QColor(0, 0, 0, 150))
        p.drawText(int(x + w) - 50, int(y) + 19, "After")

    def _move(self, e):
        x, y, w, h = self._rect()
        self.pos = min(1.0, max(0.0, (e.position().x() - x) / w))
        self.update()

    def mousePressEvent(self, e):
        self._move(e)

    def mouseMoveEvent(self, e):
        self._move(e)


class PhotoWorker(QThread):
    step = Signal(int, int, str, float)       # number, total, name, fraction of this picture
    done = Signal(list, list)                 # saved files, problems

    def __init__(self, files, outdir, scale, model, fmt):
        super().__init__()
        self.files, self.outdir, self.scale, self.model, self.fmt = files, outdir, scale, model, fmt
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        saved, bad = [], []
        n = len(self.files)
        for i, f in enumerate(self.files, 1):
            if self._stop:
                break
            name = os.path.basename(f)
            try:
                self.step.emit(i, n, name, 0.0)
                bgr, alpha = enlarge.load_picture(f)
                big, al = enlarge.enlarge_with_alpha(bgr, alpha, self.scale, self.model,
                                                     lambda fr: self.step.emit(i, n, name, fr), lambda: self._stop)
                out = cli.photo_name(f, self.outdir, self.scale, self.fmt)
                enlarge.save_picture(out, big, al)
                saved.append(out)
            except enlarge.Cancelled:
                break
            except Exception as e:
                bad.append(f"{name}: {e}")
        self.done.emit(saved, bad)


class PreviewWorker(QThread):
    ready = Signal(object, object, str)

    def __init__(self, before, scale, model):
        super().__init__()
        self.before, self.scale, self.model = before, scale, model

    def run(self):
        try:
            self.ready.emit(self.before, enlarge.enlarge(self.before, self.scale, self.model), "")
        except Exception as e:
            self.ready.emit(self.before, None, str(e))


class VideoWorker(QThread):
    progress = Signal(int, int, object)
    done = Signal(str, str)           # saved path ('' if none), message

    def __init__(self, src, dst, scale, model, smooth, crf, seconds):
        super().__init__()
        self.args = (src, dst, scale, model, smooth, crf, seconds)
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        src, dst, scale, model, smooth, crf, seconds = self.args
        try:
            n = video.process(src, dst, scale, model, smooth, crf, seconds, lambda d, t, e: self.progress.emit(d, t, e), lambda: self._stop)
            self.done.emit(dst, f"{n} frames written.")
        except enlarge.Cancelled:
            self.done.emit("", "Stopped.")
        except Exception as e:
            self.done.emit("", f"{type(e).__name__}: {e}")


def model_combo(settings, key):
    c = QComboBox()
    for m in models.present_enlargers():
        c.addItem(m.label, m.key)
        c.setItemData(c.count() - 1, m.about, Qt.ItemDataRole.ToolTipRole)
    c.setCurrentIndex(max(0, c.findData(settings.value(key, "general"))))
    return c


class PhotoTab(QWidget):
    def __init__(self, settings, status):
        super().__init__()
        self.settings, self.status = settings, status
        self.worker = None
        self.pworker = None
        self.pgen = 0
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>Pictures</b> (add them or drop them here)"))
        self.files = QListWidget()
        self.files.setIconSize(QSize(56, 56))
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.files.currentRowChanged.connect(self.preview)
        left.addWidget(self.files, 1)
        row = QHBoxLayout()
        b = QPushButton("Add pictures…")
        b.clicked.connect(self.add_dialog)
        self.b_rm = QPushButton("Remove")
        self.b_rm.clicked.connect(self.remove)
        row.addWidget(b)
        row.addWidget(self.b_rm)
        left.addLayout(row)
        box = QGroupBox("Settings")
        f = QFormLayout(box)
        self.model = model_combo(settings, "photo_model")
        self.model.currentIndexChanged.connect(self.changed)
        f.addRow("Kind of picture:", self.model)
        self.scale = QComboBox()
        for t, s in SCALES:
            self.scale.addItem(t, s)
        self.scale.setCurrentIndex(max(0, self.scale.findData(float(settings.value("photo_scale", 4.0)))))
        self.scale.currentIndexChanged.connect(self.changed)
        f.addRow("Size:", self.scale)
        self.fmt = QComboBox()
        self.fmt.addItem("PNG (best quality, big files)", "png")
        self.fmt.addItem("JPG (smaller files)", "jpg")
        self.fmt.addItem("WebP (small files)", "webp")
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(settings.value("photo_fmt", "png"))))
        f.addRow("Save as:", self.fmt)
        self.size_note = QLabel("")
        f.addRow("Result:", self.size_note)
        left.addWidget(box)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(380)
        top.addWidget(lw)
        right = QVBoxLayout()
        self.cmp = CompareView()
        self.preview_note = QLabel("The preview enlarges a small piece (up to 200 x 200 pixels) from the middle of the picture.")
        self.preview_note.setWordWrap(True)
        right.addWidget(self.cmp, 1)
        right.addWidget(self.preview_note)
        top.addLayout(right, 1)
        v.addLayout(top, 1)
        row = QHBoxLayout()
        self.b_go = QPushButton("Make them bigger…")
        self.b_go.clicked.connect(self.start)
        self.b_stop = QPushButton("Stop")
        self.b_stop.clicked.connect(lambda: self.worker and self.worker.stop())
        self.b_stop.setVisible(False)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        row.addWidget(self.b_go)
        row.addWidget(self.bar, 1)
        row.addWidget(self.b_stop)
        v.addLayout(row)
        self.setAcceptDrops(True)
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.run_preview)

    # --- list
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add([u.toLocalFile() for u in e.mimeData().urls()])

    def add_dialog(self):
        exts = " ".join("*" + x for x in PHOTO_EXTS)
        files, _ = QFileDialog.getOpenFileNames(self, "Choose pictures", self.settings.value("last_dir", ""), f"Pictures ({exts});;All files (*)")
        if files:
            self.settings.setValue("last_dir", os.path.dirname(files[0]))
            self.add(files)

    def add(self, files):
        have = {self.files.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.files.count())}
        for f in files:
            if os.path.isdir(f):
                self.add([os.path.join(f, n) for n in sorted(os.listdir(f))])
                continue
            if not f.lower().endswith(PHOTO_EXTS) or f in have:
                continue
            it = QListWidgetItem(os.path.basename(f))
            it.setData(Qt.ItemDataRole.UserRole, f)
            try:
                bgr, _ = enlarge.load_picture(f)
                h, w = bgr.shape[:2]
                t = 56 / max(h, w)
                it.setIcon(QIcon(QPixmap.fromImage(to_qimage(cv2.resize(bgr, (max(1, int(w * t)), max(1, int(h * t))), interpolation=cv2.INTER_AREA)))))
                it.setToolTip(f"{w} x {h} pixels")
                it.setData(Qt.ItemDataRole.UserRole + 1, (w, h))
            except Exception as e:
                it.setToolTip(f"Could not open: {e}")
                it.setForeground(QColor(200, 60, 60))
            self.files.addItem(it)
            have.add(f)
        if self.files.currentRow() < 0 and self.files.count():
            self.files.setCurrentRow(0)
        self.changed()

    def remove(self):
        for it in self.files.selectedItems():
            self.files.takeItem(self.files.row(it))
        self.changed()

    def changed(self, *_):
        self.settings.setValue("photo_model", self.model.currentData())
        self.settings.setValue("photo_scale", self.scale.currentData())
        self.settings.setValue("photo_fmt", self.fmt.currentData())
        it = self.files.currentItem()
        wh = it.data(Qt.ItemDataRole.UserRole + 1) if it else None
        if wh:
            ow, oh = enlarge.output_size(wh[0], wh[1], self.scale.currentData())
            self.size_note.setText(f"{wh[0]} x {wh[1]}  →  {ow} x {oh} pixels")
        else:
            self.size_note.setText("")
        self.b_go.setEnabled(self.files.count() > 0 and self.worker is None)
        self.b_rm.setEnabled(self.files.count() > 0)
        self.timer.start()

    # --- preview
    def preview(self, _row):
        self.changed()

    def run_preview(self):
        it = self.files.currentItem()
        if it is None:
            self.cmp.set_images(None, None)
            return
        if self.pworker is not None:
            self.timer.start()
            return
        try:
            bgr, _ = enlarge.load_picture(it.data(Qt.ItemDataRole.UserRole))
        except Exception:
            return
        h, w = bgr.shape[:2]
        c = min(200, h, w)
        y0, x0 = (h - c) // 2, (w - c) // 2
        crop = np.ascontiguousarray(bgr[y0:y0 + c, x0:x0 + c])
        self.pworker = PreviewWorker(crop, self.scale.currentData(), self.model.currentData())
        self.pworker.ready.connect(self.preview_ready)
        self.pworker.finished.connect(lambda: setattr(self, "pworker", None))
        self.pworker.start()

    def preview_ready(self, before, after, err):
        if after is None:
            self.preview_note.setText("Could not make the preview: " + err)
            return
        s = self.scale.currentData()
        stretched = cv2.resize(before, (after.shape[1], after.shape[0]), interpolation=cv2.INTER_CUBIC)
        self.cmp.set_images(stretched, after)
        self.preview_note.setText("Left: your picture enlarged the ordinary way (what other programs do). Right: SharpUp. Drag across to compare.")

    # --- go
    def start(self):
        files = [self.files.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.files.count())]
        if not files:
            return
        outdir = QFileDialog.getExistingDirectory(self, "Where should the bigger pictures go?", self.settings.value("last_out", os.path.dirname(files[0])))
        if not outdir:
            return
        self.settings.setValue("last_out", outdir)
        self.worker = PhotoWorker(files, outdir, self.scale.currentData(), self.model.currentData(), self.fmt.currentData())
        self.worker.step.connect(self.on_step)
        self.worker.done.connect(self.on_done)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setVisible(True)
        self.b_stop.setVisible(True)
        self.b_go.setEnabled(False)
        self.worker.start()

    def on_step(self, i, n, name, fr):
        self.bar.setValue(int(((i - 1) + fr) / n * 1000))
        self.status.setText(f"Picture {i} of {n}: {name}")

    def on_done(self, saved, bad):
        w, self.worker = self.worker, None
        if w:
            w.wait()
        self.bar.setVisible(False)
        self.b_stop.setVisible(False)
        self.changed()
        self.status.setText(f"Done: {len(saved)} picture(s) saved." if saved else "Nothing was saved.")
        if saved or bad:
            msg = f"{len(saved)} picture(s) saved in:\n{os.path.dirname(saved[0])}" if saved else "Nothing was saved."
            if bad:
                msg += "\n\nProblems:\n" + "\n".join(bad)
            QMessageBox.information(self, "Finished", msg)


class VideoTab(QWidget):
    def __init__(self, settings, status):
        super().__init__()
        self.settings, self.status = settings, status
        self.src = None
        self.info = None
        self.worker = None
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        left = QVBoxLayout()
        self.b_open = QPushButton("Choose a video…")
        self.b_open.clicked.connect(self.open_dialog)
        left.addWidget(self.b_open)
        self.about = QLabel("No video chosen yet. You can also drop one here.")
        self.about.setWordWrap(True)
        left.addWidget(self.about)
        box = QGroupBox("What to do")
        f = QFormLayout(box)
        self.scale = QComboBox()
        self.scale.addItem("Keep the size", 1.0)
        for t, s in SCALES:
            self.scale.addItem(t, s)
        self.scale.currentIndexChanged.connect(self.changed)
        f.addRow("Size:", self.scale)
        self.model = model_combo(settings, "video_model")
        f.addRow("Kind of video:", self.model)
        self.smooth = QComboBox()
        self.smooth.currentIndexChanged.connect(self.changed)
        f.addRow("Smoother motion:", self.smooth)
        self.quality = QComboBox()
        self.quality.addItem("High (bigger file)", 16)
        self.quality.addItem("Good", 20)
        self.quality.addItem("Small file", 24)
        self.quality.setCurrentIndex(min(2, max(0, settings.value("video_q", 1, int))))
        f.addRow("Quality:", self.quality)
        self.trial = QCheckBox("Only do the first 3 seconds (to try the settings)")
        self.trial.setChecked(True)
        self.trial.toggled.connect(self.changed)
        f.addRow(self.trial)
        left.addWidget(box)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        left.addWidget(self.result)
        self.gpu = QCheckBox("Use the graphics card (experimental)")
        self.gpu.setEnabled(models.available_gpu())
        self.gpu.setChecked(models.available_gpu() and settings.value("gpu", False, bool))
        self.gpu.setToolTip("Needs the 'onnxruntime-directml' package (see README). Falls back to the processor if it does not work.")
        self.gpu.toggled.connect(lambda on: (settings.setValue("gpu", on), models.set_use_gpu(on)))
        left.addWidget(self.gpu)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(380)
        top.addWidget(lw)
        right = QVBoxLayout()
        self.cmp = CompareView()
        right.addWidget(self.cmp, 1)
        self.b_prev = QPushButton("Show a before / after picture from the video")
        self.b_prev.clicked.connect(self.preview)
        right.addWidget(self.b_prev)
        top.addLayout(right, 1)
        v.addLayout(top, 1)
        row = QHBoxLayout()
        self.b_go = QPushButton("Start…")
        self.b_go.clicked.connect(self.start)
        self.b_stop = QPushButton("Stop")
        self.b_stop.clicked.connect(lambda: self.worker and self.worker.stop())
        self.b_stop.setVisible(False)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        row.addWidget(self.b_go)
        row.addWidget(self.bar, 1)
        row.addWidget(self.b_stop)
        v.addLayout(row)
        self.setAcceptDrops(True)
        self.pw = None
        self.changed()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            self.load(u.toLocalFile())
            break

    def open_dialog(self):
        exts = " ".join("*" + x for x in VIDEO_EXTS)
        f, _ = QFileDialog.getOpenFileName(self, "Choose a video", self.settings.value("last_vdir", ""), f"Videos ({exts});;All files (*)")
        if f:
            self.settings.setValue("last_vdir", os.path.dirname(f))
            self.load(f)

    def load(self, f):
        try:
            self.info = video.probe(f)
        except Exception as e:
            QMessageBox.warning(self, "Cannot open this video", str(e))
            return
        self.src = f
        i = self.info
        self.about.setText(f"<b>{os.path.basename(f)}</b><br>{i.width} x {i.height}, {i.fps:.3g} pictures per second, {fmt_time(i.duration) if i.duration else 'length unknown'}" + (", has sound" if i.has_audio else ""))
        self.smooth.blockSignals(True)
        self.smooth.clear()
        self.smooth.addItem("Keep as it is" if models.rife_present() else "Keep as it is (smoother motion needs the extra file, see README)", 1)
        for k in (2, 3, 4):
            if models.rife_present() and i.fps * k <= video.MAX_FPS + 1e-6:
                self.smooth.addItem(f"{k} times as many pictures ({i.fps * k:.3g} per second)", k)
        self.smooth.blockSignals(False)
        self.changed()

    def changed(self, *_):
        self.settings.setValue("video_model", self.model.currentData())
        ok = self.info is not None
        self.b_go.setEnabled(ok and self.worker is None)
        self.b_prev.setEnabled(ok)
        if not ok:
            self.result.setText("")
            return
        i = self.info
        sc = self.scale.currentData()
        ow, oh = video.output_size(i.width, i.height, sc)
        k = self.smooth.currentData() or 1
        secs = min(3.0, i.duration) if self.trial.isChecked() and i.duration else i.duration
        frames = int(secs * i.fps) * k if secs else 0
        self.result.setText(f"Result: {ow} x {oh}, {i.fps * k:.3g} pictures per second" + (f"<br>{frames} pictures to make. This computer makes the exact time known after a few pictures." if frames else ""))

    def preview(self):
        if not self.src or self.pw is not None:
            return
        try:
            fr = video.sample_frame(self.src, min(1.0, (self.info.duration or 0) / 2))
        except Exception as e:
            QMessageBox.warning(self, "Preview", str(e))
            return
        h, w = fr.shape[:2]
        c = min(240, h, w)
        crop = np.ascontiguousarray(fr[(h - c) // 2:(h - c) // 2 + c, (w - c) // 2:(w - c) // 2 + c])
        sc = self.scale.currentData() if self.scale.currentData() > 1 else 2.0
        self.b_prev.setEnabled(False)
        self.pw = PreviewWorker(crop, sc, self.model.currentData())
        self.pw.ready.connect(self.preview_ready)
        self.pw.finished.connect(lambda: (setattr(self, "pw", None), self.b_prev.setEnabled(True)))
        self.pw.start()

    def preview_ready(self, before, after, err):
        if after is None:
            QMessageBox.warning(self, "Preview", err)
            return
        self.cmp.set_images(cv2.resize(before, (after.shape[1], after.shape[0]), interpolation=cv2.INTER_CUBIC), after)

    def start(self):
        if not self.src:
            return
        sc, k = self.scale.currentData(), self.smooth.currentData() or 1
        if sc == 1.0 and k == 1:
            QMessageBox.information(self, "Nothing to do", "Choose a bigger size and/or smoother motion first.")
            return
        base = os.path.splitext(os.path.basename(self.src))[0] + "_sharpup" + ("_try" if self.trial.isChecked() else "") + ".mp4"
        start_dir = os.path.join(self.settings.value("last_vout", os.path.dirname(self.src)), base)
        dst, _ = QFileDialog.getSaveFileName(self, "Save the new video as", start_dir, "MP4 video (*.mp4)")
        if not dst:
            return
        if not dst.lower().endswith(".mp4"):
            dst += ".mp4"
        if os.path.abspath(dst) == os.path.abspath(self.src):
            QMessageBox.warning(self, "Choose another name", "That would overwrite the original video.")
            return
        self.settings.setValue("last_vout", os.path.dirname(dst))
        self.settings.setValue("video_q", self.quality.currentIndex())
        self.worker = VideoWorker(self.src, dst, sc, self.model.currentData(), k, self.quality.currentData(), 3.0 if self.trial.isChecked() else None)
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(self.on_done)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setVisible(True)
        self.b_stop.setVisible(True)
        self.b_go.setEnabled(False)
        self.worker.start()

    def on_progress(self, done, total, eta):
        self.bar.setValue(int(done / max(1, total) * 1000))
        self.status.setText(f"{done} of {total} pictures. About {fmt_time(eta)} left.")

    def on_done(self, path, msg):
        w, self.worker = self.worker, None
        if w:
            w.wait()
        self.bar.setVisible(False)
        self.b_stop.setVisible(False)
        self.changed()
        if path:
            self.status.setText(f"Saved: {path}")
            r = QMessageBox.information(self, "Finished", f"Saved:\n{path}\n\n{msg}")
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
        else:
            self.status.setText(msg)
            if msg != "Stopped.":
                QMessageBox.warning(self, "Could not finish", msg)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings(ORG, ORG)
        self.setWindowTitle(f"SharpUp {__version__}")
        self.resize(1150, 740)
        models.set_use_gpu(self.settings.value("gpu", False, bool))
        root = QWidget()
        v = QVBoxLayout(root)
        self.status = QLabel("Ready.")
        self.tabs = QTabWidget()
        self.photos = PhotoTab(self.settings, self.status)
        self.videos = VideoTab(self.settings, self.status)
        self.tabs.addTab(self.photos, "Pictures")
        self.tabs.addTab(self.videos, "Video")
        v.addWidget(self.tabs, 1)
        v.addWidget(self.status)
        self.setCentralWidget(root)
        m = self.menuBar().addMenu("&File")
        for t, fn in (("Add pictures…", self.photos.add_dialog), ("Choose a video…", self.videos.open_dialog)):
            a = QAction(t, self)
            a.triggered.connect(fn)
            m.addAction(a)
        m.addSeparator()
        q = QAction("Quit", self)
        q.triggered.connect(self.close)
        m.addAction(q)
        theme.add_menu(self, self.settings)
        h = self.menuBar().addMenu("&Help")
        a = QAction("About SharpUp", self)
        a.triggered.connect(self.about)
        h.addAction(a)
        a = QAction("Open the folder with the crash log", self)
        a.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.app_home()))))
        h.addAction(a)

    def about(self):
        QMessageBox.information(self, "About SharpUp", f"SharpUp {__version__}\n\nMakes pictures and videos bigger and sharper, and videos smoother.\nEverything runs on your computer; nothing is uploaded.\n\n" +
                                "\n".join(m.licence for m in models.ENLARGERS[:1]) + "\n" + models.RIFE_LICENCE)

    def closeEvent(self, e):
        for w in (self.photos.worker, self.videos.worker, self.photos.pworker, self.videos.pw):
            if w is not None:
                if hasattr(w, "stop"):
                    w.stop()
                w.wait(5000)
        super().closeEvent(e)


def install_crash_log():
    import faulthandler
    log = paths.app_home() / "crash.log"
    try:
        faulthandler.enable(open(log, "a", buffering=1))
    except Exception:
        pass

    def report(kind, value, tb):
        text = "".join(traceback.format_exception(kind, value, tb))
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n{text}")
        except Exception:
            pass
        sys.stderr.write(text)
        try:
            if QApplication.instance() and threading.current_thread() is threading.main_thread():
                QMessageBox.critical(None, "SharpUp hit a problem", f"Something went wrong, but SharpUp is still running.\n\n{kind.__name__}: {value}\n\nDetails were saved in:\n{log}")
        except Exception:
            pass
    sys.excepthook = report
    threading.excepthook = lambda a: report(a.exc_type, a.exc_value, a.exc_traceback)
    return log


def run():
    app = QApplication(sys.argv)
    install_crash_log()
    theme.init(QSettings(ORG, ORG))
    w = MainWindow()
    w.show()
    return app.exec()
