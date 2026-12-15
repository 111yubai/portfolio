"""Agent 浏览器自动化工具（Playwright）：navigate / read / click / input / screenshot。

- 每次会话最多 ``max_steps`` 步（默认 50），每步超时 ``timeout_ms``（默认 30s）；
- 每步返回结构化结果（URL/文本/截图路径），供 LLM 决策下一步；
- 失败返回明确错误（元素不存在/超时/网络不通），不裸抛；
- 登录后敏感页面（含 /admin /account /settings）权限受控。
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Optional

DEFAULT_MAX_STEPS = 50
DEFAULT_TIMEOUT_MS = 30_000
SENSITIVE_MARKERS = ("/admin", "/account", "/settings")


class BrowserTimeout(Exception):
    """页面/操作超时。"""


class ElementNotFound(Exception):
    """元素不存在。"""


class BrowserEngine:
    """浏览器引擎接口（Playwright 实现或测试 mock）。"""

    def navigate(self, url: str, timeout_ms: int) -> str: ...   # 返回页面文本
    def current_url(self) -> str: ...
    def page_text(self) -> str: ...
    def click(self, selector: str, timeout_ms: int) -> None: ...
    def input(self, selector: str, text: str, timeout_ms: int) -> None: ...
    def screenshot(self, path: str) -> None: ...
    def close(self) -> None: ...


class PlaywrightEngine(BrowserEngine):
    """Playwright 实现（真实浏览器，chromium）。"""

    def __init__(self, headless: bool = True, timeout_ms: int = DEFAULT_TIMEOUT_MS):
        from playwright.sync_api import sync_playwright  # 惰性导入

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=headless)
        self._page = self._browser.new_page()
        self._page.set_default_timeout(timeout_ms)

    def _is_timeout(self, exc: Exception) -> bool:
        return "Timeout" in type(exc).__name__

    def navigate(self, url: str, timeout_ms: int) -> str:
        try:
            self._page.goto(url, timeout=timeout_ms)
        except Exception as e:
            if self._is_timeout(e):
                raise BrowserTimeout(f"导航超时 {url}") from e
            raise
        return self._page.inner_text("body")

    def current_url(self) -> str:
        return self._page.url

    def page_text(self) -> str:
        return self._page.inner_text("body")

    def click(self, selector: str, timeout_ms: int) -> None:
        try:
            self._page.click(selector, timeout=timeout_ms)
        except Exception as e:
            if self._is_timeout(e):
                raise ElementNotFound(f"元素不存在或不可点击 {selector}") from e
            raise

    def input(self, selector: str, text: str, timeout_ms: int) -> None:
        try:
            self._page.fill(selector, text, timeout=timeout_ms)
        except Exception as e:
            if self._is_timeout(e):
                raise ElementNotFound(f"元素不存在 {selector}") from e
            raise

    def screenshot(self, path: str) -> None:
        self._page.screenshot(path=path)

    def close(self) -> None:
        self._browser.close()
        self._pw.stop()


class BrowserAgent:
    """浏览器自动化工具（5 个方法，各自返回结构化结果）。"""

    def __init__(self, engine: BrowserEngine, max_steps: int = DEFAULT_MAX_STEPS,
                 timeout_ms: int = DEFAULT_TIMEOUT_MS, screenshot_dir: str = "./screenshots"):
        self.engine = engine
        self.max_steps = max_steps
        self.timeout_ms = timeout_ms
        self.screenshot_dir = screenshot_dir
        self.steps = 0
        self.authorized = False  # 登录后敏感页面权限

    # ---- 步数上限 ----
    def _check_step(self) -> Optional[dict]:
        self.steps += 1
        if self.steps > self.max_steps:
            return {"error": f"步数超限（> {self.max_steps} 步），已拦截"}
        return None

    @staticmethod
    def _is_sensitive(url: str) -> bool:
        return any(m in url for m in SENSITIVE_MARKERS)

    def authorize(self) -> dict:
        """登录后授权访问敏感页面。"""
        self.authorized = True
        return {"authorized": True}

    # ---- 工具 1：navigate ----
    def navigate(self, url: str) -> dict:
        """打开 URL，返回当前 URL 与页面文本（供 LLM 决策下一步）。"""
        err = self._check_step()
        if err:
            return err
        if self._is_sensitive(url) and not self.authorized:
            return {"error": f"敏感页面 {url} 需要授权（登录后）"}
        try:
            text = self.engine.navigate(url, self.timeout_ms)
            return {"url": self.engine.current_url(), "text": text}
        except BrowserTimeout as e:
            return {"error": f"页面超时（>{self.timeout_ms // 1000}s）：{e}"}
        except Exception as e:
            return {"error": f"导航失败（网络不通或无效 URL）：{e}"}

    # ---- 工具 2：read ----
    def read(self) -> dict:
        """读取当前页面 URL 与文本。"""
        err = self._check_step()
        if err:
            return err
        try:
            return {"url": self.engine.current_url(), "text": self.engine.page_text()}
        except Exception as e:
            return {"error": f"读取失败：{e}"}

    # ---- 工具 3：click ----
    def click(self, selector: str) -> dict:
        """点击选择器，返回点击后的 URL 与页面文本（判断是否跳转）。"""
        err = self._check_step()
        if err:
            return err
        try:
            self.engine.click(selector, self.timeout_ms)
            return {"selector": selector, "url": self.engine.current_url(), "text": self.engine.page_text()}
        except ElementNotFound as e:
            return {"error": f"元素不存在：{e}"}
        except BrowserTimeout as e:
            return {"error": f"点击超时（>{self.timeout_ms // 1000}s）：{e}"}
        except Exception as e:
            return {"error": f"点击失败（{selector}）：{e}"}

    # ---- 工具 4：input ----
    def input(self, selector: str, text: str) -> dict:
        """向选择器输入文本（如搜索框/表单）。"""
        err = self._check_step()
        if err:
            return err
        try:
            self.engine.input(selector, text, self.timeout_ms)
            return {"selector": selector, "input": text}
        except ElementNotFound as e:
            return {"error": f"元素不存在：{e}"}
        except BrowserTimeout as e:
            return {"error": f"输入超时（>{self.timeout_ms // 1000}s）：{e}"}
        except Exception as e:
            return {"error": f"输入失败（{selector}）：{e}"}

    # ---- 工具 5：screenshot ----
    def screenshot(self, path: Optional[str] = None) -> dict:
        """截图并保存到本地，返回路径（可回看）。"""
        err = self._check_step()
        if err:
            return err
        if path is None:
            path = os.path.join(self.screenshot_dir, f"shot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        try:
            self.engine.screenshot(path)
        except Exception as e:
            return {"error": f"截图失败：{e}"}
        return {"path": path, "saved": True}
