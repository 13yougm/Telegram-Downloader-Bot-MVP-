# Deploy на Koyeb

Цей MVP складається з двох процесів:

- bot: приймає апдейти Telegram, валідить URL, ставить job у Redis
- worker: тягне job з Redis, качає (yt-dlp/cobalt), вантажить файл у Telegram

## 1) Redis

Koyeb не є managed-Redis провайдером. Найпростіше — Upstash або Redis Cloud.

Отримаєш URL виду:

- rediss://:PASSWORD@HOST:PORT

і вставиш в APP_REDIS_URL.

## 2) Створи Koyeb App із репозиторію

Варіант A (GitOps/CLI): використовуй koyeb.yaml.
Варіант B (UI): створи 2 services з одного репо/докера.

### Service 1: bot (Worker)

Run command:

- python -m app.bot

Env vars:

- APP_BOT_TOKEN
- APP_REDIS_URL
- APP_LOG_LEVEL=INFO
- APP_DOWNLOADS_DIR=/tmp/downloads
- APP_FREE_REQUESTS_PER_HOUR=10
- APP_JOB_TIMEOUT_SEC=900
- APP_MAX_CONCURRENT_JOBS=2
- APP_PREMIUM_USER_IDS=

Optional (cobalt):

- APP_COBALT_ENABLED=true
- APP_COBALT_API_URL=https://api.cobalt.tools/api/json
- APP_COBALT_API_KEY=

### Service 2: worker (Worker)

Run command:

- python -m app.worker

Env vars: ті самі, що й для bot.

## 3) Масштабування

- bot зазвичай 1 інстанс
- worker масштабуй горизонтально (2..N), плюс APP_MAX_CONCURRENT_JOBS

## 4) Нотатки

- /tmp на Koyeb — ephemeral, але для тимчасових файлів ок.
- Redis має бути зовнішнім і стабільним.