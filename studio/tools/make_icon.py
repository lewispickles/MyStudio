"""Draws the studio's app icon (gradient tile with equaliser bars)."""
from pathlib import Path
from PIL import Image, ImageDraw

WEB = Path(__file__).resolve().parent.parent / "web"
S = 256
grad = Image.new("RGBA", (S, S))
px = grad.load()
for y in range(S):
    for x in range(S):
        t = (x + y) / (2 * S)
        px[x, y] = (int(255 * (1 - t) + 123 * t), int(79 * (1 - t) + 92 * t), int(163 * (1 - t) + 255 * t), 255)
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([8, 8, S - 8, S - 8], radius=56, fill=255)
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
im.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(im)
bars = [0.35, 0.7, 0.5, 0.95, 0.6, 0.8, 0.4]
bw, gap = 18, 10
x0 = (S - (len(bars) * bw + (len(bars) - 1) * gap)) // 2
for i, b in enumerate(bars):
    h = int(150 * b)
    x = x0 + i * (bw + gap)
    d.rounded_rectangle([x, S // 2 - h // 2, x + bw, S // 2 + h // 2], radius=9, fill=(255, 255, 255, 255))
im.save(WEB / "icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
im.save(WEB / "icon.png")
print("ok")
