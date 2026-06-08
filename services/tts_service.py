from __future__ import annotations

import base64
import binascii
import json
import logging
import mimetypes
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import requests

from models.audio_result import AudioResult
from services.api_client import ApiClient, ApiClientError, ProgressCallback, StatusCallback
from utils.paths import TEMP_DIR


class ResponseFormatError(RuntimeError):
    pass


class TtsService:
    URL_KEYS = ("url", "audio_url", "audioUrl", "download_url", "downloadUrl", "file_url")
    DATA_KEYS = (
        "audio",
        "audio_data",
        "audioData",
        "base64",
        "data",
        "content",
        "output",
    )
    AUDIO_TYPES = {
        "audio/mpeg": ".mp3",
        "audio/mp3": ".mp3",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/aac": ".aac",
        "audio/ogg": ".ogg",
        "audio/opus": ".opus",
        "audio/flac": ".flac",
        "application/ogg": ".ogg",
    }

    def __init__(self, api_client: ApiClient | None = None, temp_dir: Path = TEMP_DIR) -> None:
        self.api_client = api_client or ApiClient()
        self.temp_dir = temp_dir
        self.logger = logging.getLogger(__name__)

    def generate(
        self,
        api_url: str,
        api_key: str,
        text: str,
        model: str = "tts-1",
        voice: str = "alloy",
        speed: float = 1.0,
        response_format: str = "mp3",
        status_callback: StatusCallback | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> AudioResult:
        text = text.strip()
        if not api_key:
            raise ValueError("Vui lòng nhập API Key.")
        if not text:
            raise ValueError("Vui lòng nhập nội dung cần chuyển đổi.")
        if len(text) > 4096:
            raise ValueError("Nội dung vượt quá giới hạn 4096 ký tự.")
        if not 0.25 <= speed <= 4.0:
            raise ValueError("Tốc độ đọc phải nằm trong khoảng 0.25 đến 4.0.")

        response = self.api_client.post_json(
            api_url,
            api_key,
            {
                "input": text,
                "model": model,
                "voice": voice,
                "response_format": response_format,
                "speed": speed,
            },
            status_callback,
        )
        result = self.parse_response(
            response,
            default_extension=f".{response_format}",
            status_callback=status_callback,
            progress_callback=progress_callback,
        )
        if status_callback:
            status_callback("Hoàn tất.")
        return result

    def parse_response(
        self,
        response: requests.Response,
        default_extension: str = ".mp3",
        status_callback: StatusCallback | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> AudioResult:
        content_type = self._normalized_content_type(response.headers.get("Content-Type", ""))
        content = response.content

        if content_type.startswith("audio/") or self._is_audio_magic(content):
            return self._save_binary(content, content_type, default_extension, "binary")

        parsed_json: Any = None
        if self._is_json(content_type, content):
            try:
                parsed_json = response.json()
            except (requests.JSONDecodeError, json.JSONDecodeError, ValueError) as exc:
                self.logger.warning(
                    "Response declared JSON but parsing failed content_type=%r bytes=%d preview=%r",
                    content_type,
                    len(content),
                    content[:200],
                )
                if self._is_audio_magic(content):
                    return self._save_binary(content, content_type, default_extension, "binary")
                raise ResponseFormatError("API trả về JSON không hợp lệ.") from exc

        if parsed_json is not None:
            self.logger.info(
                "JSON response shape=%s keys=%s",
                type(parsed_json).__name__,
                self._safe_keys(parsed_json),
            )
            url = self._find_url(parsed_json)
            if url:
                download_response = self.api_client.download(
                    url,
                    progress_callback=progress_callback,
                    status_callback=status_callback,
                )
                downloaded_type = self._normalized_content_type(
                    download_response.headers.get("Content-Type", "")
                )
                if self._is_json(downloaded_type, download_response.content):
                    raise ResponseFormatError(
                        "URL tải xuống trả về JSON thay vì dữ liệu âm thanh."
                    )
                return self._save_binary(
                    download_response.content,
                    downloaded_type,
                    self._extension_from_url(url) or default_extension,
                    "url",
                    metadata=self._metadata(parsed_json),
                )

            encoded = self._find_encoded_audio(parsed_json)
            if encoded:
                audio_bytes, encoded_type = self._decode_audio(encoded)
                return self._save_binary(
                    audio_bytes,
                    encoded_type,
                    default_extension,
                    "base64",
                    metadata=self._metadata(parsed_json),
                )

            self.logger.error(
                "Unsupported JSON response keys=%s preview=%s",
                self._safe_keys(parsed_json),
                self._safe_preview(parsed_json),
            )
            raise ResponseFormatError(
                "JSON response không chứa URL hoặc dữ liệu âm thanh có thể nhận diện."
            )

        if content_type == "application/octet-stream":
            return self._save_binary(content, content_type, default_extension, "binary")

        if self._looks_like_url(content):
            url = content.decode("utf-8", errors="replace").strip().strip('"')
            download_response = self.api_client.download(
                url,
                progress_callback=progress_callback,
                status_callback=status_callback,
            )
            return self._save_binary(
                download_response.content,
                self._normalized_content_type(
                    download_response.headers.get("Content-Type", "")
                ),
                self._extension_from_url(url) or default_extension,
                "url",
            )

        try:
            audio_bytes, encoded_type = self._decode_audio(
                content.decode("ascii").strip()
            )
            return self._save_binary(
                audio_bytes, encoded_type, default_extension, "base64"
            )
        except (UnicodeDecodeError, ResponseFormatError):
            pass

        self.logger.error(
            "Unsupported response content_type=%r bytes=%d preview_hex=%s",
            content_type,
            len(content),
            content[:64].hex(),
        )
        raise ResponseFormatError(
            f"Không nhận diện được response của API (Content-Type: {content_type or 'trống'})."
        )

    def _save_binary(
        self,
        content: bytes,
        content_type: str,
        fallback_extension: str,
        source_kind: str,
        metadata: dict[str, Any] | None = None,
    ) -> AudioResult:
        if not content:
            raise ResponseFormatError("API trả về file âm thanh rỗng.")
        extension = self._detect_extension(content, content_type, fallback_extension)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        path = self.temp_dir / f"tts_{uuid4().hex}{extension}"
        path.write_bytes(content)
        self.logger.info(
            "Audio stored path=%s bytes=%d source=%s content_type=%r",
            path.name,
            len(content),
            source_kind,
            content_type,
        )
        return AudioResult(
            temp_path=path,
            extension=extension.lstrip("."),
            content_type=content_type or mimetypes.guess_type(path.name)[0] or "",
            source_kind=source_kind,
            metadata=metadata or {},
        )

    @classmethod
    def _find_url(cls, value: Any) -> str | None:
        if isinstance(value, dict):
            for key in cls.URL_KEYS:
                candidate = value.get(key)
                if cls._valid_https_url(candidate):
                    return str(candidate)
            for child in value.values():
                result = cls._find_url(child)
                if result:
                    return result
        elif isinstance(value, list):
            for child in value:
                result = cls._find_url(child)
                if result:
                    return result
        elif cls._valid_https_url(value):
            return str(value)
        return None

    @classmethod
    def _find_encoded_audio(cls, value: Any) -> str | None:
        if isinstance(value, dict):
            for key in cls.DATA_KEYS:
                candidate = value.get(key)
                if isinstance(candidate, str) and cls._looks_like_base64(candidate):
                    return candidate
            for child in value.values():
                result = cls._find_encoded_audio(child)
                if result:
                    return result
        elif isinstance(value, list):
            for child in value:
                result = cls._find_encoded_audio(child)
                if result:
                    return result
        return None

    @classmethod
    def _decode_audio(cls, value: str) -> tuple[bytes, str]:
        content_type = ""
        encoded = value.strip()
        data_uri = re.match(
            r"^data:([^;,]+)?;base64,(.+)$", encoded, flags=re.IGNORECASE | re.DOTALL
        )
        if data_uri:
            content_type = data_uri.group(1) or ""
            encoded = data_uri.group(2)
        encoded = re.sub(r"\s+", "", encoded)
        try:
            decoded = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ResponseFormatError("Dữ liệu base64 không hợp lệ.") from exc
        if not decoded or not (cls._is_audio_magic(decoded) or content_type.startswith("audio/")):
            raise ResponseFormatError("Base64 không chứa dữ liệu âm thanh hợp lệ.")
        return decoded, content_type

    @classmethod
    def _detect_extension(
        cls, content: bytes, content_type: str, fallback: str
    ) -> str:
        if content.startswith(b"ID3") or content[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
            return ".mp3"
        if content.startswith(b"RIFF") and content[8:12] == b"WAVE":
            return ".wav"
        if content.startswith(b"fLaC"):
            return ".flac"
        if content.startswith(b"OggS"):
            return ".ogg"
        if content.startswith(b"ADIF") or (
            len(content) > 1 and content[0] == 0xFF and content[1] & 0xF6 == 0xF0
        ):
            return ".aac"
        return cls.AUDIO_TYPES.get(content_type, cls._clean_extension(fallback))

    @staticmethod
    def _clean_extension(value: str) -> str:
        extension = value if value.startswith(".") else f".{value}"
        return extension if re.fullmatch(r"\.[A-Za-z0-9]{2,5}", extension) else ".mp3"

    @classmethod
    def _is_audio_content(cls, content_type: str, content: bytes) -> bool:
        return (
            content_type.startswith("audio/")
            or cls._is_audio_magic(content)
        )

    @staticmethod
    def _is_audio_magic(content: bytes) -> bool:
        return (
            content.startswith((b"ID3", b"RIFF", b"fLaC", b"OggS", b"ADIF"))
            or content[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")
        )

    @staticmethod
    def _is_json(content_type: str, content: bytes) -> bool:
        stripped = content.lstrip()
        return "json" in content_type or stripped.startswith((b"{", b"["))

    @staticmethod
    def _normalized_content_type(value: str) -> str:
        return value.split(";", 1)[0].strip().lower()

    @staticmethod
    def _valid_https_url(value: Any) -> bool:
        if not isinstance(value, str):
            return False
        parsed = urlparse(value.strip())
        return parsed.scheme == "https" and bool(parsed.netloc)

    @classmethod
    def _looks_like_url(cls, content: bytes) -> bool:
        try:
            return cls._valid_https_url(content.decode("utf-8").strip().strip('"'))
        except UnicodeDecodeError:
            return False

    @staticmethod
    def _extension_from_url(url: str) -> str:
        suffix = Path(urlparse(url).path).suffix.lower()
        return suffix if re.fullmatch(r"\.[a-z0-9]{2,5}", suffix) else ""

    @staticmethod
    def _looks_like_base64(value: str) -> bool:
        stripped = value.strip()
        if stripped.lower().startswith("data:audio/") and ";base64," in stripped[:100]:
            return True
        compact = re.sub(r"\s+", "", stripped)
        return len(compact) >= 8 and len(compact) % 4 == 0 and bool(
            re.fullmatch(r"[A-Za-z0-9+/]*={0,2}", compact)
        )

    @staticmethod
    def _safe_keys(value: Any) -> list[str]:
        if isinstance(value, dict):
            return [str(key) for key in list(value.keys())[:30]]
        return []

    @classmethod
    def _metadata(cls, value: Any) -> dict[str, Any]:
        if not isinstance(value, dict):
            return {"response_type": type(value).__name__}
        return {
            str(key): item
            for key, item in value.items()
            if key not in cls.DATA_KEYS and not cls._looks_like_base64(str(item))
        }

    @staticmethod
    def _safe_preview(value: Any) -> str:
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            text = repr(value)
        return text[:500]
