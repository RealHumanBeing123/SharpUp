# SharpUp

Make **pictures and videos bigger and sharper** with AI, and make **video motion smoother** by adding in-between pictures. Everything runs on your own computer: nothing is uploaded, no account, no watermark, and the AI models are already inside the folder (no download).

Online services do this for a monthly fee. SharpUp is free and offline.

## What it does

**Pictures tab**
- Add many pictures at once (or drop a folder). Make them 2, 3 or 4 times bigger.
- Three AI models: *balanced* (photos, screenshots, old video), *cartoons - fast*, *cartoons - best*.
- A before / after slider shows a piece of your own picture, so you can see what you get before starting. Pictures with see-through parts (PNG) keep them. Saves PNG, JPG or WebP.

**Video tab**
- **Bigger and sharper:** every picture of the video is enlarged by the AI (2x, 3x, 4x).
- **Smoother motion:** the RIFE AI invents the pictures between the real ones, so 30 pictures per second become 60, 90 or 120. It knows about scene cuts and does not melt one shot into the next.
- Sound is kept. Videos that a phone recorded "sideways with a turn flag" come out the right way up.
- **"Only do the first 3 seconds"** is on by default so you can test the settings in a minute instead of waiting hours.
- Shows how long is left, and a Stop button.

## Install (Windows)

1. Download this folder and unzip it.
2. Double-click **`install_and_run.bat`**. The first time it sets itself up (a few minutes, needs internet once). Afterwards use **`run_sharpup.bat`**.
3. **Two optional extra downloads** (they were too big to put in the main zip): `SharpUp_extra_smoother.zip` (the AI for smoother video motion, 23 MB) and `SharpUp_extra_cartoon_best.zip` (the best cartoon model, 18 MB). To add one, unzip it **into the same place as SharpUp** and say yes when Windows asks to merge the `SharpUp` folders. Without them the program still works: it just hides the smoother-motion choices and the best-cartoon model.
4. Optional: `build_exe.bat` makes a normal `SharpUp.exe`; `enable_graphics_card.bat` tries to use your graphics card (see Limits).

Command line: `python -m sharpup photo a.jpg b.png -o out --scale 2` and `python -m sharpup video clip.mp4 --scale 2 --smooth 2 --seconds 3`.

## How well does it work? (measured)

Everything below was measured on real photos that ship with the scikit-image test set (coffee, cat, rocket, astronaut, retina), shrunk to a quarter size and then enlarged again, so the original was known. Nothing was tested on Windows.

**Bigger and sharper (4x)**

| | Edge sharpness (real photo = 1.00) | PSNR (higher = closer to the original pixels) |
|---|---|---|
| Ordinary enlarging (bicubic), clean small picture | 0.59 | 27.3 dB |
| SharpUp balanced, clean small picture | **0.74** | 26.0 dB |
| Ordinary enlarging, JPEG-damaged small picture | 0.62 | 24.9 dB |
| SharpUp balanced, JPEG-damaged small picture | 0.65 | 24.8 dB |

Plainly: the AI makes edges **crisper and cleaner**, but it does **not** recover real detail that is not in the picture, and by the pixel-matching score (PSNR) it is not better than ordinary enlarging (about 1 dB worse on clean pictures). It *looks* clearly better, especially on small, JPEG-damaged pictures, because it draws plausible sharp detail instead of blur - judge with the slider on your own pictures. Big tiles of a large picture join with no visible seams (largest difference 5 out of 255).

**Smoother motion (rebuilding a picture that was hidden from a test clip; the clips were made by sliding a window across a real photo, so the motion is steady camera panning, not filmed footage)**

| Motion between the neighbouring pictures | RIFE | Blending the two | Repeating one |
|---|---|---|---|
| small (8 px) | **48.3 dB** | 32.8 dB | 28.9 dB |
| medium (24 px) | **44.5 dB** | 26.7 dB | 24.8 dB |
| large (48 px) | **39.5 dB** | 26.3 dB | 24.5 dB |

This is where the AI is clearly and measurably better: the invented pictures are very close to the real ones.

**Speed (this was measured on a slow 2-core cloud computer with no graphics card; your PC is probably faster)**

| Job | Time |
|---|---|
| Enlarge a 320 x 240 picture, balanced model | about 2 seconds |
| Enlarge a 480 x 270 video picture, balanced / cartoon-fast | about 2.9 / 1.6 seconds each |
| Cartoon-best model | about 5 times slower than balanced |
| In-between picture at 960 x 576 / 1920 x 1152 | about 1.3 / 5 seconds each |

Roughly 25 millionths of a second per input pixel for enlarging, so a 12-megapixel photo is a few minutes (this is an estimate from the figures above, not a measurement). **Enlarging a long video on a processor takes hours**: a one-minute 30 fps clip is 1,800 pictures. That is why the first-3-seconds test is on by default, and smoothing on its own (no enlarging) is much quicker.

## Limits (honest list)

- Version 1.0.1 fixes a colour shift in 1.0.0: HD videos came out with slightly wrong colours because the colour matrix was not carried through. If you made videos with 1.0.0, redo them.
- **It invents detail.** Faces and skin can look a little "plastic", fine text can warp, and repeating textures can get odd patterns. Always look at the before / after.
- Pictures: the result may not be bigger than 120 megapixels. Videos: up to 8K output, MP4 (H.264) only. Only the first sound track is kept; extra tracks and subtitles are dropped.
- Videos whose frame rate changes during the clip (some screen recordings) can drift against the sound. HDR / 10-bit videos are converted to ordinary 8-bit colour and can look washed out.
- RIFE struggles with very fast, tiny or see-through objects (e.g. a spinning fan, rain): expect smearing there.
- The graphics-card option (DirectML) is **untested** by me. If it fails, SharpUp falls back to the processor.
- **Not tested:** Windows, the `.exe` build, real phone / camera videos, variable-frame-rate clips, HDR, and very long videos (tests used generated clips and real photos). The rotation fix was tested with a clip carrying the same turn flag a phone writes.

## Files

`sharpup/enlarge.py` pictures · `video.py` video and smoothing · `models.py` the AI files · `ui.py` window · `cli.py` command line · `tests/` (34 automatic tests: `python -m pytest`).

Licence: MIT; models and libraries: see NOTICE.md.
