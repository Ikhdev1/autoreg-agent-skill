FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DISPLAY=:99

RUN apt-get update && apt-get install -y --no-install-recommends \
      xvfb \
      fonts-liberation \
      fonts-noto-color-emoji \
      ca-certificates \
      curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . /app

RUN pip install --upgrade pip \
    && pip install -r requirements.txt \
    && python -m patchright install --with-deps chromium \
    && useradd -m -u 1000 autoreg \
    && mkdir -p /data && chown -R autoreg:autoreg /data /app

USER autoreg
VOLUME ["/data"]

ENTRYPOINT ["python", "/app/scripts/autoreg_mcp.py"]
