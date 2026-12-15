"""浏览器自动化工具测试（mock 引擎，不真实起浏览器）。"""
from __future__ import annotations

from pathlib import Path

from app.browser import BrowserAgent, BrowserEngine, BrowserTimeout, ElementNotFound


class MockEngine(BrowserEngine):
    def __init__(self):
        self._url = "about:blank"
        self._text = ""
        self.clicks = []
        self.inputs = []
        self.screenshots = []

    def navigate(self, url, timeout_ms):
        if url == "http://timeout":
            raise BrowserTimeout("timeout")
        self._url = url
        self._text = f"页面文本 for {url}"
        return self._text

    def current_url(self):
        return self._url

    def page_text(self):
        return self._text

    def click(self, selector, timeout_ms):
        if selector == "#missing":
            raise ElementNotFound(selector)
        self.clicks.append(selector)
        self._text = f"点击 {selector} 后的页面"

    def input(self, selector, text, timeout_ms):
        if selector == "#missing":
            raise ElementNotFound(selector)
        self.inputs.append((selector, text))

    def screenshot(self, path):
        Path(path).write_bytes(b"PNGDATA")
        self.screenshots.append(path)

    def close(self):
        pass


# ---------- 打开：navigate 返回页面文本 ----------

def test_navigate_returns_text():
    agent = BrowserAgent(MockEngine())
    r = agent.navigate("http://example.com")
    assert r["url"] == "http://example.com"
    assert "页面文本" in r["text"]


def test_read_returns_url_and_text():
    eng = MockEngine()
    agent = BrowserAgent(eng)
    agent.navigate("http://example.com")
    r = agent.read()
    assert r["url"] == "http://example.com"
    assert "页面文本" in r["text"]


# ---------- 点击：click 触发跳转 ----------

def test_click_triggers_navigation():
    eng = MockEngine()
    agent = BrowserAgent(eng)
    agent.navigate("http://example.com")
    r = agent.click("#btn")
    assert r["selector"] == "#btn"
    assert "点击" in r["text"]  # 点击后页面变化
    assert eng.clicks == ["#btn"]


def test_input_types_text():
    eng = MockEngine()
    agent = BrowserAgent(eng)
    agent.navigate("http://example.com")
    r = agent.input("#search", "蓝牙耳机")
    assert r == {"selector": "#search", "input": "蓝牙耳机"}
    assert eng.inputs == [("#search", "蓝牙耳机")]


# ---------- 截图：保存可回看 ----------

def test_screenshot_saves_file(tmp_path):
    agent = BrowserAgent(MockEngine())
    path = str(tmp_path / "shot.png")
    r = agent.screenshot(path)
    assert r["saved"] is True
    assert r["path"] == path
    assert Path(path).exists()  # 已保存，可回看


# ---------- 步数超限：拦下 ----------

def test_step_limit_blocks():
    agent = BrowserAgent(MockEngine(), max_steps=2)
    assert "error" not in agent.navigate("http://a")
    assert "error" not in agent.navigate("http://b")
    r = agent.navigate("http://c")
    assert "超限" in r["error"]


# ---------- 元素不存在 / 超时 ----------

def test_element_not_found():
    agent = BrowserAgent(MockEngine())
    agent.navigate("http://example.com")
    r = agent.click("#missing")
    assert "error" in r and "不存在" in r["error"]


def test_page_timeout():
    agent = BrowserAgent(MockEngine())
    r = agent.navigate("http://timeout")
    assert "error" in r and "超时" in r["error"]


# ---------- 敏感页面权限受控 ----------

def test_sensitive_page_requires_auth():
    agent = BrowserAgent(MockEngine())
    r = agent.navigate("http://example.com/admin")
    assert "error" in r and "授权" in r["error"]
    agent.authorize()  # 登录后授权
    assert "error" not in agent.navigate("http://example.com/admin")
