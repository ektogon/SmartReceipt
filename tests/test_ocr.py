from __future__ import annotations

import io

import pytest
from PIL import Image

from ml.ocr import (
    OCRProcessingError,
    OCRService,
    OCRUnavailableError,
    OCRValidationError,
    PaddleOCRBackend,
    UnavailableOCRBackend,
    build_backend,
    validate_image,
)
from tests.fakes import StubOCRBackend


def make_image_bytes(fmt: str = "PNG", size: tuple[int, int] = (200, 300)) -> bytes:
    image = Image.new("RGB", size, "white")
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def test_validate_image_returns_hash_and_dimensions() -> None:
    data = make_image_bytes()
    info = validate_image(data, max_bytes=1024 * 1024)
    assert info.image_format == "PNG"
    assert info.extension == "png"
    assert info.width == 200
    assert info.height == 300
    assert len(info.sha256) == 64


def test_empty_file_rejected() -> None:
    with pytest.raises(OCRValidationError, match="пустой"):
        validate_image(b"", max_bytes=1024)


def test_corrupted_file_rejected() -> None:
    with pytest.raises(OCRValidationError, match="повреждён"):
        validate_image(b"not-an-image", max_bytes=1024)


def test_too_large_file_rejected() -> None:
    with pytest.raises(OCRValidationError, match="слишком большой"):
        validate_image(make_image_bytes(), max_bytes=10)


def test_unsupported_format_rejected() -> None:
    with pytest.raises(OCRValidationError, match="JPG"):
        validate_image(make_image_bytes("GIF"), max_bytes=1024 * 1024)


def test_tiny_image_rejected() -> None:
    with pytest.raises(OCRValidationError, match="маленькое"):
        validate_image(make_image_bytes(size=(10, 10)), max_bytes=1024 * 1024)


def test_stub_ocr_service_returns_text_and_confidence() -> None:
    service = OCRService(backend=StubOCRBackend())
    result = service.recognize(make_image_bytes())
    assert "ПЯТЁРОЧКА" in result.text
    assert result.confidence > 0.9
    assert result.engine == "stub"
    assert len(result.image_hash) == 64
    assert result.image_format == "PNG"


def test_empty_ocr_output_is_an_error() -> None:
    service = OCRService(backend=StubOCRBackend(text="   "))
    with pytest.raises(OCRProcessingError, match="не найден"):
        service.recognize(make_image_bytes())


def test_unknown_backend_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown OCR backend"):
        build_backend("mock")


def test_auto_backend_reports_missing_paddle(monkeypatch) -> None:
    monkeypatch.setattr("ml.ocr._paddle_installed", lambda: False)
    backend = build_backend("auto")
    assert isinstance(backend, UnavailableOCRBackend)
    assert backend.name == "unavailable"
    with pytest.raises(OCRUnavailableError, match="PaddleOCR"):
        backend.recognize(make_image_bytes())


def test_paddle_backend_does_not_import_ml_on_construction(monkeypatch) -> None:
    def forbidden_import(*_args, **_kwargs):
        raise AssertionError("PaddleOCR must be imported lazily")

    monkeypatch.setattr("builtins.__import__", forbidden_import)
    backend = build_backend("paddle")
    assert isinstance(backend, PaddleOCRBackend)
    assert backend.name == "paddleocr"


def test_paddle_3x_result_extraction() -> None:
    lines = PaddleOCRBackend._extract_lines(
        [{"rec_texts": ["МАГНИТ", "ИТОГО 100,00"], "rec_scores": [0.98, 0.91]}]
    )
    assert [line.text for line in lines] == ["МАГНИТ", "ИТОГО 100,00"]
    assert lines[0].confidence == pytest.approx(0.98)


def test_paddle_2x_result_extraction() -> None:
    box = [[0, 0], [10, 0], [10, 10], [0, 10]]
    lines = PaddleOCRBackend._extract_lines([[[box, ("ХЛЕБ", 0.95)], [box, ("ИТОГО", 0.9)]]])
    assert [line.text for line in lines] == ["ХЛЕБ", "ИТОГО"]


def test_paddle_json_string_result_extraction() -> None:
    payload = '{"res": {"rec_texts": ["СЫР"], "rec_scores": [0.88]}}'
    lines = PaddleOCRBackend._extract_lines([payload])
    assert [line.text for line in lines] == ["СЫР"]
