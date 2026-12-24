"""Optional LLM client (OpenAI-compatible / Ollama). Disabled by default.

The deterministic extraction and extractive assistant work without any LLM.
When an LLM is configured, its output is always validated against source text
by the caller (quote verification, citation-marker checks).
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def llm_enabled() -> bool:
    return get_settings().llm_enabled


def _normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def quote_in_source(quote: str, source_text: str) -> bool:
    """True when ``quote`` appears verbatim (whitespace/punctuation-normalised) in the source."""
    q = _normalize(quote)
    if len(q) < 12:
        return False
    return q in _normalize(source_text)


class LLMClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.provider = self.settings.llm_provider.lower()
        self.model = self.settings.llm_model
        self.base_url = self.settings.llm_base_url.rstrip("/")

    @property
    def enabled(self) -> bool:
        return self.settings.llm_enabled

    def chat(self, system: str, user: str, *, temperature: float = 0.1, max_tokens: int = 900) -> str | None:
        if not self.enabled:
            return None
        try:
            if self.provider == "ollama":
                base = self.base_url if self.base_url != "https://api.openai.com/v1" else "http://localhost:11434"
                url = f"{base}/api/chat"
                payload: dict[str, Any] = {
                    "model": self.model,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "stream": False,
                    "options": {"temperature": temperature, "num_predict": max_tokens},
                }
                headers = {"Content-Type": "application/json"}
            else:
                url = f"{self.base_url}/chat/completions"
                payload = {
                    "model": self.model,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.settings.llm_api_key}"}
            with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                resp = client.post(url, json=payload, headers=headers)
            if resp.status_code != 200:
                logger.warning("LLM request failed with HTTP %s", resp.status_code)
                return None
            data = resp.json()
            if self.provider == "ollama":
                return (data.get("message") or {}).get("content")
            choices = data.get("choices") or []
            if choices:
                return (choices[0].get("message") or {}).get("content")
            return None
        except Exception as exc:
            logger.warning("LLM call failed: %s", exc)
            return None


def check_citation_markers(answer: str, n_evidence: int) -> tuple[bool, list[int]]:
    """Return (valid, markers) where markers must all be within 1..n_evidence."""
    markers = [int(m) for m in re.findall(r"\[(\d{1,2})\]", answer or "")]
    if not markers:
        return False, markers
    return all(1 <= m <= n_evidence for m in markers), markers


def strip_citation_markers(text: str) -> str:
    return re.sub(r"\s*\[\d{1,2}\]", "", text or "").strip()
