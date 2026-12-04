"""SilkSight-Agent · vlm_client.py

OpenAI 兼容格式的多模态模型调用接口。config.yaml 可切换不同模型，
便于后续做多模型横评；API key 从环境变量读取，不落盘。
"""
from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml


@dataclass
class VLMConfig:
    provider: str
    base_url: str
    model: str
    api_key: str
    temperature: float = 0.2
    max_tokens: int = 2048


class VLMError(RuntimeError):
    pass


def load_config(path: str | Path = "config.yaml", name: Optional[str] = None) -> tuple[VLMConfig, str]:
    """读取配置，返回 (所选模型配置, 审查提示词)。"""
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    name = name or cfg.get("default")
    m = (cfg.get("models") or {}).get(name)
    if not m:
        raise VLMError(f"config.yaml 中没有模型 {name!r}")
    key_env = m.get("api_key_env", "")
    api_key = os.environ.get(key_env, "")
    if not api_key:
        raise VLMError(f"环境变量 {key_env} 未设置（模型 {name}）")
    return VLMConfig(
        provider=m.get("provider", "openai"),
        base_url=m["base_url"],
        model=m["model"],
        api_key=api_key,
        temperature=m.get("temperature", 0.2),
        max_tokens=m.get("max_tokens", 2048),
    ), cfg.get("review_prompt", "")


def load_polish_prompt(path: str | Path = "config.yaml") -> str:
    """读取可读性/对齐精修（polish-pass）提示词；缺失返回空串。"""
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return cfg.get("polish_prompt", "")


class VLMClient:
    """OpenAI 兼容多模态客户端。"""

    def __init__(self, config: VLMConfig):
        from openai import OpenAI  # 延迟导入，避免无 key 环境也拖慢启动
        self.config = config
        self.client = OpenAI(base_url=config.base_url, api_key=config.api_key)

    # ------------------------------------------------------------------ #
    def review(self, prompt: str, image_paths: list[str | Path]) -> dict:
        """发送审查提示 + 一到多张 PNG，返回解析后的 JSON。"""
        content: list[dict] = [{"type": "text", "text": prompt}]
        for p in image_paths:
            b64 = base64.b64encode(Path(p).read_bytes()).decode("ascii")
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{b64}"},
            })
        resp = self.client.chat.completions.create(
            model=self.config.model,
            messages=[{"role": "user", "content": content}],
            temperature=self.config.temperature,
            max_tokens=self.config.max_tokens,
        )
        text = (resp.choices[0].message.content or "").strip()
        return parse_review_json(text)


def parse_review_json(text: str) -> dict:
    """解析 VLM 输出（容忍 ```json 包裹）。"""
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.startswith("json"):
            t = t[4:]
    start, end = t.find("{"), t.rfind("}")
    if start >= 0 and end > start:
        t = t[start:end + 1]
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        return {"items": [], "raw": text, "parse_error": True}
