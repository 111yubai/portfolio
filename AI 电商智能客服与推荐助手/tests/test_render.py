"""图片生成/渲染测试：确定性 / 非法 / 缓存 / 降级。"""
from __future__ import annotations

from pathlib import Path

from app.render import ImageGenerator, ImageRenderer, QRCodeRenderer


# ---------- 确定性渲染：同输入同输出 ----------

def test_deterministic_render():
    r = QRCodeRenderer()
    assert r.to_svg("data") == r.to_svg("data")
    assert r.render("data") == r.render("data")
    assert r.to_svg("data") != r.to_svg("other")


# ---------- 渲染：合法输入 → 生成 PNG ----------

def test_render_valid(tmp_path):
    gen = ImageGenerator(output_dir=str(tmp_path))
    r = gen.generate("https://example.com/product/123", business_ref="p123")
    assert "error" not in r
    assert r["cached"] is False
    assert r["business_ref"] == "p123"  # 路径与业务数据关联
    path = Path(r["path"])
    assert path.exists()

    from PIL import Image
    img = Image.open(path)
    assert img.size == (300, 300)


# ---------- 非法输入 → 报错不崩溃 ----------

def test_invalid_input(tmp_path):
    gen = ImageGenerator(output_dir=str(tmp_path))
    for bad in ("", "   ", None):
        r = gen.generate(bad)
        assert "error" in r


# ---------- 缓存：同输入两次 → 第二次命中缓存 ----------

def test_cache_hit(tmp_path):
    gen = ImageGenerator(output_dir=str(tmp_path))
    r1 = gen.generate("data")
    r2 = gen.generate("data")
    assert r1["cached"] is False
    assert r2["cached"] is True
    assert r1["path"] == r2["path"]
    assert gen.render_calls == 1  # 只渲染一次


# ---------- 降级：引擎挂了 → 文字兜底 ----------

def test_degrade_text_fallback(tmp_path):
    class BrokenRenderer(ImageRenderer):
        def render(self, data, size=300):
            raise RuntimeError("引擎挂了")

    gen = ImageGenerator(renderer=BrokenRenderer(), output_dir=str(tmp_path))
    r = gen.generate("data")
    assert "error" not in r  # 降级不报错
    assert r["fallback"] is True
    assert Path(r["path"]).exists()


# ---------- 文件写入失败 → 明确报错 ----------

def test_write_failure(tmp_path):
    a_file = tmp_path / "not_a_dir"
    a_file.write_text("x")  # 占位文件，使 makedirs 失败
    gen = ImageGenerator(output_dir=str(a_file))
    r = gen.generate("data")
    assert "error" in r and "写入失败" in r["error"]
