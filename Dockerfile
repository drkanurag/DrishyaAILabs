FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
COPY docker/runtime.txt ./docker/runtime.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONPATH=/app
