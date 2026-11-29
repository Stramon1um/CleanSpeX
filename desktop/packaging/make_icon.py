"""Make the application icon from the peach of the web app (../../icon.png).

Writes packaging/CleanSpeX.iconset and CleanSpeX.icns (macOS, needs iconutil) and
CleanSpeX.ico (Windows), and the 512 px PNG used by Linux and by the window.
"""

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

here = Path(__file__).resolve().parent
source = here.parent.parent / "icon.png"
size = 1024
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([60, 60, 964, 964], radius=200, fill=(255, 250, 240, 255),
                    outline=(58, 107, 53, 255), width=26)
peach = Image.open(source).convert("RGBA")
inner = 700
peach = peach.resize((inner, inner), Image.LANCZOS)
img.alpha_composite(peach, ((size - inner) // 2, (size - inner) // 2 + 10))

iconset = here / "CleanSpeX.iconset"
iconset.mkdir(exist_ok=True)
for s in (16, 32, 128, 256, 512):
    img.resize((s, s), Image.LANCZOS).save(iconset / f"icon_{s}x{s}.png")
    img.resize((s * 2, s * 2), Image.LANCZOS).save(iconset / f"icon_{s}x{s}@2x.png")
img.resize((512, 512), Image.LANCZOS).save(here / "CleanSpeX.png")
img.save(here / "CleanSpeX.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
if sys.platform == "darwin":
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(here / "CleanSpeX.icns")],
                   check=True)
print("Icon written in", here)
