"""OCR 引擎：百度 OCR（API_KEY + SECRET_KEY 从 .env 读）。"""
from __future__ import annotations

from .types import VisionError


class OCREngine:
    """OCR 引擎接口：``recognize(data) -> {'text','confidence','fields'}``，失败抛异常。"""
    name = "ocr"

    def recognize(self, data: bytes) -> dict:
        raise NotImplementedError


class BaiduOCREngine(OCREngine):
    """百度通用文字识别（general_basic + probability=true）。"""
    name = "baidu_ocr"

    def __init__(self, api_key: str, secret_key: str):
        self.api_key = api_key
        self.secret_key = secret_key
        self._token: str | None = None

    def recognize(self, data: bytes) -> dict:
        if not self.api_key or not self.secret_key:
            raise VisionError("百度 OCR 未配置 BAIDU_OCR_API_KEY / BAIDU_OCR_SECRET_KEY")
        import base64

        import requests

        token = self._get_token(requests)
        b64 = base64.b64encode(data).decode()
        resp = requests.post(
            "https://aip.baidubce.com/rest/2.0/ocr/v1/general_basic",
            data={"image": b64, "probability": "true"},
            params={"access_token": token},
            timeout=15,
        )
        resp.raise_for_status()
        payload = resp.json()
        if "error_code" in payload:
            raise VisionError(f"百度 OCR 错误 {payload.get('error_code')}：{payload.get('error_msg')}")
        words = [w.get("words", "") for w in payload.get("words_result", [])]
        confidence = float(payload.get("probability", {}).get("average", 1.0))
        return {"text": "\n".join(words), "confidence": confidence, "fields": {}}

    def _get_token(self, requests) -> str:
        if self._token:
            return self._token
        resp = requests.post(
            "https://aip.baidubce.com/oauth/2.0/token",
            data={
                "grant_type": "client_credentials",
                "client_id": self.api_key,
                "client_secret": self.secret_key,
            },
            timeout=10,
        )
        resp.raise_for_status()
        self._token = resp.json()["access_token"]
        return self._token
