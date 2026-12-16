# Third-party software and models

SharpUp's own code is MIT-licensed (see LICENSE). The AI models are included in `sharpup/data/` (converted to ONNX so they run without PyTorch):

| File | What it is | Licence |
|---|---|---|
| `general-x4v3.onnx` | Real-ESRGAN `realesr-general-x4v3` (Xintao Wang et al.) | BSD-3-Clause |
| `anime-video-v3.onnx` | Real-ESRGAN `realesr-animevideov3` | BSD-3-Clause |
| `anime-6B.onnx` | Real-ESRGAN `RealESRGAN_x4plus_anime_6B` | BSD-3-Clause |

The three Real-ESRGAN files were converted from the official `.pth` weights (github.com/xinntao/Real-ESRGAN, releases v0.2.5.0 and v0.2.2.4); each conversion was checked against the original PyTorch model (largest difference about 1e-6).

Libraries installed by `install_and_run.bat`: ONNX Runtime (MIT), OpenCV (Apache-2.0), Pillow (HPND), NumPy (BSD), PySide6 (LGPL-3.0).

