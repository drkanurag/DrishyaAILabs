FROM python:3.12-slim

WORKDIR /app

RUN useradd --create-home --shell /bin/bash drishya

COPY requirements.txt requirements-runtime.txt requirements-research.txt ./
COPY docker/runtime.txt ./docker/runtime.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=drishya:drishya . .
ENV PYTHONPATH=/app
ENV PYTHONDONTWRITEBYTECODE=1
USER drishya
