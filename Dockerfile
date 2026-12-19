FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Europe/Moscow \
    HOME=/home/app

# tzdata нужен, чтобы datetime.now() в сообщениях показывал московское время.
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 --shell /usr/sbin/nologin app \
    && mkdir -p /data \
    && chown app:app /data

WORKDIR /app

# Зависимости отдельным слоем: пересобираются только при изменении requirements.txt.
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh \
    && chmod +x /usr/local/bin/docker-entrypoint.sh

COPY bot.py ./

# База данных живёт здесь; в compose этот каталог смонтирован с хоста.
VOLUME ["/data"]

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["python", "bot.py"]
