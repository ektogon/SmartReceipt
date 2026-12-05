# Развёртывание

## Что именно разворачивается

| Компонент | Где | Почему |
| --- | --- | --- |
| Streamlit UI | Streamlit Community Cloud | Бесплатно, не требует ML-зависимостей |
| FastAPI + OCR + SQLite | Render (Docker) или другой хост с диском | Нужны RAM, CPU и постоянный диск |

UI ходит в API по HTTP. Поэтому Streamlit Cloud не устанавливает PaddleOCR,
PyTorch и не хранит базу.

> **Проверено локально:** реальный PaddleOCR 3.4.1 / PaddlePaddle 3.3.1
> распознаёт синтетический чек на Windows; API и все 6 страниц Streamlit
> проходят smoke-тесты. Публичный деплой в этом окружении не выполнялся —
> шаги ниже являются инструкцией, а не отчётом о работающем URL.

## CI/CD: тесты и автодеплой

Схема работает в два этапа:

1. `git push` в любую ветку → GitHub Actions запускает
   `.github/workflows/tests.yml`.
2. Workflow ставит `requirements-dev.txt`, компилирует код и запускает
   `pytest` на Python 3.11 и 3.12. Тесты используют mock OCR и keyword-
   категоризатор, поэтому не скачивают ML-модели.
3. Если push был в `main` или `master` и workflow `tests` завершился успешно,
   `.github/workflows/deploy.yml` вызывает Render Deploy Hook.
4. Render собирает `Dockerfile.api`, перезапускает сервис и проверяет
   `/health`.
5. Если тесты упали, deploy-job не выполняется. Для pull request тесты
   запускаются, но деплой не происходит.

### Что настроить в GitHub

1. Создайте репозиторий и выполните первый push (см. команды ниже).
2. Откройте **Settings → Secrets and variables → Actions → New repository
   secret**.
3. Добавьте секрет `RENDER_DEPLOY_HOOK` — полный URL Deploy Hook из Render.
   Не коммитьте его в репозиторий.
4. В **Settings → Branches** создайте правило для `main`/`master` и включите
   **Require status checks to pass before merging**. Выберите проверки
   `pytest (Python 3.11)` и `pytest (Python 3.12)`.

Команды первого push:

```bash
git add .
git commit -m "Initial commit"
git branch -M main          # или оставьте master
git remote add origin https://github.com/<owner>/<repo>.git
git push -u origin main
```

Если ветка называется `master`, замените `main` в командах и в настройках
Render/Streamlit на `master`. Оба имени уже указаны в workflow.

### Что настроить в Render

1. **New → Blueprint**, подключите репозиторий и примените `render.yaml`.
2. В настройках сервиса укажите ту же ветку, куда идёт push (`main` или
   `master`).
3. Убедитесь, что **Auto-Deploy выключен** (`autoDeploy: false` в
   blueprint): деплой должен запускаться только из GitHub Actions после
   тестов.
4. **Settings → Deploy Hook** → скопируйте URL и добавьте его в GitHub
   Secrets как `RENDER_DEPLOY_HOOK`.

### Как проверить

1. Сделайте push в `main`/`master`.
2. Во вкладке **Actions** дождитесь зелёного workflow `tests`.
3. Убедитесь, что автоматически запустился workflow `deploy`, а в Render —
   новое событие деплоя.
4. Проверьте сервис:

```bash
curl https://<service>.onrender.com/health
```

Ожидаемый ответ: `{"status":"ok", ...}`. Если тесты не прошли, deploy не
запустится — это и есть защита от выкладки сломанной версии.

### Streamlit UI

Streamlit Community Cloud пересобирает приложение при push в подключённую
ветку самостоятельно, без GitHub Actions. Это удобно, но не даёт гейта по
тестам. Если нужен строгий гейт и для UI:

- разверните UI отдельным web-сервисом на Render и добавьте второй Deploy
  Hook (`RENDER_UI_DEPLOY_HOOK`) в workflow `deploy.yml`; или
- оставьте UI на Streamlit Cloud и считайте его пересборку независимой от
  деплоя API.

Для учебного проекта достаточно оставить UI на Streamlit Cloud: API с
реальным OCR деплоится только после зелёных тестов, а UI не содержит ML и
быстро пересобирается.

## Требования к API-хосту

| Ресурс | Минимум | Рекомендация |
| --- | --- | --- |
| RAM | 2 ГБ (PaddleOCR, keyword-категоризация) | 4 ГБ (PaddleOCR + sentence-transformers) |
| CPU | 1 vCPU | 2 vCPU |
| Диск | 2 ГБ + место под фото | 5 ГБ постоянного диска |
| Сеть | Скачивание моделей при первом запуске | Предзагрузка моделей в образ |

Почему так:

- PaddleOCR 3.x с моделями PP-OCRv5 занимает на диске ~200–400 МБ, в RAM —
  порядка 1–1,5 ГБ при распознавании.
- `sentence-transformers` + PyTorch добавляют ~500 МБ модели и сотни мегабайт
  RAM. На 2 ГБ это риск OOM, поэтому в `render.yaml` по умолчанию включена
  keyword-категоризация.
- SQLite и загруженные изображения должны лежать на **постоянном диске**.
  Без него данные исчезнут при каждом перезапуске/деплое.

## Вариант A: Render (рекомендуемый для реального OCR)

### 1. Подготовка

- Репозиторий на GitHub.
- Аккаунт Render.
- Понимание, что бесплатный тариф Render (512 МБ RAM, без диска) **не
  подходит** для этого API. Нужен платный инстанс с диском.

### 2. Blueprint

В корне есть `render.yaml`:

- Docker-сборка `Dockerfile.api`;
- план `standard` (2 ГБ);
- постоянный диск 5 ГБ в `/var/data`;
- `DATA_DIR=/var/data`, `DATABASE_URL=sqlite:////var/data/smartreceipt.db`;
- `OCR_BACKEND=paddle`, `CATEGORIZER_BACKEND=keyword`;
- healthcheck `/health`.

Создайте Blueprint в Render и подключите репозиторий. Render прочитает
`render.yaml`.

### 3. Переменные окружения

| Переменная | Значение |
| --- | --- |
| `DATA_DIR` | `/var/data` |
| `DATABASE_URL` | `sqlite:////var/data/smartreceipt.db` |
| `OCR_BACKEND` | `paddle` |
| `OCR_LANG` | `ru` |
| `CATEGORIZER_BACKEND` | `keyword` (или `auto` на 4 ГБ) |
| `CATEGORIZER_THRESHOLD` | `0.35` |
| `MAX_UPLOAD_MB` | `10` |
| `CORS_ORIGINS` | адрес Streamlit-приложения или `*` для демо |
| `HF_HOME` | `/var/data/hf_cache` |
| `PADDLE_PDX_CACHE_HOME` | `/var/data/paddlex_cache` |

Секретов в репозитории нет. Если добавите авторизацию/внешнюю БД — только
через Environment Variables.

### 4. Первый запуск и холодный старт

1. Контейнер собирается, `uvicorn` стартует, `/health` отвечает `ok`.
2. **Первый** запрос к `/receipts/upload` инициализирует PaddleOCR и скачивает
   модели (~200–400 МБ) в `~/.paddlex` внутри контейнера. Это может занять
   1–3 минуты.
3. Healthcheck не запускает OCR, поэтому «здоровый» сервис ещё не значит, что
   модели загружены. Первый пользователь может ждать дольше обычного.
4. Render может перезапускать контейнер при деплое; модели в образ не входят,
   поэтому скачивание повторится, если не смонтировать кэш на диск.

Чтобы ускорить холодный старт, можно:

- добавить в Dockerfile шаг предзагрузки моделей (увеличит образ на
  сотни мегабайт);
- смонтировать кэш PaddleX на постоянный диск (`PADDLE_PDX_CACHE_HOME`) и
  кэш Hugging Face (`HF_HOME`), чтобы модели не скачивались заново;
- держать сервис «тёплым» внешним пингом (не бесплатно и не гарантирует
  отсутствие сна).

### 5. Проверка после деплоя

```bash
curl https://<service>.onrender.com/health
curl -F "file=@sample_data/sample_receipt.png;type=image/png" \
     https://<service>.onrender.com/receipts/upload
```

Ожидаемо: `status: ok`, затем JSON с `draft.store_name`, `purchase_date`,
`total_amount` и товарами. Если OCR вернул `422` — смотрите логи Render.

### 6. Обновления

`.github/workflows/deploy.yml` вызывает Render deploy hook только после
успешного workflow `tests` на `main` или `master`. Секрет
`RENDER_DEPLOY_HOOK` добавляется в GitHub → Settings → Secrets and variables
→ Actions. Сам hook — секретный URL, его нельзя коммитить. Полная схема —
в разделе [«CI/CD: тесты и автодеплой»](#cicd-тесты-и-автодеплой) выше.

## Вариант B: Streamlit Community Cloud (UI)

1. Push репозитория на GitHub.
2. <https://share.streamlit.io> → New app.
3. Repository/branch, main file path: `app/streamlit_app.py`.
4. Python 3.12.
5. Secrets:
   ```toml
   SMARTRECEIPT_API_URL = "https://<service>.onrender.com"
   ```
6. Deploy.

Streamlit Cloud устанавливает `requirements.txt` из корня репозитория. Там
только UI и backend-core; PaddleOCR/PyTorch не ставятся.

Особенности:

- приложение бесплатное, но засыпает при простое; первый запуск после сна
  занимает десятки секунд;
- файлы и SQLite на Streamlit Cloud не хранятся — всё состояние в API;
- `app/requirements.txt` оставлен как fallback, если вы развернёте каталог
  `app/` как корень отдельного репозитория.

## Вариант C: собственный сервер / VPS

```bash
git clone <repo>
cd smartreceipt
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-ml.txt
export DATA_DIR=/srv/smartreceipt
export DATABASE_URL=sqlite:////srv/smartreceipt/smartreceipt.db
export OCR_BACKEND=paddle
export CATEGORIZER_BACKEND=keyword
.venv/bin/uvicorn api.main:app --host 0.0.0.0 --port 8000
```

Поставьте Nginx/Caddy с HTTPS и, при публичном доступе, Basic Auth или
OAuth-прокси: в приложении нет авторизации.

Systemd-юнит (пример):

```ini
[Unit]
Description=SmartReceipt API
After=network.target

[Service]
WorkingDirectory=/srv/smartreceipt
Environment=DATA_DIR=/srv/smartreceipt
Environment=DATABASE_URL=sqlite:////srv/smartreceipt/smartreceipt.db
Environment=OCR_BACKEND=paddle
Environment=CATEGORIZER_BACKEND=keyword
ExecStart=/srv/smartreceipt/.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

## Вариант D: Docker локально

```bash
docker build -f Dockerfile.api -t smartreceipt-api .
docker run --rm -p 8000:8000 \
  -v smartreceipt-data:/var/data \
  -e DATA_DIR=/var/data \
  -e DATABASE_URL=sqlite:////var/data/smartreceipt.db \
  smartreceipt-api
```

Лёгкий образ без ML (для проверки API и тестов):

```bash
docker build -f Dockerfile.api --build-arg INSTALL_ML=false -t smartreceipt-api-lite .
docker run --rm -p 8000:8000 -e OCR_BACKEND=mock smartreceipt-api-lite
```

`OCR_BACKEND=mock` — только демонстрация интерфейса, не реальное
распознавание.

## Альтернативы Render и бесплатные тарифы

| Платформа | Плюсы | Ограничения |
| --- | --- | --- |
| Render | Docker, диски, простой blueprint | Бесплатный план: 512 МБ, без диска; реальный OCR требует платного |
| Hugging Face Spaces (Docker) | Бесплатный CPU с большим объёмом RAM | Диск эфемерный: SQLite и фото теряются при перезапуске; нужен внешний storage |
| Fly.io | Машины и volumes, близко к пользователю | Бесплатные лимиты меняются; volume и RAM нужно проверять |
| Railway | Простой деплой из GitHub | Пробный кредит, затем оплата |
| VPS (Hetzner и др.) | Полный контроль, диск, RAM | Нужно администрирование, HTTPS, бэкапы |

Честный вывод: **полностью бесплатного и надёжного варианта с реальным OCR,
постоянным диском и Sentence Transformers нет**. Для учебной демонстрации
допустимо:

- UI на Streamlit Cloud + API локально через туннель (не для постоянной
  работы);
- HF Spaces с mock-OCR или с потерей данных при рестарте;
- Render с реальным OCR за небольшую плату.

## Хранение данных и бэкапы

- SQLite: `/var/data/smartreceipt.db`.
- Изображения: `/var/data/uploads/`.
- Модели: `~/.paddlex` (или кэш, смонтированный на диск).
- Бэкап SQLite: `sqlite3 smartreceipt.db ".backup backup.db"` или скачивание
  диска Render.
- Не committing: `.env`, `data/`, `*.db`, `uploads/`, `secrets.toml` уже в
  `.gitignore`.

## CORS

Streamlit вызывает API **с сервера**, поэтому CORS для этой схемы не нужен.
`CORS_ORIGINS` полезен для Swagger из браузера, сторонних клиентов или
будущего SPA. Для продакшена сузьте до конкретного origin.

## Чек-лист деплоя

- [ ] Тесты зелёные (`pytest`), CI прошёл.
- [ ] `RENDER_DEPLOY_HOOK` добавлен в GitHub Secrets.
- [ ] `DATA_DIR` и `DATABASE_URL` указывают на постоянный диск.
- [ ] `OCR_BACKEND=paddle`, `CATEGORIZER_BACKEND=keyword` (или `auto` на 4 ГБ).
- [ ] `MAX_UPLOAD_MB` соответствует лимиту платформы.
- [ ] Streamlit secret `SMARTRECEIPT_API_URL` указывает на API.
- [ ] `/health` отвечает `ok`.
- [ ] Загружен тестовый чек, данные сохранились после перезапуска.
- [ ] Настроен бэкап диска.
- [ ] Публичный доступ закрыт авторизацией, если данные реальные.
