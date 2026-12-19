# Книжный Тайный Санта

Telegram-бот для сезонного обмена книжными рекомендациями: регистрация в сезоне, назначения, рекомендации книг и рецензии.

Стек: Python 3.13, aiogram 3, SQLite.

## Локальный запуск

```powershell
pip install -r requirements.txt
python bot.py
```

Секреты (`BOT_TOKEN`, `ADMIN_ID`) хранятся в `.env` (шаблон — `.env.example`). Файл `.env` в git не попадает.

## Docker

```powershell
.\build.bat -Save     # собрать образ и архив dist\secretbook-bot.tar.gz
```

Сборка работает без Docker Desktop: если `docker` не найден в PATH, используется Docker внутри WSL.

Развёртывание, обновление и откат описаны в [DOCKER.md](DOCKER.md).

## Деплой через git

На сервере один раз выполняется [`git-server-setup.sh`](git-server-setup.sh): создаётся bare-репозиторий и хук, который собирает и перезапускает контейнер. Дальше обновление — это `git push prod main`. Подробности в [DOCKER.md](DOCKER.md).
