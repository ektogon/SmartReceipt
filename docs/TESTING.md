# Тестирование

## Как запустить

```powershell
# из корня репозитория
.venv\Scripts\python.exe -m pytest
```

Linux/macOS:

```bash
.venv/bin/python -m pytest
```

С покрытием:

```bash
.venv/bin/python -m pytest --cov=api --cov=database --cov=ml --cov=services --cov-report=term-missing
```

Тесты **не требуют интернета и не скачивают модели**: OCR заменён
детерминированным stub backend, категоризатор работает по ключевым словам,
база — временный SQLite.

## Что покрыто

| Файл | Тестов | Проверяет |
| --- | ---: | --- |
| `tests/test_parser.py` | 14 | Даты, время, итог, товарные строки, вес, служебные строки, шапка таблицы «Итого», арифметика, отсутствующие поля, раскладка по координатам OCR |
| `tests/test_ocr.py` | 14 | Валидация пустых/битых/больших файлов, форматы, stub-backend, разбор ответов PaddleOCR 2.x/3.x, ленивый импорт, confidence |
| `tests/test_categorizer.py` | 19 | Ключевые слова, границы слов, 8 категорий, порог, fallback, ручная нормализация |
| `tests/test_duplicates.py` | 4 | Точный SHA-256, вероятный дубль, причины, отсутствие ложных срабатываний |
| `tests/test_analytics.py` | 5 | Сводка за день/неделю/месяц, средний чек, категории, месяцы, топ покупок |
| `tests/test_budget.py` | 5 | Лимит, остаток, проценты, статусы `ok`/`warning`/`exceeded`, сохранение |
| `tests/test_prices.py` | 5 | История, min/max/avg, изменение, сравнение магазинов, похожие названия |
| `tests/test_api.py` | 9 | `/health`, upload, CRUD, фильтры, дубликаты, `force`, reprocess, ошибки, русские сообщения |
| `tests/test_api_extra.py` | 9 | `/`, аналитика и бюджет, валидация цен, 404, пагинация, слишком большой файл, reprocess без изображения |
| `tests/test_db.py` | 3 | Идемпотентность миграций, каскадное удаление позиций, фильтры репозитория |
| `tests/test_no_ml.py` | 1 | `api.main` не импортирует `paddleocr`, `paddle`, `torch`, `sentence_transformers` |
| `tests/test_ui.py` | 7 | Все 6 страниц Streamlit рендерятся с поддельным API-клиентом, без ML; публичный URL API в Docker |
| **Итого** | **95** | |

## Изоляция

`tests/conftest.py`:

- `test_settings` — временная БД и каталог данных, `ocr_backend="auto"`,
  `categorizer_backend="keyword"`;
- `db` — `Database` поверх временного SQLite;
- `session` — сессия SQLAlchemy;
- `receipt_service` — сервис с тестовой сессией и `StubOCRBackend`;
- `add_receipt` — фабрика чеков с позициями;
- `app` — `create_app(test_settings, ocr_service=...)` + `TestClient`.

`api.main` создаёт приложение и `data/smartreceipt.db` при импорте, но тесты
используют `create_app(test_settings)` и не трогают рабочую базу.

## Моки

- **OCR**: `StubOCRBackend` из `tests/fakes.py` возвращает фиксированный текст
  синтетического чека. Это проверяет парсер, API и UI, но не качество
  реального OCR.
- **Категоризатор**: `KeywordBackend`, без загрузки sentence-transformers.
- **PaddleOCR**: адаптер проверяется на искусственных структурах ответа
  (dict, JSON-строка, объект с `.json`), без запуска модели.
- **Запуск без ML**: отдельный subprocess-тест проверяет, что `api.main` не
  импортирует `paddleocr`, `paddle`, `torch` и `sentence_transformers`.

## Результат прогона

Проверено 2026-12-05 в локальном окружении (Windows, Python 3.12.13,
`.venv`):

```
95 passed
```

Дополнительно проверен реальный чек «Пятёрочки»: шапка таблицы «Итого» не
принимается за итоговую сумму, строки `ПОДЫТОГ` и `ПРИНЯТО` не попадают в
товарные позиции, итог — `3436,00 ₽`, 23 позиции суммируются в
`3436,75 ₽`. Названия и денежные колонки спарены по координатам OCR, а не
по порядку строк. Эти случаи закреплены тестами
`test_itogo_table_header_is_not_total_and_service_totals_are_not_items`,
`test_total_header_alone_is_not_used_as_total` и
`test_layout_boxes_pair_names_with_right_column_totals`.

В некоторых окружениях появляется `StarletteDeprecationWarning` про `httpx` в
`fastapi.testclient`; на результат не влияет. Это предупреждение зависимости,
а не ошибка проекта.

## Ручные проверки

### 1. Реальный PaddleOCR

Скрипт (не входит в pytest, требует ML-зависимости и интернет для первой
загрузки моделей):

```powershell
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK='True'
.venv\Scripts\python.exe <скрипт проверки OCR>
```

Фактический результат на `sample_data/sample_receipt.png`:

| Параметр | Значение |
| --- | --- |
| Движок | PaddleOCR 3.4.1 / PaddlePaddle 3.3.1 |
| Время | ~18,5 с (CPU, Windows) |
| Строк | 17 |
| Confidence | 0.9732 |
| Магазин | `ООО ПЯТЁРОЧКА` |
| Дата/время | `2024-03-12` / `14:35:00` |
| Итог | `638,20` ₽ |
| Позиций | 4 |
| Статус парсера | `ok` |

Найденные артефакты OCR: `ИHН`, `З.` вместо `3.`, `2ООГ` вместо `200Г`.
Они не помешали извлечь суммы, но показывают, зачем нужно ручное
редактирование.

### 2. HTTP API

```powershell
# терминал 1
$env:OCR_BACKEND='paddle'; .venv\Scripts\python.exe -m uvicorn api.main:app --port 8000

# терминал 2
curl.exe -s http://127.0.0.1:8000/health
curl.exe -s -X POST http://127.0.0.1:8000/receipts/upload `
  -F "file=@sample_data/sample_receipt.png;type=image/png"
```

Проверено: `/health` вернул `status: ok`, upload вернул черновик с магазином,
датой, итогом и 4 позициями; сохранение вернуло `201`; повторная загрузка
того же файла дала точный дубль, а сохранение без `force` — `409`.

### 3. Реальный OCR через API

```powershell
$env:OCR_BACKEND='paddle'
$env:CATEGORIZER_BACKEND='keyword'
.venv\Scripts\python.exe -m uvicorn api.main:app --port 8000
```

Первый upload инициализирует модели. Фактический ответ:

```
status: 200, elapsed: 19.5 s
engine: paddleocr, confidence: 0.9732, duration_ms: 19434
store: ООО ПЯТЁРОЧКА
date: 2024-03-12, time: 14:35:00
total: 638.20, status: ok, items: 4
```

Сохранение вернуло `201`; повторная загрузка — точный дубль; сохранение без
`force` — `409`; с `force=true` — `201`; `POST /receipts/{id}/reprocess` —
`200` и снова 4 позиции.

### 4. Sentence-transformers

Проверено на 8 синтетических названиях (модель
`paraphrase-multilingual-MiniLM-L12-v2`, CPU):

| Товар | Категория | Confidence |
| --- | --- | ---: |
| МОЛОКО 3,2% 1Л | Продукты | 0.600 |
| СРЕДСТВО ДЛЯ ПОСУДЫ | Бытовая химия | 0.618 |
| Витамин D3 | Аптека | 0.600 |
| Бензин АИ-95 | Транспорт | 0.644 |
| Наушники Bluetooth | Электроника | 0.600 |
| Футболка хлопок | Одежда | 0.600 |
| Кофе в кафе | Развлечения | 0.600 |
| Батарейки AA | Электроника | 0.687 |

Все 8 категорий верные, `ml_error` пуст. Модель скачивается при первом
запуске и требует дополнительной RAM; в тестах она не используется.

### 5. Streamlit

Страницы проверялись через `streamlit.testing.v1.AppTest`:

```python
from streamlit.testing.v1 import AppTest

at = AppTest.from_file("app/streamlit_app.py", default_timeout=40)
at.run()
at.switch_page("app_pages/3_Analytics.py")
at.run()
print([str(e.value) for e in at.exception])
```

Проверены все 6 страниц: главная, добавление, история, аналитика, бюджет,
динамика цен. Исключений нет; страницы отрисовывают заголовки, метрики и
таблицы при наличии данных. На демо-базе из 9 чеков:

| Страница | Метрик | Таблиц | Ошибок |
| --- | ---: | ---: | ---: |
| Главная | 6 | 1 | 0 |
| Добавить чек | 0 | 0 | 0 |
| История | 2 | 3 | 0 |
| Аналитика | 5 | 4 | 0 |
| Бюджет | 4 | 1 | 0 |
| Динамика цен | 5 | 2 | 0 |

Бюджет на демо-данных показывает статус `warning` (88,7%), история —
предупреждение об удалении, что и ожидается.

Дополнительно реальный JPEG чека «Пятёрочки» загружен через Streamlit UI:
UI показал итог `3 436,00 ₽`, API вернул 23 позиции на `3 436,75 ₽`, без
строк `ПОДЫТОГ`/`ПРИНЯТО`. Предупреждения о дате и времени ожидаемы: в
OCR-тексте этого чека их нет.

### 6. Адаптивная вёрстка

Проверено в headless Chrome через Chrome DevTools Protocol на ширинах
390 px (телефон), 760 px (половина экрана) и 1463 px (десктоп) для всех
6 страниц:

- горизонтальная прокрутка страницы отсутствует: `scrollWidth == innerWidth`;
- пять метрик на телефоне раскладываются по две в ряд, на 760 px — 3 + 2,
  на десктопе — в одну строку;
- боковая панель автоматически сворачивается на узких экранах и остаётся
  раскрытой на десктопе;
- подписи навигации на русском и при прямом открытии URL, и после
  обновления страницы: страницы лежат в `app_pages/`, поэтому legacy-автообнаружение
  Streamlit (`pages/`) не подменяет меню английскими названиями;
- значения метрик не обрезаются, деньги и проценты выводятся с запятой;
- кнопка файлового загрузчика и подсказка подписаны по-русски.

### 7. Docker Compose

Проверено 2026-12-06 на Docker Desktop (Linux-контейнеры, 20 CPU, 16 ГБ RAM):

```bash
docker compose up -d --build
```

- API-образ `smartreceipt-api` — 4,08 ГБ, UI-образ `smartreceipt-ui` — 996 МБ;
- в API ставится CPU-only `torch` с `download.pytorch.org/whl/cpu`, иначе PyPI
  тянет несколько гигабайт CUDA-библиотек, которые в CPU-контейнере не нужны;
- оба контейнера `healthy`: API `/health` отвечает `ocr_backend=paddleocr`,
  `database=ok`; UI отвечает на `/_stcore/health`;
- все 6 страниц UI открыты в браузере без исключений; сайдбар показывает
  публичный адрес `http://localhost:8000`, хотя внутри Compose UI ходит в
  `http://api:8000`;
- загрузка `sample_data/sample_receipt.png` через UI: OCR 17,2 с, confidence
  97%, итог `638,20 ₽`, 4 позиции; API корректно нашёл точный дубликат уже
  сохранённого чека;
- чек сохранён через API (`201`), после перезапуска контейнеров запись осталась
  в volume `smartreceipt-data` (`/var/data`).

## CI/CD

`.github/workflows/tests.yml` запускается на **любой push и pull request**:

- Python 3.11 и 3.12;
- установка `requirements-dev.txt`;
- проверка, что `paddleocr`, `paddle`, `torch` и `sentence-transformers` не
  установлены в CI (тесты не должны незаметно начать зависеть от ML);
- `python -m compileall` для `api database ml services utils app tests config.py scripts`;
- `python -m pytest --cov=...`;
- артефакт покрытия `coverage.xml` для 3.12.

`.github/workflows/deploy.yml` запускается после завершения workflow `tests`
и вызывает Render Deploy Hook только при одновременном выполнении условий:

- workflow `tests` завершился успешно;
- событие — `push`, а не pull request;
- ветка — `main` или `master`.

Секрет `RENDER_DEPLOY_HOOK` хранится в GitHub Actions Secrets. Ручной запуск
возможен через `workflow_dispatch`. Подробная настройка —
в [DEPLOYMENT.md](DEPLOYMENT.md#cicd-тесты-и-автодеплой).

Тесты не скачивают ML-модели, поэтому CI быстрый и не зависит от Hugging
Face/Paddle.

## Что не покрыто

- Реальные фотографии чеков и метрики OCR (accuracy, CER/WER).
- Нагрузка и параллельная запись в SQLite.
- Браузерный E2E (Playwright) не автоматизирован; адаптивность проверена
  вручную в headless Chrome на 390, 760 и 1463 px.
- Восстановление после потери диска.
- Безопасность: rate limiting, антивирус, авторизация.
- Публичный деплой в Render: сервис и `RENDER_DEPLOY_HOOK` не созданы.
