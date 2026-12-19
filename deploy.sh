#!/usr/bin/env bash
# Deploy or update the bot on the server.
#
# First run (after cloning the repo):
#   cp /path/to/.env .env
#   mkdir -p data
#   cp /path/to/book_santa.db data/book_santa.db   # optional
#   bash deploy.sh
#
# Every update:
#   bash deploy.sh
#
# The script pulls the latest code from git, rebuilds the image, keeps the
# previous image as secretbook-bot:previous and restarts the container.
# .env and data/ are never touched by git.
set -euo pipefail
cd "$(dirname "$0")"

# --- Docker access ---
if docker info >/dev/null 2>&1; then
    DOCKER=(docker)
else
    echo "Docker requires sudo; you may be asked for your password..."
    DOCKER=(sudo docker)
    "${DOCKER[@]}" info >/dev/null 2>&1 || {
        echo "ERROR: Docker is not available. Install Docker or add your user to the docker group." >&2
        exit 1
    }
fi

if "${DOCKER[@]}" compose version >/dev/null 2>&1; then
    COMPOSE=("${DOCKER[@]}" compose)
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE=(docker-compose)
else
    echo "ERROR: docker compose is not installed." >&2
    exit 1
fi

# --- Secrets ---
if [ ! -f .env ]; then
    echo "ERROR: .env not found in $(pwd). Copy the provided .env here first." >&2
    exit 1
fi
chmod 600 .env 2>/dev/null || true
grep -q '^BOT_TOKEN=.' .env || {
    echo "ERROR: BOT_TOKEN is missing in .env" >&2
    exit 1
}
grep -q '^ADMIN_ID=.' .env || echo "WARNING: ADMIN_ID is missing in .env" >&2

# --- Code update ---
if [ -d .git ]; then
    if command -v git >/dev/null 2>&1; then
        echo "Pulling latest code..."
        git pull --ff-only
    else
        echo "WARNING: git is not installed, using the files as they are." >&2
    fi
else
    echo "WARNING: $(pwd) is not a git repository, using the files as they are." >&2
fi

# --- Database ---
mkdir -p data
if [ -f book_santa.db ] && [ ! -f data/book_santa.db ]; then
    cp book_santa.db data/book_santa.db
    echo "Database copied to data/book_santa.db"
fi
if [ ! -f data/book_santa.db ]; then
    echo "WARNING: data/book_santa.db not found; the bot will create an empty database." >&2
fi

# --- Rollback point ---
if "${DOCKER[@]}" image inspect secretbook-bot:latest >/dev/null 2>&1; then
    "${DOCKER[@]}" tag secretbook-bot:latest secretbook-bot:previous
fi

# --- Build and start ---
echo "Building the image and starting the container..."
"${COMPOSE[@]}" up -d --build
"${COMPOSE[@]}" ps

echo
echo "Done. Logs: ${COMPOSE[*]} logs -f --tail=50"
