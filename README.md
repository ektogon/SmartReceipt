# SmartReceipt AI

Учебный ML-проект: веб-приложение для распознавания русских кассовых чеков,
категоризации товаров и анализа личных расходов.

Пользователь загружает фото чека (JPG/JPEG/PNG). PaddleOCR распознаёт текст,
парсер извлекает магазин, дату, время, итог и товарные позиции, а
sentence-transformers вместе со словарными правилами назначает категории.
Streamlit показывает данные, позволяет исправить ошибки и сохранить чек.
FastAPI и SQLite отвечают за бизнес-логику и хранение.

## Возможности

- **OCR**: PaddleOCR (русский язык), подготовка изображения, confidence score,
  повторное распознавание, сохранение исходного текста для отладки.
- **Парсер чеков**: даты `ДД.ММ.ГГГГ` / `ГГГГ-ММ-ДД`, время, итог по ключевым
  словам, товарные строки `кол-во × цена = сумма`, многострочные позиции,
  вес (`0,415 кг`), служебные строки (ИНН, ККТ, НДС, сдача, QR), проверка
  арифметики; для табличных чеков — привязка названий к суммам по
  координатам OCR-блоков.
- **Категоризация**: 8 категорий, предобученная модель
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` + словарь
  ключевых слов + порог уверенности + ручное исправление.
- **История**: поиск по магазину и товару, фильтры по датам и суммам,
  редактирование, удаление с подтверждением, повторное OCR.
- **Аналитика**: суммы за день/неделю/месяц, средний чек, категории,
  топ покупок, сравнение и динамика по месяцам, графики Plotly.
- **Бюджет**: лимит на месяц, остаток, процент, предупреждения на 80% и при
  превышении; сохраняется в SQLite.
- **Дубликаты**: точные (SHA-256 изображения) и вероятные (магазин, дата,
  сумма, пересечение товаров). Автоматического удаления нет.
- **Динамика цен**: история цены товара, min/max/avg, сравнение магазинов,
  график; похожие названия только предлагаются, но не объединяются.
- **Деньги**: хранение в целых копейках (`int`), без ошибок округления float.

## Архитектура

```
Streamlit UI  →  FastAPI  →  Services  →  ML (OCR / parser / categorizer)  →  SQLite
     │              │            │
     └── HTTP ──────┘            └── SQLAlchemy
```

- Streamlit не содержит ML-зависимостей: он общается с API по HTTP. Поэтому
  интерфейс помещается на бесплатный Streamlit Community Cloud.
- OCR и эмбеддинги загружаются лениво. PaddleOCR — единственный реальный
  OCR-движок; тесты внедряют stub backend и не требуют ML-зависимостей.
- Бизнес-логика отделена от API и БД: `services/`, `database/repository.py`,
  `ml/`.
- API-документация: `/docs` (Swagger UI) и `/redoc`.

Подробнее: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Стек

| Слой | Технологии |
| --- | --- |
| UI | Streamlit, Plotly, Pandas |
| API | FastAPI, Pydantic v2, Uvicorn |
| БД | SQLite, SQLAlchemy 2, миграции через `PRAGMA user_version` |
| OCR | PaddleOCR 3.x (PaddlePaddle) |
| Категоризация | sentence-transformers, правила, cosine similarity |
| Тесты | Pytest, FastAPI TestClient, stub OCR |
| CI/CD | GitHub Actions, Render deploy hook |

## Структура

```
smartreceipt-ai/
├── app/                     Streamlit UI и HTTP-клиент
│   ├── streamlit_app.py     Точка входа и русская навигация
│   ├── app_pages/           Добавление, история, аналитика, бюджет, цены
│   ├── components/          Графики и редактор позиций
│   └── common.py            Общие стили, форматирование, API
├── api/                     FastAPI, схемы, маршруты, зависимости
├── ml/                      OCR, парсер, категоризатор, дубликаты
├── database/                Модели, engine, репозитории, миграции
├── services/                Аналитика, бюджет, цены, чеки
├── tests/                   95 unit/integration тестов
├── sample_data/             Синтетический чек и генератор PNG
├── notebooks/               Эксперимент с OCR
├── docs/                    Архитектура, деплой, ограничения, демо
├── scripts/                 Локальный запуск и демо-данные
├── Dockerfile.api           API-образ с PaddleOCR
├── Dockerfile.ui            Streamlit UI без ML-зависимостей
├── docker-compose.yml       API + UI одной командой
├── requirements*.txt
└── .github/workflows/       tests + deploy
```

## Быстрый старт (Windows / Linux / macOS)

Нужен **Python 3.11 или 3.12** (для PaddleOCR/PyTorch; 3.13+ может не иметь
колёс). Рекомендуется [uv](https://docs.astral.sh/uv/).

```bash
# 1. Виртуальное окружение и зависимости
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt

# 2. Конфигурация
cp .env.example .env

# 3. Реальный OCR и эмбеддинги (~1–2 ГБ; без них OCR вернёт ошибку)
uv pip install --python .venv/bin/python -r requirements-ml.txt

# 4. API
.venv/bin/python -m uvicorn api.main:app --reload

# 5. UI (второй терминал)
.venv/bin/python -m streamlit run app/streamlit_app.py
```

Windows:

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
uv pip install --python .venv\Scripts\python.exe -r requirements-ml.txt
.venv\Scripts\python.exe -m uvicorn api.main:app --reload
.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

Или `.\scripts\run_local.ps1` — запускает API и UI с настройками по умолчанию.
Для загрузки чеков нужен установленный PaddleOCR (`requirements-ml.txt`).

- UI: <http://localhost:8501>
- Swagger: <http://localhost:8000/docs>
- Health: <http://localhost:8000/health>

### Docker Compose (API + UI)

```bash
docker compose up -d --build
```

- UI: <http://localhost:8501>
- API: <http://localhost:8000>
- данные и модели: volume `smartreceipt-data` (`/var/data`)
- остановить: `docker compose down`; удалить данные: `docker compose down -v`

UI-образ не содержит PaddleOCR/PyTorch — он общается с API по HTTP.

### Без PaddleOCR

Приложение и UI запускаются, но при загрузке чека API вернёт понятную ошибку
о том, что PaddleOCR не установлен. Это ожидаемо: реального OCR без ML нет.
Тесты при этом работают — они внедряют stub backend и не требуют ML.

### Демо за 2 минуты

```powershell
# отдельная data/demo.db, 9 синтетических чеков
.venv\Scripts\python.exe scripts\seed_demo_data.py

# API
$env:DATABASE_URL='sqlite:///./data/demo.db'
$env:OCR_BACKEND='paddle'; $env:CATEGORIZER_BACKEND='keyword'
.venv\Scripts\python.exe -m uvicorn api.main:app --port 8000

# UI (второй терминал)
$env:SMARTRECEIPT_API_URL='http://localhost:8000'
.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

Сценарий целиком: [docs/DEMO.md](docs/DEMO.md). Ноутбук с OCR, парсингом и
категоризацией: `notebooks/01_ocr_experiment.ipynb`.

### Зависимости

| Файл | Для чего |
| --- | --- |
| `requirements-api.txt` | только FastAPI/БД/OCR-адаптер (Docker API) |
| `requirements.txt` | backend + Streamlit/Pandas/Plotly (локально и Streamlit Cloud) |
| `requirements-ml.txt` | PaddleOCR, PaddlePaddle, sentence-transformers |
| `requirements-dev.txt` | `requirements.txt` + pytest/httpx |

## Проверено

- `pytest`: **95 тестов**, все проходят, без интернета и ML-моделей.
- Реальный PaddleOCR 3.4.1 на синтетическом чеке: 17 строк, confidence
  **0,9732**, ~18,5 с на CPU, корректные магазин/дата/итог/4 позиции.
- Реальный чек «Пятёрочки»: итог **3 436,00 ₽**, 23 позиции на **3 436,75 ₽**,
  служебные `ПОДЫТОГ`/`ПРИНЯТО` не попали в товары.
- Реальный OCR через HTTP API: upload → сохранение → дубль `409` →
  `force` → reprocess, все шаги успешны.
- sentence-transformers: 8 из 8 тестовых товаров получили верные категории.
- Streamlit: все 6 страниц отрисовываются без исключений на демо-базе.
- Docker Compose: API (4,08 ГБ) и UI (996 МБ) собираются, оба контейнера
  `healthy`; все 6 страниц UI открываются, загрузка чека через UI запускает
  реальный PaddleOCR и находит дубликат; данные переживают рестарт в volume.

Подробные результаты и команды: [docs/TESTING.md](docs/TESTING.md).

## Переменные окружения

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./data/smartreceipt.db` | SQLAlchemy URL |
| `DATA_DIR` | `./data` | База и загруженные изображения |
| `MAX_UPLOAD_MB` | `10` | Максимальный размер файла |
| `OCR_BACKEND` | `auto` | `auto`, `paddle` |
| `OCR_LANG` | `ru` | Язык PaddleOCR |
| `CATEGORIZER_BACKEND` | `auto` | `auto`, `keyword`, `sentence-transformer` |
| `CATEGORIZER_THRESHOLD` | `0.35` | Порог уверенности ML |
| `CORS_ORIGINS` | `*` | Разрешённые origin через запятую |
| `SMARTRECEIPT_API_URL` | `http://localhost:8000` | Адрес API для Streamlit |
| `SMARTRECEIPT_API_PUBLIC_URL` | равен `SMARTRECEIPT_API_URL` | Адрес API для ссылок в браузере (в Compose — `http://localhost:8000`) |

## API

| Метод | Endpoint | Назначение |
| --- | --- | --- |
| `POST` | `/receipts/upload` | OCR + парсинг + категории + проверка дублей (без сохранения) |
| `GET` | `/receipts` | Список с фильтрами `q`, `date_from`, `date_to`, `min_amount`, `max_amount` |
| `POST` | `/receipts` | Сохранить проверенный чек (`force=true` — игнорировать точный дубль) |
| `GET` | `/receipts/{id}` | Чек с позициями |
| `PUT` | `/receipts/{id}` | Частичное обновление, замена позиций |
| `DELETE` | `/receipts/{id}` | Удаление |
| `POST` | `/receipts/{id}/reprocess` | Повторное OCR сохранённого изображения |
| `GET` | `/analytics/summary` | Сводка |
| `GET` | `/analytics/categories` | Категории (опционально даты) |
| `GET` | `/analytics/monthly?months=12` | Месяцы |
| `GET` | `/analytics/daily?days=30` | Дни |
| `GET` | `/analytics/top?limit=5` | Дорогие покупки |
| `GET` | `/budget?year=&month=` | Бюджет и расходы |
| `POST` | `/budget` | Установить лимит |
| `GET` | `/prices/products` | Товары с историей цен |
| `GET` | `/prices/history?normalized_name=` | История цены |
| `GET` | `/health` | Состояние API/БД/OCR |

Пример:

```bash
curl -F "file=@sample_data/sample_receipt.png;type=image/png" \
     http://localhost:8000/receipts/upload
```

Денежные суммы в API — рубли (`Decimal`, в JSON строка `"638.20"`), в базе —
целые копейки.

## Модель данных

`receipts`: магазин, дата, время, итог (копейки), валюта, SHA-256, путь к
изображению, исходный OCR-текст, confidence, статус, timestamps.

`receipt_items`: название, нормализованное название, количество, цена за
единицу и сумма (копейки), категория, confidence, позиция.

`budgets`: год, месяц, лимит (копейки), уникальность `(year, month)`.

Внешний ключ `receipt_items.receipt_id → receipts.id ON DELETE CASCADE`,
индексы по датам, магазину, хешу, нормализованному названию и категории.

## Тесты

```bash
.venv/bin/python -m pytest
```

Покрыты: парсер (даты, итог, позиции, ошибки), OCR-валидация и форматы
PaddleOCR, категоризация, дубликаты, аналитика, бюджет, цены, API (upload,
CRUD, фильтры, дубликаты, reprocess). Тесты не скачивают модели и не требуют
интернета.

Подробнее: [docs/TESTING.md](docs/TESTING.md).

## Если UI показывает `NotFoundError: removeChild`

Это клиентская ошибка React, а не сбой API. Обычно её вызывают расширения
браузера или автоперевод страницы: они меняют DOM, и React не может удалить
узел, который уже заменён. Что сделать:

1. Обновите страницу с очисткой кэша (`Ctrl+F5`).
2. Отключите автоперевод для `localhost` и проверьте сайт в режиме инкогнито
   без расширений.
3. Убедитесь, что контейнеры обновлены: `docker compose up -d --build`.

Со стороны приложения DOM не модифицируется: CSS вставляется через `st.html`,
статусы отрисовываются нативным `st.badge`, `unsafe_allow_html` не
используется.

## CI/CD и деплой

- `.github/workflows/tests.yml` — pytest на Python 3.11/3.12 для **любого
  push** и pull request.
- `.github/workflows/deploy.yml` — Render deploy hook **только после успешных
  тестов** на `main`/`master`; секрет `RENDER_DEPLOY_HOOK` хранится в GitHub
  Secrets.
- Render **Web Service создаётся вручную**, без Blueprint. PaddleOCR требует
  платный план с 2 ГБ RAM и постоянным диском 5 ГБ (`Dockerfile.api`); карта
  в этом случае требуется.
- Render Free (512 МБ, без диска) для PaddleOCR не подходит. Без карты
  остаются локальный запуск с туннелем или собственный VPS.
- Streamlit Community Cloud — UI, `app/streamlit_app.py`, секрет
  `SMARTRECEIPT_API_URL`.

Схема: push → `tests` → (при успехе и push в `main`/`master`) `deploy` →
Render → `/health`. В Render включите **Auto-Deploy: No**, чтобы деплой шёл
только после тестов. Для защиты ветки добавьте required status checks
`pytest (Python 3.11)` и `pytest (Python 3.12)`.

Пошагово, с настройкой секретов и анализом бесплатных тарифов:
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Безопасность

- Проверка размера и реального формата изображения через Pillow, лимит 10 МБ.
- Защита от decompression bomb и path traversal при доступе к файлам.
- Нет выполнения кода из загруженных файлов.
- SQLAlchemy-параметризация запросов, Pydantic-валидация входа.
- Секреты, `.env`, база и изображения исключены из Git.
- Один пользователь и отсутствие авторизации — осознанное ограничение
  учебного проекта; публичный деплой рекомендуется закрыть прокси-авторизацией.

## Документация

- [Архитектура](docs/ARCHITECTURE.md)
- [Развёртывание](docs/DEPLOYMENT.md)
- [Ограничения](docs/LIMITATIONS.md)
- [Тестирование](docs/TESTING.md)
- [Сценарий демонстрации](docs/DEMO.md)

## Известные ограничения

Кратко: качество OCR зависит от фото; парсер не гарантирует 100% извлечение
нестандартных чеков; категоризация вероятностная; эвристики дублей могут
давать ложные срабатывания; PaddleOCR/PyTorch требуют Python 3.11/3.12 и
ресурсов; бесплатный Render не подходит для ML + постоянного диска.
Полный список: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).
