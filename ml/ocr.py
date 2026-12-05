"""Russian receipt OCR.

PaddleOCR is imported lazily so that the API, tests and the Streamlit
frontend can run without the heavy ML stack. ``OCR_BACKEND=mock`` is used by
tests and can be enabled explicitly for a UI demo; it never pretends to be a
real OCR engine in production mode.
"""

from __future__ import annotations

import hashlib
import io
import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_FORMATS = {"JPEG": "jpg", "PNG": "png"}
MIN_IMAGE_SIDE = 32
MAX_IMAGE_SIDE = 50_000  # decompression-bomb guard


class OCRError(Exception):
    """Base class for OCR failures with a user-friendly Russian message."""


class OCRValidationError(OCRError):
    """The uploaded file is empty, too large, corrupted or not an image."""


class OCRProcessingError(OCRError):
    """The image was valid but OCR failed or returned no text."""


class OCRUnavailableError(OCRError):
    """The requested OCR engine is not installed."""


@dataclass(slots=True)
class OCRLine:
    text: str
    confidence: float
    # Bounding box in image pixels: (x0, y0, x1, y1). Optional so mock
    # backends and text-only callers keep working unchanged.
    box: tuple[float, float, float, float] | None = None


@dataclass(slots=True)
class OCRResult:
    text: str
    lines: list[OCRLine]
    confidence: float
    engine: str
    duration_ms: int
    image_hash: str = ""
    image_format: str = ""
    width: int = 0
    height: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()


@dataclass(slots=True)
class ImageInfo:
    image: Image.Image
    image_format: str
    extension: str
    width: int
    height: int
    sha256: str
    size_bytes: int


class OCRBackend(Protocol):
    name: str

    def recognize(self, image: Image.Image) -> tuple[list[OCRLine], dict[str, Any]]:
        ...


def validate_image(data: bytes, max_bytes: int) -> ImageInfo:
    """Validate uploaded bytes and return a normalised RGB image.

    Only real JPEG/PNG files are accepted. The declared MIME type is never
    trusted on its own: Pillow must decode the file successfully.
    """
    if not data:
        raise OCRValidationError("Файл пустой. Загрузите фотографию чека в формате JPG или PNG.")
    if len(data) > max_bytes:
        limit_mb = max_bytes / (1024 * 1024)
        raise OCRValidationError(f"Файл слишком большой. Максимальный размер — {limit_mb:.0f} МБ.")

    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise OCRValidationError(
            "Не удалось прочитать изображение. Файл повреждён или это не JPG/PNG."
        ) from exc

    try:
        with Image.open(io.BytesIO(data)) as opened:
            image_format = (opened.format or "").upper()
            if image_format not in ALLOWED_FORMATS:
                raise OCRValidationError(
                    "Поддерживаются только изображения JPG, JPEG и PNG."
                )
            width, height = opened.size
            if width < MIN_IMAGE_SIDE or height < MIN_IMAGE_SIDE:
                raise OCRValidationError("Изображение слишком маленькое для распознавания.")
            if width > MAX_IMAGE_SIDE or height > MAX_IMAGE_SIDE:
                raise OCRValidationError("Изображение имеет недопустимые размеры.")
            image = ImageOps.exif_transpose(opened).convert("RGB")
            image.load()
    except OCRError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise OCRValidationError("Не удалось открыть изображение чека.") from exc

    return ImageInfo(
        image=image,
        image_format=image_format,
        extension=ALLOWED_FORMATS[image_format],
        width=width,
        height=height,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
    )


def preprocess_image(image: Image.Image, max_side: int = 2400) -> Image.Image:
    """Resize very large photos and improve contrast for OCR."""
    prepared = image.convert("RGB")
    if max(prepared.size) > max_side:
        prepared.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    prepared = ImageOps.autocontrast(prepared, cutoff=1)
    return prepared


class PaddleOCRBackend:
    """Adapter for PaddleOCR 2.x and 3.x result formats."""

    name = "paddleocr"

    def __init__(self, lang: str = "ru") -> None:
        self.lang = lang
        self._engine: Any | None = None
        self._lock = threading.Lock()
        self._api_version: str = "unknown"

    def _get_engine(self) -> Any:
        if self._engine is not None:
            return self._engine
        with self._lock:
            if self._engine is not None:
                return self._engine
            try:
                from paddleocr import PaddleOCR  # type: ignore[import-not-found]
            except ImportError as exc:
                raise OCRUnavailableError(
                    "PaddleOCR не установлен. Установите ML-зависимости: "
                    "pip install -r requirements-ml.txt (Python 3.11/3.12)."
                ) from exc

            try:
                # PaddleOCR 3.x
                engine = PaddleOCR(
                    lang=self.lang,
                    use_doc_orientation_classify=False,
                    use_doc_unwarping=False,
                    use_textline_orientation=True,
                    # PaddlePaddle 3.3.x on Windows crashes inside oneDNN with
                    # "ConvertPirAttribute2RuntimeAttribute not support" while
                    # running the PP-OCRv5 detection model. Disabling oneDNN
                    # (MKLDNN) uses the plain CPU kernel and works reliably.
                    # The flag is ignored by builds without oneDNN.
                    enable_mkldnn=False,
                )
                self._api_version = "3.x"
            except (TypeError, ValueError):
                # PaddleOCR 2.x
                engine = PaddleOCR(lang=self.lang, use_angle_cls=True, show_log=False)
                self._api_version = "2.x"
            self._engine = engine
            return engine

    def recognize(self, image: Image.Image) -> tuple[list[OCRLine], dict[str, Any]]:
        engine = self._get_engine()
        prepared = preprocess_image(image)
        import numpy as np

        # PaddleOCR expects BGR numpy arrays.
        array = np.asarray(prepared)[:, :, ::-1].copy()

        try:
            if hasattr(engine, "predict"):
                result = engine.predict(array)
            else:  # pragma: no cover - only for old PaddleOCR
                result = engine.ocr(array, cls=True)
        except Exception as exc:  # noqa: BLE001 - surfaced as a friendly error
            raise OCRProcessingError(f"Ошибка OCR при обработке изображения: {exc}") from exc

        lines = self._extract_lines(result)
        raw = {"api_version": self._api_version, "lines": [line.text for line in lines]}
        return lines, raw

    @staticmethod
    def _normalise_box(box: Any) -> tuple[float, float, float, float] | None:
        """Convert a PaddleOCR box/polygon into ``(x0, y0, x1, y1)``."""
        if box is None:
            return None
        try:
            values = box.tolist() if hasattr(box, "tolist") else box
            if (
                isinstance(values, (list, tuple))
                and len(values) == 4
                and all(isinstance(value, (int, float)) for value in values)
            ):
                x0, y0, x1, y1 = (float(value) for value in values)
                return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            xs = [float(point[0]) for point in values]
            ys = [float(point[1]) for point in values]
            return (min(xs), min(ys), max(xs), max(ys))
        except (TypeError, ValueError, IndexError, AttributeError):
            return None

    @staticmethod
    def _extract_lines(result: Any) -> list[OCRLine]:
        """Normalise PaddleOCR 2.x/3.x outputs into a flat list of lines."""
        lines: list[OCRLine] = []

        def visit(node: Any, depth: int = 0) -> None:
            if depth > 8 or node is None:
                return
            if isinstance(node, dict):
                texts = node.get("rec_texts")
                if texts is None:
                    texts = node.get("texts")
                scores = node.get("rec_scores")
                if scores is None:
                    scores = node.get("scores") or []
                boxes = node.get("rec_boxes")
                if boxes is None:
                    boxes = node.get("rec_polys")
                if boxes is None:
                    boxes = node.get("dt_polys")
                if isinstance(texts, list):
                    for index, text in enumerate(texts):
                        if not isinstance(text, str) or not text.strip():
                            continue
                        score = 0.0
                        if isinstance(scores, list) and index < len(scores):
                            try:
                                score = float(scores[index])
                            except (TypeError, ValueError):
                                score = 0.0
                        box = None
                        if boxes is not None and index < len(boxes):
                            box = PaddleOCRBackend._normalise_box(boxes[index])
                        lines.append(OCRLine(text.strip(), score, box))
                    return
                for key in ("res", "result", "data"):
                    if key in node:
                        visit(node[key], depth + 1)
                if "text" in node and isinstance(node["text"], str):
                    try:
                        score = float(node.get("score", node.get("confidence", 0.0)))
                    except (TypeError, ValueError):
                        score = 0.0
                    if node["text"].strip():
                        lines.append(OCRLine(node["text"].strip(), score))
                return
            if isinstance(node, (list, tuple)):
                # PaddleOCR 2.x: [[x0, y0], ...], ("text", score).
                if (
                    len(node) >= 2
                    and isinstance(node[0], (list, tuple))
                    and len(node[0]) >= 4
                    and isinstance(node[1], (list, tuple))
                    and len(node[1]) >= 2
                    and isinstance(node[1][0], str)
                ):
                    text = node[1][0].strip()
                    try:
                        score = float(node[1][1])
                    except (TypeError, ValueError, IndexError):
                        score = 0.0
                    if text:
                        lines.append(
                            OCRLine(text, score, PaddleOCRBackend._normalise_box(node[0]))
                        )
                    return
                if (
                    len(node) >= 2
                    and isinstance(node[0], str)
                    and isinstance(node[1], (int, float))
                ):
                    if node[0].strip():
                        lines.append(OCRLine(node[0].strip(), float(node[1])))
                    return
                for child in node:
                    visit(child, depth + 1)

        # PaddleOCR 3.x OCRResult exposes .json as a dict (or JSON string).
        pages = result if isinstance(result, (list, tuple)) else [result]
        for page in pages:
            candidate = page
            if isinstance(candidate, str):
                try:
                    candidate = json.loads(candidate)
                except json.JSONDecodeError:
                    continue
            json_attr = getattr(page, "json", None)
            if json_attr is not None:
                try:
                    candidate = json_attr() if callable(json_attr) else json_attr
                except Exception:  # noqa: BLE001 - fall back to the object itself
                    candidate = page
                if isinstance(candidate, str):
                    try:
                        candidate = json.loads(candidate)
                    except json.JSONDecodeError:
                        candidate = page
            visit(candidate)
        return lines


class MockOCRBackend:
    """Deterministic backend for tests and explicit demo mode."""

    name = "mock"

    SAMPLE_TEXT = """ООО "ПЯТЁРОЧКА"
ИНН 7701234567
Магазин по адресу: г. Москва, ул. Ленина, д. 10
КАССА 001
12.03.2024 14:35
1. ХЛЕБ БОРОДИНСКИЙ
1 x 59,90 = 59,90
2. МОЛОКО 3,2% 1Л
2 x 89,90 = 179,80
3. СЫР РОССИЙСКИЙ 200Г
1 x 249,00 = 249,00
4. СРЕДСТВО ДЛЯ ПОСУДЫ
1 x 149,50 = 149,50
ИТОГО
638,20
НАЛИЧНЫМИ 700,00
СДАЧА 61,80
"""

    def __init__(self, text: str | None = None, confidence: float = 0.96) -> None:
        self.text = text or self.SAMPLE_TEXT
        self.confidence = confidence

    def recognize(self, image: Image.Image) -> tuple[list[OCRLine], dict[str, Any]]:
        lines = [OCRLine(line.strip(), self.confidence) for line in self.text.splitlines() if line.strip()]
        return lines, {"mock": True, "line_count": len(lines)}


class UnavailableOCRBackend:
    name = "unavailable"

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def recognize(self, image: Image.Image) -> tuple[list[OCRLine], dict[str, Any]]:
        raise OCRUnavailableError(self.reason)


def build_backend(name: str, lang: str = "ru") -> OCRBackend:
    normalized = (name or "auto").strip().lower()
    if normalized == "mock":
        return MockOCRBackend()
    if normalized == "paddle":
        return PaddleOCRBackend(lang=lang)
    if normalized == "auto":
        try:
            import paddleocr  # type: ignore[import-not-found]  # noqa: F401
        except ImportError:
            return UnavailableOCRBackend(
                "PaddleOCR не установлен. Установите ML-зависимости: "
                "pip install -r requirements-ml.txt (Python 3.11/3.12) "
                "или задайте OCR_BACKEND=mock только для демонстрации."
            )
        return PaddleOCRBackend(lang=lang)
    raise ValueError(f"Unknown OCR backend: {name!r}")


class OCRService:
    def __init__(self, backend_name: str = "auto", lang: str = "ru", max_upload_mb: int = 10) -> None:
        self.backend = build_backend(backend_name, lang)
        self.max_bytes = max_upload_mb * 1024 * 1024

    @property
    def backend_name(self) -> str:
        return self.backend.name

    def recognize(self, data: bytes) -> OCRResult:
        info = validate_image(data, self.max_bytes)
        started = time.perf_counter()
        try:
            lines, raw = self.backend.recognize(info.image)
        except OCRError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise OCRProcessingError(f"Не удалось распознать чек: {exc}") from exc

        duration_ms = int((time.perf_counter() - started) * 1000)
        text = "\n".join(line.text for line in lines)
        if not text.strip():
            raise OCRProcessingError(
                "Текст на изображении не найден. Сделайте фото чётче и повторите попытку."
            )
        weights = [max(len(line.text), 1) for line in lines] or [1]
        confidence = sum(line.confidence * weight for line, weight in zip(lines, weights)) / sum(weights)
        return OCRResult(
            text=text,
            lines=lines,
            confidence=round(confidence, 4),
            engine=self.backend.name,
            duration_ms=duration_ms,
            image_hash=info.sha256,
            image_format=info.image_format,
            width=info.width,
            height=info.height,
            raw=raw,
        )
