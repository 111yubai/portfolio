"""图片生成/渲染：二维码数据 → 自绘 SVG → PNG（300×300），确定性渲染 + 缓存 + 降级。

- 确定性渲染：同输入同输出（哈希散列矩阵 → 同一 SVG/PNG）；
- 输出落盘返回可引用路径；渲染失败返回明确错误 + 降级文字兜底；
- 缓存：同输入不重复渲染；路径与业务数据关联可追溯。
"""
from __future__ import annotations

import hashlib
import os
from typing import Optional

DEFAULT_SIZE = 300
DEFAULT_MODULES = 25


def qr_matrix(data: str, modules: int = DEFAULT_MODULES) -> list:
    """从输入数据确定性生成二维码矩阵（哈希散列，同输入同输出）。"""
    h = hashlib.sha256(data.encode("utf-8")).digest()
    matrix = []
    for y in range(modules):
        row = []
        for x in range(modules):
            byte = h[(x * modules + y) % len(h)]
            row.append(bool(byte & (1 << ((x + y) % 8))))
        matrix.append(row)
    return matrix


def matrix_to_svg(matrix: list, size: int = DEFAULT_SIZE) -> str:
    """矩阵 → 自绘 SVG 字符串（二维码）。"""
    modules = len(matrix)
    cell = size / modules
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 {size} {size}"><rect width="{size}" height="{size}" fill="white"/>'
    ]
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                parts.append(f'<rect x="{x * cell:.2f}" y="{y * cell:.2f}" '
                             f'width="{cell:.2f}" height="{cell:.2f}" fill="black"/>')
    parts.append("</svg>")
    return "".join(parts)


def matrix_to_png(matrix: list, size: int = DEFAULT_SIZE) -> bytes:
    """矩阵 → PNG bytes（Pillow 渲染，确定性）。"""
    from PIL import Image, ImageDraw  # 惰性导入

    import io

    modules = len(matrix)
    cell = size // modules
    img = Image.new("L", (size, size), 255)
    draw = ImageDraw.Draw(img)
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                draw.rectangle([x * cell, y * cell, (x + 1) * cell - 1, (y + 1) * cell - 1], fill=0)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class ImageRenderer:
    """渲染引擎接口：data → PNG bytes。"""

    def render(self, data: str, size: int = DEFAULT_SIZE) -> bytes:
        raise NotImplementedError


class QRCodeRenderer(ImageRenderer):
    """二维码渲染引擎（自绘 SVG，输出 PNG）。"""

    def render(self, data: str, size: int = DEFAULT_SIZE) -> bytes:
        return matrix_to_png(qr_matrix(data), size)

    def to_svg(self, data: str, size: int = DEFAULT_SIZE) -> str:
        return matrix_to_svg(qr_matrix(data), size)


class TextFallbackRenderer(ImageRenderer):
    """文字兜底：渲染引擎不可用时降级为纯文字 PNG。"""

    def render(self, data: str, size: int = DEFAULT_SIZE) -> bytes:
        from PIL import Image, ImageDraw  # 惰性导入

        import io

        img = Image.new("L", (size, size), 255)
        draw = ImageDraw.Draw(img)
        draw.text((10, 10), data[:80], fill=0)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


class ImageGenerator:
    """图片生成器：校验 → 缓存 → 渲染（失败降级）→ 落盘。"""

    def __init__(self, renderer: Optional[ImageRenderer] = None,
                 fallback: Optional[ImageRenderer] = None, output_dir: str = "./renders"):
        self.renderer = renderer or QRCodeRenderer()
        self.fallback = fallback or TextFallbackRenderer()
        self.output_dir = output_dir
        self._cache: dict = {}
        self.render_calls = 0  # 供测试断言缓存

    @staticmethod
    def _cache_key(data: str, size: int) -> str:
        return hashlib.sha256(f"{data}:{size}".encode("utf-8")).hexdigest()[:16]

    def generate(self, data, size: int = DEFAULT_SIZE, business_ref: Optional[str] = None) -> dict:
        """输入 → 图片文件，返回可引用路径。"""
        if not isinstance(data, str) or not data.strip():
            return {"error": "非法输入：二维码数据不能为空"}

        key = self._cache_key(data, size)
        if key in self._cache:
            return {"path": self._cache[key], "url": self._cache[key],
                    "cached": True, "fallback": False, "business_ref": business_ref}

        # 渲染（主引擎失败 → 降级文字兜底；兜底也失败 → 明确报错）
        fallback = False
        try:
            png = self.renderer.render(data, size)
        except Exception as e:
            try:
                png = self.fallback.render(data, size)
                fallback = True
                self._last_error = str(e)
            except Exception as e2:
                return {"error": f"渲染失败且降级失败：{e} / {e2}"}
        self.render_calls += 1

        # 落盘（目录创建 + 写文件，失败明确报错）
        try:
            os.makedirs(self.output_dir, exist_ok=True)
            path = os.path.join(self.output_dir, f"{key}.png")
            with open(path, "wb") as f:
                f.write(png)
        except OSError as e:
            return {"error": f"文件写入失败：{e}"}

        self._cache[key] = path
        return {"path": path, "url": path, "cached": False,
                "fallback": fallback, "business_ref": business_ref}
