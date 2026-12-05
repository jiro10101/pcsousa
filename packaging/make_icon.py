"""トレイと同じ赤い丸のアイコン（app.ico）を作る。"""
import sys

from PIL import Image, ImageDraw

img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.ellipse((16, 16, 240, 240), fill=(220, 40, 40, 255), outline=(255, 255, 255, 255), width=14)
img.save(sys.argv[1], sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
