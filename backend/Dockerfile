# The Flask API for Cloud Run (see DEPLOY.md). Built by `gcloud run deploy --source backend`.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.py .
# Placeholder matching numbers; MATCHING_SETTINGS_FILE points at the real ones when set.
COPY matching_settings.example.json .

# Cloud Run sets PORT and enforces the request timeout itself (--timeout 0).
# One worker with threads: the app is I/O-bound (Firestore, WhatsApp bot).
CMD exec gunicorn --bind ":${PORT}" --workers 1 --threads 8 --timeout 0 run:app
