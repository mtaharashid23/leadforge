FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
WORKDIR /app

COPY pyproject.toml ./
COPY leadforge ./leadforge
RUN pip install --no-cache-dir -e ".[dev]" \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

COPY tests ./tests

CMD ["leadforge-worker"]
