FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MICROCOIN_HOST=0.0.0.0 \
    MICROCOIN_PORT=18444 \
    MICROCOIN_DATABASE=/data/microcoin-node.sqlite3

RUN groupadd --system microcoin && useradd --system --gid microcoin --home-dir /nonexistent microcoin \
    && mkdir -p /app /data && chown -R microcoin:microcoin /app /data
WORKDIR /app
COPY --chown=microcoin:microcoin decentralization ./decentralization
USER microcoin
VOLUME ["/data"]
EXPOSE 18444
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:18444/healthz', timeout=3).read()"
CMD ["python", "-m", "decentralization.node"]
