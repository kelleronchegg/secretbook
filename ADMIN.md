# Развёртывание бота на сервере

Инструкция для администратора. Бот «Книжный Тайный Санта»: Python 3.13, aiogram 3, SQLite. Работает через Telegram long polling — домен, SSL и открытые входящие порты не нужны, достаточно исходящего HTTPS (443).

## Требования

- Linux-сервер, **физически вне РФ** (иначе `api.telegram.org` недоступен);
- Docker Engine и Docker Compose v2, git;
- 1 vCPU / 1 ГБ RAM / 10 ГБ диска — с запасом.

## Что передаётся отдельно от git

| Файл | Назначение |
|---|---|
| `.env` | `BOT_TOKEN` и `ADMIN_ID` — секрет, в git не хранится |
| `book_santa.db` | текущая база данных (если нужно сохранить данные) |

Всё остальное — в репозитории: код, `Dockerfile`, `docker-compose.yml`, `deploy.sh`, `backup.sh`.

## Доступ к репозиторию

Репозиторий публичный: https://github.com/kelleronchegg/secretbook

Клонирование без авторизации:

```bash
git clone https://github.com/kelleronchegg/secretbook.git /opt/secretbook
```

Если репозиторий снова станет приватным, используйте один из вариантов ниже.

Вариант 1 — администратора добавляют в collaborators (достаточно прав read), и он клонирует репозиторий под своим аккаунтом.

Вариант 2 — deploy key (не требует GitHub-аккаунта на сервере):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/secretbook_deploy -N ""
cat ~/.ssh/secretbook_deploy.pub
```

Публичный ключ передать владельцу репозитория: GitHub → репозиторий → **Settings → Deploy keys → Add deploy key** (read-only). После этого:

```bash
GIT_SSH_COMMAND="ssh -i ~/.ssh/secretbook_deploy -o IdentitiesOnly=yes" \
    git clone git@github.com:kelleronchegg/secretbook.git /opt/secretbook

git -C /opt/secretbook config core.sshCommand \
    "ssh -i ~/.ssh/secretbook_deploy -o IdentitiesOnly=yes"
```

Последняя команда нужна, чтобы последующие `git pull` из `deploy.sh` тоже использовали deploy key.

Вариант 3 — сделать репозиторий публичным (секретов в нём нет, клонируется по HTTPS без авторизации).

## Первый запуск

```bash
# 1. Docker и git (если ещё не установлены)
sudo apt update
sudo apt install -y git docker.io docker-compose-v2
sudo usermod -aG docker "$USER"      # затем выйти и зайти по SSH заново

# 2. Клонировать репозиторий
git clone https://github.com/kelleronchegg/secretbook.git /opt/secretbook
cd /opt/secretbook

# 3. Положить секреты
cp /path/to/.env .env
chmod 600 .env

# 4. Положить базу (если передана)
mkdir -p data
cp /path/to/book_santa.db data/book_santa.db
chmod 600 data/book_santa.db

# 5. Собрать и запустить
bash deploy.sh
```

`deploy.sh` проверит `.env`, подтянет `main`, соберёт образ, сохранит предыдущий как `secretbook-bot:previous` и запустит контейнер.

## Проверка

```bash
cd /opt/secretbook
docker compose ps
docker compose logs -f --tail=50
```

В логах должны быть строки `Start polling` и `Run polling for bot @...`. Затем написать боту `/start` в Telegram.

Если `docker` требует `sudo` — скрипт сам это обнаружит и попросит пароль; ручные команды выше можно выполнять через `sudo docker ...`.

## Обновление

```bash
cd /opt/secretbook
bash deploy.sh
```

Скрипт делает `git pull --ff-only`, пересобирает образ и перезапускает контейнер. `.env` и `data/` остаются на месте.

## Остановка и запуск

```bash
docker compose stop        # остановить
docker compose up -d       # запустить
docker compose restart     # перезапустить
```

## Бэкапы

```bash
cd /opt/secretbook
./backup.sh
```

Копия появится в `data/backups/book_santa-ГГГГ-ММ-ДД.db`. Для ежедневного бэкапа:

```
15 4 * * * cd /opt/secretbook && ./backup.sh >> /var/log/secretbook-backup.log 2>&1
```

## Откат

Если новая версия сломалась, вернуть предыдущий образ:

```bash
docker tag secretbook-bot:previous secretbook-bot:latest
docker compose up -d
```

Либо откатить код: `git revert <коммит> && bash deploy.sh`.

## Диагностика

| Симптом | Что проверить |
|---|---|
| `409 Conflict` в логах | запущена вторая копия бота с тем же токеном — остановить её |
| таймауты к `api.telegram.org` | сервер в РФ или провайдер блокирует доступ; проверить `curl -sI https://api.telegram.org` |
| бот не отвечает, контейнер Up | `docker compose logs --tail=100`; проверить `BOT_TOKEN` в `.env` |
| пустая база после перезапуска | не смонтирован `./data` в `/data` или `DB_FILE` указывает не туда |
