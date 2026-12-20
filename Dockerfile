# Lecture 11: Dockerfile for Flask + SQLite Web App
FROM python:3.11-slim

WORKDIR /app

# Install dependencies first for Docker layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY . .

# Production environment configuration (Slide 3 & Slide 17)
ENV PORT=2025 \
    LOG_LEVEL=INFO \
    FLASK_DEBUG=false \
    PYTHONUNBUFFERED=1

EXPOSE 2025

# Run via Flask/Gunicorn listening on 0.0.0.0:$PORT
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-2025} --workers 2 --access-logfile - --error-logfile - app:app"]
