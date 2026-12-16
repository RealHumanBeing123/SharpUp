# SharpUp

Make **pictures bigger and sharper** with AI. SharpUp is for pictures only. Everything runs on your own computer: nothing is uploaded, no account, no watermark, and the AI models are already inside the folder (no download).

Online services do this for a monthly fee. SharpUp is free and offline.

## What it does

- Add many pictures at once (or drop a folder). Make them 2, 3 or 4 times bigger.
- Three AI models: *balanced* (photos, screenshots), *cartoons - fast*, *cartoons - best*.
- A before / after slider shows a piece of your own picture, so you can see what you get before starting. Pictures with see-through parts (PNG) keep them. Saves PNG, JPG or WebP.

<img width="1920" height="1052" alt="su1" src="https://github.com/user-attachments/assets/91a5ccc5-d22c-4840-8a41-4b341dff3266" />
Note: Just like with videos, if the desired upscaled resolution is too much of a difference like 240p to 4k or 360p to 1080p then the final image will not look good. It will try to make it look good, but ultimately the difference between the original and finished product will determine how it looks. Take this image for example, the JEEP logo was already low quality as was the rim on the wheel so it cannot make that look any better. 

## Install (Windows)

1. Download this folder and unzip it.
2. Double-click **`install_and_run.bat`**. The first time it sets itself up (a few minutes, needs internet once). Afterwards use **`run_sharpup.bat`**.
3. **One optional extra download** (too big to put in the main zip): `SharpUp_extra_cartoon_best.zip` (the best cartoon model, 18 MB). Unzip it **into the same place as SharpUp** and say yes when Windows asks to merge the `SharpUp` folders. Without it the program still works: it just hides the best-cartoon model.
4. Optional: `build_exe.bat` makes a normal `SharpUp.exe`; `enable_graphics_card.bat` tries to use your graphics card (see Limits).

Command line: `python -m sharpup photo a.jpg b.png -o out --scale 2`.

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

**Speed (this was measured on a slow 2-core cloud computer with no graphics card; your PC is probably faster)**

| Job | Time |
|---|---|
| Enlarge a 320 x 240 picture, balanced model | about 2 seconds |
| Enlarge a 480 x 270 picture, balanced / cartoon-fast | about 2.9 / 1.6 seconds each |
| Cartoon-best model | about 5 times slower than balanced |

Roughly 25 millionths of a second per input pixel for enlarging, so a 12-megapixel photo is a few minutes (this is an estimate from the figures above, not a measurement).

## Limits (honest list)

- **Version 1.1.0 removes the video tab and the smoother-motion AI.** SharpUp is now pictures only. If you want videos, use an older version (1.0.1) until a separate video tool exists.
- **It invents detail.** Faces and skin can look a little "plastic", fine text can warp, and repeating textures can get odd patterns. Always look at the before / after.
- The result may not be bigger than 120 megapixels.
- The graphics-card option (DirectML) is **untested** by me. If it fails, SharpUp falls back to the processor.
- **Not tested:** Windows and the `.exe` build (everything was tested on Linux with generated pictures and real photos).

## Files

`sharpup/enlarge.py` pictures · `models.py` the AI files · `ui.py` window · `cli.py` command line · `tests/` (18 automatic tests: `python -m pytest`).

Licence: MIT; models and libraries: see NOTICE.md.
