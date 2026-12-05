"""Product categorisation.

Two backends are available:

* ``keyword`` — deterministic Russian keyword rules, always available;
* ``sentence-transformer`` — cosine similarity between a product name and
  category descriptions using
  ``sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2``.

``auto`` tries the transformer and falls back to keywords when the model is
not installed or cannot be loaded. Tests always use the keyword backend, so
they never download a model.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Protocol

from utils.text import normalize_text

logger = logging.getLogger(__name__)

CATEGORIES: tuple[str, ...] = (
    "Продукты",
    "Бытовая химия",
    "Одежда",
    "Электроника",
    "Транспорт",
    "Аптека",
    "Развлечения",
    "Прочее",
)

CATEGORY_DESCRIPTIONS: dict[str, str] = {
    "Продукты": (
        "продукты питания, еда, grocery food: хлеб, молоко, мясо, рыба, овощи, "
        "фрукты, сыр, колбаса, крупы, напитки, сладости, бакалея"
    ),
    "Бытовая химия": (
        "бытовая химия и товары для дома: стиральный порошок, чистящие и моющие "
        "средства, мыло, шампунь, средства гигиены, бумажные полотенца, уборка"
    ),
    "Одежда": (
        "одежда, обувь и аксессуары: футболка, джинсы, куртка, платье, брюки, "
        "рубашка, носки, кроссовки, шапка, сумка, ремень"
    ),
    "Электроника": (
        "электроника и техника: смартфон, наушники, кабель, зарядное устройство, "
        "компьютер, ноутбук, телевизор, батарейки, карта памяти, роутер, умные часы"
    ),
    "Транспорт": (
        "транспорт и топливо: бензин, дизель, заправка, билет на автобус, метро, "
        "такси, электричка, парковка, автомобиль, шины, каршеринг"
    ),
    "Аптека": (
        "аптека и здоровье: лекарства, медикаменты, витамины, таблетки, капсулы, "
        "мазь, бинт, пластырь, сироп, капли, медицинские товары"
    ),
    "Развлечения": (
        "развлечения и досуг: кино, театр, концерт, игры, подписка, стриминг, "
        "музыка, книги, кафе, ресторан, боулинг, музей, хобби"
    ),
    "Прочее": "прочие товары и услуги, разное, канцелярия, подарки, зоотовары",
}

# Keyword -> weight. Multi-word phrases are matched as substrings; short
# words must match a whole token to avoid "чай" matching "чайник".
KEYWORDS: dict[str, dict[str, float]] = {
    "Продукты": {
        "хлеб": 3, "батон": 3, "булочк": 3, "багет": 3, "лаваш": 3,
        "молок": 3, "кефир": 3, "йогурт": 3, "творог": 3, "сметан": 3,
        "сыр": 3, "сырок": 3, "масло сливочн": 3, "масло": 2,
        "мясо": 3, "куриц": 3, "курин": 3, "колбас": 3, "сосиск": 3,
        "ветчин": 3, "пельмен": 3, "рыб": 3, "селедк": 3, "икра": 2,
        "яйц": 3, "яйцо": 3, "сахар": 3, "соль": 2, "мука": 3,
        "макарон": 3, "рис": 3, "гречк": 3, "круп": 3, "овсян": 3,
        "овощ": 3, "фрукт": 3, "яблок": 3, "банан": 3, "картоф": 3,
        "помидор": 3, "томат": 2, "огурец": 3, "огурц": 3, "лук": 2,
        "морков": 3, "капуст": 3, "апельсин": 3, "лимон": 3, "виноград": 3,
        "груш": 3, "слив": 2, "персик": 3, "мандарин": 3, "киви": 3,
        "арбуз": 3, "дын": 2, "гранат": 3, "авокадо": 3, "зелень": 3,
        "салат": 2, "свекл": 3, "тыкв": 3, "кабач": 3, "брокколи": 3,
        "сок": 3, "вода": 2, "напиток": 3, "чай": 2, "кофе": 2,
        "печень": 3, "конфет": 3, "шоколад": 3, "торт": 3, "пирог": 3,
        "мороженое": 3, "мед": 2, "варенье": 3, "орех": 2, "изюм": 3,
        "консерв": 3, "майонез": 3, "кетчуп": 3, "специ": 2, "приправ": 3,
        "бакалея": 3, "продукт": 2, "еда": 2, "пиво": 2, "вино": 2,
        "заморозк": 3, "полуфабрикат": 3,
    },
    "Бытовая химия": {
        "порошок": 4, "стиральн": 4, "чистящ": 4, "моющ": 4, "мыло": 3,
        "шампун": 4, "гель для душ": 4, "зубная паста": 4, "паста зубн": 4,
        "дезодорант": 3, "салфетк": 3, "туалетн": 3, "бумага туалетн": 4,
        "губка": 3, "тряпк": 3, "средство для посуды": 5, "для посуды": 4,
        "кондиционер для белья": 5, "освежитель": 3, "отбеливатель": 4,
        "пятновыводител": 4, "бытов": 3, "химия": 3, "уборк": 3,
        "веник": 3, "швабр": 3, "мешк для мусора": 4, "пакет для мусора": 4,
        "доместос": 4, "фейри": 4, "антисептик": 3,
    },
    "Одежда": {
        "футболк": 4, "джинс": 4, "куртк": 4, "платье": 4, "юбк": 4,
        "брюк": 4, "штан": 3, "рубашк": 4, "кофт": 4, "свитер": 4,
        "носк": 4, "колготк": 4, "обувь": 4, "кроссовк": 4, "ботинк": 4,
        "туфл": 4, "сапог": 4, "шапк": 4, "шарф": 4, "перчатк": 4,
        "ремень": 3, "сумк": 3, "рюкзак": 4, "одежд": 4, "белье": 3,
        "трус": 3, "бюстгальтер": 4, "пижам": 4, "халат": 4,
        "ветровк": 4, "пуховик": 4, "костюм": 3, "кепк": 4, "бейсболк": 4,
    },
    "Электроника": {
        "телефон": 4, "смартфон": 5, "наушник": 5, "кабель": 4,
        "зарядк": 4, "зарядное": 4, "адаптер": 3, "компьютер": 5,
        "ноутбук": 5, "планшет": 5, "телевизор": 5, "монитор": 4,
        "клавиатур": 5, "мыш": 3, "колонк": 4, "power bank": 5,
        "повербанк": 5, "батарейк": 5, "аккумулятор": 4, "лампочк": 4,
        "электроник": 5, "техник": 4, "флешк": 5, "карта памяти": 5,
        "роутер": 5, "принтер": 5, "картридж": 5, "провод": 3,
        "usb": 5, "hdmi": 5, "bluetooth": 5, "смарт час": 5,
        "умные час": 5, "умная колонка": 5,
    },
    "Транспорт": {
        "бензин": 5, "топлив": 5, "дизель": 5, "азс": 5, "заправк": 5,
        "билет": 4, "проезд": 4, "такси": 5, "метро": 5, "автобус": 4,
        "трамвай": 4, "троллейбус": 4, "электричк": 4, "парковк": 5,
        "штраф": 3, "авто": 3, "автомобил": 5, "шин": 3, "масло моторн": 5,
        "каршер": 5, "каршеринг": 5, "самокат": 4, "велосипед": 3,
        "аи-9": 5, "аи 9": 5, "дт": 2,
    },
    "Аптека": {
        "аптек": 5, "лекарств": 5, "медикамент": 5, "витамин": 5,
        "таблетк": 5, "капсул": 4, "мазь": 4, "бинт": 5, "пластыр": 5,
        "йод": 4, "зеленк": 4, "валидол": 5, "аспирин": 5,
        "парацетамол": 5, "антибиотик": 5, "сироп": 3, "капли": 4,
        "спрей": 3, "шприц": 5, "тонометр": 5, "тест полоск": 5,
        "бахил": 4, "медицинск": 5, "здоровь": 3, "препарат": 4,
        "обезболива": 5, "жаропонижа": 5,
    },
    "Развлечения": {
        "кино": 5, "театр": 5, "концерт": 5, "игра": 3, "игр": 2,
        "подписк": 5, "стриминг": 5, "музык": 4, "книга": 4,
        "журнал": 3, "кафе": 5, "ресторан": 5, "кофейн": 4, "бар": 2,
        "пиццер": 4, "суши": 3, "боулинг": 5, "квест": 5, "музей": 5,
        "зоопарк": 5, "аквапарк": 5, "аттракцион": 5, "netflix": 5,
        "spotify": 5, "steam": 4, "xbox": 5, "psn": 5, "развлечен": 5,
        "досуг": 4, "хобби": 4, "творчеств": 3, "настольн": 4,
    },
    "Прочее": {
        "канцеляр": 3, "ручк": 2, "тетрад": 3, "подарок": 2,
        "зоотовар": 4, "корм для": 4, "наполнитель": 3,
    },
}


@dataclass(slots=True)
class CategoryResult:
    category: str
    confidence: float
    method: str
    scores: dict[str, float] | None = None


class CategorizationBackend(Protocol):
    name: str

    def scores(self, text: str) -> dict[str, float]:
        ...


def _keyword_match(text: str, keyword: str) -> bool:
    if " " in keyword or "-" in keyword:
        return keyword in text
    tokens = text.split()
    if len(keyword) <= 4:
        return keyword in tokens
    return any(token.startswith(keyword) for token in tokens)


class KeywordBackend:
    name = "keywords"

    def scores(self, text: str) -> dict[str, float]:
        normalized = normalize_text(text)
        raw: dict[str, float] = {}
        for category, keywords in KEYWORDS.items():
            total = 0.0
            for keyword, weight in keywords.items():
                if _keyword_match(normalized, keyword):
                    total += weight
            if total:
                raw[category] = total
        if not raw:
            return {}
        # Normalise to 0..1 while preserving ordering.
        top = max(raw.values())
        return {category: round(score / top, 4) for category, score in raw.items()}


class SentenceTransformerBackend:
    name = "sentence-transformer"

    def __init__(
        self,
        model_name: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    ) -> None:
        self.model_name = model_name
        self._model = None
        self._category_embeddings = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError(
                    "sentence-transformers не установлен. Установите requirements-ml.txt."
                ) from exc
            self._model = SentenceTransformer(self.model_name)
            descriptions = [
                f"Категория «{category}»: {CATEGORY_DESCRIPTIONS[category]}"
                for category in CATEGORIES
            ]
            self._category_embeddings = self._model.encode(
                descriptions, normalize_embeddings=True, convert_to_numpy=True
            )
            return self._model

    def scores(self, text: str) -> dict[str, float]:
        model = self._load()
        import numpy as np

        embedding = model.encode(
            [text], normalize_embeddings=True, convert_to_numpy=True
        )[0]
        similarities = np.dot(self._category_embeddings, embedding)
        return {
            category: float(score)
            for category, score in zip(CATEGORIES, similarities, strict=False)
        }


class UnavailableCategorizationBackend:
    name = "unavailable"

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def scores(self, text: str) -> dict[str, float]:
        raise RuntimeError(self.reason)


class Categorizer:
    def __init__(
        self,
        backend: str = "auto",
        threshold: float = 0.35,
        model_name: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    ) -> None:
        self.threshold = threshold
        self.keyword_backend = KeywordBackend()
        self.ml_backend: CategorizationBackend | None = None
        self.ml_error: str | None = None

        normalized = (backend or "auto").strip().lower()
        if normalized in {"sentence-transformer", "sentence_transformer", "ml"}:
            self.ml_backend = SentenceTransformerBackend(model_name)
        elif normalized == "auto":
            self.ml_backend = SentenceTransformerBackend(model_name)
        elif normalized == "keyword":
            self.ml_backend = None
        else:
            raise ValueError(f"Unknown categorizer backend: {backend!r}")

    @property
    def active_method(self) -> str:
        if self.ml_backend is not None and self.ml_error is None:
            return "auto (sentence-transformer → keywords)"
        return "keywords"

    def categorize(self, product_name: str) -> CategoryResult:
        text = (product_name or "").strip()
        if not text:
            return CategoryResult("Прочее", 0.0, "empty")

        rule_scores = self.keyword_backend.scores(text)
        ml_scores: dict[str, float] = {}
        if self.ml_backend is not None and self.ml_error is None:
            try:
                ml_scores = self.ml_backend.scores(text)
            except Exception as exc:  # noqa: BLE001 - fall back to rules
                self.ml_error = str(exc)
                logger.warning("Sentence-transformer categoriser unavailable: %s", exc)

        if ml_scores:
            combined: dict[str, float] = {}
            for category in CATEGORIES:
                ml_score = ml_scores.get(category, 0.0)
                rule_score = rule_scores.get(category, 0.0)
                combined[category] = 0.65 * ml_score + 0.35 * rule_score
            # A strong keyword match should not be overruled by a generic
            # embedding similarity to "Прочее".
            if rule_scores:
                rule_top = max(rule_scores, key=rule_scores.get)
                if rule_scores[rule_top] >= 0.75:
                    combined[rule_top] = max(combined.get(rule_top, 0.0), 0.6)
            top_category = max(combined, key=combined.get)
            top_score = combined[top_category]
            if top_category != "Прочее" and top_score < self.threshold:
                return CategoryResult("Прочее", round(top_score, 4), "ml-low-confidence", combined)
            return CategoryResult(
                top_category, round(min(top_score, 1.0), 4), "sentence-transformer+keywords", combined
            )

        if rule_scores:
            top_category = max(rule_scores, key=rule_scores.get)
            strength = rule_scores[top_category]
            if top_category == "Прочее" or strength < 0.5:
                return CategoryResult("Прочее", round(strength * 0.5, 4), "keywords", rule_scores)
            confidence = min(0.95, 0.55 + 0.4 * strength)
            return CategoryResult(top_category, round(confidence, 4), "keywords", rule_scores)

        return CategoryResult("Прочее", 0.0, "no-match")

    def categorize_many(self, names: list[str]) -> list[CategoryResult]:
        return [self.categorize(name) for name in names]


def normalize_category(value: str | None) -> str:
    """Return a valid category, defaulting to ``Прочее``."""
    if not value:
        return "Прочее"
    cleaned = value.strip()
    for category in CATEGORIES:
        if cleaned.lower() == category.lower():
            return category
    return "Прочее"
