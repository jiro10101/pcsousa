"""スクリーンショットの差分判定と圧縮（F-REC-05、非機能「容量」）。OS非依存。"""
from __future__ import annotations

import io

from PIL import Image, ImageChops, ImageStat

THUMB = (64, 36)


def thumb(img: Image.Image) -> Image.Image:
    return img.convert("L").resize(THUMB, Image.Resampling.BILINEAR)


class ShotDiff:
    """直前に保存した画像との差（縮小グレー画像の平均絶対差）で「変化あり」を判定する。"""

    def __init__(self, threshold: float):
        self.threshold = threshold
        self._last: Image.Image | None = None

    def check(self, img: Image.Image, force: bool = False) -> tuple[bool, float]:
        t = thumb(img)
        if self._last is None or self._last.size != t.size:
            diff = 255.0
        else:
            diff = ImageStat.Stat(ImageChops.difference(t, self._last)).mean[0]
        changed = force or diff >= self.threshold
        if changed:
            self._last = t
        return changed, round(diff, 2)

    def reset(self) -> None:
        self._last = None


def encode_webp(img: Image.Image, max_width: int, quality: int) -> tuple[bytes, tuple[int, int]]:
    if img.mode != "RGB":
        img = img.convert("RGB")
    if img.width > max_width:
        h = round(img.height * max_width / img.width)
        img = img.resize((max_width, h), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=quality, method=4)
    return buf.getvalue(), img.size
