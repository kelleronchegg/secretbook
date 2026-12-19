#!/usr/bin/env bash
# One-time setup on the server: bare git repo + post-receive hook that
# checks out the code and rebuilds the container on every push.
#
# Usage:  sudo bash git-server-setup.sh [workdir] [gitdir]
# Defaults: workdir=/opt/secretbook  gitdir=/opt/git/secretbook.git
#
# Before the first push, the workdir must contain .env and data/book_santa.db
# (both are ignored by git).
set -euo pipefail

WORKDIR="${1:-/opt/secretbook}"
GITDIR="${2:-/opt/git/secretbook.git}"

command -v git >/dev/null 2>&1 || { echo "ERROR: git is not installed" >&2; exit 1; }
command -v docker >/dev/null 2>&1 || { echo "ERROR: docker is not installed" >&2; exit 1; }

mkdir -p "$WORKDIR" "$GITDIR"
git init --bare "$GITDIR" >/dev/null
git --git-dir="$GITDIR" symbolic-ref HEAD refs/heads/main

cat > "$GITDIR/hooks/post-receive" <<'HOOK'
#!/bin/sh
set -e

GIT_DIR="__GITDIR__"
GIT_WORK_TREE="__WORKDIR__"
export GIT_DIR GIT_WORK_TREE

cd "$GIT_WORK_TREE"
git checkout -f

# Keep the currently running image as a rollback point.
if docker image inspect secretbook-bot:latest >/dev/null 2>&1; then
    docker tag secretbook-bot:latest secretbook-bot:previous
fi

docker compose up -d --build
docker compose ps
HOOK

sed -i "s|__GITDIR__|$GITDIR|g; s|__WORKDIR__|$WORKDIR|g" "$GITDIR/hooks/post-receive"
chmod +x "$GITDIR/hooks/post-receive"

# The hook runs as the SSH user who pushes, so hand the directories back when
# the script itself was started via sudo.
if [ "$(id -u)" -eq 0 ] && [ -n "${SUDO_USER:-}" ]; then
    chown -R "$SUDO_USER":"$SUDO_USER" "$WORKDIR" "$GITDIR"
fi

echo "Bare repo: $GITDIR"
echo "Work tree: $WORKDIR"
echo
echo "On the local machine:"
echo "  git remote add prod USER@SERVER:$GITDIR"
echo "  git push prod main"
echo
echo "Make sure $WORKDIR/.env exists before the first push."
