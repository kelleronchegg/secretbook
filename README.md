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

## Деплой

- Серверный скрипт [`deploy.sh`](deploy.sh): `git pull`, сборка образа и запуск контейнера.
- Инструкция для администратора — [ADMIN.md](ADMIN.md).
- Варианты ручного деплоя и отката — [DOCKER.md](DOCKER.md).

Из Windows: `.\build.bat -Save` (готовый образ) или `.\deploy.bat USER@IP` (сборка на сервере).
