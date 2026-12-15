"""文本切词工具：英文按字母数字 token，中文按字符 bigram。"""
from __future__ import annotations

import re

_ALNUM = re.compile(r"[a-zA-Z0-9]+")
_CJK = re.compile(r"[一-鿿]")


def tokenize(text: str) -> list[str]:
    """返回小写英文/数字 token + 中文字符 bigram，用于关键词索引与确定性 embedding。"""
    text = text or ""
    tokens: list[str] = _ALNUM.findall(text.lower())
    cjk = "".join(_CJK.findall(text))
    if len(cjk) == 1:
        tokens.append(cjk)
    else:
        for i in range(len(cjk) - 1):
            tokens.append(cjk[i:i + 2])
    return tokens
