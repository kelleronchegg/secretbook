#!/bin/sh
# Скрипт запуска контейнера.
# Если контейнер стартовал от root (обычный случай), чиним владельца каталога
# с данными и сбрасываем права до непривилегированного пользователя app.
set -eu

if [ "$(id -u)" = "0" ]; then
    mkdir -p /data
    chown -R app:app /data
    exec setpriv --reuid=app --regid=app --init-groups -- "$@"
fi

exec "$@"
