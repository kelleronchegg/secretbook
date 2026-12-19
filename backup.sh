#!/usr/bin/env bash
# Бэкап SQLite-базы запущенного контейнера.
# Запускать из каталога с docker-compose.yml:  ./backup.sh
set -euo pipefail

cd "$(dirname "$0")"
mkdir -p data/backups

docker compose exec -T bot python - <<'PY'
import datetime
import sqlite3

src = sqlite3.connect("/data/book_santa.db")
dst_path = f"/data/backups/book_santa-{datetime.date.today().isoformat()}.db"
dst = sqlite3.connect(dst_path)
src.backup(dst)  # корректный бэкап живой базы, в отличие от cp
dst.close()
src.close()
print(f"backup: {dst_path}")
PY

# Храним 14 дней
find data/backups -name 'book_santa-*.db' -mtime +14 -delete
