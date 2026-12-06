# Развёртывание

## Что именно разворачивается

| Компонент | Где | Почему |
| --- | --- | --- |
| Streamlit UI | Streamlit Community Cloud | Бесплатно, не требует ML-зависимостей |
| FastAPI + PaddleOCR + SQLite | Render Web Service (платный) или VPS | Нужны 2 ГБ RAM и постоянный диск |

UI ходит в API по HTTP. Поэтому Streamlit Cloud не устанавливает PaddleOCR,
PaddlePaddle и не хранит базу.

> **Проверено локально:** PaddleOCR 3.4.1 / PaddlePaddle 3.3.1 распознаёт
> синтетический и реальный чек на Windows; API и все 6 страниц Streamlit
> проходят smoke-тесты. Публичный деплой в этом окружении не выполнялся —
> шаги ниже являются инструкцией, а не отчётом о работающем URL.

## Требования к API-хосту

| Режим | RAM | Диск | OCR |
| --- | ---: | --- | --- |
| Минимум для PaddleOCR | 2 ГБ | 5 ГБ постоянный | PaddleOCR |
| PaddleOCR + sentence-transformers | 4 ГБ | 5 ГБ постоянный | PaddleOCR + эмбеддинги |

Почему так:

- PaddleOCR 3.x с моделями PP-OCRv5 занимает на диске ~200–400 МБ, в RAM —
  порядка 1–1,5 ГБ при распознавании.
- `sentence-transformers` + PyTorch добавляют ~500 МБ модели и сотни мегабайт
  RAM. На 2 ГБ это риск OOM, поэтому по умолчанию используется
  `CATEGORIZER_BACKEND=keyword`.
- SQLite и загруженные изображения должны лежать на **постоянном диске**.
  Без диска данные исчезают при рестарте.

### Render Free не подходит

Бесплатный Render Web Service даёт 512 МБ RAM и эфемерный диск. PaddleOCR в
такой лимит не помещается, а база и фотографии не переживают рестарт.
Поэтому в проекте нет отдельного «лёгкого» OCR-режима: единственный реальный
движок — PaddleOCR, и ему нужен хост с 2 ГБ RAM и диском.

Если карта недоступна, публичный Render-деплой с PaddleOCR не получится.
Рабочие варианты без карты:

- запуск API локально и доступ к нему через туннель;
- собственный VPS;
- локальная демонстрация на компьютере.

## CI/CD: тесты и автодеплой

Схема работает в два этапа:

1. `git push` в любую ветку → GitHub Actions запускает
   `.github/workflows/tests.yml`.
2. Workflow ставит `requirements-dev.txt`, компилирует код и запускает
   `pytest` на Python 3.11 и 3.12. Тесты используют stub OCR и keyword-
   категоризатор, поэтому не устанавливают PaddleOCR, не скачивают модели и
   не требуют интернета.
3. Если push был в `main` или `master` и workflow `tests` завершился успешно,
   `.github/workflows/deploy.yml` вызывает Render Deploy Hook.
4. Render собирает `Dockerfile.api`, перезапускает сервис и проверяет
   `/health`.
5. Если тесты упали, deploy-job не выполняется. Для pull request тесты
   запускаются, но деплой не происходит.

### Что настроить в GitHub

1. Создайте репозиторий и выполните первый push (см. команды ниже).
2. В **Settings → Branches** создайте правило для `main`/`master` и включите
   **Require status checks to pass before merging**. Выберите проверки
   `pytest (Python 3.11)` и `pytest (Python 3.12)`.
3. Секрет `RENDER_DEPLOY_HOOK` добавьте после создания Render Web Service:
   **Settings → Secrets and variables → Actions → New repository secret**.
   Полный URL Deploy Hook появится в Render (шаг 6 ниже). Не коммитьте его в
   репозиторий. Пока секрет не задан, workflow `deploy` завершается успешно с
   уведомлением «skipping deploy» — тесты при этом продолжают работать.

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

### Render Web Service: создать вручную

Blueprint не используем: он может потребовать привязку карты. Создайте
обычный Web Service вручную.

1. **New → Web Service**, подключите GitHub-репозиторий.
2. Заполните поля:

   | Поле | Значение |
   | --- | --- |
   | Name | `smartreceipt-api` |
   | Branch | `main` или `master` |
   | Language | `Docker` |
   | Dockerfile Path | `./Dockerfile.api` |
   | Docker Command | оставить пустым |
   | Compute Plan | платный план с 2 ГБ RAM |
   | Health Check Path | `/health` |

3. Добавьте постоянный диск:

   | Поле | Значение |
   | --- | --- |
   | Mount Path | `/var/data` |
   | Size | 5 ГБ |

4. В **Advanced → Environment Variables** добавьте:

   ```text
   OCR_BACKEND=paddle
   OCR_LANG=ru
   CATEGORIZER_BACKEND=keyword
   CATEGORIZER_THRESHOLD=0.35
   DATA_DIR=/var/data
   DATABASE_URL=sqlite:////var/data/smartreceipt.db
   HF_HOME=/var/data/hf_cache
   PADDLE_PDX_CACHE_HOME=/var/data/paddlex_cache
   CORS_ORIGINS=*
   PYTHONIOENCODING=utf-8
   ```

5. Включите **Auto-Deploy: No**. Иначе Render будет деплоить каждый push
   даже при упавших тестах. Нам нужен деплой только из GitHub Actions.
6. Нажмите **Deploy Web Service** и дождитесь первого успешного деплоя.
7. Откройте **Settings → Deploy Hook**, скопируйте URL и добавьте его в
   GitHub Secrets как `RENDER_DEPLOY_HOOK`.

При первом OCR-запросе PaddleOCR скачивает модели (~200–400 МБ). На платном
плане это занимает 1–3 минуты. Кэш моделей сохраняется на диске через
`PADDLE_PDX_CACHE_HOME` и `HF_HOME`.

### Как проверить

1. Сделайте push в `main`/`master`.
2. Во вкладке **Actions** дождитесь зелёного workflow `tests`.
3. Убедитесь, что автоматически запустился workflow `deploy`, а в Render —
   новое событие деплоя.
4. Проверьте сервис:

```bash
curl https://<service>.onrender.com/health
```

Ожидаемый ответ:

```json
{"status":"ok","app":"SmartReceipt AI","ocr_backend":"paddleocr",...}
```

Если тесты не прошли, deploy не запустится — это и есть защита от выкладки
сломанной версии.

## Streamlit Community Cloud (UI)

1. Push репозитория на GitHub.
2. <https://share.streamlit.io> → **New app**.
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
- Streamlit Cloud пересобирает UI при push самостоятельно, без гейта по
  тестам. Если нужен строгий гейт и для UI, разверните его отдельным Render
  Web Service и добавьте второй Deploy Hook.

## Вариант B: собственный сервер / VPS

```bash
git clone <repo>
cd smartreceipt
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-ml.txt
export DATA_DIR=/srv/smartreceipt
export DATABASE_URL=sqlite:////srv/smartreceipt/smartreceipt.db
export OCR_BACKEND=paddle
export CATEGORIZER_BACKEND=keyword
export PADDLE_PDX_CACHE_HOME=/srv/smartreceipt/paddlex_cache
export HF_HOME=/srv/smartreceipt/hf_cache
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
Environment=PADDLE_PDX_CACHE_HOME=/srv/smartreceipt/paddlex_cache
Environment=HF_HOME=/srv/smartreceipt/hf_cache
ExecStart=/srv/smartreceipt/.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

## Вариант C: Docker Compose локально

```bash
docker compose up -d --build
```

Поднимаются два контейнера:

| Сервис | Порт | Образ | Что внутри |
| --- | ---: | --- | --- |
| `api` | 8000 | `Dockerfile.api` | FastAPI + PaddleOCR + SQLite |
| `ui` | 8501 | `Dockerfile.ui` | Streamlit без ML-зависимостей |

UI обращается к API по внутреннему имени `http://api:8000`, а ссылки для
браузера формирует из `SMARTRECEIPT_API_PUBLIC_URL=http://localhost:8000`.
База, загрузки и кэш моделей лежат в named volume `smartreceipt-data`
(`/var/data`), поэтому переживают `docker compose restart`. Команды:

```bash
docker compose ps                 # статус и health
docker compose logs -f api        # логи OCR/API
docker compose down               # остановить, данные сохранить
docker compose down -v            # остановить и удалить данные
```

Отдельно только API:

```bash
docker build -f Dockerfile.api -t smartreceipt-api .
docker run --rm -p 8000:8000 \
  -v smartreceipt-data:/var/data \
  -e DATA_DIR=/var/data \
  -e DATABASE_URL=sqlite:////var/data/smartreceipt.db \
  -e OCR_BACKEND=paddle \
  smartreceipt-api
```

`Dockerfile.api` всегда устанавливает PaddleOCR (CPU-only PyTorch, без CUDA).
`Dockerfile.ui` содержит только Streamlit/Pandas/Plotly/requests. Тесты
работают через stub backend, а production — только PaddleOCR.

## Альтернативы Render

| Платформа | Плюсы | Ограничения |
| --- | --- | --- |
| Render Web Service (платный) | Docker, диск, предсказуемый деплой | Нужна карта; 2 ГБ RAM |
| VPS (Hetzner и др.) | Полный контроль, диск, RAM | Нужно администрирование, HTTPS, бэкапы |
| Локальный запуск + туннель | Без карты, реальный PaddleOCR | Компьютер должен быть включён |
| Render Free 512 МБ | Без карты | PaddleOCR не помещается, диска нет |
| Hugging Face Spaces (Docker) | 16 ГБ RAM на CPU Basic | Создание Docker Space требует платного плана; диск эфемерный |
| Fly.io / Koyeb | Docker, volumes | Для бесплатного лимита нужна карта |

Честный вывод: **бесплатного и надёжного хостинга с PaddleOCR, постоянным
диском и эмбеддингами нет**. Для реального распознавания нужен платный
Render, VPS или локальный запуск.

## Хранение данных и бэкапы

- SQLite: `/var/data/smartreceipt.db`.
- Изображения: `/var/data/uploads/`.
- Модели: `/var/data/paddlex_cache` и `/var/data/hf_cache`.
- Бэкап SQLite: `sqlite3 smartreceipt.db ".backup backup.db"` или скачивание
  диска Render.
- Не коммитьте: `.env`, `data/`, `*.db`, `uploads/`, `secrets.toml` уже в
  `.gitignore`.

## CORS

Streamlit вызывает API **с сервера**, поэтому CORS для этой схемы не нужен.
`CORS_ORIGINS` полезен для Swagger из браузера, сторонних клиентов или
будущего SPA. Для продакшена сузьте до конкретного origin.

## Чек-лист деплоя

- [ ] Тесты зелёные (`pytest`), CI прошёл.
- [ ] Render Web Service создан вручную, не через Blueprint.
- [ ] Выбран `Dockerfile.api`, платный план с 2 ГБ RAM.
- [ ] Добавлен постоянный диск 5 ГБ в `/var/data`.
- [ ] `Auto-Deploy` выключен.
- [ ] `RENDER_DEPLOY_HOOK` добавлен в GitHub Secrets.
- [ ] `OCR_BACKEND=paddle`.
- [ ] `CATEGORIZER_BACKEND=keyword`.
- [ ] `DATA_DIR`, `DATABASE_URL`, `PADDLE_PDX_CACHE_HOME`, `HF_HOME` указывают на диск.
- [ ] Streamlit secret `SMARTRECEIPT_API_URL` указывает на API.
- [ ] `/health` отвечает `ok`, `ocr_backend` = `paddleocr`.
- [ ] Первый OCR-запрос скачал модели и вернул реальный чек.
- [ ] Публичный доступ закрыт авторизацией, если данные реальные.
