from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import requests

ProgressCallback = Callable[[int, int], None]
StatusCallback = Callable[[str], None]


class ApiClientError(RuntimeError):
    pass


class ApiClient:
    def __init__(self, timeout: tuple[int, int] = (15, 180)) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.logger = logging.getLogger(__name__)

    def post_json(
        self,
        url: str,
        api_key: str,
        payload: dict[str, Any],
        status_callback: StatusCallback | None = None,
    ) -> requests.Response:
        self._validate_https_url(url)
        if status_callback:
            status_callback("Đang gửi yêu cầu...")

        started = time.monotonic()
        self.logger.info(
            "POST %s model=%s voice=%s format=%s input_chars=%d",
            url,
            payload.get("model"),
            payload.get("voice"),
            payload.get("response_format"),
            len(str(payload.get("input", ""))),
        )
        try:
            response = self.session.post(
                url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Accept": "application/json, audio/*, application/octet-stream",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            self.logger.exception("Request failed after %.2fs", time.monotonic() - started)
            raise ApiClientError(f"Không thể kết nối API: {exc}") from exc

        elapsed = time.monotonic() - started
        content_type = response.headers.get("Content-Type", "")
        self.logger.info(
            "Response status=%d content_type=%r content_length=%s elapsed=%.2fs",
            response.status_code,
            content_type,
            response.headers.get("Content-Length", "unknown"),
            elapsed,
        )
        if status_callback:
            status_callback("Đang nhận phản hồi...")

        if not response.ok:
            detail = self._error_detail(response)
            self.logger.error("API error status=%d detail=%s", response.status_code, detail)
            raise ApiClientError(f"API trả về HTTP {response.status_code}: {detail}")
        return response

    def download(
        self,
        url: str,
        progress_callback: ProgressCallback | None = None,
        status_callback: StatusCallback | None = None,
    ) -> requests.Response:
        self._validate_https_url(url)
        if status_callback:
            status_callback("Đang tải file âm thanh...")
        self.logger.info("Downloading audio from host=%s", urlparse(url).netloc)
        try:
            response = self.session.get(url, stream=True, timeout=self.timeout)
            response.raise_for_status()
        except requests.RequestException as exc:
            self.logger.exception("Audio download failed")
            raise ApiClientError(f"Không thể tải file âm thanh: {exc}") from exc

        total = int(response.headers.get("Content-Length", 0) or 0)
        chunks: list[bytes] = []
        received = 0
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            chunks.append(chunk)
            received += len(chunk)
            if progress_callback:
                progress_callback(received, total)
        response._content = b"".join(chunks)
        response._content_consumed = True
        self.logger.info(
            "Audio downloaded status=%d content_type=%r bytes=%d",
            response.status_code,
            response.headers.get("Content-Type", ""),
            len(response.content),
        )
        return response

    @staticmethod
    def _validate_https_url(url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ApiClientError("URL API hoặc URL tải xuống phải là HTTPS hợp lệ.")

    @staticmethod
    def _error_detail(response: requests.Response) -> str:
        try:
            body = response.json()
            if isinstance(body, dict):
                for key in ("message", "error", "detail"):
                    value = body.get(key)
                    if isinstance(value, dict):
                        return str(value.get("message") or value)[:500]
                    if value:
                        return str(value)[:500]
            return str(body)[:500]
        except ValueError:
            text = response.text.strip()
            return text[:500] if text else "Không có nội dung lỗi."

