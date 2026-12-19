# Развёртывание бота в Docker

## Файлы

| Файл | Назначение |
|---|---|
| `Dockerfile` | Сборка образа: Python 3.13, зависимости, непривилегированный пользователь `app` |
| `docker-entrypoint.sh` | Чинит владельца `/data` и запускает бота от пользователя `app` |
| `docker-compose.yml` | Сервис `bot`, монтирует `./data`, передаёт `.env`, автоперезапуск |
| `requirements.txt` | Зафиксированные версии зависимостей |
| `.dockerignore` | Не пускает в образ `.env`, базы, бэкапы и мусор |
| `.env.example` | Шаблон переменных окружения |
| `backup.sh` | Бэкап базы из работающего контейнера |
| `deploy.ps1` / `deploy.bat` | Доставка кода и пересборка контейнера на сервере одной командой |
| `build.ps1` / `build.bat` | Локальная сборка образа: через Docker в PATH или через Docker внутри WSL |
| `git-server-setup.sh` | Одноразовая настройка сервера для деплоя через `git push` |
| `deploy.sh` | Серверный скрипт: `git pull` + сборка + запуск (для администратора) |
| `ADMIN.md` | Инструкция для администратора по развёртыванию |

В образ попадают только `bot.py` и `requirements.txt` — код и токен разделены.

## Требования к серверу

- Linux с установленным Docker и плагином Compose v2;
- сервер физически вне РФ (иначе `api.telegram.org` недоступен);
- исходящий доступ в интернет по 443, входящие порты открывать не нужно.

## Быстрая доставка кода с Windows

Docker на Windows не нужен: образ собирается на сервере. Из каталога проекта:

```powershell
.\deploy.bat deploy@203.0.113.10
```

Скрипт копирует `bot.py`, `requirements.txt`, `Dockerfile`, `docker-entrypoint.sh`, `docker-compose.yml`, `.dockerignore`, `backup.sh`, затем на сервере выполняет `docker compose up -d --build` и `docker compose ps`. `.env` и база остаются на сервере.

Опции:

| Ключ | Что делает |
|---|---|
| `-Server deploy@IP` | обязательно, цель SSH (можно алиас из `~/.ssh/config`) |
| `-Logs` | после деплоя показать логи контейнера |
| `-WithDb` | залить локальную `book_santa.db` (останавливает контейнер, **перезаписывает** базу на сервере) |
| `-WithEnv` | залить локальный `.env` (требует `BOT_TOKEN` внутри) |
| `-DryRun` | только показать команды |

`deploy.bat` — обёртка с `-ExecutionPolicy Bypass` на случай, если PowerShell запрещает запуск `.ps1`. Её же удобно запускать двойным кликом из Проводника (окно закроется по завершении).

Первый запуск всё равно требует один раз подготовить сервер: установить Docker, создать `.env` с токеном и положить базу в `./data` (шаги 2–4 ниже).

## 1. Подготовка на Windows

Останови локального бота и приведи базу в согласованное состояние:

```powershell
cd D:\Bots\secretBook
python -c "import sqlite3; c=sqlite3.connect('book_santa.db'); c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); c.close()"
python -c "import keyring; print(keyring.get_password('secretbook_bot','BOT_TOKEN'))"
```

Последняя команда печатает токен — он понадобится для `.env` на сервере. Если токен уже есть в локальном `.env`, можно обойтись им.

## 2. Установка Docker на сервер (если ещё нет)

Ubuntu 22.04/24.04:

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"   # затем выйти из SSH и зайти снова
```

Проверка:

```bash
docker --version
docker compose version
```

## 3. Копирование проекта

```bash
sudo mkdir -p /opt/secretbook
sudo chown "$USER":"$USER" /opt/secretbook
```

С Windows (PowerShell):

```powershell
cd D:\Bots\secretBook
scp bot.py requirements.txt Dockerfile docker-entrypoint.sh docker-compose.yml .dockerignore backup.sh .env.example USER@IP:/opt/secretbook/
scp book_santa.db USER@IP:/opt/secretbook/
```

Единый архив тоже подойдёт:

```powershell
tar -czf secretbook-deploy.tar.gz bot.py requirements.txt Dockerfile docker-entrypoint.sh docker-compose.yml .dockerignore backup.sh .env.example book_santa.db
scp secretbook-deploy.tar.gz USER@IP:/opt/secretbook/
```

На сервере: `tar -xzf secretbook-deploy.tar.gz`.

## 4. Настройка окружения и базы

```bash
cd /opt/secretbook
mkdir -p data
cp book_santa.db data/book_santa.db
cp .env.example .env
nano .env
chmod 600 .env
sed -i 's/\r$//' docker-entrypoint.sh backup.sh   # если файлы копировались с Windows
```

В `.env` обязательно заполни `BOT_TOKEN` и `ADMIN_ID`. `DB_FILE` уже задан в compose, в `.env` его указывать не нужно.

## 5. Запуск

```bash
docker compose up -d --build
```

Первая сборка занимает минуту-две. Дальше:

```bash
docker compose ps                 # STATUS должен быть Up
docker compose logs -f --tail=50  # должны быть строки polling, без traceback
```

Проверка базы:

```bash
docker compose exec bot python -c "import sqlite3; print(sqlite3.connect('/data/book_santa.db').execute('select count(*) from users').fetchone())"
```

После этого напиши боту `/start` в Telegram.

## Как это работает

- `restart: unless-stopped` — контейнер поднимется после падения или перезагрузки сервера;
- код лежит в `/app` внутри образа, база — в `/data` на хосте (`./data`), поэтому пересборка не трогает данные;
- `TZ=Europe/Moscow` — время в сообщениях (`datetime.now()`) будет московским, хотя сервер может быть в UTC;
- входящие порты не публикуются: бот сам ходит к Telegram через polling.

## Обновление кода

Цикл: правишь `bot.py` → проверяешь локально → собираешь образ → отправляешь на сервер → `docker load` → `docker compose up -d`. База в `./data` при этом не трогается.

### Вариант 1: готовый образ (рекомендуется)

Локально:

```powershell
.\build.bat -Save
```

На сервер (замени `USER@IP`):

```powershell
scp dist\secretbook-bot.tar.gz USER@IP:~/secretbook/
```

Файл должен оказаться на сервере как `~/secretbook/secretbook-bot.tar.gz` — `run.sh` ждёт именно такое имя.

На сервере:

```bash
cd ~/secretbook
./backup.sh          # бэкап базы перед обновлением
bash run.sh          # сохранит прошлый образ как secretbook-bot:previous и поднимет новый
docker compose logs --tail=50
```

### Вариант 2: сборка на сервере

```powershell
.\deploy.bat deploy@203.0.113.10 -Logs
```

Скрипт копирует исходники и выполняет `docker compose up -d --build`.

Вручную то же самое:

```powershell
scp D:\Bots\secretBook\bot.py USER@IP:/opt/secretbook/
```

```bash
cd /opt/secretbook
docker compose up -d --build
docker compose logs --tail=50
```

### Откат

`run.sh` при каждом обновлении помечает текущий образ как `secretbook-bot:previous`. Вернуться на него:

```bash
cd ~/secretbook
docker tag secretbook-bot:previous secretbook-bot:latest
docker compose up -d
```

### Миграции базы

`init_db()` выполняет только `CREATE TABLE IF NOT EXISTS`: новые колонки и таблицы сами не появятся. Для изменения схемы добавь `ALTER TABLE`/`CREATE TABLE` в код (или отдельный скрипт-миграцию), проверь на копии базы и только потом деплой. Перед обновлением, меняющим схему, обязателен `./backup.sh`.

### Тестирование, пока прод работает

Не запускай вторую копию с тем же токеном — будет `409 Conflict`. Для локальных проверок создай отдельного тестового бота у @BotFather и подставь его токен в тестовый `.env`.

## Обновление через git

Сервер сам собирает образ после `git push`; Docker Hub и CI не нужны.

Скопируй скрипт на сервер и запусти один раз (как пользователь, который будет пушить):

```powershell
scp git-server-setup.sh USER@IP:~/
```

```bash
sudo bash ~/git-server-setup.sh /opt/secretbook /opt/git/secretbook.git
```

Скрипт создаёт bare-репозиторий `/opt/git/secretbook.git` и хук `post-receive`, который при пуше делает `git checkout -f` в `/opt/secretbook` и `docker compose up -d --build`. Перед первым пушем в `/opt/secretbook` должны уже лежать `.env` и база в `data/book_santa.db` — git их не переносит.

На Windows один раз:

```powershell
git remote add prod USER@IP:/opt/git/secretbook.git
```

Обновление:

```powershell
git add -A
git commit -m "fix something"
git push prod main
```

Пушить нужно в ветку `main`. После пуша хук пересоберёт образ и перезапустит контейнер; вывод сборки придёт прямо в терминал `git push`.

Логи после деплоя:

```bash
ssh USER@IP "cd /opt/secretbook && docker compose logs --tail=50"
```

Откат — либо `git revert <коммит>` и снова `git push prod main` (пересоберётся предыдущая версия), либо вернуть образ:

```bash
docker tag secretbook-bot:previous secretbook-bot:latest
docker compose up -d
```

## Бэкапы

```bash
cd /opt/secretbook
./backup.sh          # копия в ./data/backups/book_santa-ГГГГ-ММ-ДД.db
```

В cron (пользователь, у которого есть доступ к Docker):

```
15 4 * * * cd /opt/secretbook && ./backup.sh >> /var/log/secretbook-backup.log 2>&1
```

`./data/backups` стоит дополнительно копировать вне сервера (rclone, S3, Яндекс.Диск).

## Локальная сборка и перенос образа

Docker Desktop не обязателен: если `docker` не найден в PATH, `build.ps1` сам использует Docker внутри WSL-дистрибутива (по умолчанию `Ubuntu`). На этой машине Engine 29.9.2 уже работает в WSL Ubuntu 26.04.

```powershell
.\build.bat              # собрать secretbook-bot:latest
.\build.bat -Save        # плюс архив dist\secretbook-bot.tar.gz
```

Явно указать дистрибутив: `.\build.ps1 -WslDistro Ubuntu -Save`.

Проверить Docker в WSL:

```powershell
wsl -d Ubuntu -- docker version
```

### Деплой готового образа

На Windows:

```powershell
scp dist\secretbook-bot.tar.gz USER@IP:/opt/secretbook/
scp docker-compose.yml USER@IP:/opt/secretbook/      # если файла ещё нет на сервере
```

На сервере:

```bash
cd /opt/secretbook
docker load < secretbook-bot.tar.gz     # Loaded image: secretbook-bot:latest
docker compose up -d                    # без --build: образ уже загружен
docker compose ps
```

Нужны также `.env` (с `BOT_TOKEN` и `ADMIN_ID`) и база в `./data/book_santa.db`. Архив сохранён в OCI-формате (Docker 25+). Если `docker load` не примет его — собери образ на сервере: `docker compose up -d --build`.

## Диагностика

| Симптом | Что проверить |
|---|---|
| `409 Conflict` в логах | запущена вторая копия бота (например, локальный на Windows) — останови её |
| таймауты к `api.telegram.org` | сервер в РФ или провайдер блокирует доступ — проверь `docker compose exec bot python -c "import urllib.request; print(urllib.request.urlopen('https://api.telegram.org', timeout=10).status)"` |
| пустая база после редеплоя | не смонтирован `./data` в `/data` или `DB_FILE` указывает не туда |
| нет прав на запись в БД | проверь владельца `./data`; entrypoint должен был сделать `chown` при старте |
| бот молчит и процесс жив | `docker compose logs --tail=100`; проверь токен в `.env` |
