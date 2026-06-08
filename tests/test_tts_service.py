from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

import requests

from services.tts_service import ResponseFormatError, TtsService


def make_response(content: bytes, content_type: str, status: int = 200) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = content
    response.headers["Content-Type"] = content_type
    response.url = "https://api.example.test/speech"
    return response


class FakeApiClient:
    def __init__(self, download_response: requests.Response) -> None:
        self.download_response = download_response
        self.downloaded_url = ""

    def download(self, url: str, **_kwargs: object) -> requests.Response:
        self.downloaded_url = url
        return self.download_response


class TtsResponseParsingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.temp_path = Path(self.temp_directory.name)

    def tearDown(self) -> None:
        self.temp_directory.cleanup()

    def test_direct_mp3_binary(self) -> None:
        service = TtsService(temp_dir=self.temp_path)
        result = service.parse_response(
            make_response(b"ID3\x04\x00\x00audio", "audio/mpeg")
        )
        self.assertEqual(result.extension, "mp3")
        self.assertEqual(result.source_kind, "binary")
        self.assertTrue(result.temp_path.exists())

    def test_nested_json_url_download(self) -> None:
        downloaded = make_response(b"RIFF\x10\x00\x00\x00WAVEaudio", "audio/wav")
        client = FakeApiClient(downloaded)
        service = TtsService(api_client=client, temp_dir=self.temp_path)  # type: ignore[arg-type]
        body = json.dumps(
            {"data": {"result": {"audio_url": "https://files.example.test/a.wav"}}}
        ).encode()
        result = service.parse_response(make_response(body, "application/json"))
        self.assertEqual(client.downloaded_url, "https://files.example.test/a.wav")
        self.assertEqual(result.extension, "wav")
        self.assertEqual(result.source_kind, "url")

    def test_base64_data_uri(self) -> None:
        service = TtsService(temp_dir=self.temp_path)
        encoded = base64.b64encode(b"ID3\x04\x00\x00audio").decode()
        body = json.dumps({"audio": f"data:audio/mpeg;base64,{encoded}"}).encode()
        result = service.parse_response(make_response(body, "application/json"))
        self.assertEqual(result.extension, "mp3")
        self.assertEqual(result.source_kind, "base64")

    def test_octet_stream_json_is_parsed_as_json(self) -> None:
        service = TtsService(temp_dir=self.temp_path)
        encoded = base64.b64encode(b"fLaCaudio").decode()
        body = json.dumps({"result": {"base64": encoded}}).encode()
        result = service.parse_response(
            make_response(body, "application/octet-stream")
        )
        self.assertEqual(result.extension, "flac")

    def test_unknown_json_logs_shape_and_raises(self) -> None:
        service = TtsService(temp_dir=self.temp_path)
        with self.assertRaises(ResponseFormatError):
            service.parse_response(
                make_response(b'{"status":"ok","metadata":{"id":"1"}}', "application/json")
            )


if __name__ == "__main__":
    unittest.main()

