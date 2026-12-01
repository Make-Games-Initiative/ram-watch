FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RAM_WATCH_DATA=/data
WORKDIR /app
COPY pyproject.toml ./
COPY ram_watch ./ram_watch
RUN pip install --no-cache-dir . && useradd -u 10001 -r -s /usr/sbin/nologin ramwatch \
    && mkdir -p /data && chown 10001:10001 /data
COPY config.toml /app/config.toml
USER 10001
VOLUME ["/data"]
ENTRYPOINT ["ram-watch", "--config", "/app/config.toml"]
CMD ["loop"]
