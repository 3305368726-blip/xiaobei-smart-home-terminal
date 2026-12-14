from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx


class DeepSeekError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class DeepSeekClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-flash",
        http_client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self._owns_http = http_client is None
        self._http = http_client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=True,
        )
        self._headers = {"Authorization": f"Bearer {api_key}"}

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def transcribe(self, wav: bytes) -> str:
        response = await self._request_with_retry(
            "POST",
            "/v1/tools/asr",
            files={"file": ("speech.wav", wav, "audio/wav")},
        )
        text = str(response.json().get("text", "")).strip()
        if not text:
            raise DeepSeekError("ASR returned an empty transcript")
        return text

    async def reply(self, messages: Sequence[dict[str, str]]) -> str:
        response = await self._request_with_retry(
            "POST",
            "/chat/completions",
            json={
                "model": self.model,
                "messages": list(messages),
                "temperature": 0.4,
                "max_tokens": 300,
                "stream": False,
                "thinking": {"type": "disabled"},
            },
        )
        try:
            text = str(response.json()["choices"][0]["message"]["content"]).strip()
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise DeepSeekError("invalid chat response") from exc
        if not text:
            raise DeepSeekError("chat returned an empty response")
        return text

    async def synthesize(self, text: str) -> AsyncIterator[bytes]:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                async with self._http.stream(
                    "POST",
                    "/v1/tools/tts",
                    headers=self._headers,
                    json={
                        "text": text,
                        "voice_id": "stella",
                        "format": "pcm",
                        "filter_markdown": True,
                    },
                ) as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes():
                        if chunk:
                            yield chunk
                    return
            except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                last_error = exc
                if attempt == 0 and _is_retryable(exc):
                    await asyncio.sleep(0.25)
                    continue
                break
        raise DeepSeekError("TTS request failed") from last_error

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                response = await self._http.request(
                    method,
                    path,
                    headers=self._headers,
                    **kwargs,
                )
                response.raise_for_status()
                return response
            except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                last_error = exc
                if attempt == 0 and _is_retryable(exc):
                    await asyncio.sleep(0.25)
                    continue
                break
        raise DeepSeekError("DeepSeek request failed") from last_error


def _is_retryable(error: Exception) -> bool:
    if isinstance(error, (httpx.TimeoutException, httpx.NetworkError)):
        return True
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code in {429, 500, 502, 503, 504}
    return False
