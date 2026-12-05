from __future__ import annotations

import pytest

from ml.categorizer import CATEGORIES, Categorizer, normalize_category


@pytest.fixture(scope="module")
def categorizer() -> Categorizer:
    return Categorizer(backend="keyword")


@pytest.mark.parametrize(
    ("product", "expected"),
    [
        ("Молоко 3,2% 1Л", "Продукты"),
        ("Хлеб Бородинский", "Продукты"),
        ("Средство для посуды Fairy", "Бытовая химия"),
        ("Стиральный порошок Tide", "Бытовая химия"),
        ("Футболка мужская", "Одежда"),
        ("Кроссовки беговые", "Одежда"),
        ("Наушники беспроводные", "Электроника"),
        ("Батарейки AA", "Электроника"),
        ("Бензин АИ-95", "Транспорт"),
        ("Билет на автобус", "Транспорт"),
        ("Витамин D3", "Аптека"),
        ("Парацетамол 500 мг", "Аптека"),
        ("Билет в кино", "Развлечения"),
        ("Подписка Netflix", "Развлечения"),
    ],
)
def test_keyword_categories(categorizer: Categorizer, product: str, expected: str) -> None:
    result = categorizer.categorize(product)
    assert result.category == expected
    assert result.confidence > 0
    assert result.method == "keywords"


def test_unknown_product_falls_back_to_other(categorizer: Categorizer) -> None:
    result = categorizer.categorize("Неизвестный артикул XYZ-42")
    assert result.category == "Прочее"
    assert result.confidence == 0.0


def test_empty_name_is_other(categorizer: Categorizer) -> None:
    assert categorizer.categorize("").category == "Прочее"


def test_all_categories_are_valid(categorizer: Categorizer) -> None:
    for product in ["Хлеб", "Порошок", "Футболка", "Телефон", "Бензин", "Витамин", "Кино"]:
        assert categorizer.categorize(product).category in CATEGORIES


def test_manual_category_normalisation() -> None:
    assert normalize_category("продукты") == "Продукты"
    assert normalize_category("ЭЛЕКТРОНИКА") == "Электроника"
    assert normalize_category("неизвестно") == "Прочее"
    assert normalize_category(None) == "Прочее"


def test_ml_failure_falls_back_to_keywords(monkeypatch) -> None:
    categorizer = Categorizer(backend="auto")
    monkeypatch.setattr(
        categorizer.ml_backend,
        "scores",
        lambda _text: (_ for _ in ()).throw(RuntimeError("model unavailable")),
    )
    result = categorizer.categorize("Молоко")
    assert result.category == "Продукты"
    assert result.method == "keywords"
    assert categorizer.ml_error is not None
