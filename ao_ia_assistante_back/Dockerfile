# syntax=docker/dockerfile:1.4
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libxcb1 libxext6 libsm6 libxrender1 libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade pip && \
    pip install torch==2.12.1 torchvision==0.27.1 --index-url https://download.pytorch.org/whl/cpu && \
    pip install -r requirements.txt

COPY . .
CMD ["sh", "-c", "alembic upgrade head || exit 1; RELOAD=''; [ \"${DEBUG:-false}\" = 'true' ] && RELOAD='--reload'; exec uvicorn main:app --host 0.0.0.0 --port ${BACKEND_PORT:-5000} $RELOAD"]